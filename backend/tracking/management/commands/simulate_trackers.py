"""Pretends to be the trackers of demo companies, see tracking/pretend.py.

It talks to the gateway like a real tracker does. So a demo shows the whole way that a position
takes: gateway, Kafka, both consumers, and the map.
"""

import json
import logging
import signal
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from itertools import batched
from typing import Any

import urllib3
from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser
from django.db import DatabaseError, connection
from django.utils import timezone

from companies.tenancy import for_all_companies
from tracking.models import Tracker
from tracking.pretend import Pretended, demo_key, demo_trackers

logger = logging.getLogger(__name__)

REMEMBERS = timedelta(hours=24)
AT_ONCE = 400
THREADS = 16


class Simulator:
    def __init__(self, gateway: str) -> None:
        self.address = f"{gateway}/v1/positions"
        self.http = urllib3.PoolManager(maxsize=THREADS, timeout=10.0, retries=False)
        # Until when each tracker has told everything.
        self.told: dict[int, datetime] = {}

    def step(self) -> int:
        """Everything that's new since the last time. Gives back how many trackers got through."""
        with for_all_companies():
            trackers = demo_trackers()
        now = timezone.now()
        with ThreadPoolExecutor(THREADS) as pool:
            done = list(pool.map(lambda tracker: self.report(tracker, now), trackers))
        return sum(done)

    def report(self, tracker: Tracker, now: datetime) -> bool:
        """Like a real one that had no signal for a while: first the past, and then now."""
        pretended = Pretended.of(tracker)
        since = self.told.get(tracker.pk) or self.last_known(tracker, now)
        positions = [*self.missed(pretended, since, now), pretended.report(now)]
        for part in batched(positions, AT_ONCE, strict=False):
            if not self.send(tracker.pk, list(part)):
                return False
        self.told[tracker.pk] = now
        return True

    def last_known(self, tracker: Any, now: datetime) -> datetime:
        known = getattr(tracker, "whereabouts", None)
        return max(known.measured_at, now - REMEMBERS) if known else now - REMEMBERS

    def missed(
        self, pretended: Pretended, since: datetime, now: datetime
    ) -> Iterator[dict[str, Any]]:
        if now - since > timedelta(minutes=1):
            yield from pretended.past(since + timedelta(seconds=1), now)

    def send(self, tracker_id: int, positions: list[dict[str, Any]]) -> bool:
        try:
            answer = self.http.request(
                "POST",
                self.address,
                body=json.dumps({"positions": positions}),
                headers={
                    "Authorization": f"Bearer {demo_key(tracker_id)}",
                    "Content-Type": "application/json",
                },
            )
        except urllib3.exceptions.HTTPError as error:
            logger.warning("no gateway", extra={"error": str(error)})
            return False
        if answer.status != 202:
            # A new tracker needs a moment until every gateway knows it.
            logger.info("refused", extra={"tracker": tracker_id, "status": answer.status})
        return answer.status == 202


class Command(BaseCommand):
    help = "Pretends to be the trackers of demo companies, until it's stopped."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--gateway", default=settings.GATEWAY_URL)
        parser.add_argument("--every", type=float, default=5, help="Seconds")

    def handle(self, *args: Any, gateway: str, every: float, **options: Any) -> None:
        stop = threading.Event()
        for name in (signal.SIGTERM, signal.SIGINT):
            signal.signal(name, lambda *_: stop.set())
        simulator = Simulator(gateway)
        while not stop.is_set():
            started = time.monotonic()
            try:
                count = simulator.step()
                logger.debug("trackers reported", extra={"count": count})
            except DatabaseError as error:
                logger.warning("no database", extra={"error": str(error)})
                connection.close()
            stop.wait(max(0.0, every - (time.monotonic() - started)))
