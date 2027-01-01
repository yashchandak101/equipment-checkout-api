"""Settings for the test suite. It runs on real PostgreSQL and Redis."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-key-that-is-only-used-by-the-test-suite")
os.environ.setdefault("WEBHOOK_SIGNING_KEY", "test-webhook-signing-key")
os.environ.setdefault("EMAIL_HOST", "mail.invalid")  # Tests never send real emails.
os.environ.setdefault("PHOTOS_BUCKET", "kitroom-tests")
os.environ.setdefault("SECRETS_KEYS", "b25seS1mb3ItdGVzdHMtMzItYnl0ZXMtbG9uZy0tLS0=")
# The race tests open one connection per thread.
os.environ.setdefault("POSTGRES_POOL_SIZE", "40")

from .settings import *  # noqa: F403
from .settings import CACHES, MIDDLEWARE, REDIS_URL
from .settings import CASSANDRA_HOSTS as CASSANDRA_HOSTS_FOR_TESTS
from .settings import KAFKA_SERVERS as KAFKA_SERVERS_FOR_TESTS
from .settings import SEARCH_URL as SEARCH_URL_FOR_TESTS

# Keep test data away from a Redis you might be using locally.
CACHES["default"]["LOCATION"] = f"{REDIS_URL}/15"

# There are no collected static files during tests.
MIDDLEWARE = [m for m in MIDDLEWARE if "whitenoise" not in m]

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Most tests make their people without an email to confirm. test_accounts.py turns this on.
CONFIRM_EMAILS = False

# Tests about searching turn the engine on. The others search in PostgreSQL.
__all__ = ["CASSANDRA_HOSTS_FOR_TESTS", "KAFKA_SERVERS_FOR_TESTS", "SEARCH_URL_FOR_TESTS"]
SEARCH_URL = ""
SEARCH_INDEX = "kitroom-test"
# The same goes for Kafka and Cassandra.
KAFKA_SERVERS = ""
CASSANDRA_HOSTS = []
EMBEDDINGS_URL = ""
LLM_URL = ANTHROPIC_API_KEY = ""
