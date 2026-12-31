"""Who will probably be late, and why.

It's about people, so three things hold: a company has to switch it on, only managers see it, and
nothing is ever refused because of it. It only says whom to talk to before it's too late.
"""

from datetime import timedelta
from typing import Any

import pandas as pd
from django.utils import timezone

from common.remember import remembered
from companies.models import Company
from core.models import CheckOut, Reservation

from .chances import chances_of, reasons_for, while_still_out
from .clues import COLUMNS, clues_for, length_of, outcomes_of
from .exceptions import PredictionsAreOff
from .learning import WARN_FROM, learn
from .models import LateModel

# Older ones say little about today.
MOST = 100_000
MODELS_TO_KEEP = 30
MOST_WARNINGS = 20
# From here on, the time that has passed is a reason of its own.
MUCH_LIKELIER = 0.1
# Nobody can do anything yet about what's due in three weeks.
DUE_WITHIN = timedelta(days=7)
# If the next person wants it so soon after it's due, being late would hurt someone.
NEXT_WITHIN = timedelta(days=2)


def history_of(company: Company) -> pd.DataFrame:
    fields = {
        "id": "id",
        "employee_id": "employee_id",
        "rental__customer_id": "customer_id",
        "asset__category_id": "category_id",
        "asset_id": "asset_id",
        "checked_out_at": "checked_out_at",
        "due_at": "due_at",
        "returned_at": "returned_at",
    }
    newest = CheckOut.objects.filter(company=company).order_by("-checked_out_at", "-id")
    rows = list(newest.values_list(*fields)[:MOST])
    table = pd.DataFrame.from_records(rows, columns=list(fields.values()))
    table["is_customer"] = table["employee_id"].isna()
    # An employee and a customer can have the same number.
    table["holder"] = [
        f"e{employee:.0f}" if customer is None or pd.isna(customer) else f"c{customer:.0f}"
        for employee, customer in zip(table["employee_id"], table["customer_id"], strict=True)
    ]
    for moment in ("checked_out_at", "due_at", "returned_at"):
        table[moment] = pd.to_datetime(table[moment], utc=True).astype("datetime64[us, UTC]")
    return table[COLUMNS].iloc[::-1].reset_index(drop=True)


def learn_from(company: Company) -> LateModel | None:
    """None if there's too little to learn from. Then the simple rule stays."""
    lesson = learn(history_of(company), timezone.now(), company.timezone)
    if lesson is None:
        return None
    model = LateModel.objects.create(
        company=company,
        weights=lesson.weights,
        still_out=lesson.still_out,
        report=lesson.report,
    )
    old = LateModel.objects.filter(company=company).values_list("pk")[MODELS_TO_KEEP:]
    LateModel.objects.filter(pk__in=list(old.values_list("pk", flat=True))).delete()
    return model


def late_warnings(company: Company) -> dict[str, Any]:
    if not company.predicts_late:
        raise PredictionsAreOff()
    model = LateModel.objects.filter(company=company).first()
    # With a new model, the old answer is worth nothing.
    key = f"late-warnings:{company.pk}:{model.pk if model else 0}"
    answer = remembered(key, lambda: count_warnings(company, model))
    # Some of these may have come back in the last ten minutes.
    ids = [warning["id"] for warning in answer["checkouts"]]
    still_out = set(
        CheckOut.objects.filter(pk__in=ids, returned_at=None).values_list("pk", flat=True)
    )
    return answer | {"checkouts": [w for w in answer["checkouts"] if w["id"] in still_out]}


def count_warnings(company: Company, model: LateModel | None) -> dict[str, Any]:
    now = timezone.now()
    table = history_of(company)
    answer: dict[str, Any] = {
        "counted_at": now,
        "usual": None,
        "test": model.report if model else None,
        "checkouts": [],
    }
    if table.empty:
        return answer
    outcomes = outcomes_of(table, now)
    is_over = outcomes["due_at"] <= pd.Timestamp(now)
    if is_over.any():
        answer["usual"] = round(float(outcomes["is_late"][is_over].mean()), 3)
    clues = clues_for(table, now, company.timezone)
    is_asked = table["returned_at"].isna() & table["due_at"].between(
        pd.Timestamp(now), pd.Timestamp(now + DUE_WITHIN), inclusive="right"
    )
    table, clues = table[is_asked], clues[is_asked]
    weights = model.weights if model else None
    chance = at_first = chances_of(clues, weights)
    if model:
        passed = (pd.Timestamp(now) - table["checked_out_at"]) / length_of(table)
        chance = while_still_out(at_first, passed, model.still_out)
    is_running_out = chance - at_first > MUCH_LIKELIER
    risky = chance[chance >= WARN_FROM].nlargest(MOST_WARNINGS)
    ids = [int(table["id"][row]) for row in risky.index]
    checkouts = CheckOut.objects.select_related("asset", "employee", "rental__customer").in_bulk(
        ids
    )
    next_ones = next_bookings(list(checkouts.values()))
    answer["checkouts"] = [
        about(checkouts[number])
        | {
            "chance": round(float(risky[row]), 3),
            "reasons": reasons_for(clues.loc[row], weights)
            + ([{"clue": "still_out"}] if is_running_out[row] else []),
            "next_booking": next_ones.get(number),
        }
        for row, number in zip(risky.index, ids, strict=True)
    ]
    return answer


def about(checkout: CheckOut) -> dict[str, Any]:
    customer = checkout.rental.customer if checkout.rental else None
    person = checkout.employee or customer
    return {
        "id": checkout.pk,
        "asset_id": checkout.asset_id,
        "asset_tag": checkout.asset.asset_tag,
        "asset_name": checkout.asset.name,
        "holder": checkout.holder_name,
        "email": person.email if person else "",
        "is_customer": customer is not None,
        "due_at": checkout.due_at,
    }


def next_bookings(checkouts: list[CheckOut]) -> dict[int, dict[str, Any]]:
    """Who has to wait if something comes back late. By the number of the check-out."""
    bookings = (
        Reservation.objects.active()
        .filter(asset_id__in=[checkout.asset_id for checkout in checkouts])
        .select_related("employee", "rental__customer")
        .order_by("starts_at")
    )
    found: dict[int, dict[str, Any]] = {}
    for checkout in checkouts:
        for booking in bookings:
            soon = checkout.due_at <= booking.starts_at <= checkout.due_at + NEXT_WITHIN
            if booking.asset_id == checkout.asset_id and soon:
                found[checkout.pk] = {
                    "starts_at": booking.starts_at,
                    "holder": holder_of(booking),
                    "is_customer": booking.rental_id is not None,
                }
                break
    return found


def holder_of(booking: Reservation) -> str:
    if booking.employee:
        return booking.employee.full_name
    return booking.rental.customer.full_name if booking.rental else ""
