import logging

from celery import shared_task

from companies.tenancy import for_all_companies

from . import services

logger = logging.getLogger(__name__)


@shared_task
def flag_overdue_checkouts() -> None:
    with for_all_companies():
        flagged = services.flag_overdue()
    logger.info("overdue check-outs flagged", extra={"new_notices": flagged})


@shared_task
def release_uncollected_reservations() -> None:
    with for_all_companies():
        released = services.release_uncollected_reservations()
    logger.info("uncollected reservations released", extra={"released": released})
