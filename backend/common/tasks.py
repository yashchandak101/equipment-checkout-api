import logging
from datetime import timedelta

from celery import shared_task
from django.core.management import call_command
from django.utils import timezone

from companies.tenancy import for_all_companies

from .models import IdempotencyRecord

logger = logging.getLogger(__name__)

# Longer than a phone can be offline. Otherwise a phone whose first answer got lost would send
# its check-out again days later, and hear that the item is taken: by the same person.
KEEP_ANSWERS_FOR = timedelta(days=4)


@shared_task
def clean_up() -> None:
    """Deletes stored answers after a few days, and sign-in tokens that have expired."""
    with for_all_companies():
        old = IdempotencyRecord.objects.filter(created_at__lt=timezone.now() - KEEP_ANSWERS_FOR)
        deleted, _ = old.delete()
    call_command("flushexpiredtokens")
    logger.info("old records deleted", extra={"idempotency_records": deleted})
