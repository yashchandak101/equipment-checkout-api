"""Writing in the books, and reading them. See models.py for how they work."""

from collections.abc import Mapping

from django.db import transaction
from django.db.models import Sum

from common import clock

from .models import Account, Entry, Posting


@transaction.atomic
def record(
    company_id: int,
    kind: Entry.Kind,
    source: str,
    postings: Mapping[Account, int],
    *,
    rental_id: int | None = None,
) -> None:
    """More than zero goes into an account, and less than zero comes out of it.

    `source` says what this is about. Recording the same thing twice fails, so a mistake in
    the code around this can't count a payment two times.
    """
    entry = Entry.objects.create(
        company_id=company_id,
        kind=kind,
        source=source,
        rental_id=rental_id,
        created_at=clock.now(),
    )
    Posting.objects.bulk_create(
        Posting(company_id=company_id, entry=entry, account=account, amount=amount)
        for account, amount in postings.items()
        if amount
    )


def balances(company_id: int) -> dict[str, int]:
    """What's in every account. It adds up to zero, always."""
    totals = Posting.objects.filter(company_id=company_id).values_list("account")
    return dict.fromkeys(Account.values, 0) | dict(totals.annotate(Sum("amount")).order_by())
