"""Upgrading a database that was in use before Kitroom could serve many companies."""

from datetime import date, timedelta

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from companies.models import Company
from companies.roles import Role
from companies.tenancy import for_all_companies, for_company
from core.models import Asset, CheckOut, Employee, Reservation
from events.models import Event, WebhookDelivery

BEFORE = [
    ("core", "0004_reservation"),
    ("events", "0001_initial"),
    ("common", "0001_initial"),
    ("auth", "0012_alter_user_first_name_max_length"),
]


@pytest.fixture
def old_database(django_db_setup, django_db_blocker):
    """A database of its own, because this stops halfway through the migrations."""

    def use(name: str) -> None:
        connection.close()
        connection.close_pool()
        connection.settings_dict["NAME"] = name

    def run(sql: str) -> None:
        with connection._nodb_cursor() as cursor:
            cursor.execute(sql)

    with django_db_blocker.unblock():
        shared = connection.settings_dict["NAME"]
        run("DROP DATABASE IF EXISTS test_kitroom_upgrade")
        run("CREATE DATABASE test_kitroom_upgrade")
        use("test_kitroom_upgrade")
        try:
            executor = MigrationExecutor(connection)
            executor.migrate(BEFORE)
            yield executor.loader.project_state(BEFORE).apps
        finally:
            use(shared)
            run("DROP DATABASE test_kitroom_upgrade")


def upgrade() -> None:
    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())


def fill(old) -> None:
    now = timezone.now()
    users = old.get_model("auth", "User").objects
    managers = old.get_model("auth", "Group").objects.create(name="Equipment managers")
    asha, arjun, no_name = (
        users.create(username=name, email=email, first_name=first)
        for name, email, first in [
            ("asha", "asha@example.com", "Asha"),
            ("arjun", "arjun@example.com", "Arjun"),
            ("root", "", ""),
        ]
    )
    arjun.groups.add(managers)
    no_name.groups.add(managers)
    employees = old.get_model("core", "Employee").objects
    member = employees.create(
        user=asha, employee_code="EMP-1", full_name="Asha Mehta", email="asha@example.com"
    )
    assets = old.get_model("core", "Asset").objects
    camera, sensor = (
        assets.create(
            asset_tag=tag, name=tag, category=kind, status=status, purchase_date=date(2025, 1, 1)
        )
        for tag, kind, status in [("C-1", "CAMERA", "CHECKED_OUT"), ("S-1", "SENSOR", "AVAILABLE")]
    )
    old.get_model("core", "CheckOut").objects.create(
        asset=camera, employee=member, checked_out_at=now, due_at=now + timedelta(days=2)
    )
    old.get_model("core", "Reservation").objects.create(
        asset=sensor,
        employee=member,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=2),
    )
    event = old.get_model("events", "Event").objects.create(
        type="checkout.created", asset=camera, actor=asha, data={"asset_tag": "C-1"}
    )
    endpoint = old.get_model("events", "WebhookEndpoint").objects.create(
        url="https://example.com/hook"
    )
    old.get_model("events", "WebhookDelivery").objects.create(event=event, endpoint=endpoint)


def test_everything_from_before_ends_up_in_one_company(old_database):
    fill(old_database)

    upgrade()

    with for_all_companies():
        company = Company.objects.get()
    with for_company(company.pk):
        assert {a.asset_tag: a.category.slug for a in Asset.objects.all()} == {
            "C-1": "cameras",
            "S-1": "sensors",
        }
        assert {person.full_name: person.role for person in Employee.objects.all()} == {
            "Asha Mehta": Role.MEMBER,
            "Arjun": Role.OWNER,
            "root": Role.MANAGER,
        }
        assert CheckOut.objects.get().asset.asset_tag == "C-1"
        assert Reservation.objects.get().asset.asset_tag == "S-1"
        event = Event.objects.get()
        assert event.actor.full_name == "Asha Mehta"
        assert WebhookDelivery.objects.get().event == event


def test_an_empty_database_gets_no_company(old_database):
    upgrade()
    with for_all_companies():
        assert not Company.objects.exists()
