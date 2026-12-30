"""Signs in a phone that scans a code on the computer's screen.

Nobody likes typing a password on a phone, and people in a demo company don't have one. The
code works once, and only for two minutes.
"""

import secrets

from django.core.cache import cache

from core.models import Employee

from .models import digest
from .tenancy import for_all_companies

VALID_SECONDS = 120


def issue(person: Employee) -> str:
    code = secrets.token_urlsafe(24)
    cache.set(f"phone-link:{digest(code)}", person.pk, VALID_SECONDS)
    return code


def claim(code: str) -> Employee | None:
    key = f"phone-link:{digest(code)}"
    person_id = cache.get(key)
    # Two phones can scan the same code. Redis tells only one of them that it deleted it.
    if person_id is None or not cache.delete(key):
        return None
    with for_all_companies():
        people = Employee.objects.select_related("company", "user")
        return people.filter(pk=person_id, is_active=True, user__is_active=True).first()
