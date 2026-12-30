import logging
from typing import TYPE_CHECKING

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


class AnonThrottle(FailOpen, AnonRateThrottle):
    pass


class ScopedThrottle(FailOpen, ScopedRateThrottle):
    pass
