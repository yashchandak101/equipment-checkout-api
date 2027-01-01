import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from companies.tenancy import for_all_companies

from . import services
from .models import Photo

logger = logging.getLogger(__name__)


@shared_task(soft_time_limit=60, time_limit=80)
def prepare_photo(photo_id: str) -> None:
    with for_all_companies():
        photo = Photo.objects.filter(pk=photo_id, status=Photo.Status.WAITING).first()
        if photo:
            services.prepare(photo)


@shared_task
def tidy_photos() -> None:
    """Prepares photos whose turn was missed, and erases the ones that nobody used."""
    a_minute_ago = timezone.now() - timedelta(minutes=1)
    with for_all_companies():
        missed = Photo.objects.filter(status=Photo.Status.WAITING, created_at__lt=a_minute_ago)
        for photo_id in missed.exclude(checkout=None, customer=None).values_list("pk", flat=True)[
            :500
        ]:
            prepare_photo.delay(str(photo_id))
        erased = services.erase_unused()
    if erased:
        logger.info("unused photos erased", extra={"erased": erased})
