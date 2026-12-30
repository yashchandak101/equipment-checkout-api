"""Who can do what.

Members act for themselves and see their own records. Managers can act for
anyone and see everything. A manager is anyone in the "Equipment managers"
group, which `migrate` creates with the permissions listed here.
"""

from collections.abc import Sequence
from typing import Any

from django.contrib.auth.models import Group, Permission, User
from django.db.models import Q, QuerySet

from .exceptions import NotAllowed
from .models import Employee

MANAGERS = "Equipment managers"
MANAGER_PERMISSIONS = [
    "core.act_for_others",
    "core.view_reports",
    "core.add_asset",
    "core.change_asset",
    "events.view_event",
    "events.change_webhookendpoint",
]


def is_manager(user: User) -> bool:
    return user.has_perm("core.act_for_others")


def own_employee(user: User) -> Employee | None:
    return getattr(user, "employee", None)


def employee_code_for(user: User, requested: str | None) -> str:
    """The employee that this request acts for. It defaults to the person signed in."""
    own = own_employee(user)
    if own and requested in (None, own.employee_code):
        return own.employee_code
    if requested and is_manager(user):
        return requested
    if requested:
        raise NotAllowed("Only equipment managers can do this for someone else.")
    raise NotAllowed("Your account isn't linked to an employee, so say who this is for.")


def visible_to[M: QuerySet[Any]](user: User, records: M) -> M:
    """Narrows check-outs or reservations to the ones this person may see."""
    if is_manager(user):
        return records
    own = own_employee(user)
    return records.filter(employee=own) if own else records.none()


def sync_manager_group(permissions: Sequence[str] = MANAGER_PERMISSIONS, **kwargs: Any) -> None:
    """Runs after every `migrate`, so the group always matches this file."""
    wanted = Q()
    for name in permissions:
        app, codename = name.split(".")
        wanted |= Q(content_type__app_label=app, codename=codename)
    group, _ = Group.objects.get_or_create(name=MANAGERS)
    group.permissions.set(Permission.objects.filter(wanted))
