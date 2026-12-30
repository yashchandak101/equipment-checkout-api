"""Whose records a request may act on or see.

Members act for themselves and see their own records. Managers and owners can act for
anyone in their company and see everything there.
"""

from typing import Any

from django.db.models import QuerySet

from companies.access import Access
from companies.roles import Can

from .exceptions import NotAllowed


def employee_code_for(access: Access, requested: str | None) -> str:
    """The person that this request acts for. It defaults to the one signed in."""
    if requested in (None, access.person.employee_code):
        return access.person.employee_code
    if access.can(Can.ACT_FOR_OTHERS):
        return str(requested)
    raise NotAllowed("Only managers can do this for someone else.")


def visible_to[M: QuerySet[Any]](access: Access, records: M) -> M:
    """Narrows check-outs or reservations to the ones this person may see."""
    return records if access.can(Can.ACT_FOR_OTHERS) else records.filter(employee=access.person)
