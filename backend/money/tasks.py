import logging
from datetime import timedelta
from uuid import UUID

from celery import shared_task
from django.utils import timezone

from companies.tenancy import for_all_companies

from . import payouts, services
from .models import BY_HAND, Payment, Refund

logger = logging.getLogger(__name__)


@shared_task
def send_refund(refund_id: str) -> None:
    with for_all_companies():
        services.send_refund(UUID(refund_id))


@shared_task
def send_due_refunds() -> None:
    """Refunds whose turn was missed, or that have to be tried again."""
    with for_all_companies():
        due = Refund.objects.filter(
            status=Refund.Status.PENDING, next_attempt_at__lte=timezone.now()
        )
        for refund_id in due.order_by("next_attempt_at").values_list("pk", flat=True)[:200]:
            services.send_refund(refund_id)


@shared_task
def check_payouts() -> None:
    """Every night, compares what the provider sent to the bank with our own books."""
    today = timezone.now().date()
    with for_all_companies():
        paid = Payment.objects.filter(
            status=Payment.Status.PAID, paid_at__gte=timezone.now() - timedelta(days=60)
        ).exclude(provider__in=BY_HAND)
        for company_id, provider in paid.values_list("company", "provider").distinct():
            payouts.check(company_id, provider, today)
