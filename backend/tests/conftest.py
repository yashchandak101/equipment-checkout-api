import pytest
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from common.breaker import redis_breaker
from common.queue import queue_breaker
from companies.tenancy import for_all_companies
from photos import storage

from .factories import api, make_manager


@pytest.fixture(autouse=True)
def fresh_start():
    cache.clear()
    redis_breaker.paused_until = queue_breaker.paused_until = 0.0


@pytest.fixture(autouse=True)
def every_company(request):
    """Lets a test create records for any company. Requests still see only their own."""
    marker = request.node.get_closest_marker("django_db")
    if marker is None:
        yield
        return
    request.getfixturevalue("transactional_db" if marker.kwargs.get("transaction") else "db")
    with for_all_companies():
        yield


@pytest.fixture(scope="session", autouse=True)
def empty_photo_bucket():
    call_command("create_photo_bucket")
    storage.erase("")  # Company IDs start from 1 again in every run.


@pytest.fixture
def manager(db) -> APIClient:
    return api(make_manager())
