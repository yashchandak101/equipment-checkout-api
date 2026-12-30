"""Adds a few assets, people and check-outs to try the API with. Safe to run again."""

from datetime import timedelta
from typing import Any

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.access import MANAGERS
from core.models import Asset, CheckOut, Employee
from core.services import check_out, reserve, return_checkout

PASSWORD = "demo-password"  # noqa: S105

ASSETS = [
    ("CAM-001", "Sony A7 III", Asset.Category.CAMERA),
    ("CAM-002", "Canon R5", Asset.Category.CAMERA),
    ("LAP-001", "Dell XPS 15", Asset.Category.LAPTOP),
    ("LAP-002", "MacBook Pro 16", Asset.Category.LAPTOP),
    ("SEN-001", "LIDAR Scanner", Asset.Category.SENSOR),
    ("SEN-002", "Thermal Camera", Asset.Category.SENSOR),
    ("VEH-001", "Survey Van", Asset.Category.VEHICLE),
]
EMPLOYEES = [
    ("EMP-001", "Asha Mehta", "asha"),
    ("EMP-002", "Rohan Gupta", "rohan"),
    ("EMP-003", "Priya Nair", "priya"),
]


class Command(BaseCommand):
    help = __doc__

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEBUG:
            raise CommandError("This creates accounts with a known password. Use it in debug mode.")
        if Asset.objects.filter(asset_tag=ASSETS[0][0]).exists():
            self.stdout.write("The demo data is already there.")
            return

        now = timezone.now()
        for tag, name, category in ASSETS:
            Asset.objects.create(
                asset_tag=tag, name=name, category=category, purchase_date=now - timedelta(days=400)
            )
        for code, name, username in EMPLOYEES:
            user = User.objects.create_user(username, f"{username}@example.com", PASSWORD)
            Employee.objects.create(user=user, employee_code=code, full_name=name, email=user.email)
        manager = User.objects.create_user("manager", "manager@example.com", PASSWORD)
        manager.groups.add(Group.objects.get(name=MANAGERS))

        # Going through the services means that this also creates the history.
        returned = check_out(
            asset_tag="SEN-001", employee_code="EMP-003", due_at=now + timedelta(days=5)
        )
        return_checkout(returned.pk, condition_note="Works fine.")
        check_out(asset_tag="LAP-001", employee_code="EMP-002", due_at=now + timedelta(days=7))
        late = check_out(
            asset_tag="CAM-001", employee_code="EMP-001", due_at=now + timedelta(days=1)
        )
        CheckOut.objects.filter(pk=late.pk).update(
            checked_out_at=now - timedelta(days=10), due_at=now - timedelta(days=3)
        )
        reserve(
            asset_tag="VEH-001",
            employee_code="EMP-001",
            starts_at=now + timedelta(days=2),
            ends_at=now + timedelta(days=4),
        )
        self.stdout.write(
            f"Added. Sign in as asha, rohan, priya or manager with the password {PASSWORD}."
        )
