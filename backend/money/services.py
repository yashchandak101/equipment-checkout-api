"""Payments and refunds.

This knows how to move money, and nothing about why. The rules about rentals are in
rentals/paying.py, which calls this.
"""

import logging
from datetime import timedelta
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import F

from common import clock
from common.queue import wake
from companies.models import Company
from core.models import Employee

from . import books, exceptions, providers
from .models import Account, Entry, Payment, Provider, Refund, arrives_in

logger = logging.getLogger(__name__)

CLAIM_FOR = timedelta(minutes=2)
RETRY_AFTER = [timedelta(minutes=minutes) for minutes in (1, 5, 30, 120, 360, 720)]


def provider_for(company: Company) -> Provider | None:
    """How customers of this company pay online. None if they can't."""
    return providers.name_of(company)


def start_payment(
    company: Company, rental_id: int, amount: int, purpose: Payment.Purpose
) -> Payment:
    """Announces a payment to the provider. This takes a moment, so never call it while
    holding a lock."""
    provider = provider_for(company)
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
        created_at=clock.now(),
    )


def take_by_hand(
    company_id: int,
    rental_id: int,
    amount: int,
    purpose: Payment.Purpose,
    *,
    provider: Provider,
    note: str,
    taken_by: Employee,
) -> Payment:
    """Someone at the counter has the money already, so there's nothing to wait for."""
    return Payment.objects.create(
        company_id=company_id,
        rental_id=rental_id,
        purpose=purpose,
        provider=provider,
        order_number=f"hand-{clock.new_id().hex}",
        amount=amount,
        status=Payment.Status.PAID,
        paid_at=clock.now(),
        created_at=clock.now(),
        taken_by=taken_by,
        note=note,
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
        status=Payment.Status.PAID, payment_number=payment_number, paid_at=clock.now()
    )
    payment.refresh_from_db()
    return bool(changed)


def refund(
    payment: Payment, amount: int, reason: Refund.Reason, *, by_hand: bool = False
) -> Refund:
    """Promises to pay back. A worker does it, and tries again until the provider agrees. What was
    taken by hand waits for a person, see `paid_back_by_hand`.

    Our books already count it as owed. PostgreSQL refuses to refund more than was paid.
    """
    Payment.objects.filter(pk=payment.pk).update(refunded=F("refunded") + amount)
    payment.refresh_from_db(fields=["refunded"])
    by_hand = by_hand or payment.is_by_hand
    promised = Refund.objects.create(
        company_id=payment.company_id,
        payment=payment,
        amount=amount,
        reason=reason,
        status=Refund.Status.BY_HAND if by_hand else Refund.Status.PENDING,
        created_at=clock.now(),
        next_attempt_at=clock.now(),
    )
    if not by_hand:
        transaction.on_commit(lambda: wake("money.tasks.send_refund", str(promised.pk)))
    return promised


def paid_back_by_hand(refund: Refund, provider: Provider, paid_by: Employee) -> bool:
    """Someone gave the money back at the counter. True if nobody had done that before.

    It also works for a refund that the payment provider couldn't send.
    """
    done = Refund.objects.filter(
        pk=refund.pk, status__in=[Refund.Status.BY_HAND, Refund.Status.FAILED]
    ).update(status=Refund.Status.DONE, provider=provider, paid_by=paid_by, last_error="")
    if done:
        books.record(
            refund.company_id,
            Entry.Kind.REFUNDED,
            f"refunded:{refund.pk}",
            {Account.REFUNDS: refund.amount, arrives_in(provider): -refund.amount},
            rental_id=refund.payment.rental_id,
        )
    return bool(done)


def claim(refund_id: UUID) -> Refund | None:
    """Takes a refund for a few minutes. If this worker dies, another one gets it."""
    now = clock.now()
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
        refund.next_attempt_at = clock.now() + waits[0]
    else:
        refund.status = Refund.Status.FAILED
        logger.error("a refund needs someone to look at it", extra={"refund_id": str(refund.pk)})
    refund.last_error = str(error)[:300]
    refund.save(update_fields=["status", "next_attempt_at", "last_error"])
