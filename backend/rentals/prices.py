"""What a rental costs. Whole paise in, whole paise out."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

WEEK = 7
ONE_RUPEE = 100
# Since September 2025. Cameras have 18, and drones have 5.
GST_RATES = (0, 5, 18, 40)


def rent_for(days: int, daily: int, weekly: int | None) -> int:
    """The cheapest way to cover these days. Six days never cost more than a week."""
    if weekly is None:
        return days * daily
    week = min(weekly, WEEK * daily)
    weeks, rest = divmod(days, WEEK)
    return weeks * week + min(rest * daily, week)


def split(amount: int, shares: Sequence[int]) -> list[int]:
    """Divides an amount in proportion to these shares, without losing a paisa."""
    total, given, found = sum(shares), 0, []
    so_far = 0
    for share in shares:
        so_far += share
        until_here = amount * so_far // total if total else 0
        found.append(until_here - given)
        given = until_here
    return found


@dataclass(frozen=True)
class Gst:
    cgst: int = 0
    sgst: int = 0
    igst: int = 0

    @property
    def total(self) -> int:
        return self.cgst + self.sgst + self.igst


def gst_on(amount: int, percent: int, *, is_same_state: bool) -> Gst:
    """Within a state, the central and the state government each get half. Otherwise it's one
    tax for both. It's rounded to the nearest paisa, and half a paisa up."""
    if is_same_state:
        half = (amount * percent + 100) // 200
        return Gst(cgst=half, sgst=half)
    return Gst(igst=(amount * percent + 50) // 100)


def to_whole_rupees(amount: int) -> int:
    """What to add, or to take off, for the nearest rupee. Nobody has coins for 78 paise."""
    return (amount + 50) // 100 * 100 - amount


@dataclass(frozen=True)
class Taxed:
    """Everything on a bill that has the same rate."""

    percent: int
    amount: int
    gst: Gst


@dataclass(frozen=True)
class Bill:
    """Amounts and the tax on them. Renting something out has the same rate as selling it, so a
    drone and a camera on one bill can have different ones. The tax is computed once for each
    rate, and not for each line, like the law wants it on an invoice."""

    parts: tuple[Taxed, ...] = ()
    # The amounts and the tax stay exact. Only what someone has to pay is in whole rupees.
    rounding: int = 0

    @property
    def amount(self) -> int:
        return sum(part.amount for part in self.parts)

    @property
    def gst(self) -> Gst:
        taxes = [part.gst for part in self.parts]
        return Gst(
            cgst=sum(tax.cgst for tax in taxes),
            sgst=sum(tax.sgst for tax in taxes),
            igst=sum(tax.igst for tax in taxes),
        )

    @property
    def total(self) -> int:
        return self.amount + self.gst.total + self.rounding

    def __add__(self, other: Bill) -> Bill:
        """What someone agreed to first, and what came on top. Both keep their own rounding."""
        found: dict[int, Taxed] = {part.percent: part for part in self.parts}
        for part in other.parts:
            first = found.get(part.percent, Taxed(part.percent, 0, Gst()))
            found[part.percent] = Taxed(
                part.percent,
                first.amount + part.amount,
                Bill((first, part)).gst,
            )
        parts = tuple(found[percent] for percent in sorted(found, reverse=True))
        return Bill(parts, self.rounding + other.rounding)

    def as_data(self) -> list[dict[str, int]]:
        return [
            {
                "percent": part.percent,
                "amount": part.amount,
                "cgst": part.gst.cgst,
                "sgst": part.gst.sgst,
                "igst": part.gst.igst,
            }
            for part in self.parts
        ]

    @classmethod
    def from_data(cls, data: Iterable[dict[str, Any]], rounding: int = 0) -> Bill:
        return cls(
            tuple(
                Taxed(one["percent"], one["amount"], Gst(one["cgst"], one["sgst"], one["igst"]))
                for one in data
            ),
            rounding,
        )


def bill_of(amounts: Iterable[tuple[int, int]], *, is_same_state: bool) -> Bill:
    """From pairs of a rate and an amount. The highest rate comes first."""
    sums: dict[int, int] = defaultdict(int)
    for percent, amount in amounts:
        sums[percent] += amount
    bill = Bill(
        tuple(
            Taxed(percent, amount, gst_on(amount, percent, is_same_state=is_same_state))
            for percent, amount in sorted(sums.items(), reverse=True)
            if amount
        )
    )
    return Bill(bill.parts, to_whole_rupees(bill.total))


def at_most(bill: Bill, most: int, *, is_same_state: bool) -> Bill:
    """The same bill, made smaller until its total is exactly this."""
    if bill.total <= most:
        return bill
    if most < ONE_RUPEE:
        return Bill()
    smaller = bill_of(
        ((part.percent, part.amount * most // bill.total) for part in bill.parts),
        is_same_state=is_same_state,
    )
    if not smaller.parts:
        return Bill()
    # Dividing leaves a few paise, or takes a few too many. They go to the largest amount, where
    # nobody notices them, and not to the tax. A tiny amount could fall below zero.
    left = most - Bill(smaller.parts).total
    largest = max(smaller.parts, key=lambda part: part.amount)
    return Bill(
        tuple(
            Taxed(part.percent, part.amount + left, part.gst) if part is largest else part
            for part in smaller.parts
        )
    )
