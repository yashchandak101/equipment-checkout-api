import time


class CircuitBreaker:
    """Stops calling a service for a while after it fails.

    When Redis hangs, every call to it costs a full timeout. With this, one
    request per process finds out and the others carry on without Redis.
    """

    def __init__(self, pause_seconds: float) -> None:
        self.pause_seconds = pause_seconds
        self.paused_until = 0.0

    @property
    def is_paused(self) -> bool:
        return time.monotonic() < self.paused_until

    def failed(self) -> None:
        self.paused_until = time.monotonic() + self.pause_seconds


# Nothing in a request may depend on Redis: see its two uses, rate limits and webhooks.
redis_breaker = CircuitBreaker(pause_seconds=10)
