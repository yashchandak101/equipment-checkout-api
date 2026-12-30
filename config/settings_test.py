"""Settings for the test suite. It runs on real PostgreSQL and Redis."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-key-that-is-only-used-by-the-test-suite")
# The race tests open one connection per thread.
os.environ.setdefault("POSTGRES_POOL_SIZE", "40")

from .settings import *  # noqa: F403
from .settings import CACHES, MIDDLEWARE, REDIS_URL

# Keep test data away from a Redis you might be using locally.
CACHES["default"]["LOCATION"] = f"{REDIS_URL}/15"

# There are no collected static files during tests.
MIDDLEWARE = [m for m in MIDDLEWARE if "whitenoise" not in m]

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
