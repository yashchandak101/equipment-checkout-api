"""Chooses which items a rental gets.

A company has five identical cameras, and customers rent "a camera". Every booking still needs
one particular camera from its first to its last day. Handing them out as they come leaves gaps
that nobody can use:

    camera 1   [ Mon-Tue ]           [ Fri ]
    camera 2             [ Wed-Fri ]

Someone who wants Monday to Thursday fits on neither, although one camera is free on each of
those days if the bookings swap places. Nobody has been told which camera they'll get, so until
someone picks theirs up, bookings can move.

This module is only arithmetic, without a database. `services.py` saves what it decides.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

FAR_AWAY = timedelta(days=36500)


@dataclass(frozen=True)
class Period:
    start: datetime
    end: datetime

    def overlaps(self, other: Period) -> bool:
        return self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class Busy:
    """A time in which an item can't be rented."""

    item: int
    period: Period
    # A booking that can still move to another item. Empty if this one has to stay.
    booking: int | None = None


@dataclass(frozen=True)
class Plan:
    # The items for the new rental.
    items: list[int]
    # Bookings that move to another item to make room.
    moves: dict[int, int] = field(default_factory=dict)


def plan(items: Sequence[int], busy: Iterable[Busy], wanted: int, period: Period) -> Plan | None:
    """None if there aren't enough items in this period, however they're shuffled."""
    times: dict[int, list[Busy]] = defaultdict(list)
    for entry in busy:
        times[entry.item].append(entry)

    free = [
        item for item in items if not any(entry.period.overlaps(period) for entry in times[item])
    ]
    if len(free) >= wanted:
        free.sort(key=lambda item: (idle_around(period, times[item]), item))
        return Plan(free[:wanted])
    return shuffle(items, times, wanted, period)


def idle_around(period: Period, entries: Iterable[Busy]) -> timedelta:
    """How long the item would sit around before and after. Filling the tightest gap first
    keeps the large ones for long rentals."""
    before = after = FAR_AWAY
    for entry in entries:
        if entry.period.end <= period.start:
            before = min(before, period.start - entry.period.end)
        else:
            after = min(after, entry.period.start - period.end)
    return before + after


def shuffle(
    items: Sequence[int], times: dict[int, list[Busy]], wanted: int, period: Period
) -> Plan | None:
    """Hands out everything that can move again, in the order in which it starts.

    When nothing has to stay where it is, this always finds a way if there is one: when a
    booking starts, only the bookings running at that moment are in its way, and there are
    fewer of those than items. With fixed bookings in the future it can miss a way that a
    search through all combinations would find. Then someone hears "not available" too early,
    which is better than a wrong promise.
    """
    fixed = {item: [e.period for e in times[item] if e.booking is None] for item in items}
    movable = [(e.period, e.booking, e.item) for item in items for e in times[item] if e.booking]
    new = [(period, None, None)] * wanted
    busy_until: dict[int, datetime] = {}
    chosen: list[int] = []
    moves: dict[int, int] = {}

    for current, booking, home in sorted([*movable, *new], key=lambda job: job[0].start):
        options = [
            item
            for item in items
            if (item not in busy_until or busy_until[item] <= current.start)
            and not any(current.overlaps(other) for other in fixed[item])
        ]
        if not options:
            return None
        # Staying put is best. Otherwise take the item that was used last.
        item = (
            home
            if home in options
            else max(options, key=lambda option: (option in busy_until, busy_until.get(option)))
        )
        busy_until[item] = current.end
        if booking is None:
            chosen.append(item)
        elif item != home:
            moves[booking] = item
    return Plan(chosen, moves)
