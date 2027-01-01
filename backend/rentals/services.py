"""The rules for renting to customers.

Each function is one transaction. They lock the rental first, then its products and then the
items, always in that order, so two requests can't end up waiting for each other.

Nothing here talks to the payment provider while it holds a lock. That can take seconds.
"""

import logging
import secrets
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Q

from common import clock
from core.models import Asset, CheckOut, Employee, Reservation
from core.services import checkout_event
from events.models import Event
from events.services import record
from money import books, invoices
from money import services as money
from money.models import Account, Entry, Payment, Provider, Refund, arrives_in

from . import agreements, exceptions, identity, mail
from .agreements import Signature, Without
from .allocation import Period
from .calendar import items_of
from .fees import kept_when_cancelled, late_fee
from .history import rental_event
from .models import (
    Customer,
    KitContent,
    LineContent,
    Product,
    Rental,
    RentalLine,
    Shop,
    last_digits,
    payments_of,
    shop_of,
)
from .picking import (
    chosen_items,
    keep_items,
    lines_of,
    lock_needs,
    lock_products,
    lock_wanted,
    make_room,
    move_bookings,
    moves_away_from,
    release_items,
)
from .prices import Bill, Gst, rent_for
from .quotes import Quote, bill_for, check_days, quote, today_at
from .states import place_of_supply

logger = logging.getLogger(__name__)

HOLD_FOR = timedelta(minutes=15)
ANSWER_WITHIN = timedelta(hours=24)
UNPAID_PER_CUSTOMER = 3
# No letters and digits that look alike, because people read these out.
REFERENCE_LETTERS = "23456789ABCDEFGHJKMNPQRSTVWXYZ"

Status = Rental.Status
# From here on, what they haven't paid is a debt, and not only missing.
AFTER_PICKUP = (Status.OUT, Status.BACK, Status.CLOSED)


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
    """Keeps the items for a customer while they pay. The same key gives the same rental.

    A shop that can't be paid online gets a request instead, and a day to answer it.
    """
    products = lock_wanted(shop.company_id, wanted, only_published=True)
    if again := Rental.objects.filter(company_id=shop.company_id, request_key=request_key).first():
        return again
    check_days(shop, first_day, last_day)
    price = quote(shop, all_of(wanted, products), first_day, last_day, customer["state"])
    if find_blocked(shop.company_id, customer):
        raise exceptions.AskTheShop()
    person = remember_customer(shop.company_id, customer)
    if person.rentals.filter(status=Status.HELD).count() >= UNPAID_PER_CUSTOMER:
        raise exceptions.TooManyHolds()
    is_request = money.provider_for(shop.company) is None
    rental = make_rental(
        shop, price, person, request_key=request_key, status=Status.HELD, is_request=is_request
    )
    if is_request:
        mail.later(rental, lambda: mail.requested(rental, shop))
    return rental


@transaction.atomic
def accept(rental_id: int, *, actor: Employee) -> Rental:
    """Yes to a request. They pay when they come, or before."""
    rental = lock(rental_id)
    if rental.status != Status.HELD:
        raise exceptions.WrongStatus("Nobody is waiting for an answer any more.")
    confirm(rental, actor)
    return rental


@transaction.atomic
def rent_at_counter(
    shop: Shop,
    *,
    wanted: Mapping[str, int],
    first_day: date,
    last_day: date,
    customer: Customer | Mapping[str, str],
    actor: Employee,
    request_key: str,
    discount: int = 0,
    deposit: int | None = None,
) -> Rental:
    """Someone is standing at the counter, or calls. They can pay now, later, or in parts."""
    products = lock_wanted(shop.company_id, wanted)
    if again := Rental.objects.filter(company_id=shop.company_id, request_key=request_key).first():
        return again
    check_days(shop, first_day, last_day, at_counter=True)
    details = contact_of(customer) if isinstance(customer, Customer) else customer
    price = quote(
        shop,
        all_of(wanted, products),
        first_day,
        last_day,
        details["state"],
        discount=discount,
        deposit=deposit,
    )
    if blocked := find_blocked(shop.company_id, details):
        raise exceptions.CustomerBlocked(f"You don't rent to {blocked.full_name} any more.")
    if not isinstance(customer, Customer):
        customer = remember_customer(shop.company_id, details)
    rental = make_rental(
        shop, price, customer, request_key=request_key, status=Status.CONFIRMED, made_by=actor
    )
    record([rental_event(Event.Type.RENTAL_CONFIRMED, rental, actor)])
    mail.later(rental, lambda: mail.booked(rental))
    return rental


def all_of(wanted: Mapping[str, int], products: Sequence[Product]) -> list[tuple[Product, int]]:
    if len(products) != len(wanted):
        raise exceptions.WrongItems("Some of these items can't be rented any more.")
    return [(product, wanted[product.slug]) for product in products]


def make_rental(
    shop: Shop,
    price: Quote,
    customer: Customer,
    *,
    request_key: str,
    status: Status,
    is_request: bool = False,
    made_by: Employee | None = None,
) -> Rental:
    starts_at, ends_at = shop.hours_from(price.first_day, price.last_day)
    rental = Rental.objects.create(
        company_id=shop.company_id,
        reference="".join(secrets.choice(REFERENCE_LETTERS) for _ in range(7)),
        customer=customer,
        status=status,
        first_day=price.first_day,
        last_day=price.last_day,
        starts_at=starts_at,
        ends_at=ends_at,
        discount=price.discount,
        deposit=price.deposit,
        **amounts_of(price.bill),
        request_key=request_key,
        held_until=clock.now() + (ANSWER_WITHIN if is_request else HOLD_FOR),
        is_request=is_request,
        created_at=clock.now(),
        made_by=made_by,
    )
    RentalLine.objects.bulk_create(
        RentalLine(
            company_id=shop.company_id,
            rental=rental,
            product=line.product,
            quantity=line.quantity,
            daily_price=line.product.daily_price,
            weekly_price=line.product.weekly_price,
            gst_percent=line.product.gst_percent,
            rent=line.rent,
            deposit=line.deposit,
            discount=line.discount,
        )
        for line in price.lines
    )
    LineContent.objects.bulk_create(
        LineContent(
            company_id=shop.company_id,
            line=line,
            product=content.product,
            quantity=content.quantity,
            daily_price=content.product.daily_price,
        )
        for line in rental.lines.prefetch_related("product__contents__product")
        for content in line.product.contents.all()
    )
    keep_items(rental)
    return rental


def amounts_of(bill: Bill) -> dict[str, Any]:
    """The fields of a rental that say what the rent is, and the tax on it."""
    return {
        "rent": bill.amount,
        **asdict(bill.gst),
        "taxes": bill.as_data(),
        "rounding": bill.rounding,
    }


def tax_of(bill: Bill) -> dict[Account, int]:
    """What we owe the tax office because of this bill, for the books."""
    return {
        Account.CGST: -bill.gst.cgst,
        Account.SGST: -bill.gst.sgst,
        Account.IGST: -bill.gst.igst,
        Account.ROUNDING: -bill.rounding,
    }


def lock(rental_id: int) -> Rental:
    rentals = Rental.objects.select_for_update(of=("self",), no_key=True)
    return rentals.select_related("customer", "company").get(pk=rental_id)


# --- Customers ------------------------------------------------------------------------------


def contact_of(customer: Customer) -> dict[str, str]:
    return {name: getattr(customer, name) for name in ("email", "phone", "state")}


def remember_customer(company_id: int, details: Mapping[str, str]) -> Customer:
    """Whoever gives the same phone number and the same email is the same person. At the counter,
    the phone number is enough, because someone there knows whom they're talking to."""
    same_phone = Customer.objects.filter(
        company_id=company_id, phone_digits=last_digits(details["phone"])
    )
    given = {name: value for name, value in details.items() if name != "email"}
    if not details["email"] and (known := same_phone.order_by("-id").first()):
        for name, value in given.items():
            if value:
                setattr(known, name, value)
        known.save(update_fields=list(given))
        return known
    return same_phone.update_or_create(
        email=details["email"], defaults=given, create_defaults=given | {"company_id": company_id}
    )[0]


def find_blocked(company_id: int, details: Mapping[str, str]) -> Customer | None:
    """One of both is enough here. Otherwise, a new email address would unblock anyone."""
    same = Q(phone_digits=last_digits(details["phone"]))
    if details["email"]:
        same |= Q(email=details["email"])
    return Customer.objects.filter(same, company_id=company_id, is_blocked=True).first()


# --- Paying ---------------------------------------------------------------------------------


def next_payment(rental: Rental) -> Payment:
    """What the customer has to pay now. It talks to the provider, so not in a transaction."""
    amount = rental.owed
    if amount <= 0:
        raise exceptions.NothingToPay()
    purpose = purpose_now(rental)
    open_one = rental.payments.filter(
        purpose=purpose, amount=amount, status=Payment.Status.PENDING
    ).first()
    return open_one or money.start_payment(rental.company, rental.pk, amount, purpose)


def purpose_now(rental: Rental) -> Payment.Purpose:
    is_over = rental.status == Status.CLOSED
    return Payment.Purpose.REST if is_over else Payment.Purpose.RENTAL


@transaction.atomic
def payment_arrived(payment: Payment, payment_number: str) -> Rental:
    """Someone paid online. The browser and the provider both say so, in any order, and the
    provider may say it twice, or an hour later. Only the first time counts."""
    rental = lock(payment.rental_id)
    if not money.mark_paid(payment, payment_number):
        return rental
    if rental.status == Status.EXPIRED:
        get_items_again(rental)
    if too_much := count_payment(rental, payment):
        # The items are gone, or they paid twice, such as in two tabs or also at the counter.
        mail.later(rental, lambda: mail.paid_back(rental, too_much))
    elif rental.status == Status.HELD:
        confirm(rental, None)
    return rental


@transaction.atomic
def take_payment(
    rental_id: int, *, amount: int, provider: Provider, note: str = "", actor: Employee
) -> Rental:
    """Someone at the counter has the money in their hand, or on the screen of their phone."""
    rental = lock(rental_id)
    owed = rental.owed
    if owed <= 0:
        raise exceptions.NothingToPay()
    if amount > owed:
        raise exceptions.TooMuch(f"Only {mail.rupees(owed)} is open.")
    payment = money.take_by_hand(
        rental.company_id,
        rental.pk,
        amount,
        purpose_now(rental),
        provider=provider,
        note=note,
        taken_by=actor,
    )
    count_payment(rental, payment)
    record([payment_event(Event.Type.PAYMENT_TAKEN, rental, actor, amount, provider)])
    if rental.status == Status.HELD:
        # They began online, and then came to the shop. Whoever takes money also says yes.
        confirm(rental, actor)
    return rental


@transaction.atomic
def undo_payment(payment_id: UUID, *, actor: Employee) -> Rental:
    """Someone wrote down a payment that never came, or the wrong amount. Nothing is deleted:
    the books show both."""
    payment = Payment.objects.get(pk=payment_id)
    rental = lock(payment.rental_id)
    payment.refresh_from_db()
    if not payment.is_by_hand or not payment.left or rental.status == Status.CANCELLED:
        raise exceptions.CannotUndo()
    amount = payment.left
    refund = give_back(payment, amount, Refund.Reason.MISTAKE, theirs(rental), by_hand=True)
    money.paid_back_by_hand(refund, Provider(payment.provider), actor)
    record([payment_event(Event.Type.PAYMENT_UNDONE, rental, actor, amount, payment.provider)])
    return rental


@transaction.atomic
def paid_back_by_hand(refund: Refund, *, provider: Provider, actor: Employee) -> Rental:
    rental = lock(refund.payment.rental_id)
    if not money.paid_back_by_hand(refund, provider, actor):
        raise exceptions.PaidBackAlready()
    record([payment_event(Event.Type.PAID_BACK, rental, actor, refund.amount, provider)])
    return rental


def payment_event(
    event_type: Event.Type, rental: Rental, actor: Employee, amount: int, provider: str
) -> Event:
    return rental_event(event_type, rental, actor, amount=amount, provider=provider)


def theirs(rental: Rental) -> Account:
    """Where the customer's side of a payment belongs: they pay ahead, or they pay a debt."""
    return Account.RECEIVABLE if rental.status in AFTER_PICKUP else Account.ADVANCES


def count_payment(rental: Rental, payment: Payment) -> int:
    """Writes it in the books. What's more than they owe goes back, and that's the answer."""
    account = theirs(rental)
    books.record(
        rental.company_id,
        Entry.Kind.PAID,
        f"payment:{payment.pk}",
        {arrives_in(payment.provider): payment.amount, account: -payment.amount},
        rental_id=rental.pk,
    )
    too_much = min(max(0, -rental.owed), payment.amount)
    if too_much:
        give_back(payment, too_much, Refund.Reason.NOT_NEEDED, account)
    return too_much


def confirm(rental: Rental, actor: Employee | None) -> None:
    rental.status = Status.CONFIRMED
    rental.save(update_fields=["status"])
    record([rental_event(Event.Type.RENTAL_CONFIRMED, rental, actor)])
    mail.later(rental, lambda: mail.confirmed(rental))
    if actor is None:
        mail.later(rental, lambda: mail.ordered(rental, shop_of(rental.company)))


def get_items_again(rental: Rental) -> None:
    """They paid after we gave up on them. If the items are still free, all is well."""
    lock_needs(rental)
    try:
        with transaction.atomic():
            keep_items(rental)
    except exceptions.NotEnoughLeft:
        logger.info("paid too late", extra={"rental": rental.reference})
    else:
        rental.status = Status.HELD


def pay_back(
    rental: Rental,
    amount: int,
    reason: Refund.Reason,
    account: Account,
    *,
    by: Provider | None = None,
    actor: Employee | None = None,
) -> None:
    """Out of everything they paid. Online payments go back by themselves, and for the others,
    someone has to do it. `by` says that someone just did, for all of it."""
    payments = sorted(payments_of(rental.pk), key=lambda one: one.is_by_hand != bool(by))
    for payment in payments:
        part = min(amount, payment.left)
        if part:
            refund = give_back(payment, part, reason, account, by_hand=bool(by))
            amount -= part
            if by and actor:
                money.paid_back_by_hand(refund, by, actor)
    if amount:
        raise RuntimeError("Nobody gets back more than they paid.")


def give_back(
    payment: Payment, amount: int, reason: Refund.Reason, account: Account, *, by_hand: bool = False
) -> Refund:
    """Promises to pay back a part of one payment, out of one of our accounts."""
    refund = money.refund(payment, amount, reason, by_hand=by_hand)
    books.record(
        payment.company_id,
        Entry.Kind.REFUND,
        f"refund:{refund.pk}",
        {account: amount, Account.REFUNDS: -amount},
        rental_id=payment.rental_id,
    )
    return refund


@transaction.atomic
def give_up_waiting(rental_id: int) -> bool:
    """Nobody paid, so others can have the items."""
    rental = lock(rental_id)
    if rental.status != Status.HELD or rental.held_until > clock.now():
        return False
    rental.status = Status.EXPIRED
    rental.ended_at = clock.now()
    rental.save(update_fields=["status", "ended_at"])
    release_items(rental, Reservation.Status.EXPIRED)
    if rental.is_request:
        mail.later(rental, lambda: mail.not_answered(rental))
    return True


# --- Cancelling -----------------------------------------------------------------------------


@transaction.atomic
def cancel(
    rental_id: int, *, actor: Employee | None = None, pay_back_by: Provider | None = None
) -> Rental:
    """By the customer, or by the company. When the company cancels, it never costs anything."""
    rental = lock(rental_id)
    if rental.status not in (Status.HELD, Status.CONFIRMED):
        raise exceptions.WrongStatus("This rental can't be cancelled any more.")
    shop, paid = shop_of(rental.company), rental.paid
    fee = Bill() if actor else kept_when_cancelled(rental, shop, paid)
    if fee.total:
        books.record(
            rental.company_id,
            Entry.Kind.CANCELLED,
            f"cancelled:{rental.pk}",
            {
                Account.ADVANCES: fee.total,
                Account.FEES: -fee.amount,
                **tax_of(fee),
            },
            rental_id=rental.pk,
        )
        issue_invoice(rental, fee_lines("Cancelled too late", fee), fee)
    if back := paid - fee.total:
        pay_back(
            rental, back, Refund.Reason.CANCELLED, Account.ADVANCES, by=pay_back_by, actor=actor
        )
    if rental.status == Status.CONFIRMED:
        mail.later(rental, lambda: mail.cancelled(rental))
    rental.status = Status.CANCELLED
    rental.ended_at = clock.now()
    rental.save(update_fields=["status", "ended_at"])
    release_items(rental, Reservation.Status.CANCELLED)
    record([rental_event(Event.Type.RENTAL_CANCELLED, rental, actor)])
    return rental


# --- Handing over ---------------------------------------------------------------------------


@transaction.atomic
def hand_over(
    rental_id: int,
    tags: Sequence[str],
    *,
    actor: Employee,
    pays_later: bool = False,
    without: Without | None = None,
    signature: Signature | None = None,
) -> Rental:
    """The customer takes the items along. These are the ones that were really handed over,
    which don't have to be the ones that were booked, as long as they're the same."""
    rental = lock(rental_id)
    now = clock.now()
    if rental.status != Status.CONFIRMED:
        raise exceptions.WrongStatus(f"This rental is {rental.get_status_display().lower()}.")
    if now >= rental.ends_at:
        raise exceptions.InvalidDays("The days of this rental are over.")
    owed = rental.owed
    if owed > 0 and not pays_later:
        raise exceptions.NotPaidYet(f"{mail.rupees(owed)} is still open.")
    if identity.is_needed(rental):
        raise exceptions.IdNeeded()
    needs = lock_needs(rental)
    items = chosen_items(rental, needs, tags)
    products = {need.product.pk: need.product for need in needs}
    taken = agreements.what_they_take(items, products, without or {})
    agreements.make_sure_its_signed(rental, taken, signature, actor)
    make_room(rental, needs, items, Period(min(now, rental.starts_at), rental.ends_at))

    checkouts = CheckOut.objects.bulk_create(
        CheckOut(
            company_id=rental.company_id,
            asset=one.item,
            rental=rental,
            checked_out_at=now,
            due_at=rental.ends_at,
            parts=one.parts,
        )
        for one in taken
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
            # What was paid ahead is now earned, except for the deposit. The rest is a debt.
            Account.ADVANCES: rental.total - owed,
            Account.RECEIVABLE: owed,
            Account.RENT: -rental.rent,
            **tax_of(rental.bill),
            Account.DEPOSITS: -rental.deposit,
        },
        rental_id=rental.pk,
    )
    issue_invoice(rental, rent_lines(rental), rental.bill)
    for item in items:
        item.status = Asset.Status.CHECKED_OUT
    record(
        [
            rental_event(Event.Type.RENTAL_HANDED_OVER, rental, actor),
            *(checkout_event(Event.Type.CHECKED_OUT, checkout, actor) for checkout in checkouts),
        ]
    )
    return rental


def rent_lines(rental: Rental) -> list[dict[str, Any]]:
    """For the invoice. Each rate has its own part of the discount, because that changes the tax."""
    found = []
    less: dict[int, int] = defaultdict(int)
    for line in lines_of(rental):
        percent = line.gst_percent if rental.tax else 0
        less[percent] += line.discount
        text = f"Rent of {line.product.name}"
        found.append(
            invoice_line(text, line.rent, percent, line.quantity, rental.days, in_words(line))
        )
    if rest := rental.discount - sum(less.values()):
        less[next(iter(less))] += rest  # From before the lines knew their part.
    return found + [
        invoice_line("Discount", -amount, percent) for percent, amount in less.items() if amount
    ]


def fee_lines(text: str, bill: Bill, days: int | None = None) -> list[dict[str, Any]]:
    """One line for each rate of GST."""
    return [invoice_line(text, part.amount, part.percent, days=days) for part in bill.parts]


def invoice_line(
    text: str,
    amount: int,
    gst_percent: int,
    quantity: int = 1,
    days: int | None = None,
    contents: str = "",
) -> dict[str, Any]:
    return {
        "text": text,
        "contents": contents,
        "quantity": quantity,
        "days": days,
        "amount": amount,
        "gst_percent": gst_percent,
    }


def in_words(line: RentalLine) -> str:
    """What's in a kit: "Sony FX3, 2 x LED panel 60W". Empty for everything else."""
    return ", ".join(
        f"{one.quantity} x {one.product.name}" if one.quantity > 1 else one.product.name
        for one in line.contents.all()
    )


# --- Keeping it longer ----------------------------------------------------------------------


@dataclass(frozen=True)
class Extension:
    """What some more days cost. They're priced like one long rental, so a week stays cheap."""

    last_day: date
    extra: dict[int, int]
    bill: Bill

    @property
    def rent(self) -> int:
        return self.bill.amount

    @property
    def gst(self) -> Gst:
        return self.bill.gst

    @property
    def total(self) -> int:
        return self.bill.total


def extension(rental: Rental, last_day: date) -> Extension:
    shop = shop_of(rental.company)
    if last_day <= rental.last_day:
        raise exceptions.InvalidDays("That isn't longer than before.")
    days = (last_day - rental.first_day).days + 1
    if days > rental.company.longest_loan_days:
        raise exceptions.InvalidDays(
            f"You can rent for {rental.company.longest_loan_days} days at most."
        )
    lines = rental.lines.all()
    extra = {
        line.pk: max(
            0, line.quantity * rent_for(days, line.daily_price, line.weekly_price) - line.rent
        )
        for line in lines
    }
    amounts = [(line.gst_percent, extra[line.pk]) for line in lines]
    return Extension(last_day, extra, bill_for(shop, rental.customer.state, amounts))


@transaction.atomic
def extend(rental_id: int, last_day: date, *, actor: Employee) -> Rental:
    """The customer calls, and wants to keep everything for longer. They pay when they come."""
    rental = lock(rental_id)
    if rental.status not in (Status.CONFIRMED, Status.OUT):
        raise exceptions.WrongStatus("This rental can't get longer any more.")
    more = extension(rental, last_day)
    lock_needs(rental)
    before = rental.last_day
    rental.last_day = last_day
    rental.ends_at = shop_of(rental.company).hours_from(last_day, last_day)[1]
    if rental.status == Status.CONFIRMED:
        release_items(rental, Reservation.Status.CANCELLED)
        keep_items(rental)
    else:
        keep_for_longer(rental)

    for line in rental.lines.all():
        line.rent += more.extra[line.pk]
        line.save(update_fields=["rent"])
    amounts = amounts_of(rental.bill + more.bill)
    for name, amount in amounts.items():
        setattr(rental, name, amount)
    # The evening before the new last day, they hear from us again.
    rental.reminded_at = None
    rental.save(update_fields=["last_day", "ends_at", "reminded_at", *amounts])
    if rental.status == Status.OUT and more.total:
        # They have everything already, so this is earned, and not paid ahead.
        books.record(
            rental.company_id,
            Entry.Kind.EXTENDED,
            f"extended:{rental.pk}:{last_day}",
            {
                Account.RECEIVABLE: more.total,
                Account.RENT: -more.rent,
                **tax_of(more.bill),
            },
            rental_id=rental.pk,
        )
        days = (last_day - before).days
        issue_invoice(rental, fee_lines("Kept for longer", more.bill, days), more.bill)
    record([rental_event(Event.Type.RENTAL_EXTENDED, rental, actor)])
    mail.later(rental, lambda: mail.extended(rental))
    return rental


def keep_for_longer(rental: Rental) -> None:
    """The items stay with them, so other bookings have to move, if they can."""
    still_out = list(rental.checkouts.filter(returned_at=None).select_related("asset"))
    period = Period(rental.handed_over_at or rental.starts_at, rental.ends_at)
    items = items_of(one.asset.product_id for one in still_out if one.asset.product_id)
    moves: dict[int, int] = {}
    for product, mine in items.items():
        taken = [one.asset for one in still_out if one.asset.product_id == product]
        moves |= moves_away_from(taken, mine, rental, period, "It has to come back on time.")
    move_bookings(moves)
    rental.checkouts.filter(returned_at=None).update(due_at=rental.ends_at)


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
    rental.returned_at = clock.now()
    fee = late_fee(rental, shop_of(rental.company))
    rental.late_fee, rental.fee_gst = fee.amount, fee.gst.total
    rental.fee_taxes, rental.fee_rounding = fee.as_data(), fee.rounding
    fees = ["late_fee", "fee_gst", "fee_taxes", "fee_rounding"]
    rental.save(update_fields=["status", "returned_at", *fees])
    record([rental_event(Event.Type.RENTAL_RETURNED, rental, None)])


@transaction.atomic
def close(
    rental_id: int, *, damage_fee: int, actor: Employee, pay_back_by: Provider | None = None
) -> Rental:
    """Someone looked at the items. What's open comes out of the deposit, and the rest goes
    back."""
    rental = lock(rental_id)
    if rental.status != Status.BACK:
        raise exceptions.WrongStatus("Everything has to be back before you can close this.")
    fee = Bill.from_data(rental.fee_taxes, rental.fee_rounding)
    if fee.amount != rental.late_fee:  # It came back before we wrote down the rates.
        fee = late_fee(rental, shop_of(rental.company))
        rental.fee_gst, rental.fee_rounding = fee.gst.total, fee.rounding
    owed = rental.owed
    rental.damage_fee = damage_fee
    rental.status = Status.CLOSED
    rental.ended_at = clock.now()
    rental.save(update_fields=["status", "damage_fee", "fee_gst", "fee_rounding", "ended_at"])

    from_deposit = min(owed + rental.fees, rental.deposit)
    if from_deposit or rental.fees:
        books.record(
            rental.company_id,
            Entry.Kind.SETTLED,
            f"settled:{rental.pk}",
            {
                Account.DEPOSITS: from_deposit,
                Account.RECEIVABLE: rental.fees - from_deposit,
                Account.FEES: -rental.late_fee,
                Account.DAMAGES: -damage_fee,
                **tax_of(fee),
            },
            rental_id=rental.pk,
        )
    if rental.late_fee:
        issue_invoice(rental, fee_lines("Late return", fee), fee)
    if back := rental.deposit - from_deposit:
        pay_back(rental, back, Refund.Reason.DEPOSIT, Account.DEPOSITS, by=pay_back_by, actor=actor)
    record([rental_event(Event.Type.RENTAL_CLOSED, rental, actor)])
    mail.later(rental, lambda: mail.closed(rental))
    return rental


def issue_invoice(rental: Rental, lines: list[dict[str, Any]], bill: Bill) -> None:
    """Keeps a copy of everything on it, because names and addresses change later."""
    shop, customer, gst = shop_of(rental.company), rental.customer, bill.gst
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
        "place_of_supply": place_of_supply(customer.state),
        "reference": rental.reference,
        "first_day": rental.first_day.isoformat(),
        "last_day": rental.last_day.isoformat(),
        "lines": lines,
        "amount": bill.amount,
        "taxes": bill.as_data(),
        "cgst": gst.cgst,
        "sgst": gst.sgst,
        "igst": gst.igst,
        "rounding": bill.rounding,
        "total": bill.total,
    }
    invoices.issue(rental.company_id, rental.pk, today_at(shop), content)


# --- Products -------------------------------------------------------------------------------


@transaction.atomic
def set_items(product: Product, tags: set[str]) -> None:
    """These items, and no others, are this product. An item can only be one product."""
    lock_products(product.company_id, pk=product.pk)
    if tags and product.contents.exists():
        raise exceptions.WrongItems(f"{product.name} is a kit, so it has no items of its own.")
    items = Asset.objects.filter(company_id=product.company_id)
    wanted = set(items.filter(asset_tag__in=tags).values_list("asset_tag", flat=True))
    if unknown := tags - wanted:
        raise exceptions.WrongItems(f"There's no item with the tag {sorted(unknown)[0]}.")
    leaving = items.filter(product=product).exclude(asset_tag__in=tags)
    moving = items.filter(asset_tag__in=tags).exclude(product=product).exclude(product=None)
    for item in [*leaving, *moving]:
        bookings = item.reservations.active().exclude(rental=None)
        if bookings.exists() or item.checkouts.filter(returned_at=None, employee=None).exists():
            raise exceptions.KeptForSomeoneElse(
                f"A customer has {item.asset_tag}. Change it when that rental is over."
            )
    leaving.update(product=None)
    items.filter(asset_tag__in=tags).update(product=product)


@transaction.atomic
def set_contents(kit: Product, wanted: Mapping[str, int]) -> None:
    """These products, and no others, are in this kit. What people rented already stays as it is."""
    products = {
        product.slug: product
        for product in lock_products(kit.company_id, slug__in=[*wanted, kit.slug])
    }
    if unknown := set(wanted) - set(products):
        raise exceptions.WrongItems(f"There's no product called {min(unknown)}.")
    if kit.slug in wanted:
        raise exceptions.WrongItems("A kit can't be in itself.")
    if wanted and kit.items.exists():
        raise exceptions.WrongItems(f"{kit.name} has items of its own, so it can't be a kit.")
    other_kits = KitContent.objects.select_related("kit")
    if wanted and (outer := other_kits.filter(product=kit).first()):
        raise exceptions.WrongItems(f"{kit.name} is in {outer.kit.name}, so it can't be a kit.")
    inside = [products[slug] for slug in wanted]
    if inner := other_kits.filter(kit__in=inside).first():
        raise exceptions.WrongItems(f"{inner.kit.name} is a kit. Add what's in it instead.")
    kit.contents.all().delete()
    KitContent.objects.bulk_create(
        KitContent(
            company_id=kit.company_id, kit=kit, product=product, quantity=wanted[product.slug]
        )
        for product in inside
    )
    kit.save(update_fields=["updated_at"])
