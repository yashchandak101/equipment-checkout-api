"""Creates the bucket for photos. Only for your own machine: in the cloud, Terraform does it."""

from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand

from photos.storage import ours


class Command(BaseCommand):
    help = __doc__

    def handle(self, *args: Any, **options: Any) -> None:
        names = {bucket["Name"] for bucket in ours().list_buckets().get("Buckets", [])}
        if settings.PHOTOS_BUCKET not in names:
            ours().create_bucket(Bucket=settings.PHOTOS_BUCKET)
        self.stdout.write(f"The bucket {settings.PHOTOS_BUCKET} is there.")
