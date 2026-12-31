import logging

from celery import shared_task

from companies.tenancy import for_all_companies

from . import kafka
from .directory import BATCH, announce_trackers
from .history import history
from .watching import look_for_silence

logger = logging.getLogger(__name__)


@shared_task
def tell_gateways() -> None:
    """Right after a change, and every few seconds in case that didn't work."""
    if not kafka.is_configured():
        return
    with for_all_companies():
        try:
            while announce_trackers() == BATCH:
                pass
        except kafka.NotSent as error:
            logger.warning("Kafka doesn't answer", extra={"error": str(error)})


@shared_task
def find_silent_trackers() -> None:
    if not kafka.is_configured():
        return
    with for_all_companies():
        found = look_for_silence()
    if found:
        logger.info("silent trackers found", extra={"count": found})


@shared_task
def prepare_history() -> None:
    """Every day: makes room for the next days, and forgets what's too old."""
    if kafka.is_configured():
        with for_all_companies():
            history().prepare()
