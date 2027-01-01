"""Emails to customers. They don't have an account, so the link in them opens the rental."""

from collections.abc import Callable
from datetime import datetime

from django.conf import settings
from django.db import transaction

from common.mail import deliver
from companies.accounts import may_send_emails
from companies.tenancy import for_company
from money.models import Refund

from .models import Agreement, Contact, Rental, Shop


def rupees(paise: int) -> str:
    """As people in India write it: ₹1,25,000 and not ₹125,000."""
    whole, part = divmod(paise, 100)
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"₹{tail}" + (f".{part:02}" if part else "")


def hour_of(moment: datetime) -> str:
    """7 pm, or 7:30 pm."""
    return f"{moment:%-I:%M %p}".replace(":00", "").lower()


def later(rental: Rental, write: Callable[[], None]) -> None:
    """Writes an email once everything is saved, so it says what's true by then.

    A demo is made, and some jobs run, without being at a company any more at that moment.
    """

    def at_the_company() -> None:
        with for_company(rental.company_id):
            write()

    transaction.on_commit(at_the_company)


def link_to(rental: Rental) -> str:
    return f"{settings.WEB_URL}/rental/{rental.link_token}"


def send(rental: Rental, subject: str, *paragraphs: str) -> None:
    if not rental.customer.email or not may_send_emails(rental.company):
        return
    deliver(
        rental.customer.email,
        f"{subject} ({rental.reference})",
        f"Hi {rental.customer.full_name},",
        *paragraphs,
        f"Everything about your rental is here:\n{link_to(rental)}",
        rental.company.name,
    )
    # So that nobody at the shop wonders whether the customer knows.
    Contact.objects.create(
        company_id=rental.company_id, rental=rental, way=Contact.Way.EMAIL, about=subject
    )


def days_of(rental: Rental) -> str:
    first, last = f"{rental.first_day:%-d %B}", f"{rental.last_day:%-d %B %Y}"
    return f"on {last}" if rental.days == 1 else f"from {first} to {last}"


def about_deposit(rental: Rental) -> str:
    if not rental.deposit:
        return ""
    return f" {rupees(rental.deposit)} of it is a deposit, which you get back at the end."


def about_open(rental: Rental) -> str:
    owed = rental.owed
    return f"{rupees(owed)} is still open." if owed > 0 else ""


def confirmed(rental: Rental) -> None:
    paid = rental.paid
    if not paid:
        booked(rental)
        return
    send(
        rental,
        "Your rental is confirmed",
        f"We received {rupees(paid)}.{about_deposit(rental)}",
        f"Your items are yours {days_of(rental)}.",
        about_open(rental),
    )


def requested(rental: Rental, shop: Shop) -> None:
    send(
        rental,
        "We got your request",
        f"We keep your items {days_of(rental)}, and we'll tell you within a day whether you can"
        " have them. You pay when you pick them up.",
    )
    tell_shop(rental, shop, "wants to rent", "Say yes within 24 hours, or others can have them.")


def not_answered(rental: Rental) -> None:
    send(
        rental,
        "Sorry, nobody answered",
        "We couldn't confirm your request in time, so your items aren't kept any more. Please"
        " call us, or try other days.",
    )


def ordered(rental: Rental, shop: Shop) -> None:
    tell_shop(rental, shop, "rented from you", f"They paid {rupees(rental.paid)} online.")


def tell_shop(rental: Rental, shop: Shop, did: str, *paragraphs: str) -> None:
    """Somebody at the shop has to get things ready."""
    if not shop.orders_email or not may_send_emails(rental.company):
        return
    customer = rental.customer
    lines = rental.lines.select_related("product")
    things = ", ".join(f"{line.quantity} x {line.product.name}" for line in lines)
    deliver(
        shop.orders_email,
        f"{customer.full_name} {did} ({rental.reference})",
        f"{customer.full_name} {did}: {things}, {days_of(rental)}.",
        *paragraphs,
        f"Their phone number is {customer.phone}.",
        f"{settings.WEB_URL}/rentals/{rental.reference}",
    )


def booked(rental: Rental) -> None:
    """Someone at the shop did it for them, and maybe they haven't paid yet."""
    send(
        rental,
        "Your rental is booked",
        f"Your items are yours {days_of(rental)}.",
        f"It costs {rupees(rental.total)}.{about_deposit(rental)}",
        about_open(rental),
    )


def extended(rental: Rental) -> None:
    send(
        rental,
        "You can keep everything for longer",
        f"Your items are yours until {rental.last_day:%-d %B %Y} now.",
        about_open(rental),
    )


def paid_back(rental: Rental, amount: int) -> None:
    send(
        rental,
        "We're sending your money back",
        f"{rupees(amount)} arrived after the items had gone to someone else, or you had paid it"
        " already. We're sending it back.",
    )


def about_refunds(rental: Rental, reason: Refund.Reason, name: str) -> str:
    """Some of it is on its way, some waits in the shop, and some they have already."""
    found = Refund.objects.filter(payment__rental=rental, reason=reason)
    amounts = dict.fromkeys(Refund.Status, 0)
    for refund in found:
        amounts[Refund.Status(refund.status)] += refund.amount
    sentences = {
        Refund.Status.DONE: f"You got {{}} {name} back.",
        Refund.Status.PENDING: f"We're sending {{}} {name} back to you. It takes a few days to"
        " arrive.",
        Refund.Status.BY_HAND: f"We owe you {{}} {name}. Please pick it up from us.",
    }
    return " ".join(
        sentence.format(rupees(amounts[status]))
        for status, sentence in sentences.items()
        if amounts[status]
    )


def cancelled(rental: Rental) -> None:
    send(
        rental,
        "Your rental is cancelled",
        about_refunds(rental, Refund.Reason.CANCELLED, "of what you paid"),
    )


def reminder(rental: Rental) -> None:
    send(
        rental,
        "Your rental ends tomorrow",
        "Please bring everything back tomorrow. Every day after that costs the price of a day.",
    )


def late(rental: Rental) -> None:
    send(
        rental,
        "Your rental should be back by now",
        f"It was until {rental.last_day:%-d %B}. Every day after that costs the price of a day.",
        "Please bring everything back as soon as you can. And if something happened, call us.",
    )


def closed(rental: Rental) -> None:
    send(
        rental,
        "Thanks for bringing everything back",
        f"{rupees(rental.owed)} is still open, because the deposit didn't cover everything."
        if rental.owed > 0
        else about_refunds(rental, Refund.Reason.DEPOSIT, "of your deposit"),
    )


def signed(rental: Rental, agreement: Agreement) -> None:
    send(
        rental,
        "What you signed",
        f"Here's your copy of the agreement that {agreement.signed_by} signed:"
        f"\n{link_to(rental)}/agreement/{agreement.pk}",
        f"Its fingerprint is {agreement.fingerprint}. If anyone changed a single letter, it would"
        " be a different one. So keep this email.",
    )
