"""What a rental costs. Whole paise in, whole paise out."""

from dataclasses import dataclass

GST_PERCENT = 18
WEEK = 7


def rent_for(days: int, daily: int, weekly: int | None) -> int:
    """The cheapest way to cover these days. Six days never cost more than a week."""
    if weekly is None:
        return days * daily
    week = min(weekly, WEEK * daily)
    weeks, rest = divmod(days, WEEK)
    return weeks * week + min(rest * daily, week)


def percent_of(amount: int, percent: int) -> int:
    """Rounded to the nearest paisa, and half a paisa up."""
    return (amount * percent + 50) // 100


def without_gst(total: int) -> int:
    """The part of an amount that isn't tax."""
    return total * 100 // (100 + GST_PERCENT)


@dataclass(frozen=True)
class Gst:
    cgst: int = 0
    sgst: int = 0
    igst: int = 0

    @property
    def total(self) -> int:
        return self.cgst + self.sgst + self.igst


def gst_on(amount: int, *, is_registered: bool, is_same_state: bool) -> Gst:
    """Within a state, the central and the state government each get half. Otherwise it's one
    tax for both. A company without a GST number mustn't charge any."""
    if not is_registered:
        return Gst()
    if is_same_state:
        half = percent_of(amount, GST_PERCENT // 2)
        return Gst(cgst=half, sgst=half)
    return Gst(igst=percent_of(amount, GST_PERCENT))
