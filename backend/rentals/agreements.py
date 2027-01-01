"""What a customer signs before they take anything along.

The text is written here and nowhere else. A page shows it, and sends the text's fingerprint back
with the signature. So nobody signs anything that they couldn't read.
"""

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypedDict
from zoneinfo import ZoneInfo

from django.db import transaction

from common import clock
from core.models import Asset, Employee
from events.models import Event
from events.services import record

from . import exceptions, mail
from .history import rental_event
from .models import Agreement, Product, Rental, Shop, shop_of
from .picking import chosen_items, lines_of, needs_of

Content = dict[str, Any]
Without = Mapping[str, Sequence[str]]

# If one of these is different, they agreed to something else. New rules of the shop, or a new
# address, don't make anyone sign twice.
WHAT_COUNTS = ("items", "first_day", "last_day", "back_by", "deposit", "total")


@dataclass(frozen=True)
class Taken:
    """An item that a customer takes along, and everything that belongs to it."""

    item: Asset
    product: Product
    parts: list[str]


class Signature(TypedDict):
    name: str
    # Empty if they can't draw here. Then their full name counts.
    strokes: list[list[int]]
    # Of what they read.
    fingerprint: str


def what_they_take(
    items: Iterable[Asset], products: Mapping[int, Product], without: Without
) -> list[Taken]:
    """Everything that belongs to an item goes along, except for what someone keeps here."""
    found = []
    left = dict(without)
    for item in items:
        product = products[item.product_id or 0]
        kept = left.pop(item.asset_tag, ())
        if unknown := set(kept) - set(product.parts):
            raise exceptions.WrongItems(f"{item.asset_tag} has no part called {min(unknown)}.")
        found.append(Taken(item, product, [part for part in product.parts if part not in kept]))
    if left:
        raise exceptions.WrongItems(f"{min(left)} isn't one of the items that they take.")
    return found


def what_is_booked(rental: Rental) -> list[Taken]:
    """What they'd take along if nobody chose other items at the counter."""
    bookings = rental.reservations.active().select_related("asset__product")
    return [
        Taken(booking.asset, booking.asset.product, booking.asset.product.parts)
        for booking in bookings
        if booking.asset.product
    ]


@transaction.atomic
def draft(rental: Rental, tags: Sequence[str], without: Without) -> tuple[Content, bool]:
    """What they'd sign for these items, and whether they have done that already."""
    needs = needs_of(lines_of(rental))
    items = chosen_items(rental, needs, tags)
    taken = what_they_take(items, {need.product.pk: need.product for need in needs}, without)
    content = write(rental, shop_of(rental.company), taken)
    return content, signed_for(rental, content) is not None


def write(rental: Rental, shop: Shop, taken: Iterable[Taken]) -> Content:
    """The whole agreement. Everything is in it, so it still says the same in ten years."""
    customer = rental.customer
    name = shop.legal_name or rental.company.name
    back_by = rental.ends_at.astimezone(ZoneInfo(rental.company.timezone))
    late_day = sum(line.daily_price * line.quantity for line in rental.lines.all())
    return {
        "shop": {
            "name": name,
            "address": shop.address,
            "phone": shop.phone,
            "gstin": shop.gstin,
        },
        "customer": {
            "name": customer.full_name,
            "phone": customer.phone,
            "address": customer.address,
        },
        "reference": rental.reference,
        "first_day": rental.first_day.isoformat(),
        "last_day": rental.last_day.isoformat(),
        "back_by": back_by.isoformat(),
        "items": [
            {
                "tag": one.item.asset_tag,
                "name": one.product.name,
                "serial_number": one.item.serial_number,
                "parts": one.parts,
                "worth": one.product.worth,
            }
            for one in sorted(taken, key=lambda one: one.item.asset_tag)
        ],
        "rent": rental.rent,
        "tax": rental.tax,
        "rounding": rental.rounding,
        "deposit": rental.deposit,
        "total": rental.total,
        "promise": promise(rental, name, back_by, late_day),
        "terms": shop.terms,
    }


def promise(rental: Rental, shop_name: str, back_by: datetime, late_day: int) -> str:
    plus_tax = " plus GST" if rental.tax else ""
    sentences = [
        f"I'm renting these items from {shop_name}, and they're in working order.",
        f"I'll bring everything back by {mail.hour_of(back_by)} on {back_by:%A, %-d %B %Y}.",
        f"Every day after that costs {mail.rupees(late_day)}{plus_tax}.",
        "If something gets lost or broken while I have it, I pay for the repair, or for a new one.",
    ]
    if rental.deposit:
        sentences.append(
            f"My deposit of {mail.rupees(rental.deposit)} comes back once everything is here and in"
            " order."
        )
    return " ".join(sentences)


def fingerprint_of(content: Mapping[str, Any]) -> str:
    """Always the same for the same text, and a different one after the smallest change."""
    text = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def fingerprint_of_all(agreement: Agreement) -> str:
    """Of the text together with who signed it, how, and when."""
    return fingerprint_of(
        {
            "content": agreement.content,
            "signed_by": agreement.signed_by,
            "signed_at": agreement.signed_at.isoformat(),
            "strokes": agreement.strokes,
        }
    )


def signed_for(rental: Rental, content: Content) -> Agreement | None:
    """The newest one that they signed, if it's still about the same."""
    newest = rental.agreements.first()
    if newest and all(newest.content[name] == content[name] for name in WHAT_COUNTS):
        return newest
    return None


def sign(
    rental: Rental,
    content: Content,
    signature: Signature,
    *,
    witness: Employee | None = None,
    ip_address: str | None = None,
) -> Agreement:
    if signature["fingerprint"] != fingerprint_of(content):
        raise exceptions.AgreementChanged()
    agreement = Agreement(
        company_id=rental.company_id,
        rental=rental,
        content=content,
        signed_by=signature["name"],
        signed_at=clock.now(),
        strokes=signature["strokes"],
        witness=witness,
        ip_address=ip_address,
    )
    agreement.fingerprint = fingerprint_of_all(agreement)
    agreement.save()
    record([rental_event(Event.Type.RENTAL_SIGNED, rental, witness)])
    mail.later(rental, lambda: mail.signed(rental, agreement))
    return agreement


def make_sure_its_signed(
    rental: Rental, taken: Sequence[Taken], signature: Signature | None, witness: Employee
) -> None:
    """Runs in the transaction that hands the items over, so there's never one without the other."""
    shop = shop_of(rental.company)
    content = write(rental, shop, taken)
    if signature:
        sign(rental, content, signature, witness=witness)
    elif shop.needs_signature and signed_for(rental, content) is None:
        raise exceptions.SignatureNeeded()


# --- On their own page ----------------------------------------------------------------------


def to_sign_at_home(rental: Rental) -> Content | None:
    """What a customer can sign before they come, so that nobody has to wait at the counter."""
    shop = shop_of(rental.company)
    if rental.status != Rental.Status.CONFIRMED or not shop.needs_signature:
        return None
    content = write(rental, shop, what_is_booked(rental))
    return None if signed_for(rental, content) else content


@transaction.atomic
def sign_at_home(rental_id: int, signature: Signature, ip_address: str | None) -> Agreement:
    rentals = Rental.objects.select_for_update(of=("self",), no_key=True)
    rental = rentals.select_related("customer", "company").get(pk=rental_id)
    content = to_sign_at_home(rental)
    if content is None:
        raise exceptions.WrongStatus("There's nothing to sign here now.")
    return sign(rental, content, signature, ip_address=ip_address)
