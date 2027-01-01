"""Companies, the people in them, and the keys other programs use.

Each function is one transaction and records what happened, like core/services.py.
"""

import secrets
from typing import Any

from django.conf import settings
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.text import slugify

from core.models import Category, Employee
from core.shapes import shape_for
from events.models import Event
from events.services import new_event, record

from . import accounts, exceptions
from .access import Access
from .mail import send_invitation
from .models import ApiKey, Company, Invitation, digest
from .roles import Can, Role
from .tenancy import for_all_companies, for_company

FIRST_CATEGORIES = ["Cameras", "Lenses", "Lights", "Audio", "Tripods", "Drones", "Accessories"]


def person_event(event_type: Event.Type, person: Employee, actor: Employee | None) -> Event:
    data = {
        "employee_code": person.employee_code,
        "full_name": person.full_name,
        "role": person.role,
        "is_active": person.is_active,
    }
    return new_event(event_type, person.company_id, data, actor)


def free_slug(name: str) -> str:
    """The name in a form that fits in an address, with a random end if it's taken."""
    slug = slugify(name)[:50] or "company"
    return (
        slug if not Company.objects.filter(slug=slug).exists() else f"{slug}-{secrets.token_hex(3)}"
    )


def new_account(email: str, password: str) -> User:
    try:
        with transaction.atomic():
            return User.objects.create_user(username=email, email=email, password=password)
    except IntegrityError as error:
        raise exceptions.EmailTaken() from error


@transaction.atomic
def sign_up(*, company_name: str, full_name: str, email: str, password: str) -> Employee:
    """Creates a company, with this person as its owner."""
    user = new_account(email, password)
    company = Company.objects.create(name=company_name, slug=free_slug(company_name))
    with for_company(company.pk):
        owner = Employee.objects.create(
            company=company,
            user=user,
            role=Role.OWNER,
            employee_code="EMP-001",
            full_name=full_name,
            email=email,
        )
        Category.objects.bulk_create(
            Category(company=company, name=name, slug=slugify(name), shape=shape_for(name))
            for name in FIRST_CATEGORIES
        )
        record([new_event(Event.Type.COMPANY_CREATED, company.pk, {"name": company.name}, owner)])
    if settings.CONFIRM_EMAILS:
        accounts.send_confirmation(user)
    return owner


def places_of(user: User) -> list[Employee]:
    """Every company this person can sign in to."""
    with for_all_companies():
        places = Employee.objects.filter(user=user, is_active=True).select_related("company")
        return list(places.order_by("id"))


def choose_place(user: User, company_slug: str | None) -> tuple[Employee, list[Employee]]:
    places = places_of(user)
    for place in places:
        if company_slug in (None, place.company.slug):
            return place, places
    raise exceptions.NoCompany()


def next_employee_code(company_id: int) -> str:
    count = Employee.objects.filter(company_id=company_id).count()
    return f"EMP-{count + 1:03}"


@transaction.atomic
def add_person(access: Access, **fields: Any) -> Employee:
    if fields.get("role", Role.MEMBER) != Role.MEMBER and not access.can(Can.MANAGE_COMPANY):
        raise exceptions.OwnersOnly()
    fields.setdefault("employee_code", next_employee_code(access.company_id))
    try:
        with transaction.atomic():
            person = Employee.objects.create(company_id=access.company_id, **fields)
    except IntegrityError as error:
        raise exceptions.AlreadyInCompany() from error
    record([person_event(Event.Type.PERSON_ADDED, person, access.person)])
    return person


@transaction.atomic
def change_person(access: Access, person_id: int, **changes: Any) -> Employee:
    # Locking the company makes role changes take turns. Otherwise two owners could
    # remove each other in the same moment and leave the company without one.
    Company.objects.select_for_update().get(pk=access.company_id)
    person = Employee.objects.get(company_id=access.company_id, pk=person_id)
    role = changes.get("role", person.role)
    if (role != person.role or person.role == Role.OWNER) and not access.can(Can.MANAGE_COMPANY):
        raise exceptions.OwnersOnly()
    stays_owner = role == Role.OWNER and changes.get("is_active", person.is_active)
    if person.role == Role.OWNER and person.is_active and not stays_owner:
        owners = Employee.objects.filter(
            company_id=access.company_id, role=Role.OWNER, is_active=True, user__isnull=False
        )
        if not owners.exclude(pk=person.pk).exists():
            raise exceptions.LastOwner()
    if changes.get("email", person.email) != person.email:
        # An open invitation went to the old address, and would show that the new one is theirs.
        person.invitations.filter(accepted_at=None).update(expires_at=timezone.now())
    for name, value in changes.items():
        setattr(person, name, value)
    try:
        with transaction.atomic():
            person.save(update_fields=list(changes))
    except IntegrityError as error:
        raise exceptions.AlreadyInCompany() from error
    record([person_event(Event.Type.PERSON_CHANGED, person, access.person)])
    return person


@transaction.atomic
def invite(access: Access, person_id: int) -> Invitation:
    """Emails a link that lets this person sign in. An older link stops working."""
    company = access.person.company
    if company.erase_after:
        # Anyone can open a demo. It mustn't become a way to send emails to strangers.
        raise exceptions.NoEmailsFromDemos()
    if not accounts.may_send_emails(company):
        raise exceptions.ConfirmEmailFirst()
    person = Employee.objects.select_for_update(of=("self",), no_key=True).get(
        company_id=access.company_id, pk=person_id
    )
    if person.user_id:
        raise exceptions.AlreadyJoined()
    now = timezone.now()
    person.invitations.filter(accepted_at=None).update(expires_at=now)
    token = secrets.token_urlsafe(32)
    invitation = Invitation.objects.create(
        company_id=access.company_id,
        employee=person,
        token_hash=digest(token),
        expires_at=now + Invitation.VALID_FOR,
    )
    record([person_event(Event.Type.PERSON_INVITED, person, access.person)])
    transaction.on_commit(lambda: send_invitation(person, company, access.person, token))
    return invitation


def open_invitation(token: str, *, lock: bool = False) -> Invitation:
    invitations = Invitation.objects.select_related("company", "employee")
    if lock:
        invitations = invitations.select_for_update(of=("self",))
    invitation = invitations.filter(
        token_hash=digest(token), accepted_at=None, expires_at__gt=timezone.now()
    ).first()
    if invitation is None or not invitation.employee.is_active:
        raise exceptions.InvitationNotValid()
    return invitation


def preview_invitation(token: str) -> tuple[Invitation, bool]:
    """The invitation, and whether this email already has an account."""
    with for_all_companies():
        invitation = open_invitation(token)
    return invitation, User.objects.filter(username=invitation.employee.email).exists()


def accept_invitation(token: str, password: str, code: str = "") -> Employee:
    """Someone new picks a password. Someone with an account proves it with theirs."""
    invitation, has_account = preview_invitation(token)
    email = invitation.employee.email
    # This isn't part of the transaction, because a wrong code has to count.
    user = accounts.check_sign_in(email, password, code) if has_account else None
    with for_all_companies(), transaction.atomic():
        invitation = open_invitation(token, lock=True)
        person = invitation.employee
        if user is None:
            user = new_account(email, password)
            # The link was in an email, so that one is really theirs.
            accounts.mark_confirmed(user)
        person.user = user
        person.save(update_fields=["user"])
        invitation.accepted_at = timezone.now()
        invitation.save(update_fields=["accepted_at"])
        record([person_event(Event.Type.PERSON_JOINED, person, person)])
    return person


@transaction.atomic
def create_api_key(access: Access, *, name: str, permissions: list[str]) -> tuple[ApiKey, str]:
    if not {Can(p) for p in permissions} <= access.permissions:
        raise exceptions.TooManyPermissions()
    api_key, key = ApiKey.generate(
        company_id=access.company_id, created_by=access.person, name=name, permissions=permissions
    )
    data = {"name": name, "key": api_key.shown_as, "permissions": permissions}
    record([new_event(Event.Type.API_KEY_CREATED, access.company_id, data, access.person)])
    return api_key, key


@transaction.atomic
def revoke_api_key(access: Access, api_key: ApiKey) -> None:
    if ApiKey.objects.filter(pk=api_key.pk, revoked_at=None).update(revoked_at=timezone.now()):
        data = {"name": api_key.name, "key": api_key.shown_as}
        record([new_event(Event.Type.API_KEY_REVOKED, access.company_id, data, access.person)])
