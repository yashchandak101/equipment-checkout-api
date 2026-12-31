"""GET /metrics for Prometheus."""

import hmac
import os
from collections.abc import Iterator

from django.conf import settings
from django.db import connection
from django.db.models import Count, Min, Q
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_GET
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.multiprocess import MultiProcessCollector
from prometheus_client.registry import Collector

from companies.tenancy import for_all_companies
from core.models import CheckOut
from events.models import WebhookDelivery


class DatabaseNumbers(Collector):
    """Read from the database when Prometheus asks, so they're right whichever process answers."""

    def collect(self) -> Iterator[GaugeMetricFamily]:
        with for_all_companies():
            yield from self.totals()

    def totals(self) -> Iterator[GaugeMetricFamily]:
        now = timezone.now()
        still_out = CheckOut.objects.filter(returned_at=None).aggregate(
            total=Count("id"), overdue=Count("id", filter=Q(due_at__lt=now))
        )
        pending = WebhookDelivery.objects.filter(status=WebhookDelivery.Status.PENDING).aggregate(
            total=Count("id"), oldest_due=Min("next_attempt_at", filter=Q(next_attempt_at__lt=now))
        )
        dead = WebhookDelivery.objects.filter(status=WebhookDelivery.Status.DEAD).count()
        oldest = pending["oldest_due"]
        lag = (now - oldest).total_seconds() if oldest else 0

        yield from postgresql()
        yield GaugeMetricFamily("checkouts_open", "Assets checked out now", still_out["total"])
        yield GaugeMetricFamily("checkouts_overdue", "Open and past due", still_out["overdue"])
        yield GaugeMetricFamily("webhooks_pending", "Webhooks waiting to be sent", pending["total"])
        yield GaugeMetricFamily("webhooks_lag_seconds", "How late the oldest due webhook is", lag)
        yield GaugeMetricFamily("webhooks_dead", "Webhooks that ran out of attempts", dead)


ABOUT_POSTGRESQL = """
SELECT (SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()),
       current_setting('max_connections')::int,
       (SELECT coalesce(extract(epoch FROM max(now() - xact_start)), 0)::float
        FROM pg_stat_activity WHERE datname = current_database()),
       pg_database_size(current_database()), deadlocks
FROM pg_stat_database WHERE datname = current_database()
"""


def postgresql() -> Iterator[GaugeMetricFamily]:
    with connection.cursor() as cursor:
        cursor.execute(ABOUT_POSTGRESQL)
        used, allowed, oldest, size, deadlocks = cursor.fetchone()
    yield GaugeMetricFamily("postgresql_connections", "Connections to our database", used)
    yield GaugeMetricFamily("postgresql_connections_allowed", "At most, in total", allowed)
    yield GaugeMetricFamily(
        "postgresql_oldest_transaction_seconds",
        "Old rows can't be cleaned up until it ends",
        oldest,
    )
    yield GaugeMetricFamily("postgresql_size_bytes", "Size of our database", size)
    yield GaugeMetricFamily("postgresql_deadlocks", "Since its numbers were last reset", deadlocks)


database_registry = CollectorRegistry()
database_registry.register(DatabaseNumbers())


def process_numbers() -> bytes:
    if "PROMETHEUS_MULTIPROC_DIR" in os.environ:
        # Adds up the numbers of every Gunicorn worker.
        registry = CollectorRegistry()
        MultiProcessCollector(registry)
        return generate_latest(registry)
    return generate_latest()


@require_GET
def metrics(request: HttpRequest) -> HttpResponse:
    if not settings.METRICS_TOKEN:
        if not settings.DEBUG:
            return HttpResponse("Set METRICS_TOKEN to use this.", status=404)
    elif not hmac.compare_digest(
        request.headers.get("Authorization", ""), f"Bearer {settings.METRICS_TOKEN}"
    ):
        return HttpResponse(status=401)
    body = process_numbers() + generate_latest(database_registry)
    return HttpResponse(body, content_type=CONTENT_TYPE_LATEST)
