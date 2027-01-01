"""The cash box.

The books know what should be in it. At the end of the day, someone counts what really is. The
difference gets an entry of its own, so the next day starts with what's there.
"""

from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Case, Count, F, QuerySet, Sum, When

from common import clock
from companies.models import Company
from core.models import Employee
from events.models import Event
from events.services import new_event, record

from . import books, exceptions
from .models import (
    Account,
    CashChange,
    Entry,
    Payment,
    Posting,
    Provider,
    Refund,
)

Kind = CashChange.Kind
# Where it goes when it leaves the box, and where it comes from.
OTHER_SIDE = {
    Kind.BANK: Account.BANK,
    Kind.OWNER: Account.OWNER,
    Kind.SPENT: Account.EXPENSES,
}


def in_the_box(company_id: int) -> int:
    """What should be in there."""
    postings = Posting.objects.filter(company_id=company_id, account=Account.CASH)
    return postings.aggregate(total=Sum("amount", default=0))["total"]


def one_at_a_time(company_id: int) -> None:
    """Two people who count at the same time would both correct the same difference."""
    Company.objects.select_for_update(no_key=True).get(pk=company_id)


@transaction.atomic
def count(company_id: int, counted: int, *, expected: int, note: str, by: Employee) -> CashChange:
    """`expected` is what the person saw on the page while they counted."""
    one_at_a_time(company_id)
    should_be = in_the_box(company_id)
    if expected != should_be:
        raise exceptions.CashChanged()
    # The first time, nothing is missing: that's the change that the shop starts with.
    is_first = not CashChange.objects.filter(company_id=company_id, kind=Kind.COUNTED).exists()
    other = Account.OWNER if is_first else Account.CASH_DIFFERENCE
    return write_down(
        company_id, Kind.COUNTED, counted - should_be, left=counted, other=other, note=note, by=by
    )


@transaction.atomic
def move(company_id: int, kind: Kind, amount: int, *, note: str, by: Employee) -> CashChange:
    """Less than zero leaves the box, and more goes into it."""
    one_at_a_time(company_id)
    should_be = in_the_box(company_id)
    if should_be + amount < 0:
        raise exceptions.NotEnoughCash("There isn't that much in the box.")
    return write_down(
        company_id,
        kind,
        amount,
        left=should_be + amount,
        other=OTHER_SIDE[kind],
        note=note,
        by=by,
    )


def write_down(
    company_id: int,
    kind: Kind,
    amount: int,
    *,
    left: int,
    other: Account,
    note: str,
    by: Employee,
) -> CashChange:
    change = CashChange.objects.create(
        company_id=company_id,
        kind=kind,
        amount=amount,
        left=left,
        note=note,
        by=by,
        at=clock.now(),
    )
    is_count = kind == Kind.COUNTED
    if amount:
        books.record(
            company_id,
            Entry.Kind.CASH_COUNTED if is_count else Entry.Kind.CASH_MOVED,
            source_of(change),
            {Account.CASH: amount, other: -amount},
        )
    event_type = Event.Type.CASH_COUNTED if is_count else Event.Type.CASH_MOVED
    data = {"kind": kind, "amount": amount, "left": left, "note": note}
    record([new_event(event_type, company_id, data, by)])
    return change


def source_of(change: CashChange) -> str:
    return f"cash:{change.pk}"


# --- What the page shows --------------------------------------------------------------------


def overview(company: Company) -> dict[str, Any]:
    counts = CashChange.objects.filter(company=company, kind=Kind.COUNTED).select_related("by")
    last = counts.first()
    return {
        "expected": in_the_box(company.pk),
        "last_count": last,
        "since_then": since(company.pk, last),
        "today": taken_on(company, clock.now()),
    }


def since(company_id: int, last: CashChange | None) -> dict[str, int]:
    """Why there should be so much in it. All of these add up to the difference since then."""
    postings = Posting.objects.filter(company_id=company_id, account=Account.CASH)
    if last:
        later = postings.filter(entry__created_at__gt=last.at)
        postings = later.exclude(entry__source=source_of(last))
    kinds = Entry.Kind
    return postings.aggregate(
        from_customers=sum_of(entry__kind=kinds.PAID),
        back_to_customers=sum_of(entry__kind=kinds.REFUNDED),
        taken_or_put_in=sum_of(entry__kind__in=[kinds.CASH_MOVED, kinds.CASH_COUNTED]),
    )


def sum_of(**which: Any) -> Sum:
    return Sum(Case(When(**which, then=F("amount")), default=0), default=0)


def taken_on(company: Company, moment: datetime) -> list[dict[str, Any]]:
    """What came in on that day, for each way to pay. So people can compare it with their UPI app
    and with the card machine. What someone wrote down by mistake never came."""
    zone = ZoneInfo(company.timezone)
    midnight = datetime.combine(moment.astimezone(zone).date(), time.min, zone)
    payments = Payment.objects.filter(
        company=company, status=Payment.Status.PAID, paid_at__gte=midnight
    )
    mistakes = Refund.objects.filter(payment__in=payments, reason=Refund.Reason.MISTAKE)
    came, never_came = summed(payments, "provider"), summed(mistakes, "payment__provider")
    found = []
    for way in Provider.values:
        count, amount = came.get(way, (0, 0))
        less_count, less = never_came.get(way, (0, 0))
        if count > less_count:
            found.append({"provider": way, "count": count - less_count, "amount": amount - less})
    return found


def summed(rows: QuerySet[Any], way: str) -> dict[str, tuple[int, int]]:
    """How many there are for each way to pay, and how much that is."""
    sums = rows.order_by().values_list(way).annotate(Count("pk"), Sum("amount"))
    return {way: (count, amount) for way, count, amount in sums}
