"""Customers, employees and the clock do things in any order. After every step, the books have to
say exactly what the rentals say, and no item may be in two places."""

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
from money import books
from money.models import Payment, PracticeOrder, Refund
from money.providers import practice
from money.services import send_refund
from rentals import payments, services
from rentals.models import Product, Rental, shop_of
from rentals.tasks import release_unpaid

from .factories import home, make_asset, make_category, make_employee

ITEMS = 3
Status = Rental.Status
pick = st.integers(0, 30)
mostly = st.sampled_from([True, True, True, False])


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
        self.product = Product.objects.create(
            company=home(),
            name="Camera",
            slug="camera",
            category=make_category(home()),
            daily_price=999_99,
            deposit=1500_00,
            is_published=True,
        )
        self.items = [make_asset(product=self.product) for _ in range(ITEMS)]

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
        self.rent(first=0, days=days, quantity=1, state=1, pays=True)

    @rule(
        first=st.integers(0, 3),
        days=st.integers(1, 4),
        quantity=st.integers(1, 2),
        state=pick,
        pays=mostly,
    )
    def rent(self, first, days, quantity, state, pays):
        today = services.today_at(self.shop)
        rental = self.attempt(
            services.hold,
            self.shop,
            wanted={"camera": quantity},
            first_day=today + timedelta(days=first),
            last_day=today + timedelta(days=first + days - 1),
            customer={
                "full_name": "Someone",
                "email": f"{next(self.keys)}@example.com",
                "phone": "12345678",
                "address": "",
                "gstin": "",
                "state": "23" if state % 2 else "27",
            },
            request_key=f"key-{next(self.keys)}",
        )
        payment = rental and self.attempt(services.next_payment, rental)
        if payment and pays:
            practice.pay(PracticeOrder.objects.get(order_number=payment.order_number))
            payments.ask_provider(payment)

    @when(Status.HELD, Status.EXPIRED, Status.CLOSED)
    @rule(number=pick)
    def pay_for_any(self, number):
        """Also for rentals that nobody waits for any more, and for what's still owed."""
        for rental in Rental.objects.filter(status=Status.CLOSED):
            self.attempt(services.next_payment, rental)
        if payment := self.one_of(Payment.objects.all(), number):
            practice.pay(PracticeOrder.objects.get(order_number=payment.order_number))
            payments.ask_provider(payment)

    @when(Status.HELD, Status.CONFIRMED)
    @rule(number=pick, by_company=st.booleans())
    def cancel(self, number, by_company):
        if rental := self.one_of(Rental.objects.all(), number):
            self.attempt(services.cancel, rental.pk, actor=self.employee if by_company else None)

    @when(Status.CONFIRMED)
    @rule(number=pick, other=pick, as_booked=mostly)
    def hand_over(self, number, other, as_booked):
        """With the booked items, or with whatever is on the shelf."""
        if rental := self.one_of(Rental.objects.filter(status=Status.CONFIRMED), number):
            quantity = rental.lines.get().quantity
            tags = [item.asset_tag for item in self.items]
            tags = (tags[other % ITEMS :] + tags[: other % ITEMS])[:quantity]
            if as_booked:
                tags = [booking.asset.asset_tag for booking in rental.reservations.active()]
            self.attempt(services.hand_over, rental.pk, tags, actor=self.employee)

    @still_out
    @rule(number=pick, broken=st.booleans(), everything=mostly)
    def bring_back(self, number, broken, everything):
        """All items of a customer or an employee, or only one of them."""
        if checkout := self.one_of(CheckOut.objects.filter(returned_at=None), number):
            together = CheckOut.objects.filter(returned_at=None, rental=checkout.rental)
            for one in together if everything else [checkout]:
                self.attempt(lending.return_checkout, one.pk, needs_maintenance=broken)

    @when(Status.BACK)
    @rule(number=pick, damage=st.sampled_from([0, 0, 700_00, 9000_00]))
    def close(self, number, damage):
        if rental := self.one_of(Rental.objects.filter(status=Status.BACK), number):
            self.attempt(services.close, rental.pk, damage_fee=damage, actor=self.employee)

    @rule(number=pick, first=st.integers(0, 5))
    def employee_takes_or_books_one(self, number, first):
        item = self.items[number % ITEMS]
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

        # Paid ahead, until it's picked up. Then the deposit, until it's closed.
        assert money["advances"] == -total({Status.CONFIRMED}, lambda r: r.total)
        assert money["deposits"] == -total({Status.OUT, Status.BACK}, lambda r: r.deposit)
        assert money["receivable"] == total({Status.CLOSED}, lambda r: r.owed)

        paid = sum(p.amount for r in rentals for p in r.payments.all() if p.status == "PAID")
        refunds = list(Refund.objects.all())
        done = sum(refund.amount for refund in refunds if refund.status == "DONE")
        assert money["provider"] == paid - done
        assert money["refunds"] == -sum(r.amount for r in refunds if r.status == "PENDING")
        # The bank has the same idea about every refund.
        assert not Refund.objects.filter(status="FAILED").exists()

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
            booked = Reservation.objects.active().filter(rental=rental)
            assert booked.count() == rental.lines.get().quantity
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
