import logging
from smtplib import SMTPException
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.mail import send_mail

if TYPE_CHECKING:
    from core.models import Employee

    from .models import Company

logger = logging.getLogger(__name__)


def send_invitation(person: Employee, company: Company, inviter: Employee, token: str) -> None:
    link = f"{settings.WEB_URL}/join?token={token}"
    try:
        send_mail(
            subject=f"{inviter.full_name} invited you to {company.name}",
            message=(
                f"Hi {person.full_name},\n\n"
                f"{inviter.full_name} added you to {company.name}, where you can check out and"
                f" book equipment.\n\nJoin here within 7 days:\n{link}\n"
            ),
            from_email=None,
            recipient_list=[person.email],
        )
    except SMTPException, OSError:
        # The invitation is saved, and it can be sent again.
        logger.exception("an invitation email couldn't be sent", extra={"person_id": person.pk})
