"""When items are taken, whoever takes them: customers, employees or the workshop."""

from collections.abc import Iterable, Sequence
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone

from core.models import Asset, CheckOut, Reservation

from .allocation import Busy, Period
from .models import Product, Rental, Shop

BOOKED_AHEAD_DAYS = 180


def items_of(product_ids: Iterable[int]) -> dict[int, list[int]]:
    """The items that can be rented, for each product. Not the ones that need a repair."""
    found: dict[int, list[int]] = {product_id: [] for product_id in product_ids}
    items = Asset.objects.filter(product__in=found).exclude(status=Asset.Status.MAINTENANCE)
    for item, product in items.order_by("pk").values_list("pk", "product"):
        found[product].append(item)
    return found


def busy_times(items: Sequence[int], *, except_for: Rental | None = None) -> list[Busy]:
    """Everything from now on that keeps these items busy."""
    now = timezone.now()
    bookings = Reservation.objects.active().filter(asset__in=items, ends_at__gt=now)
    if except_for:
        bookings = bookings.exclude(rental=except_for)
    busy = [
        # An employee books one particular item. A customer gets any that's the same.
        Busy(item, Period(start, end), pk if rental else None)
        for pk, item, start, end, rental in bookings.values_list(
            "pk", "asset", "starts_at", "ends_at", "rental"
        )
    ]
    # What's late could come back any moment, but nobody should count on it today.
    tomorrow = now + timedelta(days=1)
    still_out = CheckOut.objects.filter(asset__in=items, returned_at=None)
    busy += [
        Busy(item, Period(start, max(end, tomorrow) if end < now else end))
        for item, start, end in still_out.values_list("asset", "checked_out_at", "due_at")
    ]
    return busy


def free_per_day(shop: Shop, products: Sequence[Product], first: date, days: int) -> Free:
    """How many of each product are free on each day.

    A rental of several days fits if every one of its days has enough: bookings move to other
    items to make room, see allocation.py.
    """
    items = items_of(product.pk for product in products)
    product_of = {item: product for product, mine in items.items() for item in mine}
    calendar = [first + timedelta(days=number) for number in range(days)]
    hours = [Period(*shop.hours_from(day, day)) for day in calendar]
    taken = {product.pk: [set[int]() for _ in calendar] for product in products}
    for busy in busy_times(list(product_of)):
        for index, period in enumerate(hours):
            if busy.period.overlaps(period):
                taken[product_of[busy.item]][index].add(busy.item)
    return {
        product: {day: len(mine) - len(taken[product][index]) for index, day in enumerate(calendar)}
        for product, mine in items.items()
    }


type Free = dict[int, dict[date, int]]

ACTIVE_RENTALS = Q(status__in=Rental.HOLDS_ITEMS)
