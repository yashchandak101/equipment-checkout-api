from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core.models import OverdueNotice
from core.services import flag_overdue

from .factories import api, in_days, make_asset, make_checkout, make_employee, make_member

pytestmark = pytest.mark.django_db


def overdue(days, employee=None):
    return make_checkout(
        make_asset(),
        employee or make_employee(),
        checked_out_at=in_days(-days - 5),
        due_at=in_days(-days),
    )


class TestOverdueReport:
    def test_lists_open_overdue_items_longest_first(self, manager):
        one_day, five_days = overdue(1), overdue(5)
        make_checkout(make_asset(), make_employee(), due_at=in_days(0.01))
        make_checkout(
            make_asset(),
            make_employee(),
            checked_out_at=in_days(-9),
            due_at=in_days(-3),
            returned_at=in_days(-1),
        )

        rows = manager.get("/api/v1/reports/overdue/").json()["results"]

        assert [row["checkout_id"] for row in rows] == [five_days.pk, one_day.pk]
        assert [row["days_overdue"] for row in rows] == [5, 1]

    def test_the_number_of_queries_does_not_grow_with_the_rows(self, manager):
        def queries():
            with CaptureQueriesContext(connection) as captured:
                assert manager.get("/api/v1/reports/overdue/").status_code == 200
            return len(captured)

        overdue(1)
        queries()  # The first request also loads this user's permissions.
        with_one = queries()
        for _ in range(10):
            overdue(2)
        assert queries() == with_one


class TestEmployeeSummary:
    def test_totals(self):
        member = make_member()
        make_checkout(make_asset(), member)
        overdue(2, member)
        for held_for in (2, 4):
            start = in_days(-10)
            make_checkout(
                make_asset(),
                member,
                checked_out_at=start,
                returned_at=start + timedelta(days=held_for),
            )

        summary = api(member).get(f"/api/v1/employees/{member.employee_code}/summary/").json()

        assert summary == {
            "employee_code": member.employee_code,
            "lifetime_checkout_count": 4,
            "currently_held_count": 2,
            "currently_overdue_count": 1,
            "mean_hold_duration_days": 3.0,
        }

    def test_no_average_before_the_first_return(self):
        member = make_member()
        summary = api(member).get(f"/api/v1/employees/{member.employee_code}/summary/").json()
        assert summary["mean_hold_duration_days"] is None


class TestOverdueNotices:
    def test_one_notice_per_check_out_per_day(self):
        late = overdue(2)
        make_checkout(make_asset(), make_employee())

        assert flag_overdue() == 1
        assert flag_overdue() == 0
        assert list(OverdueNotice.objects.values_list("checkout_id", flat=True)) == [late.pk]

    def test_works_through_more_than_one_batch(self, monkeypatch):
        monkeypatch.setattr("core.services.BATCH_SIZE", 2)
        for _ in range(5):
            overdue(1)

        assert flag_overdue() == 5
