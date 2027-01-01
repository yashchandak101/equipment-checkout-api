from datetime import timedelta
from threading import Thread

import pytest
from django.contrib.auth.models import User
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from common import clock
from common.ids import uuid7_at
from companies.demo import create_demo_company
from companies.erase import erase_company
from companies.models import Company, CompanyOwned
from companies.tasks import erase_old_demos
from core.models import Asset, CheckOut, Employee
from events.models import Event
from money.books import balances
from money.models import Invoice, Mismatch, Payout, Refund
from money.providers import practice
from money.tasks import check_payouts

from .factories import (
    api,
    in_days,
    make_asset,
    make_checkout,
    make_employee,
    make_member,
    make_owner,
)

pytestmark = pytest.mark.django_db


def rows_left(company_id):
    left = {}
    with connection.cursor() as cursor:
        for model in CompanyOwned.__subclasses__():
            cursor.execute(
                f"SELECT count(*) FROM {model._meta.db_table} WHERE company_id = %s",  # noqa: S608
                [company_id],
            )
            left[model._meta.label] = cursor.fetchone()[0]
    return left


def test_every_visitor_gets_a_company_of_their_own(settings):
    settings.DEMO_COMPANIES = True
    first, second = (api(None).post("/api/v1/demo/").json() for _ in range(2))
    assert first["company"]["slug"] != second["company"]["slug"]

    client = api(None)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {first['access']}")
    numbers = client.get("/api/v1/dashboard/").json()
    assert sum(numbers["assets"].values()) == Asset.objects.count() / 2
    assert numbers["overdue"] >= 3
    assert numbers["bookings_this_week"] > 0


def test_there_are_no_demos_unless_turned_on():
    assert api(None).post("/api/v1/demo/").status_code == 404


def test_a_demo_can_be_seen_as_someone_else(settings):
    settings.DEMO_COMPANIES = True
    owner = create_demo_company()
    member = Employee.objects.get(company=owner.company, employee_code="EMP-003")

    answer = api(owner).post("/api/v1/demo/person/", {"employee_code": "EMP-003"})
    client = api(None)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {answer.json()['access']}")
    as_member = client.get("/api/v1/me/").json()

    assert as_member["full_name"] == member.full_name
    assert as_member["permissions"] == []
    assert as_member["company"]["demo_ends_at"]


def test_nobody_can_become_someone_else_in_a_real_company():
    owner = make_owner()
    other = make_member(company=owner.company)
    url, body = "/api/v1/demo/person/", {"employee_code": other.employee_code}

    assert api(owner).post(url, body).status_code == 404
    # Not even with a demo company of their own.
    assert api(create_demo_company()).post(url, body).status_code == 404


def test_a_demo_cannot_send_emails(mailoutbox):
    owner = create_demo_company()
    make_employee(company=owner.company, employee_code="NEW")

    answer = api(owner).post("/api/v1/employees/NEW/invite/")

    assert answer.json()["code"] == "no_emails_from_demos"
    assert mailoutbox == []


def test_demo_data_follows_the_rules():
    company = create_demo_company().company
    for asset in Asset.objects.filter(company=company):
        still_out = CheckOut.objects.filter(asset=asset, returned_at=None).count()
        assert still_out == (1 if asset.status == Asset.Status.CHECKED_OUT else 0)
    ids = list(Event.objects.filter(company=company).order_by("id").values_list("id", "created_at"))
    assert [created for _, created in ids] == sorted(created for _, created in ids)


def test_the_rentals_of_a_demo_are_as_old_as_they_look():
    """Nobody can change the books afterwards, so every date was right from the start."""
    company = create_demo_company().company
    invoices = Invoice.objects.filter(company=company).order_by("number")
    days = list(invoices.values_list("created_at", flat=True))
    assert days == sorted(days)
    assert days[0] < in_days(-80)
    # What they paid has arrived at the bank, and the bank sees it the same way. Only the newest
    # money is still on its way. At night, that's what they paid in the evening.
    bank, today = practice.PracticeBank(company.pk), timezone.now().date()
    here = set(Payout.objects.values_list("payout_number", flat=True))
    days = [today, today + timedelta(days=1)]
    coming = [one for day in days for one in bank.payouts_on(day) if one.number not in here]
    assert balances(company.pk)["provider"] == sum(one.amount + one.charges for one in coming)
    check_payouts()
    assert not Mismatch.objects.filter(company=company).exists()
    assert set(Refund.objects.values_list("status", flat=True)) == {"DONE"}


def test_only_the_demo_thinks_that_it_is_another_day():
    elsewhere = []
    with clock.pretending(in_days(-20)):
        assert in_days(-20) - clock.now() < timedelta(seconds=1)
        old = clock.new_id()
        someone_else = Thread(target=lambda: elsewhere.append(clock.now()))
        someone_else.start()
        someone_else.join()
    assert in_days(0) - elsewhere[0] < timedelta(seconds=1)
    assert in_days(0) - clock.now() < timedelta(seconds=1)
    assert old < uuid7_at(in_days(-19))


def test_ids_from_the_past_sort_before_new_ones():
    import uuid

    assert uuid7_at(in_days(-3)) < uuid7_at(in_days(-2)) < uuid.uuid7()
    assert uuid7_at(in_days(-3)).version == 7


def test_erasing_a_company_leaves_nothing_behind_and_touches_nobody_else():
    gone, stays = create_demo_company().company, make_owner()
    make_checkout(make_asset(), make_member())
    before = rows_left(stays.company_id)

    erase_company(gone.pk)

    assert set(rows_left(gone.pk).values()) == {0}
    assert not Company.objects.filter(pk=gone.pk).exists()
    assert not User.objects.filter(email__endswith=f"@{gone.slug}.example").exists()
    assert rows_left(stays.company_id) == before
    # The history is locked again.
    with pytest.raises(IntegrityError, match="append-only"), transaction.atomic():
        Event.objects.create(company=stays.company, type=Event.Type.OVERDUE, data={}).delete()


def test_someone_who_also_works_elsewhere_keeps_their_account():
    demo = create_demo_company().company
    person = make_member()
    make_employee(company=demo, user=person.user, email=person.email)
    erase_company(demo.pk)
    assert User.objects.filter(pk=person.user_id).exists()


def test_only_demos_that_ran_out_are_erased():
    old, new = create_demo_company().company, create_demo_company().company
    Company.objects.filter(pk=old.pk).update(erase_after=timezone.now())
    real = make_owner().company

    erase_old_demos()

    assert set(Company.objects.all()) == {new, real}
