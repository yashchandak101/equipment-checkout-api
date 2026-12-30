import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from common.breaker import redis_breaker
from companies.tenancy import for_all_companies

from .factories import api, make_manager


@pytest.fixture(autouse=True)
def fresh_redis():
    cache.clear()
    redis_breaker.paused_until = 0.0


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


@pytest.fixture
def manager(db) -> APIClient:
    return api(make_manager())
