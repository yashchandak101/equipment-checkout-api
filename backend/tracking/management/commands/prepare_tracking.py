from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand

from companies.tenancy import for_all_companies
from tracking import kafka
from tracking.history import history


class Command(BaseCommand):
    help = "Creates the Kafka topics and the table for positions. Run it after every migration."

    def handle(self, *args: Any, **options: Any) -> None:
        if not kafka.is_configured():
            self.stdout.write("There's no Kafka, so there's nothing to prepare.")
            return
        created = kafka.create_topics(copies=settings.KAFKA_COPIES)
        with for_all_companies():
            history().prepare()
        self.stdout.write(self.style.SUCCESS(f"Ready. New topics: {', '.join(created) or 'none'}"))
