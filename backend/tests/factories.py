"""Small helpers that create the records a test needs."""

import itertools
from datetime import datetime, timedelta
from typing import Any

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.test import APIClient

from companies.authentication import tokens_for
from companies.models import Company
from companies.roles import Role
from core.models import Asset, Category, CheckOut, Employee

PASSWORD = "a-long-test-password"
# Low, so that a test reaches the limit quickly.
ITEMS_PER_PERSON = 3
numbers = itertools.count(1)


def in_days(days: float) -> datetime:
    return timezone.now() + timedelta(days=days)


def make_company(slug: str | None = None) -> Company:
    slug = slug or f"company-{next(numbers)}"
    defaults = {"name": slug.title(), "items_per_person": ITEMS_PER_PERSON}
    return Company.objects.get_or_create(slug=slug, defaults=defaults)[0]


def home() -> Company:
    """Where records go when a test doesn't care about companies."""
    return make_company("home")


def make_category(company: Company, slug: str = "cameras") -> Category:
    return Category.objects.get_or_create(
        company=company, slug=slug, defaults={"name": slug.title()}
    )[0]


def make_asset(**fields: Any) -> Asset:
    n = next(numbers)
    company = fields.setdefault("company", home())
    defaults = {
        "asset_tag": f"AST-{n}",
        "name": f"Test asset {n}",
        "purchase_date": timezone.localdate(),
    }
    if "category" not in fields:
        fields["category"] = make_category(company)
    return Asset.objects.create(**(defaults | fields))


def make_employee(**fields: Any) -> Employee:
    n = next(numbers)
    defaults = {
        "company": home(),
        "employee_code": f"EMP-{n}",
        "full_name": f"Test Employee {n}",
        "email": f"employee{n}@example.com",
    }
    return Employee.objects.create(**(defaults | fields))


def make_member(**fields: Any) -> Employee:
    """Someone who can sign in."""
    email = fields.setdefault("email", f"member{next(numbers)}@example.com")
    user = fields.pop("user", None) or User.objects.create_user(email, email, PASSWORD)
    return make_employee(user=user, **fields)


def make_manager(**fields: Any) -> Employee:
    return make_member(role=Role.MANAGER, **fields)


def make_owner(**fields: Any) -> Employee:
    return make_member(role=Role.OWNER, **fields)


def make_checkout(asset: Asset, employee: Employee, **fields: Any) -> CheckOut:
    """An open check-out by default. Pass `returned_at` for a finished one."""
    defaults = {"checked_out_at": in_days(-1), "due_at": in_days(5)}
    checkout = CheckOut.objects.create(
        company_id=asset.company_id, asset=asset, employee=employee, **(defaults | fields)
    )
    if checkout.returned_at is None:
        Asset.objects.filter(pk=asset.pk).update(status=Asset.Status.CHECKED_OUT)
    return checkout


def api(person: Employee | None) -> APIClient:
    """An API client signed in as this person, with a real token."""
    client = APIClient()
    if person:
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens_for(person)['access']}")
    return client
