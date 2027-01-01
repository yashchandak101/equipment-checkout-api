"""Answers for the page, and Excel files to keep.

Adding up a year of a big company takes half a second, and everyone who opens the page wants the
same numbers. So they're remembered for ten minutes.
"""

import logging
from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
from django.db import transaction
from django.utils import timezone

from common import storage
from common.queue import wake
from common.remember import remembered
from companies.access import Access
from companies.models import Company
from companies.roles import ROLE_CAN, Can
from core.models import Employee
from money.models import Invoice
from rentals.models import shop_of

from . import gst, mail, numbers
from .models import Workbook
from .workbook import write_workbook

logger = logging.getLogger(__name__)

EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MOST_IN_A_LIST = 10
KEEP_FOR = timedelta(days=7)
KEEP_MONTHS_FOR = timedelta(days=400)
# On the first of the month, before people start to work.
SEND_AT = 7


def month_report(company: Company) -> dict[str, Any]:
    def work() -> dict[str, Any]:
        table = numbers.months(company)
        table["month"] = table["month"].dt.date
        return {"counted_at": timezone.now(), "months": table.to_dict("records")}

    return remembered(f"report:months:{company.pk}", work)


def use_report(company: Company, days: int) -> dict[str, Any]:
    def work() -> dict[str, Any]:
        period = numbers.last_days(company, days)
        items = numbers.use_of_items(company, period)
        # What they bought last week hasn't had a chance yet.
        long_enough = min(timedelta(days=30), period.end - period.start)
        unused = items[(items["checkouts"] == 0) & (items["time_here"] >= long_enough)]
        # The ones that nobody has ever used come first, and then the ones from long ago.
        unused = unused.sort_values(["last_used", "asset_tag"], na_position="first")
        busiest = items[items["checkouts"] > 0].nlargest(MOST_IN_A_LIST, "share")
        about_an_item = ["id", "asset_tag", "name", "category"]
        return {
            "counted_at": timezone.now(),
            "since": period.start,
            "categories": records(
                numbers.by_category(items), "category", "items", "checkouts", "share"
            ),
            "busiest": records(busiest, *about_an_item, "checkouts", "share"),
            "unused": records(unused.head(MOST_IN_A_LIST), *about_an_item, "last_used"),
            "unused_count": len(unused),
            "hours": records(
                numbers.busy_hours(company, period), "weekday", "hour", "taken", "returned"
            ),
        }

    return remembered(f"report:use:{company.pk}:{days}", work)


def product_report(company: Company, days: int) -> dict[str, Any]:
    def work() -> dict[str, Any]:
        period = numbers.last_days(company, days)
        columns = ["product_id", "product", "items", "rentals", "rent", "days_all_out"]
        return {
            "counted_at": timezone.now(),
            "products": records(numbers.products(company, period), *columns),
            "kits": records(numbers.kits(company, period), "kit", "rentals", "rent"),
        }

    return remembered(f"report:products-and-kits:{company.pk}:{days}", work)


def gst_report(month: gst.Month) -> dict[str, Any]:
    company = month.company
    first = Invoice.objects.filter(company=company).order_by("pk").first()
    zone = ZoneInfo(company.timezone)
    return {
        "month": month.first_day,
        "first_month": first.created_at.astimezone(zone).date().replace(day=1) if first else None,
        "gstin": shop_of(company).gstin,
        "invoices": len(month.numbers),
        "to_companies": month.sold(to_companies=True),
        "to_others": month.sold(to_companies=False),
        "came_in_ahead": gst.total_of(part for _, part in month.came_in_ahead),
        "used_up": gst.total_of(part for _, part in month.used_up),
        "to_declare": month.to_declare,
    }


def records(table: pd.DataFrame, *columns: str) -> list[dict[str, Any]]:
    """Rows with ordinary Python values in them. What's missing is None."""
    values = table[list(columns)].astype(object)
    values = values.where(values.notna(), None)
    return [dict(zip(columns, row, strict=True)) for row in values.itertuples(index=False)]


# --- Excel files ----------------------------------------------------------------------------------


def ask_for_workbook(access: Access, days: int) -> Workbook:
    workbook = Workbook.objects.create(
        company_id=access.company_id,
        asked_by=access.person,
        days=days,
        has_income=access.can(Can.MANAGE_RENTALS),
    )
    transaction.on_commit(lambda: wake("reports.tasks.write_workbook", str(workbook.pk)))
    return workbook


def write(workbook: Workbook) -> None:
    """Safe to run twice: the second file replaces the first."""
    company = workbook.company
    if workbook.month:
        period = numbers.whole_month(company, workbook.month)
    else:
        period = numbers.last_days(company, workbook.days or 0)
    try:
        content = write_workbook(company, period, with_income=workbook.has_income)
        storage.write(workbook.key, content, EXCEL)
    except Exception:
        # Someone is waiting for it, so they should hear that it won't come.
        Workbook.objects.filter(pk=workbook.pk).update(status=Workbook.Status.FAILED)
        raise
    workbook.status = Workbook.Status.READY
    workbook.save(update_fields=["status"])


def send_monthly_report(company: Company) -> bool:
    """On the first of the month, managers hear about the last one. True if it was sent now."""
    now = timezone.now().astimezone(ZoneInfo(company.timezone))
    if now.day > 1 or now.hour < SEND_AT:
        return False
    month = (now.date() - timedelta(days=1)).replace(day=1)
    workbook, is_new = Workbook.objects.get_or_create(
        company=company, month=month, defaults={"has_income": True}
    )
    if is_new or workbook.status == Workbook.Status.WAITING:
        write(workbook)
    # Whoever changes this row sends the emails, so nobody gets two of them. If this breaks
    # now, some get none, and find the file on the page.
    claimed = Workbook.objects.filter(pk=workbook.pk, emailed_at=None).update(emailed_at=now)
    if not claimed:
        return False
    table = numbers.months(company)
    of_that_month = table[table["month"].dt.date == month].to_dict("records")
    figures = of_that_month[0] if of_that_month else dict.fromkeys(table.columns, 0)
    for person in readers(company):
        mail.monthly(person, f"{month:%B}", figures)
    return True


def readers(company: Company) -> list[Employee]:
    """Everyone who may see reports, and has an account to see them with."""
    roles = [role for role, can in ROLE_CAN.items() if Can.VIEW_REPORTS in can]
    people = Employee.objects.filter(
        company=company, role__in=roles, is_active=True, user__isnull=False
    )
    return list(people.select_related("company"))


def forget_old_workbooks() -> int:
    now = timezone.now()
    old = Workbook.objects.filter(month=None, created_at__lt=now - KEEP_FOR)
    old_months = Workbook.objects.filter(month__isnull=False, created_at__lt=now - KEEP_MONTHS_FOR)
    workbooks = [*old[:500], *old_months[:500]]
    for workbook in workbooks:
        storage.forget(workbook.key)
    Workbook.objects.filter(pk__in=[workbook.pk for workbook in workbooks]).delete()
    return len(workbooks)
