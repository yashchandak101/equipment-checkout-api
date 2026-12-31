"""Adding trackers, switching them off, and everything else that people do with them."""

from django.db import IntegrityError, transaction
from django.utils import timezone

from common.queue import wake
from core.models import Asset, Employee

from . import kafka
from .directory import forget_trackers
from .exceptions import AlreadyTracked
from .history import history
from .models import Alert, Tracker


@transaction.atomic
def add_tracker(asset: Asset) -> tuple[Tracker, str]:
    """Gives back the key too. It's the only time that anyone sees it."""
    try:
        with transaction.atomic():
            tracker = Tracker.objects.create(company_id=asset.company_id, asset=asset)
    except IntegrityError as error:
        raise AlreadyTracked() from error
    key = tracker.new_key()
    _changed(tracker, "key_hash")
    return tracker, key


@transaction.atomic
def replace_key(tracker_id: int) -> tuple[Tracker, str]:
    """For a key that got lost, or that someone else has seen."""
    tracker = Tracker.objects.select_for_update().get(pk=tracker_id)
    key = tracker.new_key()
    _changed(tracker, "key_hash")
    return tracker, key


@transaction.atomic
def switch(tracker_id: int, *, on: bool) -> Tracker:
    tracker = Tracker.objects.select_for_update().get(pk=tracker_id)
    if tracker.is_active == on:
        return tracker
    tracker.is_active = on
    try:
        with transaction.atomic():
            _changed(tracker, "is_active")
    except IntegrityError as error:
        raise AlreadyTracked() from error
    if not on:
        # Nobody will hear from it again, so nothing could end these.
        Alert.objects.filter(tracker=tracker, ended_at=None).update(ended_at=timezone.now())
    return tracker


def _changed(tracker: Tracker, column: str) -> None:
    tracker.is_announced = False
    tracker.save(update_fields=[column, "is_announced"])
    transaction.on_commit(lambda: wake("tracking.tasks.tell_gateways"))


def mark_seen(alert: Alert, person: Employee) -> Alert:
    """The first one who looked stays the one who looked."""
    Alert.objects.filter(pk=alert.pk, seen_at=None).update(seen_at=timezone.now(), seen_by=person)
    alert.refresh_from_db()
    return alert


def forget_trackers_of(company_id: int) -> None:
    """For a company that leaves. The rest of its data disappears right after this."""
    trackers = list(Tracker.objects.filter(company_id=company_id).values_list("pk", flat=True))
    if not trackers:
        return
    if kafka.is_configured():  # It was, but maybe someone switched tracking off since.
        forget_trackers(trackers)
    history().forget(trackers)
