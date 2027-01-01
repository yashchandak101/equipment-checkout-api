from datetime import date
from typing import Any

from django.db.models import F

from common import clock

from .models import Invoice, InvoiceCounter


def financial_year(day: date) -> str:
    """India's runs from April to March, so January 2027 belongs to 26-27."""
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start % 100:02}-{(start + 1) % 100:02}"


def issue(company_id: int, rental_id: int, day: date, content: dict[str, Any]) -> Invoice:
    """Takes the next number. This has to run in a transaction.

    A sequence in PostgreSQL would be faster, but it leaves a gap whenever a transaction fails,
    and an auditor asks about gaps. This way, invoices of one company take turns.
    """
    year = financial_year(day)
    InvoiceCounter.objects.get_or_create(company_id=company_id, year=year)
    counter = InvoiceCounter.objects.filter(company_id=company_id, year=year)
    counter.update(last=F("last") + 1)
    return Invoice.objects.create(
        company_id=company_id,
        rental_id=rental_id,
        year=year,
        number=counter.get().last,
        content=content,
        created_at=clock.now(),
    )
