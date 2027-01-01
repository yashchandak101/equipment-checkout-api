import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from companies.tenancy import for_all_companies, for_company

from . import answering, services
from .models import Turn

logger = logging.getLogger(__name__)


@shared_task(
    soft_time_limit=settings.ASSISTANT_SECONDS + 30, time_limit=settings.ASSISTANT_SECONDS + 60
)
def answer_turn(turn_id: str) -> None:
    with for_all_companies():
        turn = answering.claim(turn_id)
    if turn:
        with for_company(turn.company_id):
            answering.answer(turn)


@shared_task
def look_after_turns() -> None:
    """Questions that were asked while the queue was away, and those whose worker has died."""
    now = timezone.now()
    with for_all_companies():
        services.give_up_on_old()
        missed = Turn.objects.filter(
            Q(status=Turn.Status.WAITING, created_at__lt=now - timedelta(seconds=30))
            | Q(status=Turn.Status.WORKING, started_at__lt=now - answering.STUCK_AFTER)
        )
        for turn_id in missed.values_list("pk", flat=True)[:100]:
            answer_turn.delay(str(turn_id))


@shared_task
def forget_old_conversations() -> None:
    with for_all_companies():
        forgotten = services.forget_old()
    logger.info("old conversations forgotten", extra={"forgotten": forgotten})
    if forgotten == 500:
        forget_old_conversations.delay()
