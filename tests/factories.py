"""Small helpers that create the records a test needs."""

import itertools
from datetime import datetime, timedelta
from typing import Any

from django.contrib.auth.models import Group, User
from django.utils import timezone
from rest_framework.test import APIClient

from core.access import MANAGERS
from core.models import Asset, CheckOut, Employee

numbers = itertools.count(1)


def in_days(days: float) -> datetime:
    return timezone.now() + timedelta(days=days)


def make_asset(**fields: Any) -> Asset:
    n = next(numbers)
    defaults = {
        "asset_tag": f"AST-{n}",
        "name": f"Test asset {n}",
        "category": Asset.Category.CAMERA,
        "purchase_date": timezone.localdate(),
    }
    return Asset.objects.create(**(defaults | fields))


def make_employee(**fields: Any) -> Employee:
    n = next(numbers)
    defaults = {
        "employee_code": f"EMP-{n}",
        "full_name": f"Test Employee {n}",
        "email": f"employee{n}@example.com",
    }
    return Employee.objects.create(**(defaults | fields))


def make_member(**fields: Any) -> Employee:
    """An employee who can sign in."""
    user = User.objects.create_user(f"member{next(numbers)}", password="a-long-test-password")
    return make_employee(user=user, **fields)


def make_manager() -> User:
    user = User.objects.create_user(f"manager{next(numbers)}", password="a-long-test-password")
    user.groups.add(Group.objects.get(name=MANAGERS))
    return user


def make_checkout(asset: Asset, employee: Employee, **fields: Any) -> CheckOut:
    """An open check-out by default. Pass `returned_at` for a finished one."""
    defaults = {"checked_out_at": in_days(-1), "due_at": in_days(5)}
    checkout = CheckOut.objects.create(asset=asset, employee=employee, **(defaults | fields))
    if checkout.returned_at is None:
        Asset.objects.filter(pk=asset.pk).update(status=Asset.Status.CHECKED_OUT)
    return checkout


def api(user: User | Employee | None) -> APIClient:
    """An API client signed in as this person."""
    client = APIClient()
    if isinstance(user, Employee):
        user = user.user
    if user:
        client.force_authenticate(user)
    return client
