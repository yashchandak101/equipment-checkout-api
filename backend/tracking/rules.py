"""When a position is a reason to worry. Only decisions, without a database.

    taken      It isn't where it belongs, and nobody has checked it out.
    too_far    Whoever has it left the area where it's allowed.
    battery    The tracker will go silent soon.

Trackers are wrong now and then: one position jumps ten kilometers, and the next one is right
again. So one position is never enough. And a position that could be on either side of an edge
doesn't count at all.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from .geometry import Circle, Place, is_outside

STRIKES = 2
LOW_BATTERY, GOOD_BATTERY = 15, 25
# When a tracker doesn't say how sure it is.
USUAL_ACCURACY = 30.0


class Worry(StrEnum):
    TAKEN = "taken"
    TOO_FAR = "too_far"
    BATTERY = "battery"
    # This one comes from a schedule, because a silent tracker sends nothing that we could judge.
    SILENT = "silent"


@dataclass(frozen=True)
class Rules:
    """Where a company's items belong, and how far they may go. Both can be empty."""

    home: Sequence[Circle] = ()
    limits: Sequence[Circle] = ()


@dataclass(frozen=True)
class Strikes:
    """How many positions in a row broke each rule. Kept between two positions."""

    taken: int = 0
    too_far: int = 0
    battery: int = 0


@dataclass(frozen=True)
class Verdict:
    strikes: Strikes
    starts: frozenset[Worry]
    ends: frozenset[Worry]


def judge(
    strikes: Strikes,
    place: Place,
    accuracy: float | None,
    battery: int | None,
    *,
    is_out: bool,
    rules: Rules,
) -> Verdict:
    """What the newest position changes. Whatever isn't in `starts` or `ends` stays as it was."""
    unsure_by = USUAL_ACCURACY if accuracy is None else accuracy
    broken: dict[Worry, bool | None] = {
        Worry.TAKEN: (
            is_outside(place, unsure_by, rules.home) if rules.home and not is_out else False
        ),
        Worry.TOO_FAR: is_outside(place, unsure_by, rules.limits) if rules.limits else False,
        Worry.BATTERY: is_low(battery),
    }
    starts, ends = set(), set()
    for worry, is_broken in broken.items():
        if is_broken is None:
            continue
        before = getattr(strikes, worry)
        # Counting further than needed would only grow the number forever.
        now = min(before + 1, needed(worry)) if is_broken else 0
        strikes = replace(strikes, **{worry: now})
        if now == needed(worry):
            starts.add(worry)
        elif now == 0:
            ends.add(worry)
    return Verdict(strikes, frozenset(starts), frozenset(ends))


def needed(worry: Worry) -> int:
    return 1 if worry == Worry.BATTERY else STRIKES


def is_low(battery: int | None) -> bool | None:
    """There's a gap between low and good, so a battery at the edge doesn't raise ten alerts."""
    if battery is None or LOW_BATTERY <= battery < GOOD_BATTERY:
        return None
    return battery < LOW_BATTERY
