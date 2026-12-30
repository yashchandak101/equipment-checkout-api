"""Tells open screens that something changed, right after it's saved.

It goes over Redis pub/sub, which forgets a message once it's sent. That's fine here: a
message only says "this changed", and a screen that missed one gets the truth from the
API the next time it loads.
"""

import json
import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING

import redis
from django.conf import settings
from redis.exceptions import RedisError

from common.breaker import redis_breaker

if TYPE_CHECKING:
    from events.models import Event

logger = logging.getLogger(__name__)

CHANNEL = "live:"
client = redis.Redis.from_url(
    f"{settings.REDIS_URL}/0", socket_connect_timeout=0.5, socket_timeout=0.5
)


def announce(events: Sequence[Event]) -> None:
    if redis_breaker.is_paused:
        return
    try:
        with client.pipeline(transaction=False) as pipe:
            for event in events:
                pipe.publish(f"{CHANNEL}{event.company_id}", json.dumps(summary_of(event)))
            pipe.execute()
    except RedisError:
        redis_breaker.failed()
        logger.warning("Redis is unavailable, so open screens won't update by themselves")


def summary_of(event: Event) -> dict[str, object]:
    """Everyone in the company gets this, so it doesn't say who did what."""
    return {
        "type": event.type,
        "asset_id": event.asset_id,
        "asset_tag": event.data.get("asset_tag"),
        "asset_status": event.data.get("asset_status"),
    }
