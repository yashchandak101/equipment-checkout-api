"""Copies all photos into a folder, or back from there. For the backup of a single server.

    python manage.py copy_photos save /backup/photos
    python manage.py copy_photos load /backup/photos

On AWS, the bucket keeps what was deleted for a month, so it doesn't need this.
"""

import os
from argparse import ArgumentParser
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand

from photos.storage import ours


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("what", choices=["save", "load"])
        parser.add_argument("folder", type=Path)

    def handle(self, *args: Any, what: str, folder: Path, **options: Any) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        there = {
            item["Key"]: item["Size"]
            for page in ours()
            .get_paginator("list_objects_v2")
            .paginate(Bucket=settings.PHOTOS_BUCKET)
            for item in page.get("Contents", [])
        }
        here = {
            path.relative_to(folder).as_posix(): path.stat().st_size
            for path in folder.rglob("*")
            if path.is_file()
        }
        if what == "save":
            self.save(folder, there, here)
        else:
            self.load(folder, there, here)

    def save(self, folder: Path, there: dict[str, int], here: dict[str, int]) -> None:
        # A photo never changes, so one with the same size is the same.
        new = [key for key, size in there.items() if here.get(key) != size]
        for key in new:
            path = folder / key
            path.parent.mkdir(parents=True, exist_ok=True)
            unfinished = path.with_name(f"{path.name}.unfinished")
            ours().download_file(settings.PHOTOS_BUCKET, key, str(unfinished))
            os.replace(unfinished, path)
        # Whoever erases a photo wants it gone here too.
        gone = here.keys() - there.keys()
        for key in gone:
            (folder / key).unlink()
        self.stdout.write(f"{len(new)} new photos, {len(gone)} erased, {len(there)} in total")

    def load(self, folder: Path, there: dict[str, int], here: dict[str, int]) -> None:
        missing = [key for key, size in here.items() if there.get(key) != size]
        for key in missing:
            # What isn't a finished copy yet is looked at again anyway.
            kind = "application/octet-stream" if key.endswith("/original") else "image/webp"
            with (folder / key).open("rb") as content:
                ours().put_object(
                    Bucket=settings.PHOTOS_BUCKET, Key=key, Body=content, ContentType=kind
                )
        self.stdout.write(f"{len(missing)} photos are back, {len(here)} in total")
