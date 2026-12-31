"""Emails to customers. They don't have an account, so the link in them opens the rental."""

import logging
from smtplib import SMTPException

from django.conf import settings
from django.core.mail import send_mail

from .models import Rental

logger = logging.getLogger(__name__)


def rupees(paise: int) -> str:
    """As people in India write it: ₹1,25,000 and not ₹125,000."""
    whole, part = divmod(paise, 100)
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"₹{tail}" + (f".{part:02}" if part else "")


def link_to(rental: Rental) -> str:
    return f"{settings.WEB_URL}/rental/{rental.link_token}"


def send(rental: Rental, subject: str, *paragraphs: str) -> None:
    """The rental matters more than the email, so a broken mail server doesn't stop it."""
    if rental.company.erase_after:
        return  # Anyone can open a demo. It mustn't become a way to email strangers.
    greeting = f"Hi {rental.customer.full_name},"
    ending = f"Everything about your rental is here:\n{link_to(rental)}\n\n{rental.company.name}"
    try:
        send_mail(
            subject=f"{subject} ({rental.reference})",
            message="\n\n".join([greeting, *paragraphs, ending]),
            from_email=None,
            recipient_list=[rental.customer.email],
        )
    except SMTPException, OSError:
        logger.exception("an email to a customer failed", extra={"rental": rental.reference})


def days_of(rental: Rental) -> str:
    first, last = f"{rental.first_day:%-d %B}", f"{rental.last_day:%-d %B %Y}"
    return f"on {last}" if rental.days == 1 else f"from {first} to {last}"


def confirmed(rental: Rental) -> None:
    deposit = (
        f" {rupees(rental.deposit)} of it is a deposit, which you get back at the end."
        if rental.deposit
        else ""
    )
    send(
        rental,
        "Your rental is confirmed",
        f"We received {rupees(rental.total)}.{deposit}",
        f"Your items are yours {days_of(rental)}.",
    )


def paid_back(rental: Rental, amount: int) -> None:
    send(
        rental,
        "We're sending your money back",
        f"Your payment of {rupees(amount)} arrived after the items had gone to someone else, or"
        " you had paid already. We're sending all of it back.",
    )


def cancelled(rental: Rental, amount: int) -> None:
    send(
        rental,
        "Your rental is cancelled",
        f"We're sending {rupees(amount)} back to you. It takes a few days to arrive.",
    )


def reminder(rental: Rental) -> None:
    send(
        rental,
        "Your rental ends tomorrow",
        "Please bring everything back tomorrow. Every day after that costs the price of a day.",
    )


def closed(rental: Rental) -> None:
    if rental.owed > 0:
        text = f"{rupees(rental.owed)} is still open, because the deposit didn't cover everything."
    else:
        back = rental.deposit - rental.fees
        text = f"We're sending {rupees(back)} of your deposit back." if back else ""
    send(rental, "Thanks for bringing everything back", *filter(None, [text]))
