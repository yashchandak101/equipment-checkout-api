import logging
from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from common import storage
from common.errors import DomainError
from common.queue import wake
from core.models import CheckOut, Employee

from .models import Photo
from .pictures import NotAPicture, copies_of

logger = logging.getLogger(__name__)

MOST_PER_MOMENT = 5
UNUSED_AFTER = timedelta(days=1)


class PhotoNotFound(DomainError):
    status = 400
    code = "photo_not_found"
    message = "One of these photos doesn't exist, or belongs to something else."


def attach(
    checkout: CheckOut, photo_ids: Sequence[UUID], moment: Photo.Moment, person: Employee | None
) -> None:
    """Runs in the transaction of the check-out or return, so both happen or neither does."""
    wanted = set(photo_ids)
    if not wanted:
        return
    found = Photo.objects.filter(
        company_id=checkout.company_id, pk__in=wanted, added_by=person, checkout=None
    )
    if found.update(checkout=checkout, moment=moment) != len(wanted):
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
        copies = copies_of(original)
    except NotAPicture:
        photo.status = Photo.Status.BROKEN
    else:
        for name, content in copies.files.items():
            storage.write(photo.key(name), content, "image/webp")
        photo.width, photo.height = copies.width, copies.height
        photo.status = Photo.Status.READY
    photo.save(update_fields=["status", "width", "height"])
    storage.forget(photo.key("original"))


def erase_unused() -> int:
    """Someone took a photo and then changed their mind."""
    unused = Photo.objects.filter(checkout=None, created_at__lt=timezone.now() - UNUSED_AFTER)
    photos = list(unused[:500])
    for photo in photos:
        storage.erase(photo.key(""))
    Photo.objects.filter(pk__in=[photo.pk for photo in photos]).delete()
    return len(photos)
