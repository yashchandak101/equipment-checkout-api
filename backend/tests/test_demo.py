import pytest
from django.contrib.auth.models import User
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from companies.demo import create_demo_company, uuid7_at
from companies.erase import erase_company
from companies.models import Company, CompanyOwned
from companies.tasks import erase_old_demos
from core.models import Asset, CheckOut
from events.models import Event

from .factories import api, in_days, make_asset, make_checkout, make_member, make_owner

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


def test_demo_data_follows_the_rules():
    company = create_demo_company().company
    for asset in Asset.objects.filter(company=company):
        still_out = CheckOut.objects.filter(asset=asset, returned_at=None).count()
        assert still_out == (1 if asset.status == Asset.Status.CHECKED_OUT else 0)
    ids = list(Event.objects.filter(company=company).order_by("id").values_list("id", "created_at"))
    assert [created for _, created in ids] == sorted(created for _, created in ids)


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
    from .factories import make_employee

    make_employee(company=demo, user=person.user, email=person.email)
    erase_company(demo.pk)
    assert User.objects.filter(pk=person.user_id).exists()


def test_only_demos_that_ran_out_are_erased():
    old, new = create_demo_company().company, create_demo_company().company
    Company.objects.filter(pk=old.pk).update(erase_after=timezone.now())
    real = make_owner().company

    erase_old_demos()

    assert set(Company.objects.all()) == {new, real}
