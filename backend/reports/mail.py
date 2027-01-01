from typing import Any

from django.conf import settings

from common.mail import deliver
from core.models import Employee
from rentals.mail import rupees


def monthly(person: Employee, month_name: str, numbers: dict[str, Any]) -> None:
    """Only a few numbers. Emails get forwarded, and for the rest people have to sign in."""
    taken, late = numbers["taken"], numbers["late"]
    earned = numbers["rent"] + numbers["fees"]
    sentences = [
        f"In {month_name}, {taken} {'item was' if taken == 1 else 'items were'} taken,"
        f" and {late or 'none'} came back late."
    ]
    if earned:
        sentences.append(f"The shop earned {rupees(earned)}.")
    deliver(
        person.email,
        f"{person.company.name} in {month_name}",
        f"Hi {person.full_name},",
        " ".join(sentences),
        "What gets used, what doesn't, and an Excel file with all of it:"
        f"\n{settings.WEB_URL}/reports",
    )
