import logging.config
import os
from typing import Any

from celery import Celery
from celery.signals import before_task_publish, setup_logging, task_postrun, task_prerun

from common.request_context import current_request_id

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("equipment_checkout")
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
def restore_request_id(task: Any, **kwargs: Any) -> None:
    current_request_id.set(getattr(task.request, "request_id", None))


@task_postrun.connect
def forget_request_id(**kwargs: Any) -> None:
    current_request_id.set(None)
