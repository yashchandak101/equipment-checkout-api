from typing import TYPE_CHECKING

from django.conf import settings

from common.mail import deliver

if TYPE_CHECKING:
    from core.models import Employee

    from .models import Company


def send_invitation(person: Employee, company: Company, inviter: Employee, token: str) -> None:
    """If it doesn't arrive, the invitation is saved and can be sent again."""
    deliver(
        person.email,
        f"{inviter.full_name} invited you to {company.name}",
        f"Hi {person.full_name},",
        f"{inviter.full_name} added you to {company.name}, where you can check out and book"
        " equipment.",
        f"Join here within 7 days:\n{settings.WEB_URL}/join?token={token}",
    )
