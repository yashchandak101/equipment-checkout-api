"""What someone at the shop can write to a customer right now, on WhatsApp.

A link opens WhatsApp with the text filled in, and a person presses send. That needs no account
with Meta and costs nothing. And the customer hears from a number that they can answer to.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

from django.utils import timezone

from companies.models import Company
from core.models import Employee
from money.models import Refund

from . import agreements
from .mail import about_deposit, about_refunds, days_of, hour_of, link_to, rupees
from .models import Contact, Rental, Shop, shop_of

Status = Rental.Status
INDIA = "91"


@dataclass(frozen=True)
class Message:
    # For the button, and for the list of who wrote what.
    about: str
    text: str
    whatsapp: str


def whatsapp_number(phone: str) -> str:
    """As WhatsApp wants it: with the country, and only digits. Most people here leave it out."""
    digits = re.sub(r"\D", "", phone)
    if phone.strip().startswith("+"):
        return digits
    if digits.startswith("00"):
        return digits[2:]
    return INDIA + digits[-10:] if len(digits.lstrip("0")) <= 10 else digits


def whatsapp_link(company: Company, phone: str, text: str) -> str:
    """The numbers in a demo are made up, so they may belong to anyone. There, WhatsApp asks whom
    to send it to."""
    number = "" if company.erase_after else whatsapp_number(phone)
    return f"https://wa.me/{number}?text={quote(text, safe='')}"


def to_the_shop(shop: Shop, text: str) -> str | None:
    """For customers who want to write first."""
    return whatsapp_link(shop.company, shop.whatsapp, text) if shop.whatsapp else None


def messages_for(rental: Rental) -> list[Message]:
    """The one that fits best right now comes first."""
    shop = shop_of(rental.company)
    hello = f"Hi {rental.customer.full_name.split()[0]}, this is {rental.company.name}."
    return [
        Message(about, text, whatsapp_link(rental.company, rental.customer.phone, text))
        for about, *sentences in what_fits(rental, shop, timezone.now())
        for text in ["\n\n".join(filter(None, [hello, *sentences]))]
    ]


def what_fits(rental: Rental, shop: Shop, now: datetime) -> list[tuple[str, ...]]:
    """What each one is about, and then its paragraphs."""
    found: list[tuple[str, ...]] = []
    things, link, owed = things_of(rental), link_to(rental), rental.owed
    everything = f"Everything about your rental is here: {link}"
    if rental.status == Status.OUT and now > rental.ends_at:
        found.append(("It's late", *about_being_late(rental, things, now), everything))
    if rental.status == Status.OUT and now <= rental.ends_at:
        by = f"Please bring {things} back by {moment_of(rental.ends_at, rental.company)}."
        found.append(("When it has to be back", by, late_price_of(rental), everything))
    if rental.status == Status.CONFIRMED:
        pick_up = f"You can pick it up from {moment_of(rental.starts_at, rental.company)}"
        where = f" at {' '.join(shop.address.split())}." if shop.address else "."
        cost = f"It costs {rupees(rental.total)}.{about_deposit(rental)}"
        booked = f"Your booking: {things}, {days_of(rental)}."
        found.append(("Your booking", booked, pick_up + where, cost, everything))
        if agreements.to_sign_at_home(rental):
            sign = "Please sign the agreement before you come, and you don't have to wait:"
            found.append(("Sign the agreement", f"{sign}\n{link}/agreement"))
    if owed > 0 and rental.status not in (Status.HELD, Status.CANCELLED, Status.EXPIRED):
        open_amount = f"{rupees(owed)} is still open for {things}, {days_of(rental)}."
        found.append(("What's still open", open_amount, f"You can see it and pay here: {link}"))
    if rental.status in (Status.CLOSED, Status.CANCELLED):
        reason = "DEPOSIT" if rental.status == Status.CLOSED else "CANCELLED"
        name = "of your deposit" if rental.status == Status.CLOSED else "of what you paid"
        back = about_refunds(rental, Refund.Reason(reason), name)
        if back:
            found.append(("Your money back", f"Thank you for renting {things}.", back, everything))
    found.append(("Something else", everything))
    return found


def things_of(rental: Rental) -> str:
    """'your Sony FX3 and 2 x Tube light'."""
    lines = rental.lines.select_related("product")
    names = [
        line.product.name if line.quantity == 1 else f"{line.quantity} x {line.product.name}"
        for line in lines
    ]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def moment_of(moment: datetime, company: Company) -> str:
    local = moment.astimezone(ZoneInfo(company.timezone))
    return f"{hour_of(local)} on {local:%A, %-d %B}"


def late_price_of(rental: Rental) -> str:
    price = sum(line.daily_price * line.quantity for line in rental.lines.all())
    return f"Every day after that costs {rupees(price)}{' plus GST' if rental.tax else ''}."


def about_being_late(rental: Rental, things: str, now: datetime) -> tuple[str, str]:
    today = now.astimezone(ZoneInfo(rental.company.timezone)).date()
    days = (today - rental.last_day).days
    since = f"{'a day' if days == 1 else f'{days} days'} ago" if days else "earlier today"
    return (
        f"{things} should have been back {since}. When can you bring it?",
        late_price_of(rental).replace("after that", "until then"),
    )


def write_down(rental: Rental, by: Employee, *, way: Contact.Way, about: str, note: str) -> None:
    """They wrote or called from their own phone, so this is only what they say about it."""
    Contact.objects.create(
        company_id=rental.company_id, rental=rental, by=by, way=way, about=about, note=note
    )
