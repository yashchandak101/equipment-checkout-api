"""Recording events, and queueing them for webhooks."""

import logging
from collections.abc import Sequence
from typing import Any

from celery import current_app
from django.contrib.auth.models import User
from django.db import connection, transaction
from kombu.exceptions import OperationalError

from common.breaker import redis_breaker
from common.request_context import current_request_id

from .models import Event, WebhookDelivery, WebhookEndpoint

logger = logging.getLogger(__name__)


def new_event(
    event_type: Event.Type, asset_id: int, data: dict[str, Any], actor: User | None
) -> Event:
    return Event(
        type=event_type,
        asset_id=asset_id,
        actor=actor,
        request_id=current_request_id.get() or "",
        data=data,
    )


def record(events: Sequence[Event]) -> None:
    """Saves events, with one delivery for each endpoint that wants them.

    This has to run in the transaction that made the change (the "transactional
    outbox" pattern). Then a check-out can't be saved without its event, and an event
    can't be sent for a check-out that was rolled back.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("Record events in the transaction that makes the change.")
    Event.objects.bulk_create(events)
    endpoints = list(WebhookEndpoint.objects.filter(is_active=True))
    deliveries = [
        WebhookDelivery(event=event, endpoint=endpoint)
        for event in events
        for endpoint in endpoints
        if not endpoint.event_types or event.type in endpoint.event_types
    ]
    if deliveries:
        WebhookDelivery.objects.bulk_create(deliveries)
        transaction.on_commit(wake_dispatcher)


def wake_dispatcher() -> None:
    """Asks a worker to send what's pending right away.

    It's only a shortcut. When Redis is down, the deliveries wait in PostgreSQL
    until the schedule runs, and the request that got us here still succeeds.
    """
    if redis_breaker.is_paused:
        return
    try:
        current_app.send_task("events.tasks.dispatch_webhooks", retry=False)
    except OperationalError:
        redis_breaker.failed()
        logger.warning("Redis is unavailable, so webhooks wait for the schedule")
