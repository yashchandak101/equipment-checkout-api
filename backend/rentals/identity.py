"""Who a customer really is: what someone at the shop saw on their ID.

Four characters are enough to recognize a document, so that's all we write down. Photos of it are
for the police, if something never comes back. They're erased once that can't happen any more, and
the history says who opened one.
"""

from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import Exists, OuterRef

from common import clock
from core.models import Employee
from events.models import Event
from events.services import record
from photos import services as photo_services
from photos.models import Photo

from .history import customer_event
from .models import Customer, IdKind, Rental, shop_of

KEEP_PHOTOS_FOR = timedelta(days=30)
Status = Rental.Status


def is_needed(rental: Rental) -> bool:
    """Before they get anything. Once someone has seen it, it's fine for the next time too."""
    is_coming = rental.status == Status.CONFIRMED and rental.customer.id_seen_at is None
    return is_coming and shop_of(rental.company).needs_id


def lock(customer_id: int) -> Customer:
    return Customer.objects.select_for_update(no_key=True).get(pk=customer_id)


@transaction.atomic
def saw_id(
    customer_id: int, *, kind: IdKind, ending: str, actor: Employee, photos: Sequence[UUID] = ()
) -> Customer:
    customer = lock(customer_id)
    customer.id_kind, customer.id_ending = kind, ending.upper()
    customer.id_seen_at, customer.id_seen_by = clock.now(), actor
    customer.save(update_fields=["id_kind", "id_ending", "id_seen_at", "id_seen_by"])
    if photos:
        photo_services.erase(customer.id_photos.all())
        photo_services.attach_id(customer, photos, actor)
    record([customer_event(Event.Type.ID_SEEN, customer, actor)])
    return customer


@transaction.atomic
def look_at_photos(customer: Customer, actor: Employee) -> list[Photo]:
    photos = list(customer.id_photos.filter(status=Photo.Status.READY))
    if photos:
        record([customer_event(Event.Type.ID_LOOKED_AT, customer, actor)])
    return photos


@transaction.atomic
def forget_id(customer_id: int, actor: Employee) -> Customer:
    customer = lock(customer_id)
    photo_services.erase(customer.id_photos.all())
    customer.id_kind = customer.id_ending = ""
    customer.id_seen_at = customer.id_seen_by = None
    customer.save(update_fields=["id_kind", "id_ending", "id_seen_at", "id_seen_by"])
    record([customer_event(Event.Type.ID_FORGOTTEN, customer, actor)])
    return customer


def forget_old_photos() -> int:
    """Once everything has been back for a while, nobody needs them any more."""
    long_ago = clock.now() - KEEP_PHOTOS_FOR
    theirs = Rental.objects.filter(customer=OuterRef("customer"))
    running = theirs.filter(status__in=[Status.HELD, Status.CONFIRMED, Status.OUT, Status.BACK])
    recent = theirs.filter(ended_at__gte=long_ago)
    old = Photo.objects.filter(
        ~Exists(running), ~Exists(recent), customer__isnull=False, created_at__lt=long_ago
    )
    return photo_services.erase(old.select_related(None)[:500])
