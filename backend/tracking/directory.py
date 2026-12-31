"""Tells the gateways which trackers exist.

They have no database. They read this topic, which always has the newest version of every
tracker. So a tracker that's switched off here is refused there a moment later.
"""

import logging
from collections.abc import Iterable

from django.db import connection, transaction

from . import kafka
from .models import Tracker

logger = logging.getLogger(__name__)

BATCH = 500
ANNOUNCER_LOCK = 7_203_115  # Any number will do, as long as nothing else locks it.


def announce_trackers() -> int:
    """Sends what changed since the last time."""
    with transaction.atomic():
        if not _only_one_at_a_time():
            return 0
        trackers = list(Tracker.objects.filter(is_announced=False).order_by("pk")[:BATCH])
        if not trackers:
            return 0
        kafka.send(kafka.TRACKERS, [(str(tracker.pk), describe(tracker)) for tracker in trackers])
        for tracker in trackers:
            # Nobody had to wait for Kafka, so someone may have changed it meanwhile. Then this
            # finds nothing, and the next run sends the newer version.
            Tracker.objects.filter(
                pk=tracker.pk, key_hash=tracker.key_hash, is_active=tracker.is_active
            ).update(is_announced=True)
    return len(trackers)


def describe(tracker: Tracker) -> dict[str, object] | None:
    if not tracker.is_active:
        return None
    return {"id": tracker.pk, "company": tracker.company_id, "key_hash": tracker.key_hash}


def forget_trackers(tracker_ids: Iterable[int]) -> None:
    """For a company that leaves. Its rows are about to disappear, so this can't wait."""
    kafka.send(kafka.TRACKERS, [(str(tracker_id), None) for tracker_id in tracker_ids])


def _only_one_at_a_time() -> bool:
    """Two workers could overtake each other. Then the older version would arrive last, and a
    tracker that was switched off could send again."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [ANNOUNCER_LOCK])
        return bool(cursor.fetchone()[0])
