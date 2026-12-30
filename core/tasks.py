import logging

from celery import shared_task

from . import services

logger = logging.getLogger(__name__)


@shared_task
def flag_overdue_checkouts() -> None:
    logger.info("overdue check-outs flagged", extra={"new_notices": services.flag_overdue()})


@shared_task
def release_uncollected_reservations() -> None:
    released = services.release_uncollected_reservations()
    logger.info("uncollected reservations released", extra={"released": released})
