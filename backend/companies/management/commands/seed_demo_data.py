"""Adds two companies to try the platform with. Safe to run again."""

from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from companies.demo import create_demo_company
from companies.models import Company

PASSWORD = "demo-password"  # noqa: S105


class Command(BaseCommand):
    help = __doc__

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEBUG:
            raise CommandError("This creates accounts with a known password. Use it in debug mode.")
        for name in ("Northlight Studios", "Greenfield Survey"):
            if Company.objects.filter(name=name, erase_after=None).exists():
                self.stdout.write(f"{name} is already there.")
                continue
            owner = create_demo_company(name=name, password=PASSWORD, temporary=False)
            self.stdout.write(f"{name}: sign in as {owner.email} with the password {PASSWORD}")
