import logging

from celery import shared_task
from django.utils import timezone

from . import accounts
from .erase import erase_company
from .models import Company

logger = logging.getLogger(__name__)


@shared_task
def send_reset_link(email: str) -> None:
    accounts.send_reset_link(email)


@shared_task
def erase_old_demos() -> None:
    old = list(
        Company.objects.filter(erase_after__lt=timezone.now()).values_list("pk", flat=True)[:200]
    )
    for company_id in old:
        erase_company(company_id)
    logger.info("old demo companies erased", extra={"erased": len(old)})
