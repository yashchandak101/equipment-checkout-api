import logging
from smtplib import SMTPException
from typing import Any

from django.conf import settings
from django.core.mail import send_mail

from core.models import Employee
from rentals.mail import rupees

logger = logging.getLogger(__name__)


def monthly(person: Employee, month_name: str, numbers: dict[str, Any]) -> None:
    """Only a few numbers. Emails get forwarded, and for the rest people have to sign in."""
    taken, late = numbers["taken"], numbers["late"]
    earned = numbers["rent"] + numbers["fees"]
    sentences = [
        f"In {month_name}, {taken} {'item was' if taken == 1 else 'items were'} taken,"
        f" and {late or 'none'} came back late."
    ]
    if earned:
        sentences.append(f"The shop earned {rupees(earned)}.")
    try:
        send_mail(
            subject=f"{person.company.name} in {month_name}",
            message=(
                f"Hi {person.full_name},\n\n{' '.join(sentences)}\n\n"
                f"What gets used, what doesn't, and an Excel file with all of it:\n"
                f"{settings.WEB_URL}/reports\n"
            ),
            from_email=None,
            recipient_list=[person.email],
        )
    except SMTPException, OSError:
        logger.exception("a monthly report couldn't be sent", extra={"person_id": person.pk})
