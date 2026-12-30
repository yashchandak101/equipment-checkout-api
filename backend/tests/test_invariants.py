"""Random sequences of actions, checked against the rules after every step.

Hypothesis invents the sequences. When one breaks a rule, it shrinks it to the
shortest version that still fails, which makes the bug easy to see.
"""

from datetime import UTC, datetime, timedelta
from itertools import pairwise
from unittest import mock

import pytest
from django.db import transaction
from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from common.errors import DomainError
from core import services
from core.models import Asset, CheckOut, Reservation

from companies.tenancy import for_all_companies

from .factories import home, make_asset, make_employee

pick = st.integers(min_value=0, max_value=2)
days = st.integers(min_value=1, max_value=40)


class EquipmentDesk(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.clock = datetime(2026, 1, 1, 9, tzinfo=UTC)
        self.time = mock.patch("django.utils.timezone.now", lambda: self.clock)
        self.time.start()
        self.scope = for_all_companies()
        self.scope.__enter__()
        self.sandbox = transaction.atomic()
        self.sandbox.__enter__()
        self.company_id = home().pk
        self.assets = [make_asset() for _ in range(3)]
        self.employees = [make_employee() for _ in range(3)]

    def teardown(self):
        transaction.set_rollback(True)
        self.sandbox.__exit__(None, None, None)
        self.scope.__exit__(None, None, None)
        self.time.stop()

    def attempt(self, action, *args, **kwargs):
        """Being refused is a valid answer. Any other exception is a bug."""
        try:
            return action(*args, **kwargs)
        except DomainError:
            return None

    def who(self, asset, employee):
        return {
            "asset_tag": self.assets[asset].asset_tag,
            "employee_code": self.employees[employee].employee_code,
        }

    @rule(asset=pick, employee=pick, length=days)
    def check_out(self, asset, employee, length):
        due_at = self.clock + timedelta(days=length)
        who = self.who(asset, employee)
        self.attempt(services.check_out, self.company_id, **who, due_at=due_at)

    @rule(asset=pick, employee=pick, wait=days, length=days)
    def reserve(self, asset, employee, wait, length):
        starts_at = self.clock + timedelta(days=wait)
        ends_at = starts_at + timedelta(days=length)
        who = self.who(asset, employee)
        self.attempt(
            services.reserve, self.company_id, **who, starts_at=starts_at, ends_at=ends_at
        )

    @precondition(lambda self: CheckOut.objects.exists())
    @rule(data=st.data(), needs_maintenance=st.booleans())
    def return_asset(self, data, needs_maintenance):
        checkout_id = data.draw(
            st.sampled_from(sorted(CheckOut.objects.values_list("id", flat=True)))
        )
        self.attempt(services.return_checkout, checkout_id, needs_maintenance=needs_maintenance)

    @precondition(lambda self: Reservation.objects.exists())
    @rule(data=st.data())
    def cancel(self, data):
        ids = sorted(Reservation.objects.values_list("id", flat=True))
        self.attempt(services.cancel_reservation, data.draw(st.sampled_from(ids)))

    @rule(asset=pick)
    def finish_maintenance(self, asset):
        self.attempt(services.finish_maintenance, self.assets[asset].pk)

    @rule(hours=st.integers(min_value=1, max_value=24 * 15))
    def time_passes(self, hours):
        self.clock += timedelta(hours=hours)
        services.release_uncollected_reservations()
        services.flag_overdue()

    @invariant()
    def status_matches_the_open_check_out(self):
        for asset in Asset.objects.all():
            still_out = asset.checkouts.filter(returned_at=None).count()
            assert still_out == (1 if asset.status == Asset.Status.CHECKED_OUT else 0)

    @invariant()
    def nobody_holds_more_than_the_limit(self):
        for employee in self.employees:
            still_out = employee.checkouts.filter(returned_at=None).count()
            assert still_out <= services.MAX_OPEN_CHECKOUTS

    @invariant()
    def bookings_never_overlap(self):
        for asset in self.assets:
            for one, next_one in pairwise(asset.reservations.active().order_by("starts_at")):
                assert one.ends_at <= next_one.starts_at

    @invariant()
    def collected_bookings_know_their_check_out(self):
        collected = Reservation.objects.filter(status=Reservation.Status.FULFILLED)
        assert not collected.filter(checkout=None).exists()


TestEquipmentDesk = EquipmentDesk.TestCase
TestEquipmentDesk.settings = settings(
    max_examples=60,
    stateful_step_count=30,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
TestEquipmentDesk.pytestmark = [pytest.mark.django_db]
