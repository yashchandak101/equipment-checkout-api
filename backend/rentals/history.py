"""What the company's history says about a rental."""

from typing import Any

from core.models import Employee
from events.models import Event
from events.services import new_event

from .models import Customer, Rental


def rental_event(
    event_type: Event.Type, rental: Rental, actor: Employee | None, **more: Any
) -> Event:
    data = {
        "reference": rental.reference,
        "status": rental.status,
        "customer_name": rental.customer.full_name,
        "first_day": rental.first_day,
        "last_day": rental.last_day,
        "late_fee": rental.late_fee,
        "damage_fee": rental.damage_fee,
    }
    return new_event(event_type, rental.company_id, data | more, actor)


def customer_event(event_type: Event.Type, customer: Customer, actor: Employee | None) -> Event:
    data = {"customer_id": customer.pk, "customer_name": customer.full_name}
    return new_event(event_type, customer.company_id, data, actor)
