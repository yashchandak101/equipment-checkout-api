"""The topics, and how to talk to Kafka."""

import json
import logging
from collections.abc import Iterable
from typing import Any

from confluent_kafka import KafkaError, KafkaException, Message, Producer
from confluent_kafka.admin import AdminClient, NewTopic
from django.conf import settings

logger = logging.getLogger(__name__)

# The number is the version of the format. A change that old programs can't read gets a new topic.
POSITIONS = "positions.v1"
TRACKERS = "trackers.v1"
# Reports that nobody can read. They're kept, because they're the only trace of a mistake.
UNREADABLE = "positions.unreadable"

DAY = 24 * 60 * 60 * 1000
# As many programs as there are partitions can share the work. More of them can be added later,
# but that moves trackers to other partitions, so start with enough.
PARTITIONS = {POSITIONS: 12, TRACKERS: 1, UNREADABLE: 1}
SETTINGS = {
    # A week to repair whatever is broken, without losing a position.
    POSITIONS: {"retention.ms": str(7 * DAY), "compression.type": "producer"},
    # Keeps the newest version of every tracker forever, and forgets the older ones.
    TRACKERS: {"cleanup.policy": "compact"},
    UNREADABLE: {"retention.ms": str(30 * DAY)},
}


def is_configured() -> bool:
    return bool(settings.KAFKA_SERVERS)


def connection() -> dict[str, Any]:
    """Where Kafka is, and how to reach it."""
    where = {"bootstrap.servers": settings.KAFKA_SERVERS}
    if settings.KAFKA_TLS:
        where |= {"security.protocol": "SSL", "ssl.ca.location": settings.KAFKA_CA}
    return where


def create_topics(copies: int = 1) -> list[str]:
    """Creates the topics that are missing, and gives back their names."""
    admin = AdminClient(connection())
    existing = admin.list_topics(timeout=10).topics
    missing = [
        NewTopic(name, partitions, copies, config=SETTINGS[name])
        for name, partitions in PARTITIONS.items()
        if name not in existing
    ]
    if missing:
        for name, creation in admin.create_topics(missing).items():
            try:
                creation.result()
            except KafkaException as error:
                # Another server that starts at the same moment was faster.
                if error.args[0].code() != KafkaError.TOPIC_ALREADY_EXISTS:
                    raise
            logger.info("topic created", extra={"topic": name})
    return [topic.topic for topic in missing]


class NotSent(Exception):
    """Kafka didn't confirm that it has everything."""


def send(topic: str, messages: Iterable[tuple[str, dict[str, Any] | bytes | None]]) -> None:
    """Returns once Kafka has all of them. None deletes what was there under the same key."""
    failures: list[str] = []

    def on_delivery(error: KafkaError | None, message: Message) -> None:
        if error:
            failures.append(str(error))

    producer = Producer(
        connection()
        | {
            "acks": "all",
            "enable.idempotence": True,
            "message.timeout.ms": 8000,
        }
    )
    for key, content in messages:
        value = json.dumps(content).encode() if isinstance(content, dict) else content
        producer.produce(topic, key=key, value=value, on_delivery=on_delivery)
        producer.poll(0)
    waiting = producer.flush(10)
    if failures or waiting:
        raise NotSent(f"{len(failures) + waiting} messages, such as: {failures[:1]}")
