"""Settings that nobody would notice if they were wrong."""

import json
import os
import subprocess
import sys
from typing import Any

from tracking import kafka


def read_with(name: str, **environment: str) -> Any:
    """Settings are read once at the start, so this needs a Python of its own."""
    program = f"import json; from config import settings; print(json.dumps(settings.{name}))"
    answer = subprocess.run(  # noqa: S603
        [sys.executable, "-c", program],
        env=os.environ | {"DJANGO_DEBUG": "1", "QUEUE_URL": ""} | environment,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(answer.stdout)


def test_celery_checks_whose_redis_it_talks_to() -> None:
    options = read_with("CELERY_BROKER_USE_SSL", REDIS_URL="rediss://:secret@redis.example.com")
    assert options == {"ssl_cert_reqs": "required"}


def test_kafka_is_only_encrypted_if_someone_says_so(settings: Any) -> None:
    settings.KAFKA_SERVERS = "kafka.example.com:9094"
    assert kafka.connection() == {"bootstrap.servers": "kafka.example.com:9094"}
    settings.KAFKA_TLS = True
    assert kafka.connection()["security.protocol"] == "SSL"
    # This finds the authorities that Linux knows. Without it, no certificate would be good.
    assert kafka.connection()["ssl.ca.location"] == "probe"


def test_the_database_can_insist_on_encryption() -> None:
    options = read_with("DATABASES", POSTGRES_SSLMODE="require")["default"]["OPTIONS"]
    assert options["sslmode"] == "require"
