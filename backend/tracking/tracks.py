"""Turns thousands of positions into a line that a screen can draw."""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from .geometry import Place, meters_between, simplify
from .history import Fix

POINTS = 500
# Simplifying looks at every point several times, so a long trip is thinned out first.
MOST_TO_SIMPLIFY = 5000
# Worse than this, it's somewhere in the neighborhood, and the line would zigzag.
WORST_ACCURACY = 200


@dataclass(frozen=True)
class Track:
    points: Sequence[Fix]
    measured: int
    kilometers: float


def track_of(fixes: Sequence[Fix]) -> Track:
    good = [fix for fix in fixes if (fix.accuracy or 0) <= WORST_ACCURACY]
    if len(good) > MOST_TO_SIMPLIFY:
        step = len(good) // MOST_TO_SIMPLIFY + 1
        good = [*good[:-1:step], good[-1]]
    kept = simplify([Place(fix.lat, fix.lon) for fix in good], POINTS)
    points = [good[index] for index in kept]
    # Measured along the simpler line. A parked van seems to dance around by a few meters, and
    # over a day that would add up to kilometers.
    meters = sum(
        meters_between(Place(a.lat, a.lon), Place(b.lat, b.lon)) for a, b in pairwise(points)
    )
    return Track(points, len(fixes), round(meters / 1000, 1))
