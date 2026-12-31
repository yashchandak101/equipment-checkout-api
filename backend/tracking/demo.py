"""Puts trackers on some items of a demo company, and makes one of them disappear."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from common.ids import uuid7_at
from common.queue import wake
from companies.models import Company
from core.models import Asset
from events.models import Event

from .models import Alert, Tracker, Zone
from .pretend import DEPOTS, NOTICED_AFTER, Trip, demo_key

# Everything with wheels or wings, and what's expensive or late.
TRACKED = [
    *("VEH-001", "VEH-002", "VEH-003", "VEH-004"),
    *("DRO-001", "DRO-002", "DRO-003", "DRO-004", "CAM-002", "CAM-004", "CAM-010", "LIG-007"),
]


def add_demo_trackers(company: Company) -> None:
    Zone.objects.bulk_create(
        [
            *(
                Zone(
                    company=company,
                    name=name,
                    kind=Zone.Kind.HOME,
                    lat=place.lat,
                    lon=place.lon,
                    radius=300,
                )
                for name, place in DEPOTS.items()
            ),
            Zone(
                company=company,
                name="Around Indore",
                kind=Zone.Kind.LIMIT,
                lat=22.7196,
                lon=75.8577,
                radius=25_000,
            ),
        ]
    )
    assets = Asset.objects.filter(company=company, asset_tag__in=TRACKED).select_related("location")
    trackers = Tracker.objects.bulk_create(
        Tracker(company=company, asset=asset) for asset in assets.order_by("asset_tag")
    )
    for tracker in trackers:
        tracker.use_key(demo_key(tracker.pk))
    Tracker.objects.bulk_update(trackers, ["key_hash"])
    transaction.on_commit(lambda: wake("tracking.tasks.tell_gateways"))
    lose_one(trackers)


def lose_one(trackers: list[Tracker]) -> None:
    """Something left without a check-out. The program that pretends to be the tracker sees this
    alert, and takes the item away, see pretend.py."""
    at_home = [t for t in trackers if t.asset.status == Asset.Status.AVAILABLE]
    # A drone is easy to carry. A van would be a bit much.
    at_home.sort(key=lambda tracker: tracker.asset.asset_tag.startswith("VEH"))
    if not at_home:
        return
    tracker, asset = at_home[0], at_home[0].asset
    noticed_at = timezone.now() - timedelta(minutes=25)
    depot = DEPOTS[asset.location.name if asset.location else "Main studio"]
    place, _ = Trip(tracker.pk, depot, comes_back=False).at(NOTICED_AFTER.total_seconds())
    Alert.objects.create(
        company_id=tracker.company_id,
        tracker=tracker,
        asset=asset,
        kind=Alert.Kind.TAKEN,
        lat=place.lat,
        lon=place.lon,
        started_at=noticed_at,
    )
    data = {
        "alert": Alert.Kind.TAKEN.value,
        "tracker_id": tracker.pk,
        "asset_id": asset.pk,
        "asset_tag": asset.asset_tag,
        "asset_name": asset.name,
        "asset_status": asset.status,
    }
    Event.objects.create(
        id=uuid7_at(noticed_at),
        company_id=tracker.company_id,
        type=Event.Type.ALERT_STARTED,
        asset=asset,
        data=data,
        created_at=noticed_at,
    )
