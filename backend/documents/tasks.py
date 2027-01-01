import logging
from datetime import timedelta

from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded
from django.core.cache import cache
from django.utils import timezone

from companies.models import Company
from companies.tenancy import for_all_companies, for_company

from . import meaning, services
from .models import Document

logger = logging.getLogger(__name__)
BUSY = "documents:finding-meanings"


@shared_task
def read_document(document_id: str) -> None:
    with for_all_companies():
        document = Document.objects.filter(pk=document_id, status=Document.Status.WAITING).first()
    if document:
        with for_company(document.company_id):
            try:
                services.read(document)
            except SoftTimeLimitExceeded:
                services.give_up(document)


@shared_task
def look_after_documents() -> None:
    """What was missed while the queue was away, and files that never came."""
    a_minute_ago = timezone.now() - timedelta(minutes=1)
    with for_all_companies():
        waiting = Document.objects.filter(
            status=Document.Status.WAITING, created_at__lt=a_minute_ago
        )
        for document_id in waiting.values_list("pk", flat=True)[:100]:
            read_document.delay(str(document_id))
        services.forget_never_sent()
    if meaning.is_configured():
        find_meanings.delay()


@shared_task(soft_time_limit=300, time_limit=330)
def find_meanings() -> None:
    if not meaning.is_configured() or meaning.breaker.is_paused:
        return
    # The next one starts every minute, and this can take longer.
    if not cache.add(BUSY, 1, timeout=330):
        return
    done = 0
    try:
        with for_all_companies():
            done = services.find_meanings()
    except meaning.NoMeaning as error:
        meaning.breaker.failed()
        logger.warning("no embeddings for now", extra={"error": str(error)})
    finally:
        cache.delete(BUSY)
    if done == services.MEANINGS_AT_ONCE:
        find_meanings.delay()  # There may be more.


@shared_task
def write_examples(company_id: str) -> None:
    if Company.objects.filter(pk=company_id).exists():
        with for_company(int(company_id)):
            services.write_examples(int(company_id))
