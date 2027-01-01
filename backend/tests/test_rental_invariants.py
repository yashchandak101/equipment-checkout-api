"""Customers, employees and the clock do things in any order. After every step, the books have to
say exactly what the rentals say, and no item may be in two places."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import count, pairwise
from unittest import mock

import pytest
from django.conf import settings as django_settings
from django.db import transaction
from hypothesis import HealthCheck, Phase, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule

from common.errors import DomainError
from companies.tenancy import for_all_companies
from core import services as lending
from core.models import Asset, CheckOut, Reservation
from money import books, cash
from money.models import (
    CashChange,
    Invoice,
    Payment,
    PracticeOrder,
    Provider,
    Refund,
    arrives_in,
)
from money.providers import practice
from money.services import send_refund
from rentals import payments, services
from rentals.models import Product, Rental, shop_of
from rentals.picking import lines_of, needs_of
from rentals.prices import Bill
from rentals.tasks import release_unpaid

from .factories import home, make_asset, make_category, make_employee

ITEMS = 3
Status = Rental.Status
pick = st.integers(0, 30)
mostly = st.sampled_from([True, True, True, False])
by_hand = st.sampled_from(["cash", "upi"])
# Online payments go back by themselves, unless someone opens the cash box.
maybe_by_hand = st.sampled_from([None, None, "cash", "upi"])
# In percent of what's open. Over 100 is refused.
share = st.sampled_from([0, 10, 50, 100, 100, 101])
# A kit is a camera and a drone. So it can need the last camera, or one more of them.
wish = st.sampled_from(
    [
        {"camera": 1},
        {"camera": 2},
        {"drone": 1},
        {"kit": 1},
        {"kit": 1, "camera": 1},
        {"kit": 1, "drone": 1},
    ]
)


def when(*status):
    """Rules that would do nothing right now are left out, so that no step is wasted."""
    return precondition(lambda self: Rental.objects.filter(status__in=status).exists())


still_out = precondition(lambda self: CheckOut.objects.filter(returned_at=None).exists())


class RentalDesk(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.clock = datetime(2026, 1, 1, 9, tzinfo=UTC)
        self.time = mock.patch("django.utils.timezone.now", lambda: self.clock)
        self.time.start()
        self.practice = mock.patch.object(django_settings, "PRACTICE_PAYMENTS", True)
        self.practice.start()
        self.scope = for_all_companies()
        self.scope.__enter__()
        self.sandbox = transaction.atomic()
        self.sandbox.__enter__()
        self.keys = count(1)
        self.employee = make_employee()
        self.shop = shop_of(home())
        self.shop.gstin = "23ABCDE1234F1Z5"
        self.shop.save()
        camera, drone, kit = (
            Product.objects.create(
                company=home(),
                name=name,
                slug=name,
                category=make_category(home()),
                daily_price=price,
                gst_percent=percent,
                deposit=1500_00,
                is_published=True,
            )
            for name, price, percent in [
                ("camera", 999_99, 18),
                ("drone", 1499_99, 5),
                ("kit", 2222_22, 18),
            ]
        )
        services.set_contents(kit, {"camera": 1, "drone": 1})
        self.items = [make_asset(product=camera) for _ in range(ITEMS)]
        self.items += [make_asset(product=drone) for _ in range(ITEMS - 1)]

    def teardown(self):
        transaction.set_rollback(True)
        self.sandbox.__exit__(None, None, None)
        self.scope.__exit__(None, None, None)
        self.practice.stop()
        self.time.stop()

    def attempt(self, action, *args, **kwargs):
        """Being refused is a valid answer. Any other exception is a bug."""
        try:
            with transaction.atomic():
                return action(*args, **kwargs)
        except DomainError:
            return None

    def one_of(self, records, number):
        records = list(records.order_by("pk"))
        return records[number % len(records)] if records else None

    @initialize(days=st.integers(1, 4))
    def someone_rents(self, days):
        self.rent(first=0, days=days, wanted={"kit": 1}, state=1, pays=True)

    @rule(
        first=st.integers(0, 3),
        days=st.integers(1, 4),
        wanted=wish,
        state=pick,
        pays=mostly,
    )
    def rent(self, first, days, wanted, state, pays):
        today = services.today_at(self.shop)
        rental = self.attempt(
            services.hold,
            self.shop,
            wanted=wanted,
            first_day=today + timedelta(days=first),
            last_day=today + timedelta(days=first + days - 1),
            customer={
                "full_name": "Someone",
                "email": f"{next(self.keys)}@example.com",
                "phone": "12345678",
                "address": "",
                "gstin": "",
                "state": "MP" if state % 2 else "MH",
            },
            request_key=f"key-{next(self.keys)}",
        )
        payment = rental and self.attempt(services.next_payment, rental)
        if payment and pays:
            practice.pay(PracticeOrder.objects.get(order_number=payment.order_number))
            payments.ask_provider(payment)

    @rule(
        first=st.integers(0, 2),
        days=st.integers(1, 3),
        wanted=wish,
        discount=st.sampled_from([0, 0, 333_33]),
        deposit=st.sampled_from([None, None, 0, 200_00]),
        pays=share,
        provider=by_hand,
    )
    def rent_at_the_counter(self, first, days, wanted, discount, deposit, pays, provider):
        today = services.today_at(self.shop)
        rental = self.attempt(
            services.rent_at_counter,
            self.shop,
            wanted=wanted,
            first_day=today + timedelta(days=first),
            last_day=today + timedelta(days=first + days - 1),
            customer={
                "full_name": "Someone",
                "email": "",
                "phone": f"900000{next(self.keys):04}",
                "address": "",
                "gstin": "",
                "state": "MP",
            },
            discount=discount,
            deposit=deposit,
            actor=self.employee,
            request_key=f"key-{next(self.keys)}",
        )
        if rental:
            self.pay_by_hand(rental, pays, provider)

    def pay_by_hand(self, rental, percent, provider):
        amount = rental.owed * percent // 100
        if amount > 0:
            how = {"provider": Provider(provider), "actor": self.employee}
            self.attempt(services.take_payment, rental.pk, amount=amount, **how)

    @when(Status.HELD, Status.CONFIRMED, Status.OUT, Status.BACK, Status.CLOSED)
    @rule(number=pick, percent=share, provider=by_hand)
    def someone_pays_at_the_counter(self, number, percent, provider):
        self.pay_by_hand(self.one_of(Rental.objects.all(), number), percent, provider)

    @rule(number=pick)
    def a_payment_was_a_mistake(self, number):
        if payment := self.one_of(Payment.objects.all(), number):
            self.attempt(services.undo_payment, payment.pk, actor=self.employee)

    @precondition(lambda self: Refund.objects.filter(status="BY_HAND").exists())
    @rule(number=pick, provider=by_hand)
    def someone_gets_their_money_back_by_hand(self, number, provider):
        refund = self.one_of(Refund.objects.select_related("payment"), number)
        how = {"provider": Provider(provider), "actor": self.employee}
        self.attempt(services.paid_back_by_hand, refund, **how)

    @when(Status.CONFIRMED, Status.OUT)
    @rule(number=pick, days=st.integers(1, 3))
    def extend(self, number, days):
        running = Rental.objects.filter(status__in=[Status.CONFIRMED, Status.OUT])
        if rental := self.one_of(running, number):
            last_day = rental.last_day + timedelta(days=days)
            self.attempt(services.extend, rental.pk, last_day, actor=self.employee)

    @when(Status.HELD, Status.EXPIRED, Status.CLOSED)
    @rule(number=pick)
    def pay_for_any(self, number):
        """Also for rentals that nobody waits for any more, and for what's still owed."""
        for rental in Rental.objects.filter(status=Status.CLOSED):
            self.attempt(services.next_payment, rental)
        if payment := self.one_of(Payment.objects.filter(provider="practice"), number):
            practice.pay(PracticeOrder.objects.get(order_number=payment.order_number))
            payments.ask_provider(payment)

    @when(Status.HELD, Status.CONFIRMED)
    @rule(number=pick, by_company=st.booleans(), pays_back=maybe_by_hand)
    def cancel(self, number, by_company, pays_back):
        if rental := self.one_of(Rental.objects.all(), number):
            how = {"actor": self.employee, "pay_back_by": pays_back and Provider(pays_back)}
            self.attempt(services.cancel, rental.pk, **(how if by_company else {}))

    @when(Status.CONFIRMED)
    @rule(number=pick, other=pick, as_booked=mostly, pays_later=st.booleans())
    def hand_over(self, number, other, as_booked, pays_later):
        """With the booked items, or with whatever is on the shelf."""
        if rental := self.one_of(Rental.objects.filter(status=Status.CONFIRMED), number):
            tags = []
            for need in needs_of(lines_of(rental)):
                mine = [one.asset_tag for one in self.items if one.product == need.product]
                start = other % len(mine)
                tags += (mine[start:] + mine[:start])[: need.quantity]
            if as_booked:
                tags = [booking.asset.asset_tag for booking in rental.reservations.active()]
            how = {"actor": self.employee, "pays_later": pays_later}
            self.attempt(services.hand_over, rental.pk, tags, **how)

    @still_out
    @rule(number=pick, broken=st.booleans(), everything=mostly)
    def bring_back(self, number, broken, everything):
        """All items of a customer or an employee, or only one of them."""
        if checkout := self.one_of(CheckOut.objects.filter(returned_at=None), number):
            together = CheckOut.objects.filter(returned_at=None, rental=checkout.rental)
            for one in together if everything else [checkout]:
                self.attempt(lending.return_checkout, one.pk, needs_maintenance=broken)

    @when(Status.BACK)
    @rule(number=pick, damage=st.sampled_from([0, 0, 700_00, 9000_00]), pays_back=maybe_by_hand)
    def close(self, number, damage, pays_back):
        if rental := self.one_of(Rental.objects.filter(status=Status.BACK), number):
            how = {"actor": self.employee, "pay_back_by": pays_back and Provider(pays_back)}
            self.attempt(services.close, rental.pk, damage_fee=damage, **how)

    @rule(number=pick, first=st.integers(0, 5))
    def employee_takes_or_books_one(self, number, first):
        item = self.items[number % len(self.items)]
        who = {"asset_tag": item.asset_tag, "employee_code": self.employee.employee_code}
        if first == 0:
            due = {"due_at": self.clock + timedelta(days=2)}
            self.attempt(lending.check_out, home().pk, **who, **due)
        else:
            starts = self.clock + timedelta(days=first)
            period = {"starts_at": starts, "ends_at": starts + timedelta(days=1)}
            self.attempt(lending.reserve, home().pk, **who, **period)

    @precondition(lambda self: Asset.objects.filter(status="MAINTENANCE").exists())
    @rule()
    def workshop_repairs(self):
        for item in Asset.objects.filter(status=Asset.Status.MAINTENANCE):
            lending.finish_maintenance(item.pk)

    @precondition(lambda self: Refund.objects.filter(status="PENDING").exists())
    @rule()
    def refunds_go_out(self):
        for refund in Refund.objects.filter(status=Refund.Status.PENDING):
            send_refund(refund.pk)

    @rule(off=st.sampled_from([0, 0, -50_00, 20_00]), takes=st.sampled_from([0, 100, 50]))
    def someone_closes_the_shop(self, off, takes):
        """They count the cash, and bring some of it to the bank."""
        box, by = cash.in_the_box(home().pk), self.employee
        counted = max(0, box + off)
        self.attempt(cash.count, home().pk, counted, expected=box, note="", by=by)
        if amount := counted * takes // 100:
            self.attempt(cash.move, home().pk, CashChange.Kind.BANK, -amount, note="", by=by)

    @rule(hours=st.sampled_from([1, 10, 26, 50]))
    def time_passes(self, hours):
        self.clock += timedelta(hours=hours)
        lending.release_uncollected_reservations()
        release_unpaid()

    @invariant()
    def the_books_say_what_the_rentals_say(self):
        money = books.balances(home().pk)
        assert sum(money.values()) == 0
        rentals = list(Rental.objects.prefetch_related("payments"))

        def total(status, value):
            return sum(value(rental) for rental in rentals if rental.status in status)

        # Paid ahead, until it's picked up. Then the deposit, until it's closed, and a debt.
        assert money["advances"] == -total({Status.CONFIRMED}, lambda r: r.paid)
        assert money["deposits"] == -total({Status.OUT, Status.BACK}, lambda r: r.deposit)
        assert money["receivable"] == total(services.AFTER_PICKUP, lambda r: r.owed)
        assert all(rental.owed >= 0 for rental in rentals if rental.status != Status.CANCELLED)

        refunds = list(Refund.objects.select_related("payment"))
        now_in = Counter()
        for payment in Payment.objects.filter(status="PAID"):
            now_in[arrives_in(payment.provider)] += payment.amount
        for refund in refunds:
            if refund.status == "DONE":
                now_in[arrives_in(refund.provider or refund.payment.provider)] -= refund.amount
        for change in CashChange.objects.all():
            now_in["cash"] += change.amount
            now_in["bank"] -= change.amount if change.kind == "BANK" else 0
        for account in ("cash", "bank", "provider"):
            assert money[account] == now_in[account]
        waiting = {"PENDING", "BY_HAND"}
        assert money["refunds"] == -sum(r.amount for r in refunds if r.status in waiting)
        # The bank has the same idea about every refund.
        assert not Refund.objects.filter(status="FAILED").exists()

    @invariant()
    def the_invoices_say_what_the_books_say(self):
        contents = [invoice.content for invoice in Invoice.objects.all()]
        for content in contents:
            bill = Bill.from_data(content["taxes"], content["rounding"])
            assert sum(line["amount"] for line in content["lines"]) == bill.amount
            assert (content["amount"], content["total"]) == (bill.amount, bill.total)
        money = books.balances(home().pk)
        for account in ("cgst", "sgst", "igst", "rounding"):
            assert money[account] == -sum(content[account] for content in contents)
        for rental in Rental.objects.all():
            assert (rental.bill.amount, rental.bill.gst.total) == (rental.rent, rental.tax)
            # Nobody has coins for 78 paise.
            assert (rental.total - rental.deposit) % 100 == 0

    @invariant()
    def nothing_is_in_two_places(self):
        for item in Asset.objects.all():
            out = list(item.checkouts.filter(returned_at=None))
            assert len(out) == (item.status == Asset.Status.CHECKED_OUT)
            busy = [(checkout.checked_out_at, checkout.due_at) for checkout in out]
            busy += [(b.starts_at, b.ends_at) for b in item.reservations.active()]
            # Nobody can know when something that's late comes back.
            on_time = [period for period in busy if period[1] >= self.clock]
            for one, other in pairwise(sorted(on_time)):
                assert one[1] <= other[0]

    @invariant()
    def every_rental_has_its_items(self):
        for rental in Rental.objects.filter(status__in=[Status.HELD, Status.CONFIRMED]):
            booked = Reservation.objects.active().filter(rental=rental).select_related("asset")
            needs = {need.product.pk: need.quantity for need in needs_of(lines_of(rental))}
            assert Counter(booking.asset.product_id for booking in booked) == needs
            assert {(b.starts_at, b.ends_at) for b in booked} == {
                (rental.starts_at, rental.ends_at)
            }
        for rental in Rental.objects.filter(status=Status.OUT):
            assert rental.checkouts.filter(returned_at=None).exists()


RentalDesk.TestCase.settings = settings(
    max_examples=60,
    stateful_step_count=40,
    # Making a failing sequence shorter takes minutes here. The first one is short enough.
    phases=[Phase.explicit, Phase.reuse, Phase.generate],
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)


@pytest.mark.django_db
class TestRentalDesk(RentalDesk.TestCase):
    pass
