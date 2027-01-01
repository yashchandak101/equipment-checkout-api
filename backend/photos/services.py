import logging
from collections.abc import Iterable, Sequence
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from common import storage
from common.errors import DomainError
from common.queue import wake
from core.models import CheckOut, Employee

from .models import Photo
from .pictures import SHOP_SIZES, SIZES, NotAPicture, copies_of

if TYPE_CHECKING:
    from rentals.models import Customer, Product

logger = logging.getLogger(__name__)

MOST_PER_MOMENT = 5
UNUSED_AFTER = timedelta(days=1)
UNUSED: dict[str, None] = {"checkout": None, "customer": None, "product": None}


class PhotoNotFound(DomainError):
    status = 400
    code = "photo_not_found"
    message = "One of these photos doesn't exist, or belongs to something else."


def attach(
    checkout: CheckOut, photo_ids: Sequence[UUID], moment: Photo.Moment, person: Employee | None
) -> None:
    """Runs in the transaction of the check-out or return, so both happen or neither does."""
    claim(checkout.company_id, photo_ids, person, checkout=checkout, moment=moment)


def attach_id(customer: Customer, photo_ids: Sequence[UUID], person: Employee) -> None:
    claim(customer.company_id, photo_ids, person, customer=customer, moment=Photo.Moment.ID)


def show(product: Product, photo_ids: Sequence[UUID], person: Employee) -> None:
    """These photos, in this order, and no others. What's left over is erased in a day or two."""
    mine = Photo.objects.filter(product=product)
    known = set(mine.values_list("pk", flat=True))
    new = [photo_id for photo_id in photo_ids if photo_id not in known]
    claim(product.company_id, new, person, product=product, moment=Photo.Moment.SHOP)
    mine.exclude(pk__in=photo_ids).update(product=None)
    for position, photo_id in enumerate(photo_ids):
        mine.filter(pk=photo_id).update(position=position)


def claim(
    company_id: int, photo_ids: Sequence[UUID], person: Employee | None, **belongs_to: Any
) -> None:
    """Only your own photos, and only once. Until then, nobody knows what they show."""
    wanted = set(photo_ids)
    if not wanted:
        return
    unused = Photo.objects.filter(company_id=company_id, **UNUSED)
    if unused.filter(pk__in=wanted, added_by=person).update(**belongs_to) != len(wanted):
        raise PhotoNotFound()
    transaction.on_commit(lambda: wake_workers(wanted))


def wake_workers(photo_ids: set[UUID]) -> None:
    for photo_id in photo_ids:
        wake("photos.tasks.prepare_photo", str(photo_id))


def prepare(photo: Photo) -> None:
    """Makes the copies that people see, and deletes the original. Safe to run twice."""
    original = storage.read(photo.key("original"))
    try:
        if original is None:
            raise NotAPicture()
        copies = copies_of(original, SHOP_SIZES if photo.product_id else SIZES)
    except NotAPicture:
        photo.status = Photo.Status.BROKEN
    else:
        for name, content in copies.files.items():
            storage.write(photo.key(name), content, "image/webp", keep=keep_for(photo))
        photo.width, photo.height = copies.width, copies.height
        photo.status = Photo.Status.READY
    photo.save(update_fields=["status", "width", "height"])
    storage.forget(photo.key("original"))


def keep_for(photo: Photo) -> str:
    """What browsers hear. The picture behind one address never changes, but not every picture
    should stay behind on a computer: an ID mustn't."""
    if photo.product_id:
        return "public, max-age=31536000, immutable"
    return "no-store" if photo.customer_id else "private, max-age=3600"


def erase(photos: Iterable[Photo]) -> int:
    """The files first. If that fails, the rows are still there, and this runs again later."""
    found = list(photos)
    for photo in found:
        storage.erase(photo.key(""))
    Photo.objects.filter(pk__in=[photo.pk for photo in found]).delete()
    return len(found)


def erase_unused() -> int:
    """Someone took a photo and then changed their mind."""
    long_ago = timezone.now() - UNUSED_AFTER
    return erase(Photo.objects.filter(**UNUSED, created_at__lt=long_ago)[:500])
