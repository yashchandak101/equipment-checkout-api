import pytest
from celery import current_app
from django.conf import settings

from core.models import OverdueNotice

from .factories import in_days, make_asset, make_checkout, make_employee

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("name", settings.CELERY_BEAT_SCHEDULE)
def test_every_scheduled_task_exists_and_runs(name):
    current_app.loader.import_default_modules()
    task = current_app.tasks[settings.CELERY_BEAT_SCHEDULE[name]["task"]]

    assert task.apply().successful()


def test_the_hourly_task_flags_what_is_overdue():
    make_checkout(make_asset(), make_employee(), checked_out_at=in_days(-9), due_at=in_days(-2))

    current_app.tasks["core.tasks.flag_overdue_checkouts"].apply()

    assert OverdueNotice.objects.count() == 1
