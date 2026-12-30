"""Sends pending webhooks: at least once, with retries.

PostgreSQL holds the queue. Celery and Redis only make it faster. A worker takes a
delivery by moving its next attempt a few minutes into the future. If that worker
dies, the time passes and another worker takes over, so nothing is lost.
"""

import json
import logging
import random
from datetime import timedelta

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from urllib3.exceptions import HTTPError

from . import transport
from .models import Event, WebhookDelivery
from .signing import signed_headers

logger = logging.getLogger(__name__)

CLAIM_FOR = timedelta(minutes=2)
RETRY_AFTER = [
    timedelta(seconds=10),
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=30),
    timedelta(hours=2),
    timedelta(hours=6),
    timedelta(hours=12),
]
MAX_ATTEMPTS = len(RETRY_AFTER) + 1

Status = WebhookDelivery.Status


@transaction.atomic
def claim_due(limit: int = 100) -> list[tuple[int, int]]:
    """Takes a batch of due deliveries. Returns their IDs and claim numbers.

    SKIP LOCKED lets several workers do this at once without waiting for each
    other or taking the same row.
    """
    now = timezone.now()
    due = list(
        WebhookDelivery.objects.select_for_update(of=("self",), skip_locked=True)
        .filter(status=Status.PENDING, next_attempt_at__lte=now, endpoint__is_active=True)
        .order_by("next_attempt_at")[:limit]
    )
    for delivery in due:
        delivery.claim += 1
        delivery.next_attempt_at = now + CLAIM_FOR
    WebhookDelivery.objects.bulk_update(due, ["claim", "next_attempt_at"])
    return [(delivery.pk, delivery.claim) for delivery in due]


def deliver(delivery_id: int, claim: int) -> None:
    """Makes one attempt and records how it went."""
    mine = WebhookDelivery.objects.filter(pk=delivery_id, claim=claim, status=Status.PENDING)
    # Counting the attempt before sending means that a delivery which crashes its
    # worker still runs out of attempts.
    if not mine.update(attempts=F("attempts") + 1):
        return  # Another worker has it now, or it's already done.
    delivery = mine.select_related("event", "endpoint").get()

    error, can_retry = send(delivery)
    now = timezone.now()
    if not error:
        mine.update(status=Status.DELIVERED, delivered_at=now, last_error="")
    elif can_retry and delivery.attempts < MAX_ATTEMPTS:
        wait = RETRY_AFTER[delivery.attempts - 1] * random.uniform(0.8, 1.2)  # noqa: S311
        mine.update(next_attempt_at=now + wait, last_error=error)
    else:
        mine.update(status=Status.DEAD, last_error=error)
    logger.info(
        "webhook attempt finished",
        extra={
            "event_id": str(delivery.event_id),
            "endpoint_id": str(delivery.endpoint_id),
            "attempt": delivery.attempts,
            "error": error,
        },
    )


def send(delivery: WebhookDelivery) -> tuple[str, bool]:
    """Returns what went wrong, if anything, and whether trying again could help."""
    if delivery.attempts > MAX_ATTEMPTS:
        return "Workers kept stopping while sending this.", False
    body = body_of(delivery.event)
    headers = signed_headers(delivery.endpoint, str(delivery.event_id), body)
    try:
        status = transport.post(delivery.endpoint.url, body, headers)
    except transport.AddressNotAllowed as error:
        return str(error), False
    except (HTTPError, OSError) as error:
        return f"{type(error).__name__}: {error}"[:300], True
    return ("", True) if 200 <= status < 300 else (f"The endpoint answered {status}.", True)


def body_of(event: Event) -> bytes:
    payload = {
        "id": event.pk,
        "type": event.type,
        "timestamp": event.created_at,
        "data": event.data,
    }
    return json.dumps(payload, cls=DjangoJSONEncoder, separators=(",", ":")).encode()


def retry(delivery: WebhookDelivery) -> WebhookDelivery:
    """Gives a delivery a fresh set of attempts, starting now."""
    delivery.status = Status.PENDING
    delivery.attempts = 0
    delivery.next_attempt_at = timezone.now()
    delivery.save(update_fields=["status", "attempts", "next_attempt_at"])
    return delivery
