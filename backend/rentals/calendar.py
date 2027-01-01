"""When items are taken, whoever takes them: customers, employees or the workshop."""

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta

from common import clock
from core.models import Asset, CheckOut, Reservation

from .allocation import Busy, Period
from .models import KitContent, Product, Rental, Shop

BOOKED_AHEAD_DAYS = 180


def contents_of(products: Iterable[Product]) -> dict[int, dict[int, int]]:
    """What has to leave the shelf for one of each: the product itself, or what's in the kit."""
    found: dict[int, dict[int, int]] = {product.pk: {} for product in products}
    rows = KitContent.objects.filter(kit__in=found).values_list("kit", "product", "quantity")
    for kit, product, quantity in rows:
        found[kit][product] = quantity
    return {product: inside or {product: 1} for product, inside in found.items()}


def totals_of(products: Iterable[Product]) -> dict[int, int]:
    """How many there are of each. For a kit, as many as you could put together."""
    contents = contents_of(products)
    items = items_of(everything_in(contents))
    return {
        product: min(len(items[one]) // quantity for one, quantity in inside.items())
        for product, inside in contents.items()
    }


def everything_in(contents: Mapping[int, Mapping[int, int]]) -> set[int]:
    return {product for inside in contents.values() for product in inside}


def items_of(product_ids: Iterable[int]) -> dict[int, list[int]]:
    """The items that can be rented, for each product. Not the ones that need a repair."""
    found: dict[int, list[int]] = {product_id: [] for product_id in product_ids}
    items = Asset.objects.filter(product__in=found).exclude(status=Asset.Status.MAINTENANCE)
    for item, product in items.order_by("pk").values_list("pk", "product"):
        found[product].append(item)
    return found


def busy_times(items: Sequence[int], *, except_for: Rental | None = None) -> list[Busy]:
    """Everything from now on that keeps these items busy."""
    now = clock.now()
    bookings = Reservation.objects.active().filter(asset__in=items, ends_at__gt=now)
    still_out = CheckOut.objects.filter(asset__in=items, returned_at=None)
    if except_for:
        bookings = bookings.exclude(rental=except_for)
        still_out = still_out.exclude(rental=except_for)
    busy = [
        # An employee books one particular item. A customer gets any that's the same.
        Busy(item, Period(start, end), pk if rental else None)
        for pk, item, start, end, rental in bookings.values_list(
            "pk", "asset", "starts_at", "ends_at", "rental"
        )
    ]
    # What's late could come back any moment, but nobody should count on it today.
    tomorrow = now + timedelta(days=1)
    busy += [
        Busy(item, Period(start, max(end, tomorrow) if end < now else end))
        for item, start, end in still_out.values_list("asset", "checked_out_at", "due_at")
    ]
    return busy


def free_per_day(shop: Shop, products: Sequence[Product], first: date, days: int) -> Free:
    """How many of each product are free on each day.

    A rental of several days fits if every one of its days has enough: bookings move to other
    items to make room, see allocation.py. And there's a kit for as long as there's enough of
    everything in it.
    """
    contents = contents_of(products)
    items = items_of(everything_in(contents))
    product_of = {item: product for product, mine in items.items() for item in mine}
    calendar = [first + timedelta(days=number) for number in range(days)]
    hours = [Period(*shop.hours_from(day, day)) for day in calendar]
    taken = {product: [set[int]() for _ in calendar] for product in items}
    for busy in busy_times(list(product_of)):
        for index, period in enumerate(hours):
            if busy.period.overlaps(period):
                taken[product_of[busy.item]][index].add(busy.item)
    return {
        product: {
            day: min(
                (len(items[one]) - len(taken[one][index])) // quantity
                for one, quantity in inside.items()
            )
            for index, day in enumerate(calendar)
        }
        for product, inside in contents.items()
    }


type Free = dict[int, dict[date, int]]
