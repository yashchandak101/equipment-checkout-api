"""Turns a token or an API key into a person at a company."""

from datetime import timedelta

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.request import Request
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.tokens import RefreshToken

from core.models import Employee

from .access import Access, access_for
from .models import ApiKey, digest, generation_of
from .tenancy import enter_company, enter_company_of

NOT_ALLOWED = "Your access to this company has ended. Please sign in again."


def tokens_for(person: Employee) -> dict[str, str]:
    """A pair of tokens that work for one company only."""
    assert person.user, "only people with an account can sign in"  # noqa: S101
    refresh = RefreshToken.for_user(person.user)
    refresh["company"] = person.company_id
    refresh["generation"] = generation_of(person.user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class TokenAuthentication(JWTAuthentication):
    def authenticate(self, request: Request) -> tuple[User, Access] | None:  # type: ignore[override]
        header = self.get_header(request)
        raw_token = self.get_raw_token(header) if header else None
        if raw_token is None:
            return None
        token = self.get_validated_token(raw_token)
        company_id = token.get("company")
        if not isinstance(company_id, int):
            raise AuthenticationFailed(NOT_ALLOWED)
        # The token is signed, so its company can be trusted. Whether this person still
        # works there can't be, so that's looked up every time.
        enter_company(company_id)
        person = (
            Employee.objects.select_related("company", "user__login")
            .filter(
                company_id=company_id,
                user_id=token.get("user_id"),
                user__is_active=True,
                is_active=True,
            )
            .first()
        )
        if person is None or person.user is None:
            raise AuthenticationFailed(NOT_ALLOWED)
        if token.get("generation", 0) != generation_of(person.user):
            raise AuthenticationFailed("You signed out everywhere, or changed your password.")
        return person.user, access_for(person)


class ApiKeyAuthentication(BaseAuthentication):
    """`Authorization: Bearer kr_...`. The key works while its maker is still at the company."""

    def authenticate(self, request: Request) -> tuple[User, Access] | None:
        scheme, _, key = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not key.startswith(ApiKey.PREFIX):
            return None
        access = access_with(key)
        if access is None or access.person.user is None:
            raise AuthenticationFailed("This API key doesn't work. It may have been revoked.")
        return access.person.user, access

    def authenticate_header(self, request: Request) -> str:
        return "Bearer"


def access_with(key: str) -> Access | None:
    """What this key may do, and for whom. None if it doesn't work, or not any more."""
    keys = ApiKey.objects.select_related("created_by__user", "created_by__company").filter(
        key_hash=digest(key), revoked_at=None, created_by__is_active=True
    )
    api_key = enter_company_of(keys.first)
    if api_key is None or api_key.created_by.user is None:
        return None
    note_use(api_key)
    return access_for(api_key.created_by, api_key)


def note_use(api_key: ApiKey) -> None:
    """Saves the time at most once an hour, so a busy key doesn't mean a write per request."""
    now = timezone.now()
    if api_key.last_used_at is None or api_key.last_used_at < now - timedelta(hours=1):
        ApiKey.objects.filter(pk=api_key.pk).update(last_used_at=now)
