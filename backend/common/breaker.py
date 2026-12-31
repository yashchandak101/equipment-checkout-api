import time

from .metrics import OUTAGES


class CircuitBreaker:
    """Stops calling a service for a while after it fails.

    When Redis hangs, every call to it costs a full timeout. With this, one
    request per process finds out and the others carry on without Redis.
    """

    def __init__(self, name: str, pause_seconds: float) -> None:
        self.pause_seconds = pause_seconds
        # It starts at zero. Prometheus can't see the first step of something that just appeared.
        self.outages = OUTAGES.labels(name)
        self.paused_until = 0.0

    @property
    def is_paused(self) -> bool:
        return time.monotonic() < self.paused_until

    def failed(self) -> None:
        self.paused_until = time.monotonic() + self.pause_seconds
        self.outages.inc()


# Nothing in a request may depend on Redis: see its uses, rate limits and live screens.
redis_breaker = CircuitBreaker("redis", pause_seconds=10)
