import signal
import threading
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser
from prometheus_client import start_http_server

from common.tracing import start_tracing
from tracking.consumer import JOBS, Worker


class Command(BaseCommand):
    help = "Handles positions from trackers until it's stopped. Start as many as you like."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("job", choices=sorted(JOBS))

    def handle(self, *args: Any, job: str, **options: Any) -> None:
        stop = threading.Event()
        for name in (signal.SIGTERM, signal.SIGINT):
            signal.signal(name, lambda *_: stop.set())
        start_tracing(f"positions-{job}")
        if settings.CONSUMER_METRICS_PORT:
            start_http_server(settings.CONSUMER_METRICS_PORT)
        Worker(job, stop).run()
