"""Asking workers to do something."""

import logging

from celery import current_app
from kombu.exceptions import OperationalError

from .breaker import CircuitBreaker

logger = logging.getLogger(__name__)

queue_breaker = CircuitBreaker("queue", pause_seconds=10)


def wake(task: str, *arguments: str) -> None:
    """Starts a task right away, instead of waiting for its schedule.

    It's only a shortcut. What has to be done is always saved in PostgreSQL first, and every one
    of these tasks also runs on a schedule. So when the queue is down, things take longer, but
    nothing gets lost, and the request that got us here still succeeds.
    """
    if not ask_worker(task, *arguments):
        logger.warning("the queue is unavailable, so work waits for the schedule")


def ask_worker(task: str, *arguments: str) -> bool:
    """For something that isn't on any schedule. False if nobody can take it now, and then it's up
    to you."""
    if queue_breaker.is_paused:
        return False
    try:
        current_app.send_task(task, arguments, retry=False)
    except OperationalError:
        queue_breaker.failed()
        return False
    return True
