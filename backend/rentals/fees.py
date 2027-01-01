"""What comes on top of the rent: cancelling too late, and bringing things back too late.

Both are taxed like the rent itself, because they're a price for the same thing.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from common import clock

from .models import Rental, RentalLine, Shop
from .prices import Bill, at_most
from .quotes import bill_for


def cancellation_fee(rental: Rental, shop: Shop) -> Bill:
    """Nothing if it's early enough, then the price of one day. And all of the rent for someone
    who never came: nobody else could have those items."""
    now = clock.now()
    free_until = rental.starts_at - timedelta(hours=shop.free_cancellation_hours)
    if rental.status != Rental.Status.CONFIRMED or now <= free_until:
        return Bill()
    if now >= rental.ends_at:
        return rental.bill
    one_day = bill_for(
        shop,
        rental.customer.state,
        [(line.gst_percent, line.quantity * line.daily_price) for line in rental.lines.all()],
    )
    return one_day if one_day.amount < rental.rent else rental.bill


def kept_when_cancelled(rental: Rental, shop: Shop, paid: int) -> Bill:
    """The fee and its tax. It's never more than they paid: nobody runs after the rest."""
    is_same_state = shop.state == rental.customer.state
    return at_most(cancellation_fee(rental, shop), paid, is_same_state=is_same_state)


def late_fee(rental: Rental, shop: Shop) -> Bill:
    """Every day too late costs the normal price of a day, for each item that was late."""
    zone = ZoneInfo(rental.company.timezone)
    days_late: dict[int, list[int]] = {}
    for checkout in rental.checkouts.select_related("asset"):
        if checkout.returned_at and checkout.asset.product_id:
            days = (local_day(checkout.returned_at, zone) - rental.last_day).days
            days_late.setdefault(checkout.asset.product_id, []).append(days)
    # What someone rented by itself has its own price. Only the rest can be from a kit.
    lines = sorted(
        rental.lines.prefetch_related("contents"), key=lambda line: len(line.contents.all()) > 0
    )
    last = max((days for some in days_late.values() for days in some), default=0)
    amounts: list[tuple[int, int]] = []
    for day in range(1, last + 1):
        missing = {
            product: sum(days >= day for days in some) for product, some in days_late.items()
        }
        amounts += [(line.gst_percent, one_late_day(line, missing)) for line in lines]
    return bill_for(shop, rental.customer.state, amounts)


def one_late_day(line: RentalLine, missing: dict[int, int]) -> int:
    """What this line costs for one day, when so many items of each product aren't back. It takes
    them out of `missing`, so that no other line counts them again."""
    contents = line.contents.all()
    if not contents:
        return take(missing, line.product_id, line.quantity) * line.daily_price
    price, kits = 0, 0
    for content in contents:
        count = take(missing, content.product_id, content.quantity * line.quantity)
        price += count * content.daily_price
        kits = max(kits, -(-count // content.quantity))
    # One lens of a kit costs what the lens costs. All of it never costs more than the kit.
    return min(price, kits * line.daily_price)


def take(missing: dict[int, int], product: int, most: int) -> int:
    count = min(missing.get(product, 0), most)
    missing[product] = missing.get(product, 0) - count
    return count


def local_day(moment: datetime, zone: ZoneInfo) -> date:
    return moment.astimezone(zone).date()
