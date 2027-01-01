import logging
import time
from typing import TYPE_CHECKING

from django.core.cache import cache
from redis.exceptions import RedisError
from rest_framework.request import Request
from rest_framework.throttling import (
    AnonRateThrottle,
    ScopedRateThrottle,
    SimpleRateThrottle,
    UserRateThrottle,
)

from .breaker import redis_breaker

if TYPE_CHECKING:
    # REST framework loads this module while it's still loading its own views.
    from rest_framework.views import APIView

logger = logging.getLogger(__name__)


class FailOpen(SimpleRateThrottle):
    """Lets requests through when Redis is down.

    Rate limits protect against abuse. Losing them for a few minutes is better
    than refusing every check-out until Redis comes back.
    """

    def allow_request(self, request: Request, view: APIView) -> bool:
        if redis_breaker.is_paused:
            return True
        try:
            return super().allow_request(request, view)
        except RedisError:
            redis_breaker.failed()
            logger.warning("Redis is unavailable, so rate limits are off for now")
            return True


class UserThrottle(FailOpen, UserRateThrottle):
    pass


class CompanyThrottle(FailOpen):
    """One limit for a whole company, so a busy one can't slow the others down."""

    scope = "company"

    def get_cache_key(self, request: Request, view: APIView) -> str | None:
        company_id = getattr(request.auth, "company_id", None)
        if company_id is None:
            return None
        return self.cache_format % {"scope": self.scope, "ident": company_id}


class AnonThrottle(FailOpen, AnonRateThrottle):
    pass


class ScopedThrottle(FailOpen, ScopedRateThrottle):
    pass


def is_within(name: str, most_per_minute: int) -> bool:
    """A limit for what doesn't come in as a normal request. It counts whole minutes."""
    if redis_breaker.is_paused:
        return True
    key = f"limit:{name}:{int(time.time() // 60)}"
    try:
        cache.add(key, 0, timeout=120)
        return cache.incr(key) <= most_per_minute
    except ValueError:  # It has just run out.
        return True
    except RedisError:
        redis_breaker.failed()
        return True
