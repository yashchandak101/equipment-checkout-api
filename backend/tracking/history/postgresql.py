"""Positions in PostgreSQL. That's enough for a few hundred trackers, and there's nothing more
to run.

The table has one part for each day. Reading a trip only touches the days that it took, and
forgetting a day drops its table, which is quick and leaves no holes behind.
"""

import logging
import re
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta

from django.db import OperationalError, connection, transaction
from django.utils import timezone

from ..models import Position
from .base import KEEP_FOR, Fix

logger = logging.getLogger(__name__)

PART = "tracking_position_{:%Y%m%d}"
# Trackers send what they saved for up to a week, and clocks can be a little fast.
FIRST, LAST = timedelta(days=-8), timedelta(days=3)


class InPostgresql:
    def prepare(self) -> None:
        today = timezone.now().astimezone(UTC).date()
        existing = self.days()
        for offset in range(FIRST.days, LAST.days + 1):
            day = today + timedelta(days=offset)
            if day not in existing:
                self._add(day)
        for day in existing:
            if day < today - KEEP_FOR:
                self._drop(day)

    def days(self) -> set[date]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT child.relname FROM pg_inherits
                JOIN pg_class child ON child.oid = inhrelid
                WHERE inhparent = 'tracking_position'::regclass
                """
            )
            names = [row[0] for row in cursor]
        found = (re.search(r"_(\d{8})$", name) for name in names)
        return {datetime.strptime(m[1], "%Y%m%d").replace(tzinfo=UTC).date() for m in found if m}

    @transaction.atomic
    def _add(self, day: date) -> None:
        name = PART.format(day)
        with connection.cursor() as cursor:
            # Two workers can start at the same time, and the second one finds it done.
            cursor.execute(
                f"CREATE TABLE IF NOT EXISTS {name} PARTITION OF tracking_position"
                " FOR VALUES FROM (%s) TO (%s)",
                [day.isoformat(), (day + timedelta(days=1)).isoformat()],
            )
            # Queries go through the whole table, and that has the policy. Asking a part of it
            # directly shows nothing at all.
            cursor.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
            cursor.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")

    def _drop(self, day: date) -> None:
        """Dropping needs the whole table for a moment, and everyone waits for that. So if it's
        busy, this gives up quickly. Tomorrow is fine too."""
        try:
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '2s'")
                cursor.execute(f"DROP TABLE IF EXISTS {PART.format(day)}")
        except OperationalError:
            logger.warning("couldn't delete old positions yet", extra={"day": day.isoformat()})
        else:
            logger.info("old positions deleted", extra={"day": day.isoformat()})

    def save(self, fixes: Sequence[Fix]) -> None:
        with connection.cursor() as cursor:
            # One statement with eight long lists. That's several times quicker than one row
            # after the other.
            cursor.execute(
                """
                INSERT INTO tracking_position
                    (company_id, tracker_id, measured_at, lat, lon, accuracy, speed, battery)
                SELECT * FROM unnest(
                    %s::bigint[], %s::bigint[], %s::timestamptz[], %s::float8[], %s::float8[],
                    %s::real[], %s::real[], %s::smallint[]
                )
                ON CONFLICT DO NOTHING
                """,
                [
                    [fix.company_id for fix in fixes],
                    [fix.tracker_id for fix in fixes],
                    [fix.measured_at for fix in fixes],
                    [fix.lat for fix in fixes],
                    [fix.lon for fix in fixes],
                    [fix.accuracy for fix in fixes],
                    [fix.speed for fix in fixes],
                    [fix.battery for fix in fixes],
                ],
            )

    def between(self, tracker_id: int, start: datetime, end: datetime) -> list[Fix]:
        rows = Position.objects.filter(
            tracker_id=tracker_id, measured_at__gte=start, measured_at__lt=end
        ).order_by("measured_at")
        columns = ["company_id", "tracker_id", "measured_at", "lat", "lon"]
        return [Fix(*row) for row in rows.values_list(*columns, "accuracy", "speed", "battery")]

    def forget(self, tracker_ids: Iterable[int]) -> None:
        Position.objects.filter(tracker_id__in=list(tracker_ids)).delete()
