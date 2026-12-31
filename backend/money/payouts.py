"""Does the provider's report agree with our books?

A webhook can get lost, a refund can be made by hand in the provider's own dashboard, and code
has bugs. Comparing both sides every night finds all of that, whatever the reason was.
"""

import logging
from collections.abc import Iterable
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from . import books
from .models import Account, Entry, Mismatch, Payment, Payout, Refund
from .providers import ProviderError, provider_of
from .providers.base import ReportedPayout, ReportLine

logger = logging.getLogger(__name__)

# Reports can come late, so the last few days are checked again every night.
LOOK_BACK_DAYS = 3
# Money that isn't in any payout after this long is worth a question.
EXPECTED_WITHIN = timedelta(days=7)

Kind = Mismatch.Kind


def check(company_id: int, provider: str, today: date) -> None:
    try:
        reported = [
            payout
            for days_ago in range(LOOK_BACK_DAYS, -1, -1)
            for payout in provider_of(company_id, provider).payouts_on(
                today - timedelta(days=days_ago)
            )
        ]
    except ProviderError as error:
        logger.warning("no payout report", extra={"company_id": company_id, "error": str(error)})
        return
    for payout in reported:
        accept(company_id, provider, payout)
    look_for_missing(company_id, provider)


@transaction.atomic
def accept(company_id: int, provider: str, reported: ReportedPayout) -> None:
    """Books a payout, once, and notes everything in it that we see differently."""
    payout, is_new = Payout.objects.get_or_create(
        company_id=company_id,
        provider=provider,
        payout_number=reported.number,
        defaults={
            "amount": reported.amount,
            "charges": reported.charges,
            "paid_on": reported.paid_on,
        },
    )
    if not is_new:
        return
    books.record(
        company_id,
        Entry.Kind.PAYOUT,
        f"payout:{payout.pk}",
        {
            Account.BANK: reported.amount,
            Account.PROVIDER_COST: reported.charges,
            Account.PROVIDER: -(reported.amount + reported.charges),
        },
    )
    payments = [line for line in reported.lines if not line.is_refund]
    refunds = [line for line in reported.lines if line.is_refund]
    ours = Payment.objects.filter(
        company_id=company_id, payment_number__in=[line.number for line in payments]
    )
    ours.update(payout=payout)
    compare(company_id, payments, dict(ours.values_list("payment_number", "amount")))
    paid_back = Refund.objects.filter(
        company_id=company_id, refund_number__in=[line.number for line in refunds]
    )
    compare(company_id, refunds, dict(paid_back.values_list("refund_number", "amount")))


def compare(company_id: int, lines: Iterable[ReportLine], ours: dict[str, int]) -> None:
    for line in lines:
        mine = ours.get(line.number)
        if mine is None:
            note(company_id, Kind.UNKNOWN_HERE, line.number, None, line.amount)
        elif mine != line.amount:
            note(company_id, Kind.OTHER_AMOUNT, line.number, mine, line.amount)


def look_for_missing(company_id: int, provider: str) -> None:
    waiting = Payment.objects.filter(
        company_id=company_id,
        provider=provider,
        status=Payment.Status.PAID,
        payout=None,
        paid_at__lt=timezone.now() - EXPECTED_WITHIN,
    )
    for number, amount in waiting.values_list("payment_number", "amount")[:500]:
        note(company_id, Kind.UNKNOWN_THERE, number, amount, None)


def note(company_id: int, kind: Kind, number: str, ours: int | None, theirs: int | None) -> None:
    _, is_new = Mismatch.objects.get_or_create(
        company_id=company_id, kind=kind, number=number, defaults={"ours": ours, "theirs": theirs}
    )
    if is_new:
        logger.error(
            "the books don't agree with the provider",
            extra={"company_id": company_id, "kind": kind, "number": number},
        )
