import logging
from smtplib import SMTPException

from django.core.mail import send_mail

logger = logging.getLogger(__name__)


def deliver(address: str, subject: str, *paragraphs: str) -> None:
    """What an email is about is already saved, and matters more than the email. So a broken mail
    server doesn't stop anything."""
    try:
        send_mail(
            subject=subject,
            message="\n\n".join(filter(None, paragraphs)),
            from_email=None,
            recipient_list=[address],
        )
    except SMTPException, OSError:
        logger.exception("an email couldn't be sent", extra={"subject": subject})
