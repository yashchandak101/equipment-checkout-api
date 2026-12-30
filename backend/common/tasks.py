import logging
from datetime import timedelta

from celery import shared_task
from django.core.management import call_command
from django.utils import timezone

from companies.tenancy import for_all_companies

from .models import IdempotencyRecord

logger = logging.getLogger(__name__)

KEEP_ANSWERS_FOR = timedelta(hours=24)


@shared_task
def clean_up() -> None:
    """Deletes stored answers after 24 hours, and sign-in tokens that have expired."""
    with for_all_companies():
        old = IdempotencyRecord.objects.filter(created_at__lt=timezone.now() - KEEP_ANSWERS_FOR)
        deleted, _ = old.delete()
    call_command("flushexpiredtokens")
    logger.info("old records deleted", extra={"idempotency_records": deleted})
