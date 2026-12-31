"""Distances on a round world, and simpler lines. Only arithmetic, without a database."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import asin, cos, hypot, radians, sin, sqrt

EARTH_RADIUS = 6_371_000.0  # Meters.
METERS_PER_DEGREE = radians(1) * EARTH_RADIUS  # Of latitude, and of longitude at the equator.


@dataclass(frozen=True)
class Place:
    lat: float
    lon: float


def meters_between(a: Place, b: Place) -> float:
    """The haversine formula. The world is a bit flat, so it's off by half a percent at most."""
    lat_a, lat_b = radians(a.lat), radians(b.lat)
    across = sin((lat_b - lat_a) / 2) ** 2
    along = sin(radians(b.lon - a.lon) / 2) ** 2
    return 2 * EARTH_RADIUS * asin(min(1.0, sqrt(across + cos(lat_a) * cos(lat_b) * along)))


@dataclass(frozen=True)
class Circle:
    center: Place
    radius: float  # Meters.

    def has(self, place: Place, accuracy: float) -> bool | None:
        """None when it's too close to the edge to be sure.

        A tracker only knows roughly where it is. Without the "maybe", one that's parked at the
        edge would go in and out all night.
        """
        distance = meters_between(self.center, place)
        if distance + accuracy <= self.radius:
            return True
        return False if distance - accuracy > self.radius else None


def is_outside(place: Place, accuracy: float, circles: Sequence[Circle]) -> bool | None:
    """Outside all of them? None when we can't be sure."""
    answers = [circle.has(place, accuracy) for circle in circles]
    if True in answers:
        return False
    return None if None in answers else True


def simplify(line: Sequence[Place], most: int) -> list[int]:
    """Which points to keep, so that the line has `most` points and still looks the same.

    This is the Ramer-Douglas-Peucker algorithm, run the other way around: it starts with the
    two ends, and adds whichever point is farthest from the line so far. So it can stop at an
    exact number of points, and the ones it has by then are the ones that matter most.
    """
    if len(line) <= most:
        return list(range(len(line)))
    if most < 2:
        return [0][:most]
    kept = {0, len(line) - 1}
    # The worst point of every open stretch. Most lines need a few hundred points at most, so
    # looking through this list is quicker than keeping it sorted.
    open_stretches = [worst_point(line, 0, len(line) - 1)]
    while len(kept) < most and open_stretches:
        worst = max(open_stretches)
        open_stretches.remove(worst)
        distance, index, start, end = worst
        if distance == 0:
            break
        kept.add(index)
        for part in ((start, index), (index, end)):
            if part[1] - part[0] > 1:
                open_stretches.append(worst_point(line, *part))
    return sorted(kept)


def worst_point(line: Sequence[Place], start: int, end: int) -> tuple[float, int, int, int]:
    """The point that's farthest from a straight line between two others."""
    farthest, index = 0.0, start + 1
    for candidate in range(start + 1, end):
        distance = meters_from_line(line[candidate], line[start], line[end])
        if distance > farthest:
            farthest, index = distance, candidate
    return farthest, index, start, end


def meters_from_line(place: Place, a: Place, b: Place) -> float:
    """On a flat map around the place. Over the length of a trip that's close enough."""
    scale = cos(radians(place.lat))

    def flat(other: Place) -> tuple[float, float]:
        return (
            radians(other.lon - place.lon) * EARTH_RADIUS * scale,
            radians(other.lat - place.lat) * EARTH_RADIUS,
        )

    (ax, ay), (bx, by) = flat(a), flat(b)
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    # How far along the line the closest point is, and never beyond its ends.
    along = 0.0 if length == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length))
    return hypot(ax + along * dx, ay + along * dy)
