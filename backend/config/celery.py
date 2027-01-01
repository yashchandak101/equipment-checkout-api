import logging.config
import os
import tempfile
import time
from typing import Any

from celery import Celery
from celery.signals import (
    beat_init,
    before_task_publish,
    setup_logging,
    task_postrun,
    task_prerun,
    worker_init,
    worker_process_init,
    worker_process_shutdown,
    worker_ready,
)

METRICS_PORT = int(os.environ.get("WORKER_METRICS_PORT", "0"))
if METRICS_PORT:
    # A worker has several processes, and each one writes its numbers here. This has to be set
    # before anything loads the Prometheus library.
    os.environ.setdefault("PROMETHEUS_MULTIPROC_DIR", tempfile.mkdtemp(prefix="metrics-"))

from common.metrics import TASK_SECONDS  # noqa: E402
from common.request_context import current_request_id  # noqa: E402
from common.tracing import start_tracing  # noqa: E402

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("kitroom")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@setup_logging.connect
def use_django_logging(**kwargs: Any) -> None:
    from django.conf import settings

    logging.config.dictConfig(settings.LOGGING)


# A task keeps the ID of the request that started it, so one search in the logs
# finds the check-out and the webhook it led to.
@before_task_publish.connect
def send_request_id(headers: dict[str, Any], **kwargs: Any) -> None:
    headers["request_id"] = current_request_id.get()


@task_prerun.connect
def task_starts(task: Any, **kwargs: Any) -> None:
    current_request_id.set(getattr(task.request, "request_id", None))
    task.request.started = time.perf_counter()


@task_postrun.connect
def task_is_over(task: Any, state: str | None = None, **kwargs: Any) -> None:
    current_request_id.set(None)
    seconds = time.perf_counter() - task.request.started
    TASK_SECONDS.labels(task.name, state or "UNKNOWN").observe(seconds)


@worker_process_init.connect
def trace_the_worker(**kwargs: Any) -> None:
    start_tracing("worker")


@worker_init.connect
def trace_a_worker_with_threads(sender: Any, **kwargs: Any) -> None:
    """It never forks, so the signal above never comes."""
    if sender.pool_cls.__module__.endswith(".thread"):
        start_tracing("worker")


@beat_init.connect
def trace_the_scheduler(**kwargs: Any) -> None:
    start_tracing("scheduler")


@worker_ready.connect
def serve_metrics(**kwargs: Any) -> None:
    if METRICS_PORT:
        from prometheus_client import CollectorRegistry, start_http_server
        from prometheus_client.multiprocess import MultiProcessCollector

        registry = CollectorRegistry()
        MultiProcessCollector(registry)
        start_http_server(METRICS_PORT, registry=registry)


@worker_process_shutdown.connect
def forget_process(pid: int, **kwargs: Any) -> None:
    if METRICS_PORT:
        from prometheus_client.multiprocess import mark_process_dead

        mark_process_dead(pid)
