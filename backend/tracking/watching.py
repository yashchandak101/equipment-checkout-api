"""Moves the pins on the map, and raises alerts when something is wrong."""

import json
import logging
import time
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import timedelta

from django.db import connection, transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone
from redis.exceptions import RedisError

from common.breaker import redis_breaker
from core.models import Asset
from events.models import Event
from events.services import new_event, record
from live.announce import CHANNEL, client

from .geometry import Circle, Place
from .history import Fix
from .models import Alert, Tracker, Whereabouts, Zone
from .rules import Rules, Strikes, Worry, judge

logger = logging.getLogger(__name__)

# An older position is about the past. Whoever had the item then may have returned it since, so
# it moves the pin but raises no alarm.
STILL_NEWS = timedelta(minutes=5)
SILENT_AFTER = timedelta(minutes=30)

MOVE = """
INSERT INTO tracking_whereabouts AS known
    (tracker_id, company_id, measured_at, lat, lon, accuracy, speed, battery,
     taken, too_far, low_battery)
SELECT tracker.id, tracker.company_id, new.measured_at, new.lat, new.lon, new.accuracy,
       new.speed, new.battery, 0, 0, 0
FROM unnest(
    %s::bigint[], %s::bigint[], %s::timestamptz[], %s::float8[], %s::float8[],
    %s::float8[], %s::float8[], %s::smallint[]
) AS new (company_id, tracker_id, measured_at, lat, lon, accuracy, speed, battery)
JOIN tracking_tracker tracker
    ON tracker.id = new.tracker_id AND tracker.company_id = new.company_id AND tracker.is_active
ORDER BY tracker.id
ON CONFLICT (tracker_id) DO UPDATE SET
    measured_at = EXCLUDED.measured_at, lat = EXCLUDED.lat, lon = EXCLUDED.lon,
    accuracy = EXCLUDED.accuracy, speed = EXCLUDED.speed,
    battery = COALESCE(EXCLUDED.battery, known.battery)
WHERE known.measured_at < EXCLUDED.measured_at
RETURNING tracker_id
"""
START = """
INSERT INTO tracking_alert (company_id, tracker_id, asset_id, kind, lat, lon, started_at)
VALUES (%s, %s, %s, %s, %s, %s, now())
ON CONFLICT (tracker_id, kind) WHERE ended_at IS NULL DO NOTHING
RETURNING id
"""


def watch(fixes: Sequence[Fix]) -> None:
    """Can run twice with the same positions. The second time, nothing is newer."""
    newest: dict[int, Fix] = {}
    for fix in fixes:
        before = newest.get(fix.tracker_id)
        if before is None or fix.measured_at > before.measured_at:
            newest[fix.tracker_id] = fix
    with transaction.atomic():
        moved = _move(list(newest.values()))
        since = timezone.now() - STILL_NEWS
        _judge([newest[pk] for pk in moved if newest[pk].measured_at >= since])
    announce_moves({newest[pk].company_id for pk in moved})


def _move(fixes: Sequence[Fix]) -> list[int]:
    """Gives back the trackers for which this was news."""
    with connection.cursor() as cursor:
        cursor.execute(
            MOVE,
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
        return [row[0] for row in cursor]


def _judge(fixes: Sequence[Fix]) -> None:
    if not fixes:
        return
    trackers = Tracker.objects.select_related("asset", "whereabouts").in_bulk(
        [fix.tracker_id for fix in fixes]
    )
    rules = rules_of({fix.company_id for fix in fixes})
    open_alerts = open_alerts_of(trackers)
    changed, news = [], []
    for fix in fixes:
        tracker = trackers[fix.tracker_id]
        known = tracker.whereabouts
        before = Strikes(known.taken, known.too_far, known.low_battery)
        verdict = judge(
            before,
            Place(fix.lat, fix.lon),
            fix.accuracy,
            fix.battery,
            is_out=tracker.asset.status == Asset.Status.CHECKED_OUT,
            rules=rules[fix.company_id],
        )
        if verdict.strikes != before:
            known.taken, known.too_far = verdict.strikes.taken, verdict.strikes.too_far
            known.low_battery = verdict.strikes.battery
            changed.append(known)
        is_open = open_alerts[tracker.pk]
        # It reported, so it isn't silent.
        if over := is_open & (verdict.ends | {Worry.SILENT}):
            news += end_alerts(tracker, over)
        if starts := verdict.starts - is_open:
            news += start_alerts(tracker, starts, fix.lat, fix.lon)
    Whereabouts.objects.bulk_update(changed, ["taken", "too_far", "low_battery"])
    record(news)


def open_alerts_of(tracker_ids: Iterable[int]) -> defaultdict[int, set[Worry]]:
    """One question for all of them. Nearly all trackers have none, so nothing else is asked."""
    known = Alert.objects.filter(tracker_id__in=list(tracker_ids), ended_at=None)
    found: defaultdict[int, set[Worry]] = defaultdict(set)
    for tracker_id, kind in known.values_list("tracker_id", "kind"):
        found[tracker_id].add(Worry(kind))
    return found


def rules_of(company_ids: Iterable[int]) -> dict[int, Rules]:
    rules = {company_id: Rules() for company_id in company_ids}
    for zone in Zone.objects.filter(company_id__in=rules).order_by("pk"):
        circle = Circle(Place(zone.lat, zone.lon), zone.radius)
        ours = rules[zone.company_id]
        if zone.kind == Zone.Kind.HOME:
            rules[zone.company_id] = replace(ours, home=[*ours.home, circle])
        else:
            rules[zone.company_id] = replace(ours, limits=[*ours.limits, circle])
    return rules


def start_alerts(tracker: Tracker, worries: Iterable[Worry], lat: float, lon: float) -> list[Event]:
    """Does nothing for the ones that are open already. PostgreSQL only allows one of a kind."""
    started = []
    for worry in sorted(worries):
        with connection.cursor() as cursor:
            cursor.execute(
                START, [tracker.company_id, tracker.pk, tracker.asset_id, worry, lat, lon]
            )
            if cursor.fetchone():
                started.append(_event(Event.Type.ALERT_STARTED, tracker, worry))
    return started


def end_alerts(tracker: Tracker, worries: Iterable[Worry]) -> list[Event]:
    over = Alert.objects.filter(tracker=tracker, kind__in=worries, ended_at=None)
    kinds = list(over.values_list("kind", flat=True))
    if kinds:
        over.update(ended_at=timezone.now())
    return [_event(Event.Type.ALERT_ENDED, tracker, Worry(kind)) for kind in kinds]


def _event(event_type: Event.Type, tracker: Tracker, worry: Worry) -> Event:
    asset = tracker.asset
    data = {
        "alert": worry.value,
        "tracker_id": tracker.pk,
        "asset_id": asset.pk,
        "asset_tag": asset.asset_tag,
        "asset_name": asset.name,
        "asset_status": asset.status,
    }
    return new_event(event_type, tracker.company_id, data, None, asset_id=asset.pk)


def look_for_silence() -> int:
    """For items that someone has, and that haven't said where they are for a while."""
    now = timezone.now()
    # Not exclude(alerts__kind=..., alerts__ended_at=...): Django looks for these two in any
    # alerts, and not in the same one.
    known = Alert.objects.filter(tracker=OuterRef("pk"), kind=Worry.SILENT, ended_at=None)
    quiet = Tracker.objects.select_related("asset", "whereabouts").filter(
        ~Exists(known),
        is_active=True,
        asset__status=Asset.Status.CHECKED_OUT,
        # A tracker that never said anything probably isn't switched on yet.
        whereabouts__measured_at__lt=now - SILENT_AFTER,
    )
    with transaction.atomic():
        news = []
        for tracker in quiet.order_by("pk")[:500]:
            place = tracker.whereabouts
            news += start_alerts(tracker, {Worry.SILENT}, place.lat, place.lon)
        record(news)
    return len(news)


# --- Open maps --------------------------------------------------------------

_last_told: dict[int, float] = defaultdict(float)


def announce_moves(company_ids: Iterable[int]) -> None:
    """Tells open maps to look again, once a second at most. The message doesn't say where
    anything is, because everyone in the company gets it."""
    now = time.monotonic()
    due = [company_id for company_id in company_ids if now - _last_told[company_id] >= 1]
    if not due or redis_breaker.is_paused:
        return
    try:
        with client.pipeline(transaction=False) as pipe:
            for company_id in due:
                pipe.publish(f"{CHANNEL}{company_id}", json.dumps({"type": "trackers.moved"}))
                _last_told[company_id] = now
            pipe.execute()
    except RedisError:
        redis_breaker.failed()
        logger.warning("Redis is unavailable, so open maps won't move by themselves")
