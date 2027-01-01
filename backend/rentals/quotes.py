"""What a rental would cost, and for which days someone can rent at all."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from common import clock

from . import exceptions
from .calendar import BOOKED_AHEAD_DAYS, free_per_day, totals_of
from .models import Product, Shop
from .prices import Bill, Gst, bill_of, rent_for, split


@dataclass(frozen=True)
class QuotedLine:
    product: Product
    quantity: int
    rent: int
    deposit: int
    # Its part of the discount.
    discount: int = 0


@dataclass(frozen=True)
class Quote:
    first_day: date
    last_day: date
    lines: list[QuotedLine]
    discount: int
    deposit: int
    bill: Bill

    @property
    def days(self) -> int:
        return (self.last_day - self.first_day).days + 1

    @property
    def rent(self) -> int:
        return sum(line.rent for line in self.lines) - self.discount

    @property
    def gst(self) -> Gst:
        return self.bill.gst

    @property
    def total(self) -> int:
        return self.bill.total + self.deposit


def quote(
    shop: Shop,
    wanted: Sequence[tuple[Product, int]],
    first: date,
    last: date,
    state: str,
    *,
    discount: int = 0,
    deposit: int | None = None,
) -> Quote:
    """At the counter, people can agree on a discount and on another deposit."""
    days = (last - first).days + 1
    rents = [
        quantity * rent_for(days, product.daily_price, product.weekly_price)
        for product, quantity in wanted
    ]
    if discount > sum(rents):
        raise exceptions.TooMuch("The discount is more than the rent.")
    lines = [
        QuotedLine(
            product=product,
            quantity=quantity,
            rent=rent,
            deposit=quantity * product.deposit,
            discount=less,
        )
        for (product, quantity), rent, less in zip(
            wanted, rents, split(discount, rents), strict=True
        )
    ]
    return Quote(
        first_day=first,
        last_day=last,
        lines=lines,
        discount=discount,
        deposit=sum(line.deposit for line in lines) if deposit is None else deposit,
        bill=bill_for(
            shop, state, [(line.product.gst_percent, line.rent - line.discount) for line in lines]
        ),
    )


def bill_for(shop: Shop, customer_state: str, amounts: Iterable[tuple[int, int]]) -> Bill:
    """Pairs of a rate and an amount. A company without a GST number mustn't charge any."""
    if not shop.gstin:
        amounts = [(0, amount) for _, amount in amounts]
    return bill_of(amounts, is_same_state=shop.state == customer_state)


def today_at(shop: Shop) -> date:
    return clock.now().astimezone(ZoneInfo(shop.company.timezone)).date()


def check_days(shop: Shop, first: date, last: date, *, at_counter: bool = False) -> None:
    """Online, nobody can start a rental after the shop has closed, or come when nobody is there.
    At the counter, people know when they'll be there themselves. But nothing can be back today any
    more once the shop has closed."""
    today = today_at(shop)
    if last < first:
        raise exceptions.InvalidDays("The last day can't be before the first one.")
    has_to_be_open = last if at_counter else first
    if first < today or clock.now() >= shop.hours_from(has_to_be_open, has_to_be_open)[1]:
        which = "last" if at_counter and first >= today else "first"
        raise exceptions.InvalidDays(f"The {which} day is over already. Pick a later one.")
    closed = [day for day in (first, last) if shop.is_closed_on(day)]
    if closed and not at_counter:
        raise exceptions.InvalidDays(
            f"The shop is closed on {closed[0]:%A, %-d %B}. Pick another day to come."
        )
    if (last - first).days >= shop.company.longest_loan_days:
        raise exceptions.InvalidDays(
            f"You can rent for {shop.company.longest_loan_days} days at most."
        )
    if (last - today).days > BOOKED_AHEAD_DAYS:
        raise exceptions.InvalidDays(f"You can book {BOOKED_AHEAD_DAYS} days ahead at most.")


@dataclass(frozen=True)
class Offer:
    """A product, and what the chosen days mean for it."""

    product: Product
    total: int
    free: int | None = None
    rent: int | None = None


def offers_for(
    shop: Shop, products: Sequence[Product], first: date | None, last: date | None
) -> list[Offer]:
    totals = totals_of(products)
    if first is None or last is None:
        return [Offer(product, total=totals[product.pk]) for product in products]
    days = (last - first).days + 1
    free = free_per_day(shop, products, first, days)
    return [
        Offer(
            product,
            total=totals[product.pk],
            free=min(free[product.pk].values()),
            rent=rent_for(days, product.daily_price, product.weekly_price),
        )
        for product in products
    ]
