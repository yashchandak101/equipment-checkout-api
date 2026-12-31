"""Payments and refunds.

This knows how to move money, and nothing about why. The rules about rentals are in
rentals/services.py, which calls this.
"""

import logging
from datetime import timedelta
from typing import Any
from uuid import UUID

from celery import current_app
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from kombu.exceptions import OperationalError

from common.breaker import redis_breaker
from companies.models import Company

from . import books, exceptions, providers
from .models import Account, Entry, Payment, Refund

logger = logging.getLogger(__name__)

CLAIM_FOR = timedelta(minutes=2)
RETRY_AFTER = [timedelta(minutes=minutes) for minutes in (1, 5, 30, 120, 360, 720)]


def start_payment(
    company: Company, rental_id: int, amount: int, purpose: Payment.Purpose
) -> Payment:
    """Announces a payment to the provider. This takes a moment, so never call it while
    holding a lock."""
    provider = providers.name_of(company)
    if provider is None:
        raise exceptions.CannotBePaidYet()
    try:
        number = providers.provider_of(company.pk, provider).open_order(str(rental_id), amount)
    except providers.ProviderError as error:
        logger.warning("a payment couldn't be started", extra={"error": str(error)})
        raise exceptions.ProviderUnavailable() from error
    return Payment.objects.create(
        company=company,
        rental_id=rental_id,
        purpose=purpose,
        provider=provider,
        order_number=number,
        amount=amount,
    )


def checkout_details(payment: Payment) -> dict[str, Any]:
    """What the customer's browser needs to pay."""
    try:
        provider = providers.provider_of(payment.company_id, payment.provider)
    except providers.ProviderError as error:
        raise exceptions.ProviderUnavailable() from error
    return provider.checkout_details(payment)


def mark_paid(payment: Payment, payment_number: str) -> bool:
    """True the first time. The browser and the provider both tell us, in any order.

    Runs in the caller's transaction, which has locked the rental already.
    """
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("A payment and what it pays for change together.")
    waiting = Payment.objects.filter(pk=payment.pk).exclude(status=Payment.Status.PAID)
    changed = waiting.update(
        status=Payment.Status.PAID, payment_number=payment_number, paid_at=timezone.now()
    )
    payment.refresh_from_db()
    return bool(changed)


def refund(payment: Payment, amount: int, reason: Refund.Reason) -> Refund:
    """Promises to pay back. A worker does it, and tries again until the provider agrees.

    Our books already count it as owed. PostgreSQL refuses to refund more than was paid.
    """
    Payment.objects.filter(pk=payment.pk).update(refunded=F("refunded") + amount)
    promised = Refund.objects.create(
        company_id=payment.company_id, payment=payment, amount=amount, reason=reason
    )
    transaction.on_commit(lambda: wake_worker(promised.pk))
    return promised


def wake_worker(refund_id: UUID) -> None:
    """Only a shortcut, like for webhooks. Without Redis, refunds wait for the schedule."""
    if redis_breaker.is_paused:
        return
    try:
        current_app.send_task("money.tasks.send_refund", [str(refund_id)], retry=False)
    except OperationalError:
        redis_breaker.failed()
        logger.warning("Redis is unavailable, so refunds wait for the schedule")


def claim(refund_id: UUID) -> Refund | None:
    """Takes a refund for a few minutes. If this worker dies, another one gets it."""
    now = timezone.now()
    mine = Refund.objects.filter(
        pk=refund_id, status=Refund.Status.PENDING, next_attempt_at__lte=now
    ).update(next_attempt_at=now + CLAIM_FOR, attempts=F("attempts") + 1)
    return Refund.objects.select_related("payment").get(pk=refund_id) if mine else None


def send_refund(refund_id: UUID) -> None:
    refund = claim(refund_id)
    if refund is None:
        return
    try:
        provider = providers.provider_of(refund.company_id, refund.payment.provider)
        number = provider.refund(refund)
    except providers.ProviderError as error:
        postpone(refund, error)
        return
    with transaction.atomic():
        # Another worker may have been faster. The provider gave us both the same refund.
        done = Refund.objects.filter(pk=refund.pk, status=Refund.Status.PENDING).update(
            status=Refund.Status.DONE, refund_number=number, last_error=""
        )
        if done:
            books.record(
                refund.company_id,
                Entry.Kind.REFUNDED,
                f"refunded:{refund.pk}",
                {Account.REFUNDS: refund.amount, Account.PROVIDER: -refund.amount},
                rental_id=refund.payment.rental_id,
            )


def postpone(refund: Refund, error: providers.ProviderError) -> None:
    waits = RETRY_AFTER[refund.attempts - 1 : refund.attempts]
    if error.can_retry and waits:
        refund.next_attempt_at = timezone.now() + waits[0]
    else:
        refund.status = Refund.Status.FAILED
        logger.error("a refund needs someone to look at it", extra={"refund_id": str(refund.pk)})
    refund.last_error = str(error)[:300]
    refund.save(update_fields=["status", "next_attempt_at", "last_error"])
