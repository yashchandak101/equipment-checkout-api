import time
from collections.abc import Callable
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from companies.tenancy import for_all_companies
from tracking import kafka
from tracking.history import history
from tracking.models import Tracker

PAUSE = 2


class Command(BaseCommand):
    help = "Creates the Kafka topics and the table for positions. Run it after every migration."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--wait", type=int, default=60, help="Seconds, for a slow start")
        parser.add_argument(
            "--again",
            action="store_true",
            help="Tells the gateways about every tracker again, such as after restoring a backup",
        )

    def handle(self, *args: Any, wait: int, again: bool, **options: Any) -> None:
        if not kafka.is_configured():
            self.stdout.write("There's no Kafka, so there's nothing to prepare.")
            return
        deadline = time.monotonic() + wait
        created = self.patiently(
            "Kafka", lambda: kafka.create_topics(copies=settings.KAFKA_COPIES), deadline
        )
        with for_all_companies():
            if again or kafka.TRACKERS in created:
                # This Kafka is new, and maybe it replaces another one. The gateways only know
                # what's in there, so they'd refuse every tracker that we announced before.
                Tracker.objects.update(is_announced=False)
            self.patiently("The history", lambda: history().prepare(), deadline)
        self.stdout.write(self.style.SUCCESS(f"Ready. New topics: {', '.join(created) or 'none'}"))

    def patiently[Answer](self, name: str, action: Callable[[], Answer], deadline: float) -> Answer:
        """When everything starts at once, these two take the longest."""
        while True:
            try:
                return action()
            except Exception as error:
                if time.monotonic() > deadline:
                    raise CommandError(f"{name} isn't ready: {error}") from error
                self.stdout.write(f"{name} isn't ready yet.")
                time.sleep(PAUSE)
