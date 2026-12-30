import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from common.breaker import redis_breaker

from .factories import api, make_manager


@pytest.fixture(autouse=True)
def fresh_redis():
    cache.clear()
    redis_breaker.paused_until = 0.0


@pytest.fixture
def manager(db) -> APIClient:
    return api(make_manager())
