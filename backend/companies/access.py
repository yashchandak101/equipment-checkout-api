"""Who is making a request, and what they may do."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from rest_framework.permissions import BasePermission

from .roles import ROLE_CAN, Can

if TYPE_CHECKING:
    # REST framework loads this module while it's still loading its own views.
    from rest_framework.request import Request
    from rest_framework.views import APIView

    from core.models import Employee

    from .models import ApiKey


@dataclass(frozen=True)
class Access:
    """Who is making a request, for which company, and what they may do there."""

    person: Employee
    permissions: frozenset[Can]
    api_key: ApiKey | None = None

    @property
    def company_id(self) -> int:
        return self.person.company_id

    def can(self, permission: Can) -> bool:
        return permission in self.permissions


def access_for(person: Employee, api_key: ApiKey | None = None) -> Access:
    """An API key never allows more than the person who made it."""
    permissions = ROLE_CAN[person.role]
    if api_key:
        permissions &= {Can(name) for name in api_key.permissions}
    return Access(person, permissions, api_key)


def access_of(request: Request) -> Access:
    """Permissions have already refused anyone who isn't signed in."""
    return cast(Access, request.auth)


class IsSession(BasePermission):
    """Refuses API keys. For whatever hands out a session, which could do more than the key."""

    message = "API keys can't do this. Sign in instead."

    def has_permission(self, request: Request, view: APIView) -> bool:
        return isinstance(request.auth, Access) and request.auth.api_key is None


def requires(permission: Can) -> type[BasePermission]:
    class HasPermission(BasePermission):
        def has_permission(self, request: Request, view: APIView) -> bool:
            return isinstance(request.auth, Access) and request.auth.can(permission)

    return HasPermission
