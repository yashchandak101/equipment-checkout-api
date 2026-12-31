"""Where the things of a demo company are. Nobody drives around for a demo, so we make it up.

A place only depends on the time. So a demo's last hours fit to what happens now, and after a
restart everything goes on where it was.
"""

import math
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise
from random import Random
from typing import Any

from django.conf import settings
from django.db.models import Prefetch
from django.utils.crypto import salted_hmac

from companies.models import digest
from core.models import Asset, CheckOut

from .geometry import METERS_PER_DEGREE, Place
from .models import Alert, Tracker

DEPOTS = {"Main studio": Place(22.7533, 75.8937), "Warehouse": Place(22.7720, 75.8520)}
# The streets in this city aren't quite north to south, but they meet at right angles.
TURNED = math.radians(14)
BLOCK = 180  # Meters
# An alert needs two positions outside of the depot, so by then it's been away for a while.
NOTICED_AFTER = timedelta(minutes=2)


@dataclass(frozen=True)
class Leg:
    """Straight ahead, or standing still when both ends are the same."""

    starts: float
    ends: float
    origin: tuple[float, float]
    target: tuple[float, float]

    @property
    def speed(self) -> float:
        """Kilometers per hour."""
        return math.dist(self.origin, self.target) / (self.ends - self.starts) * 3.6

    def at(self, seconds: float) -> tuple[float, float]:
        share = (seconds - self.starts) / (self.ends - self.starts)
        (x, y), (to_x, to_y) = self.origin, self.target
        return x + (to_x - x) * share, y + (to_y - y) * share


class Trip:
    """Through the streets to a few customers and back, again and again. Or away for good."""

    def __init__(self, seed: int, start: Place, *, comes_back: bool = True) -> None:
        self.start, self.comes_back = start, comes_back
        self.chance = Random(seed)  # noqa: S311
        self.legs: list[Leg] = []
        if comes_back:
            for _ in range(self.chance.randint(3, 5)):
                self.drive_to(self.blocks(4, 26), self.blocks(4, 26))
                self.wait(minutes=self.chance.randint(6, 18))
            self.drive_to(0, 0)
            self.wait(minutes=5)
        else:
            self.drive_to(self.blocks(20, 30), self.blocks(20, 30))
        self.takes = self.legs[-1].ends

    def blocks(self, fewest: int, most: int) -> float:
        return self.chance.choice([-1, 1]) * self.chance.randint(fewest, most) * BLOCK

    @property
    def here(self) -> tuple[float, float]:
        return self.legs[-1].target if self.legs else (0, 0)

    @property
    def clock(self) -> float:
        return self.legs[-1].ends if self.legs else 0

    def drive_to(self, x: float, y: float) -> None:
        """With a few turns, like someone who avoids the traffic."""
        from_x, from_y = self.here
        corner_x = from_x + round((x - from_x) * self.chance.random() / BLOCK) * BLOCK
        corners = [(corner_x, from_y), (corner_x, y), (x, y)]
        for origin, target in pairwise([(from_x, from_y), *corners]):
            meters = math.dist(origin, target)
            if meters:
                speed = self.chance.uniform(18, 45) / 3.6
                self.legs.append(Leg(self.clock, self.clock + meters / speed, origin, target))

    def wait(self, minutes: int) -> None:
        self.legs.append(Leg(self.clock, self.clock + minutes * 60, self.here, self.here))

    def leg_at(self, seconds: float) -> Leg | None:
        """None once it's where it stays."""
        if self.comes_back:
            seconds %= self.takes
        index = bisect_right(self.legs, seconds, key=lambda leg: leg.ends)
        return self.legs[index] if index < len(self.legs) else None

    def at(self, seconds: float) -> tuple[Place, float]:
        """The place and the speed."""
        leg = self.leg_at(seconds)
        if not leg:
            return self.place(*self.here), 0
        return self.place(*leg.at(seconds % self.takes)), leg.speed

    def next_corner(self, seconds: float) -> float:
        """How many seconds are left until something changes."""
        leg = self.leg_at(seconds)
        return leg.ends - seconds % self.takes if leg else math.inf

    def place(self, x: float, y: float) -> Place:
        east = x * math.cos(TURNED) + y * math.sin(TURNED)
        north = y * math.cos(TURNED) - x * math.sin(TURNED)
        across = METERS_PER_DEGREE * math.cos(math.radians(self.start.lat))
        return Place(self.start.lat + north / METERS_PER_DEGREE, self.start.lon + east / across)


@dataclass(frozen=True)
class Pretended:
    """One tracker of a demo company, with everything that decides where it is."""

    tracker_id: int
    depot: Place
    trip: Trip | None = None
    left_at: datetime | None = None

    @classmethod
    def of(cls, tracker: Any) -> Pretended:
        """Needs the open check-outs and alerts, see demo_trackers()."""
        asset = tracker.asset
        depot = DEPOTS.get(asset.location.name if asset.location else "", DEPOTS["Main studio"])
        if asset.open_checkouts:
            checkout = asset.open_checkouts[0]
            return cls(tracker.pk, depot, Trip(checkout.pk, depot), checkout.checked_out_at)
        if tracker.open_alerts and asset.status == Asset.Status.AVAILABLE:
            left_at = tracker.open_alerts[0].started_at - NOTICED_AFTER
            return cls(tracker.pk, depot, Trip(tracker.pk, depot, comes_back=False), left_at)
        return cls(tracker.pk, depot)

    def report(self, moment: datetime) -> dict[str, Any]:
        """What the tracker would say, in the gateway's words."""
        place, speed = self.depot, 0.0
        if self.trip and self.left_at and moment >= self.left_at:
            place, speed = self.trip.at((moment - self.left_at).total_seconds())
        # Satellites are never exact. Always the same mistake at the same time, though.
        chance = Random(f"{self.tracker_id} {moment.timestamp():.0f}")  # noqa: S311
        shaky = 0.00004
        hours = moment.timestamp() / 3600
        return {
            "at": moment.isoformat(),
            "lat": round(place.lat + chance.uniform(-shaky, shaky), 6),
            "lon": round(place.lon + chance.uniform(-shaky, shaky), 6),
            "accuracy": round(chance.uniform(3, 9), 1),
            "speed": round(speed, 1),
            # Lasts for about four days, and then someone charges it at 22 percent.
            "battery": 100 - int((hours + self.tracker_id * 17) % 97 * 0.8),
        }

    def past(self, since: datetime, until: datetime) -> Iterator[dict[str, Any]]:
        """Every minute on the way, and at every corner. Now and then while it stands still."""
        moment = since
        while moment < until:
            report = self.report(moment)
            yield report
            step = 60.0 if report["speed"] else 15 * 60.0
            if self.trip and self.left_at:
                gone_for = (moment - self.left_at).total_seconds()
                corner = -gone_for if gone_for < 0 else self.trip.next_corner(gone_for)
                step = min(step, corner + 0.1)
            moment += timedelta(seconds=step)


def demo_key(tracker_id: int) -> str:
    """The same every time, so the program that pretends to be this tracker needs no list."""
    secret = salted_hmac("tracking.demo", str(tracker_id), algorithm="sha256").hexdigest()
    return f"ktr_{tracker_id}_{secret[:40]}"


def is_pretended(tracker: Tracker) -> bool:
    """False once someone makes a new key for it."""
    return tracker.key_hash == digest(demo_key(tracker.pk))


def demo_trackers() -> list[Tracker]:
    """The ones that we pretend to be, with everything that decides where they are."""
    trackers = Tracker.objects.filter(is_active=True)
    if not settings.DEBUG:  # There, the seeded companies stay for longer than a day.
        trackers = trackers.filter(company__erase_after__isnull=False)
    trackers = trackers.select_related("asset__location", "whereabouts").prefetch_related(
        Prefetch(
            "asset__checkouts",
            CheckOut.objects.filter(returned_at=None),
            to_attr="open_checkouts",
        ),
        Prefetch(
            "alerts",
            Alert.objects.filter(ended_at=None, kind=Alert.Kind.TAKEN),
            to_attr="open_alerts",
        ),
    )
    return [tracker for tracker in trackers if is_pretended(tracker)]
