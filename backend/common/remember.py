import logging
from collections.abc import Callable
from typing import Any

from django.core.cache import cache
from redis.exceptions import RedisError

from .breaker import redis_breaker

logger = logging.getLogger(__name__)

TEN_MINUTES = 10 * 60


def remembered(key: str, work: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """The answer from at most ten minutes ago. For what takes long, and may be a bit old.

    Without Redis, everyone gets a new one.
    """
    if redis_breaker.is_paused:
        return work()
    try:
        return cache.get_or_set(key, work, TEN_MINUTES) or work()
    except RedisError:
        redis_breaker.failed()
        logger.warning("Redis is unavailable, so nothing is remembered")
        return work()
