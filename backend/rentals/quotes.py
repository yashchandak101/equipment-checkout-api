"""What a rental would cost, and for which days someone can rent at all."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from common import clock

from . import exceptions
from .calendar import BOOKED_AHEAD_DAYS, free_per_day, items_of
from .models import Product, Shop
from .prices import Gst, gst_on, rent_for


@dataclass(frozen=True)
class QuotedLine:
    product: Product
    quantity: int
    rent: int
    deposit: int


@dataclass(frozen=True)
class Quote:
    first_day: date
    last_day: date
    lines: list[QuotedLine]
    discount: int
    deposit: int
    gst: Gst

    @property
    def days(self) -> int:
        return (self.last_day - self.first_day).days + 1

    @property
    def rent(self) -> int:
        return sum(line.rent for line in self.lines) - self.discount

    @property
    def total(self) -> int:
        return self.rent + self.gst.total + self.deposit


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
    lines = [
        QuotedLine(
            product=product,
            quantity=quantity,
            rent=quantity * rent_for(days, product.daily_price, product.weekly_price),
            deposit=quantity * product.deposit,
        )
        for product, quantity in wanted
    ]
    rent = sum(line.rent for line in lines)
    if discount > rent:
        raise exceptions.TooMuch("The discount is more than the rent.")
    return Quote(
        first_day=first,
        last_day=last,
        lines=lines,
        discount=discount,
        deposit=sum(line.deposit for line in lines) if deposit is None else deposit,
        gst=gst_for(shop, rent - discount, state),
    )


def gst_for(shop: Shop, amount: int, customer_state: str) -> Gst:
    return gst_on(
        amount, is_registered=bool(shop.gstin), is_same_state=shop.state == customer_state
    )


def today_at(shop: Shop) -> date:
    return clock.now().astimezone(ZoneInfo(shop.company.timezone)).date()


def check_days(shop: Shop, first: date, last: date, *, at_counter: bool = False) -> None:
    """Online, nobody can start a rental after the shop has closed. At the counter, someone is
    still there, but nothing can be back today any more."""
    today = today_at(shop)
    if last < first:
        raise exceptions.InvalidDays("The last day can't be before the first one.")
    has_to_be_open = last if at_counter else first
    if first < today or clock.now() >= shop.hours_from(has_to_be_open, has_to_be_open)[1]:
        which = "last" if at_counter and first >= today else "first"
        raise exceptions.InvalidDays(f"The {which} day is over already. Pick a later one.")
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
    items = items_of(product.pk for product in products)
    if first is None or last is None:
        return [Offer(product, total=len(items[product.pk])) for product in products]
    days = (last - first).days + 1
    free = free_per_day(shop, products, first, days)
    return [
        Offer(
            product,
            total=len(items[product.pk]),
            free=min(free[product.pk].values()),
            rent=rent_for(days, product.daily_price, product.weekly_price),
        )
        for product in products
    ]
