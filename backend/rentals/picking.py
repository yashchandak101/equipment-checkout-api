"""Which items a customer gets: the ones that are booked, and the ones that they really take.

Everything in here needs the products to be locked, see `lock_products`. That makes everyone who
rents the same thing take turns, which is what lets bookings move between identical items.
"""

from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import QuerySet

from core.models import Asset, Reservation

from . import exceptions
from .allocation import Busy, Period, plan
from .calendar import busy_times, contents_of, everything_in, items_of
from .models import Product, Rental, RentalLine


@dataclass(frozen=True)
class Need:
    """So many items of one product have to leave the shelf."""

    product: Product
    quantity: int


def lines_of(rental: Rental) -> QuerySet[RentalLine]:
    return rental.lines.select_related("product").prefetch_related("contents__product")


def needs_of(lines: Iterable[RentalLine]) -> list[Need]:
    """What has to leave the shelf. Someone can rent a kit with a camera in it, and another one of
    the same camera, so this adds them up."""
    products: dict[int, Product] = {}
    counts: Counter[int] = Counter()
    for line in lines:
        inside = [(one.product, one.quantity) for one in line.contents.all()]
        for product, quantity in inside or [(line.product, 1)]:
            products[product.pk] = product
            counts[product.pk] += quantity * line.quantity
    return [Need(product, counts[pk]) for pk, product in products.items()]


def lock_products(company_id: int, **which: Any) -> list[Product]:
    products = Product.objects.select_for_update(no_key=True).filter(company_id=company_id)
    return list(products.filter(**which).order_by("pk"))


def lock_wanted(
    company_id: int, slugs: Collection[str], *, only_published: bool = False
) -> list[Product]:
    """The products that someone wants to rent. What's in a kit gets locked too."""
    wanted = Product.objects.filter(company_id=company_id, slug__in=slugs)
    locked = lock_products(company_id, pk__in=everything_in(contents_of(wanted)) | pks_of(wanted))
    found = [
        product
        for product in locked
        if product.slug in slugs and (product.is_published or not only_published)
    ]
    # The locks may have waited for someone who changed a kit.
    if everything_in(contents_of(found)) - pks_of(locked):
        raise exceptions.NotEnoughLeft("Someone just changed this kit. Please try again.")
    return found


def pks_of(products: Iterable[Product]) -> set[int]:
    return {product.pk for product in products}


def lock_needs(rental: Rental) -> list[Need]:
    needs = needs_of(lines_of(rental))
    lock_products(rental.company_id, pk__in=[need.product.pk for need in needs])
    return needs


def keep_items(rental: Rental) -> None:
    """Books an item for everything in the rental, and moves other bookings to make room if
    that's needed."""
    period = Period(rental.starts_at, rental.ends_at)
    needs = needs_of(lines_of(rental))
    items = items_of(need.product.pk for need in needs)
    moves: dict[int, int] = {}
    chosen: list[int] = []
    for need in needs:
        mine = items[need.product.pk]
        found = plan(mine, busy_times(mine), need.quantity, period)
        if found is None:
            raise exceptions.NotEnoughLeft(
                f"{need.product.name} isn't free on all of these days any more."
            )
        moves |= found.moves
        chosen += found.items
    try:
        with transaction.atomic():
            move_bookings(moves)
            Reservation.objects.bulk_create(
                Reservation(
                    company_id=rental.company_id,
                    asset_id=item,
                    rental=rental,
                    starts_at=rental.starts_at,
                    ends_at=rental.ends_at,
                )
                for item in chosen
            )
    except IntegrityError as error:
        # An employee booked one of these items in the same moment. PostgreSQL noticed.
        raise exceptions.NotEnoughLeft("Someone else was faster. Please try again.") from error


def move_bookings(moves: Mapping[int, int]) -> None:
    """In one statement, so that two bookings can swap their items."""
    bookings = list(Reservation.objects.filter(pk__in=moves))
    for booking in bookings:
        booking.asset_id = moves[booking.pk]
    if bookings:
        Reservation.objects.bulk_update(bookings, ["asset"])


def release_items(rental: Rental, status: Reservation.Status) -> None:
    rental.reservations.filter(status=Reservation.Status.ACTIVE).update(status=status)


def chosen_items(rental: Rental, needs: Sequence[Need], tags: Sequence[str]) -> list[Asset]:
    """The items with these tags, if they're what the customer rented."""
    items = list(
        Asset.objects.select_for_update(of=("self",), no_key=True)
        .filter(company_id=rental.company_id, asset_tag__in=tags)
        .order_by("pk")
    )
    if unknown := set(tags) - {item.asset_tag for item in items}:
        raise exceptions.WrongItems(f"There's no item with the tag {sorted(unknown)[0]}.")
    for item in items:
        if item.status != Asset.Status.AVAILABLE:
            raise exceptions.WrongItems(f"{item.asset_tag} isn't here.")
    for need in needs:
        count = sum(item.product_id == need.product.pk for item in items)
        if count != need.quantity:
            raise exceptions.WrongItems(
                f"This rental needs {need.quantity} of {need.product.name}, and not {count}."
            )
    if len(items) != sum(need.quantity for need in needs):
        raise exceptions.WrongItems("Some of these items aren't part of this rental.")
    return items


def make_room(
    rental: Rental, needs: Sequence[Need], items: Sequence[Asset], period: Period
) -> None:
    """Moves our own bookings to the items that were picked up, and other customers' bookings
    away from them."""
    own = list(rental.reservations.active().select_related("asset"))
    is_as_booked = {booking.asset_id for booking in own} == {item.pk for item in items}
    if is_as_booked and period.start == rental.starts_at:
        return
    moves: dict[int, int] = {}
    everything = items_of(need.product.pk for need in needs)
    for need in needs:
        taken = [item for item in items if item.product_id == need.product.pk]
        moves |= moves_away_from(taken, everything[need.product.pk], rental, period)
        # By the product, and not by looking in `everything`. The item that they booked may need
        # a repair by now, and then it isn't in there.
        bookings = [one.pk for one in own if one.asset.product_id == need.product.pk]
        moves |= dict(zip(bookings, (item.pk for item in taken), strict=True))
    move_bookings(moves)


def moves_away_from(
    taken: Sequence[Asset],
    mine: Sequence[int],
    rental: Rental,
    period: Period,
    advice: str = "Please take another one.",
) -> dict[int, int]:
    """Where the bookings of other customers can go that are in the way of these items."""
    moves: dict[int, int] = {}
    busy = busy_times(mine, except_for=rental)
    rest = [entry for entry in busy if not is_in_the_way(entry, taken, period)]
    rest += [Busy(item.pk, period) for item in taken]
    for entry in busy:
        if not is_in_the_way(entry, taken, period):
            continue
        found = plan(mine, rest, 1, entry.period) if entry.booking else None
        if found is None or entry.booking is None:
            tag = next(item.asset_tag for item in taken if item.pk == entry.item)
            raise exceptions.KeptForSomeoneElse(f"{tag} is kept for someone else. {advice}")
        moves |= {entry.booking: found.items[0]} | found.moves
        rest = [
            Busy(found.moves.get(other.booking or 0, other.item), other.period, other.booking)
            for other in rest
        ]
        rest.append(Busy(found.items[0], entry.period, entry.booking))
    return moves


def is_in_the_way(entry: Busy, taken: Sequence[Asset], period: Period) -> bool:
    return entry.item in {item.pk for item in taken} and entry.period.overlaps(period)
