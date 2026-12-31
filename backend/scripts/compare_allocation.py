"""How much does it help that bookings can move between identical items?

Random customers ask for random days, for as many days as there are to give away. This counts how
many of those days get rented, with and without moving earlier bookings. See decision 14.

    python scripts/compare_allocation.py
"""

import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from rentals.allocation import Busy, Period, plan

START = datetime(2027, 1, 1)
DAYS = 60
LENGTHS = [1, 1, 2, 2, 3, 4, 5, 7]
RUNS = 200


def rented_share(items: int, seed: int, *, can_move: bool) -> float:
    chance = random.Random(seed)  # noqa: S311
    booked: list[Busy] = []
    asked = rented = 0
    while asked < items * DAYS:
        length = chance.choice(LENGTHS)
        first = START + timedelta(days=chance.randrange(DAYS - length + 1))
        period = Period(first, first + timedelta(days=length))
        asked += length
        busy = booked if can_move else [Busy(b.item, b.period) for b in booked]
        found = plan(range(items), busy, 1, period)
        if found:
            rented += length
            booked = [
                Busy(found.moves.get(b.booking or 0, b.item), b.period, b.booking) for b in booked
            ]
            booked.append(Busy(found.items[0], period, booking=len(booked) + 1))
    return rented / (items * DAYS)


for items in (2, 5, 10):
    stay, move = (
        sum(rented_share(items, seed, can_move=can_move) for seed in range(RUNS)) / RUNS
        for can_move in (False, True)
    )
    print(f"{items:2} items: {stay:.1%} of days rented, and {move:.1%} when bookings can move")
