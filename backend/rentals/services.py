"""The rules for renting to customers.

Each function is one transaction. They lock the rental first, then its products and then the
items, always in that order, so two requests can't end up waiting for each other. Locking a
product also makes everyone who rents it take turns, which is what lets bookings move between
identical items.

Nothing here talks to the payment provider while it holds a lock. That can take seconds.
"""

import logging
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.models import Asset, CheckOut, Employee, Reservation
from core.services import checkout_event
from events.models import Event
from events.services import new_event, record
from money import books, invoices
from money import services as money
from money.models import Account, Entry, Payment, Refund

from . import exceptions, mail
from .allocation import Busy, Period, plan
from .calendar import BOOKED_AHEAD_DAYS, busy_times, items_of
from .models import Customer, Product, Rental, RentalLine, Shop, shop_of
from .prices import Gst, gst_on, rent_for

logger = logging.getLogger(__name__)

HOLD_FOR = timedelta(minutes=15)
UNPAID_PER_CUSTOMER = 3
# No letters and digits that look alike, because people read these out.
REFERENCE_LETTERS = "23456789ABCDEFGHJKMNPQRSTVWXYZ"

Status = Rental.Status


# --- Prices ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class QuotedLine:
    product: Product
    quantity: int
    rent: int
    deposit: int


@dataclass(frozen=True)
class Quote:
    first_day: date
    last_day: date
    lines: list[QuotedLine]
    gst: Gst

    @property
    def days(self) -> int:
        return (self.last_day - self.first_day).days + 1

    @property
    def rent(self) -> int:
        return sum(line.rent for line in self.lines)

    @property
    def deposit(self) -> int:
        return sum(line.deposit for line in self.lines)

    @property
    def total(self) -> int:
        return self.rent + self.gst.total + self.deposit


def quote(
    shop: Shop, wanted: Sequence[tuple[Product, int]], first: date, last: date, state: str
) -> Quote:
    check_days(shop, first, last)
    days = (last - first).days + 1
    lines = [
        QuotedLine(
            product=product,
            quantity=quantity,
            rent=quantity * rent_for(days, product.daily_price, product.weekly_price),
            deposit=quantity * product.deposit,
        )
        for product, quantity in wanted
    ]
    return Quote(first, last, lines, gst_for(shop, sum(line.rent for line in lines), state))


def gst_for(shop: Shop, amount: int, customer_state: str) -> Gst:
    return gst_on(
        amount, is_registered=bool(shop.gstin), is_same_state=shop.state == customer_state
    )


def today_at(shop: Shop) -> date:
    return timezone.localdate(timezone=ZoneInfo(shop.company.timezone))


def check_days(shop: Shop, first: date, last: date) -> None:
    today = today_at(shop)
    if last < first:
        raise exceptions.InvalidDays("The last day can't be before the first one.")
    if first < today or timezone.now() >= shop.hours_from(first, first)[1]:
        raise exceptions.InvalidDays("The first day is over already. Pick a later one.")
    if (last - first).days >= shop.company.longest_loan_days:
        raise exceptions.InvalidDays(
            f"You can rent for {shop.company.longest_loan_days} days at most."
        )
    if (last - today).days > BOOKED_AHEAD_DAYS:
        raise exceptions.InvalidDays(f"You can book {BOOKED_AHEAD_DAYS} days ahead at most.")


# --- Renting --------------------------------------------------------------------------------


@transaction.atomic
def hold(
    shop: Shop,
    *,
    wanted: Mapping[str, int],
    first_day: date,
    last_day: date,
    customer: Mapping[str, str],
    request_key: str,
) -> Rental:
    """Keeps the items for a customer while they pay. The same key gives the same rental."""
    products = lock_products(shop.company_id, slug__in=wanted, is_published=True)
    if again := Rental.objects.filter(company_id=shop.company_id, request_key=request_key).first():
        return again
    if len(products) != len(wanted):
        raise exceptions.WrongItems("Some of these items can't be rented any more.")
    price = quote(
        shop,
        [(product, wanted[product.slug]) for product in products],
        first_day,
        last_day,
        customer["state"],
    )
    details = dict(customer)
    person, _ = Customer.objects.update_or_create(
        company_id=shop.company_id, email=details.pop("email"), defaults=details
    )
    if person.rentals.filter(status=Status.HELD).count() >= UNPAID_PER_CUSTOMER:
        raise exceptions.TooManyHolds()

    starts_at, ends_at = shop.hours_from(first_day, last_day)
    rental = Rental.objects.create(
        company_id=shop.company_id,
        reference="".join(secrets.choice(REFERENCE_LETTERS) for _ in range(7)),
        customer=person,
        first_day=first_day,
        last_day=last_day,
        starts_at=starts_at,
        ends_at=ends_at,
        rent=price.rent,
        cgst=price.gst.cgst,
        sgst=price.gst.sgst,
        igst=price.gst.igst,
        deposit=price.deposit,
        request_key=request_key,
        held_until=timezone.now() + HOLD_FOR,
    )
    RentalLine.objects.bulk_create(
        RentalLine(
            company_id=shop.company_id,
            rental=rental,
            product=line.product,
            quantity=line.quantity,
            daily_price=line.product.daily_price,
            rent=line.rent,
            deposit=line.deposit,
        )
        for line in price.lines
    )
    keep_items(rental)
    return rental


def lock_products(company_id: int, **which: Any) -> list[Product]:
    products = Product.objects.select_for_update(no_key=True).filter(company_id=company_id)
    return list(products.filter(**which).order_by("pk"))


def keep_items(rental: Rental) -> None:
    """Books an item for everything in the rental, and moves other bookings to make room if
    that's needed. The products have to be locked."""
    period = Period(rental.starts_at, rental.ends_at)
    lines = list(rental.lines.select_related("product"))
    items = items_of(line.product_id for line in lines)
    moves: dict[int, int] = {}
    chosen: list[int] = []
    for line in lines:
        mine = items[line.product_id]
        found = plan(mine, busy_times(mine), line.quantity, period)
        if found is None:
            raise exceptions.NotEnoughLeft(
                f"{line.product.name} isn't free on all of these days any more."
            )
        moves |= found.moves
        chosen += found.items
    try:
        with transaction.atomic():
            move_bookings(moves)
            Reservation.objects.bulk_create(
                Reservation(
                    company_id=rental.company_id,
                    asset_id=item,
                    rental=rental,
                    starts_at=rental.starts_at,
                    ends_at=rental.ends_at,
                )
                for item in chosen
            )
    except IntegrityError as error:
        # An employee booked one of these items in the same moment. PostgreSQL noticed.
        raise exceptions.NotEnoughLeft("Someone else was faster. Please try again.") from error


def move_bookings(moves: Mapping[int, int]) -> None:
    """In one statement, so that two bookings can swap their items."""
    bookings = list(Reservation.objects.filter(pk__in=moves))
    for booking in bookings:
        booking.asset_id = moves[booking.pk]
    if bookings:
        Reservation.objects.bulk_update(bookings, ["asset"])


def lock(rental_id: int) -> Rental:
    rentals = Rental.objects.select_for_update(of=("self",), no_key=True)
    return rentals.select_related("customer", "company").get(pk=rental_id)


def rental_event(event_type: Event.Type, rental: Rental, actor: Employee | None) -> Event:
    data = {
        "reference": rental.reference,
        "status": rental.status,
        "customer_name": rental.customer.full_name,
        "first_day": rental.first_day,
        "last_day": rental.last_day,
        "late_fee": rental.late_fee,
        "damage_fee": rental.damage_fee,
    }
    return new_event(event_type, rental.company_id, data, actor)


# --- Paying ---------------------------------------------------------------------------------


def next_payment(rental: Rental) -> Payment:
    """What the customer has to pay now. It talks to the provider, so not in a transaction."""
    if rental.status == Status.HELD:
        amount, purpose = rental.total, Payment.Purpose.RENTAL
    elif rental.owed:
        amount, purpose = rental.owed, Payment.Purpose.REST
    else:
        raise exceptions.NothingToPay()
    open_one = rental.payments.filter(
        purpose=purpose, amount=amount, status=Payment.Status.PENDING
    ).first()
    return open_one or money.start_payment(rental.company, rental.pk, amount, purpose)


@transaction.atomic
def payment_arrived(payment: Payment, payment_number: str) -> Rental:
    """Someone paid. The browser and the provider both say so, in any order, and the provider
    may say it twice, or an hour later. Only the first time counts."""
    rental = lock(payment.rental_id)
    if not money.mark_paid(payment, payment_number):
        return rental
    source = f"payment:{payment.pk}"

    if payment.purpose == Payment.Purpose.REST:
        books.record(
            rental.company_id,
            Entry.Kind.PAID,
            source,
            {Account.PROVIDER: payment.amount, Account.RECEIVABLE: -payment.amount},
            rental_id=rental.pk,
        )
        if rental.owed < 0:  # They paid twice, in two tabs.
            pay_back(payment, payment.amount, Refund.Reason.NOT_NEEDED, Account.RECEIVABLE)
        return rental

    books.record(
        rental.company_id,
        Entry.Kind.PAID,
        source,
        {Account.PROVIDER: payment.amount, Account.ADVANCES: -payment.amount},
        rental_id=rental.pk,
    )
    if rental.status == Status.EXPIRED:
        get_items_again(rental)
    if rental.status == Status.HELD:
        rental.status = Status.CONFIRMED
        rental.save(update_fields=["status"])
        record([rental_event(Event.Type.RENTAL_CONFIRMED, rental, None)])
        transaction.on_commit(lambda: mail.confirmed(rental))
    else:
        # The items are gone, or this is the second payment for the same rental.
        pay_back(payment, payment.amount, Refund.Reason.NOT_NEEDED, Account.ADVANCES)
        transaction.on_commit(lambda: mail.paid_back(rental, payment.amount))
    return rental


def get_items_again(rental: Rental) -> None:
    """They paid after we gave up on them. If the items are still free, all is well."""
    lock_products(rental.company_id, lines__rental=rental)
    try:
        with transaction.atomic():
            keep_items(rental)
    except exceptions.NotEnoughLeft:
        logger.info("paid too late", extra={"rental": rental.reference})
    else:
        rental.status = Status.HELD


def pay_back(payment: Payment, amount: int, reason: Refund.Reason, account: Account) -> None:
    """Promises to pay back money that's in one of our accounts."""
    refund = money.refund(payment, amount, reason)
    books.record(
        payment.company_id,
        Entry.Kind.REFUND,
        f"refund:{refund.pk}",
        {account: amount, Account.REFUNDS: -amount},
        rental_id=payment.rental_id,
    )


@transaction.atomic
def give_up_waiting(rental_id: int) -> bool:
    """Nobody paid, so others can have the items."""
    rental = lock(rental_id)
    if rental.status != Status.HELD or rental.held_until > timezone.now():
        return False
    rental.status = Status.EXPIRED
    rental.ended_at = timezone.now()
    rental.save(update_fields=["status", "ended_at"])
    release_items(rental, Reservation.Status.EXPIRED)
    return True


def release_items(rental: Rental, status: Reservation.Status) -> None:
    rental.reservations.filter(status=Reservation.Status.ACTIVE).update(status=status)


# --- Cancelling -----------------------------------------------------------------------------


def cancellation_fee(rental: Rental, shop: Shop) -> int:
    """Nothing if it's early enough, then the price of one day. And all of the rent for someone
    who never came: nobody else could have those items."""
    now = timezone.now()
    free_until = rental.starts_at - timedelta(hours=shop.free_cancellation_hours)
    if rental.status != Status.CONFIRMED or now <= free_until:
        return 0
    if now >= rental.ends_at:
        return rental.rent
    one_day = sum(line.quantity * line.daily_price for line in rental.lines.all())
    return min(one_day, rental.rent)


@transaction.atomic
def cancel(rental_id: int, *, actor: Employee | None = None) -> Rental:
    """By the customer, or by the company. When the company cancels, it never costs anything."""
    rental = lock(rental_id)
    if rental.status not in (Status.HELD, Status.CONFIRMED):
        raise exceptions.WrongStatus("This rental can't be cancelled any more.")
    if rental.status == Status.CONFIRMED:
        shop = shop_of(rental.company)
        fee = 0 if actor else cancellation_fee(rental, shop)
        gst = gst_for(shop, fee, rental.customer.state)
        kept = fee + gst.total
        if kept:
            books.record(
                rental.company_id,
                Entry.Kind.CANCELLED,
                f"cancelled:{rental.pk}",
                {
                    Account.ADVANCES: kept,
                    Account.FEES: -fee,
                    Account.CGST: -gst.cgst,
                    Account.SGST: -gst.sgst,
                    Account.IGST: -gst.igst,
                },
                rental_id=rental.pk,
            )
        back = rental.total - kept
        pay_back(rental.paid_with(), back, Refund.Reason.CANCELLED, Account.ADVANCES)
        transaction.on_commit(lambda: mail.cancelled(rental, back))
    rental.status = Status.CANCELLED
    rental.ended_at = timezone.now()
    rental.save(update_fields=["status", "ended_at"])
    release_items(rental, Reservation.Status.CANCELLED)
    record([rental_event(Event.Type.RENTAL_CANCELLED, rental, actor)])
    return rental


# --- Handing over ---------------------------------------------------------------------------


@transaction.atomic
def hand_over(
    rental_id: int, tags: Sequence[str], *, actor: Employee, at: datetime | None = None
) -> Rental:
    """The customer takes the items along. These are the ones that were really handed over,
    which don't have to be the ones that were booked, as long as they're the same.

    `at` is for demo companies, where some rentals are older than the company.
    """
    rental = lock(rental_id)
    now = at or timezone.now()
    if rental.status != Status.CONFIRMED:
        raise exceptions.WrongStatus(f"This rental is {rental.get_status_display().lower()}.")
    if now >= rental.ends_at:
        raise exceptions.InvalidDays("The days of this rental are over.")
    lines = list(rental.lines.select_related("product"))
    lock_products(rental.company_id, pk__in=[line.product_id for line in lines])
    items = chosen_items(rental, lines, tags)
    make_room(rental, lines, items, Period(min(now, rental.starts_at), rental.ends_at))

    checkouts = CheckOut.objects.bulk_create(
        CheckOut(
            company_id=rental.company_id,
            asset=item,
            rental=rental,
            checked_out_at=now,
            due_at=rental.ends_at,
        )
        for item in items
    )
    Asset.objects.filter(pk__in=[item.pk for item in items]).update(
        status=Asset.Status.CHECKED_OUT, updated_at=now
    )
    checkout_of = {checkout.asset_id: checkout for checkout in checkouts}
    bookings = list(rental.reservations.active())
    for booking in bookings:
        booking.status = Reservation.Status.FULFILLED
        booking.checkout = checkout_of[booking.asset_id]
    Reservation.objects.bulk_update(bookings, ["status", "checkout"])

    rental.status = Status.OUT
    rental.handed_over_at = now
    rental.save(update_fields=["status", "handed_over_at"])
    books.record(
        rental.company_id,
        Entry.Kind.HANDED_OVER,
        f"handed-over:{rental.pk}",
        {
            # What was paid ahead is now earned, except for the deposit.
            Account.ADVANCES: rental.total,
            Account.RENT: -rental.rent,
            Account.CGST: -rental.cgst,
            Account.SGST: -rental.sgst,
            Account.IGST: -rental.igst,
            Account.DEPOSITS: -rental.deposit,
        },
        rental_id=rental.pk,
    )
    issue_invoice(
        rental,
        [
            {
                "text": f"Rent of {line.product.name}",
                "quantity": line.quantity,
                "days": rental.days,
                "amount": line.rent,
            }
            for line in lines
        ],
        Gst(rental.cgst, rental.sgst, rental.igst),
    )
    for item in items:
        item.status = Asset.Status.CHECKED_OUT
    record(
        [
            rental_event(Event.Type.RENTAL_HANDED_OVER, rental, actor),
            *(checkout_event(Event.Type.CHECKED_OUT, checkout, actor) for checkout in checkouts),
        ]
    )
    return rental


def chosen_items(rental: Rental, lines: Sequence[RentalLine], tags: Sequence[str]) -> list[Asset]:
    """The items with these tags, if they're what the customer rented."""
    items = list(
        Asset.objects.select_for_update(of=("self",), no_key=True)
        .filter(company_id=rental.company_id, asset_tag__in=tags)
        .order_by("pk")
    )
    if unknown := set(tags) - {item.asset_tag for item in items}:
        raise exceptions.WrongItems(f"There's no item with the tag {sorted(unknown)[0]}.")
    for item in items:
        if item.status != Asset.Status.AVAILABLE:
            raise exceptions.WrongItems(f"{item.asset_tag} isn't here.")
    for line in lines:
        count = sum(item.product_id == line.product_id for item in items)
        if count != line.quantity:
            raise exceptions.WrongItems(
                f"This rental needs {line.quantity} of {line.product.name}, and not {count}."
            )
    if len(items) != sum(line.quantity for line in lines):
        raise exceptions.WrongItems("Some of these items aren't part of this rental.")
    return items


def make_room(
    rental: Rental, lines: Sequence[RentalLine], items: Sequence[Asset], period: Period
) -> None:
    """Moves our own bookings to the items that were picked up, and other customers' bookings
    away from them."""
    own = list(rental.reservations.active().select_related("asset"))
    is_as_booked = {booking.asset_id for booking in own} == {item.pk for item in items}
    if is_as_booked and period.start == rental.starts_at:
        return
    moves: dict[int, int] = {}
    everything = items_of(line.product_id for line in lines)
    for line in lines:
        mine = everything[line.product_id]
        taken = [item for item in items if item.product_id == line.product_id]
        busy = busy_times(mine, except_for=rental)
        rest = [entry for entry in busy if not is_in_the_way(entry, taken, period)]
        rest += [Busy(item.pk, period) for item in taken]
        for entry in busy:
            if not is_in_the_way(entry, taken, period):
                continue
            found = plan(mine, rest, 1, entry.period) if entry.booking else None
            if found is None or entry.booking is None:
                tag = next(item.asset_tag for item in taken if item.pk == entry.item)
                raise exceptions.KeptForSomeoneElse(
                    f"{tag} is kept for someone else. Please take another one."
                )
            moves |= {entry.booking: found.items[0]} | found.moves
            rest = [
                Busy(found.moves.get(other.booking or 0, other.item), other.period, other.booking)
                for other in rest
            ]
            rest.append(Busy(found.items[0], entry.period, entry.booking))
        # By the product, and not by looking in `mine`. The item that they booked may need a
        # repair by now, and then it isn't in there.
        bookings = [one.pk for one in own if one.asset.product_id == line.product_id]
        moves |= dict(zip(bookings, (item.pk for item in taken), strict=True))
    move_bookings(moves)


def is_in_the_way(entry: Busy, taken: Sequence[Asset], period: Period) -> bool:
    return entry.item in {item.pk for item in taken} and entry.period.overlaps(period)


# --- Coming back ----------------------------------------------------------------------------


def item_came_back(checkout: CheckOut) -> None:
    """Runs in the transaction that returns an item, wherever that was: at the counter, or
    with someone's phone. When it's the last one, the rental is ready to be closed."""
    if checkout.rental_id is None:
        return
    rental = lock(checkout.rental_id)
    if rental.checkouts.filter(returned_at=None).exists():
        return
    rental.status = Status.BACK
    rental.returned_at = timezone.now()
    rental.late_fee = late_fee_for(rental)
    rental.save(update_fields=["status", "returned_at", "late_fee"])
    record([rental_event(Event.Type.RENTAL_RETURNED, rental, None)])


def late_fee_for(rental: Rental) -> int:
    """Every day too late costs the normal price of a day, for each item that was late."""
    price = {line.product_id: line.daily_price for line in rental.lines.all()}
    zone = ZoneInfo(rental.company.timezone)
    return sum(
        max(0, (local_day(checkout.returned_at, zone) - rental.last_day).days)
        * price[checkout.asset.product_id or 0]
        for checkout in rental.checkouts.select_related("asset")
        if checkout.returned_at
    )


def local_day(moment: datetime, zone: ZoneInfo) -> date:
    return moment.astimezone(zone).date()


@transaction.atomic
def close(rental_id: int, *, damage_fee: int, actor: Employee) -> Rental:
    """Someone looked at the items. Fees come out of the deposit, and the rest goes back."""
    rental = lock(rental_id)
    if rental.status != Status.BACK:
        raise exceptions.WrongStatus("Everything has to be back before you can close this.")
    shop = shop_of(rental.company)
    gst = gst_for(shop, rental.late_fee, rental.customer.state)
    rental.damage_fee = damage_fee
    rental.fee_gst = gst.total
    rental.status = Status.CLOSED
    rental.ended_at = timezone.now()
    rental.save(update_fields=["status", "damage_fee", "fee_gst", "ended_at"])

    from_deposit = min(rental.fees, rental.deposit)
    if rental.fees:
        books.record(
            rental.company_id,
            Entry.Kind.SETTLED,
            f"settled:{rental.pk}",
            {
                Account.DEPOSITS: from_deposit,
                Account.RECEIVABLE: rental.fees - from_deposit,
                Account.FEES: -rental.late_fee,
                Account.DAMAGES: -damage_fee,
                Account.CGST: -gst.cgst,
                Account.SGST: -gst.sgst,
                Account.IGST: -gst.igst,
            },
            rental_id=rental.pk,
        )
    if rental.late_fee:
        late = {"text": "Late return", "quantity": 1, "days": None, "amount": rental.late_fee}
        issue_invoice(rental, [late], gst)
    if back := rental.deposit - from_deposit:
        pay_back(rental.paid_with(), back, Refund.Reason.DEPOSIT, Account.DEPOSITS)
    record([rental_event(Event.Type.RENTAL_CLOSED, rental, actor)])
    transaction.on_commit(lambda: mail.closed(rental))
    return rental


def issue_invoice(rental: Rental, lines: list[dict[str, Any]], gst: Gst) -> None:
    """Keeps a copy of everything on it, because names and addresses change later."""
    shop, customer = shop_of(rental.company), rental.customer
    amount = sum(line["amount"] for line in lines)
    content = {
        "seller": {
            "name": shop.legal_name or rental.company.name,
            "address": shop.address,
            "state": shop.get_state_display(),
            "gstin": shop.gstin,
        },
        "buyer": {
            "name": customer.full_name,
            "address": customer.address,
            "state": customer.get_state_display(),
            "gstin": customer.gstin,
        },
        "reference": rental.reference,
        "first_day": rental.first_day.isoformat(),
        "last_day": rental.last_day.isoformat(),
        "lines": lines,
        "amount": amount,
        "cgst": gst.cgst,
        "sgst": gst.sgst,
        "igst": gst.igst,
        "total": amount + gst.total,
    }
    invoices.issue(rental.company_id, rental.pk, today_at(shop), content)


# --- Products -------------------------------------------------------------------------------


@transaction.atomic
def set_items(product: Product, tags: set[str]) -> None:
    """These items, and no others, are this product. An item can only be one product."""
    lock_products(product.company_id, pk=product.pk)
    items = Asset.objects.filter(company_id=product.company_id)
    wanted = set(items.filter(asset_tag__in=tags).values_list("asset_tag", flat=True))
    if unknown := tags - wanted:
        raise exceptions.WrongItems(f"There's no item with the tag {sorted(unknown)[0]}.")
    leaving = items.filter(product=product).exclude(asset_tag__in=tags)
    moving = items.filter(asset_tag__in=tags).exclude(product=product).exclude(product=None)
    for item in [*leaving, *moving]:
        if item.reservations.active().exclude(rental=None).exists():
            raise exceptions.KeptForSomeoneElse(
                f"A customer has booked {item.asset_tag}. Change it when that rental is over."
            )
    leaving.update(product=None)
    items.filter(asset_tag__in=tags).update(product=product)
