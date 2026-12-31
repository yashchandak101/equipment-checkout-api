"""Reads positions from Kafka, many at a time, and hands them to someone who does the work.

There are two of these jobs, and Kafka remembers for each one how far it got: `map` moves the
pins and raises alerts, and `history` keeps every position. If Cassandra is down, only the
history falls behind. The map stays live, and nothing is lost, because Kafka keeps everything
for a week.
"""

import json
import logging
import threading
from collections.abc import Callable, Sequence
from contextlib import suppress
from typing import Any

from confluent_kafka import Consumer, KafkaException, Message, TopicPartition
from django.conf import settings
from django.db import connection
from django.utils import timezone

from common.tracing import span_for_messages
from companies.tenancy import for_all_companies

from . import kafka, metrics
from .history import Fix, history
from .reports import Report, Unreadable, read_report
from .watching import watch

logger = logging.getLogger(__name__)

AT_ONCE = 500
# How long to wait after each failure, in seconds. After the last one the program ends, and
# whatever started it starts it again.
PATIENCE = [1, 2, 5, 10, 30, 60, 60]

type Job = Callable[[Sequence[Fix]], None]


def save_history(fixes: Sequence[Fix]) -> None:
    history().save(fixes)


JOBS: dict[str, Job] = {"map": watch, "history": save_history}


class Worker:
    def __init__(self, name: str, stop: threading.Event) -> None:
        self.name = name
        self.job = JOBS[name]
        self.stop = stop
        # These start at zero. Prometheus can't see the first step of something that just appeared.
        self.failures = metrics.FAILURES.labels(name)
        self.unreadable = metrics.UNREADABLE.labels(name)

    def run(self) -> None:
        consumer = Consumer(
            {
                "bootstrap.servers": settings.KAFKA_SERVERS,
                "group.id": f"kitroom-{self.name}",
                # A new group starts with what's still there, and not with what comes next.
                "auto.offset.reset": "earliest",
                # We say how far we got, and only once the work is really done.
                "enable.auto.commit": False,
                # Longer than all the waiting in PATIENCE together.
                "max.poll.interval.ms": 600_000,
                # When a worker comes or goes, the others keep the partitions that they have.
                "partition.assignment.strategy": "cooperative-sticky",
                "statistics.interval.ms": 5000,
                "stats_cb": self.note_lag,
            }
        )
        consumer.subscribe([kafka.POSITIONS], on_revoke=self.forget_lag)
        logger.info("waiting for positions", extra={"job": self.name})
        try:
            while not self.stop.is_set():
                messages = consumer.consume(AT_ONCE, timeout=0.5)
                if messages and self.handle(messages):
                    self.remember(consumer)
        finally:
            consumer.close()

    def note_lag(self, statistics: str) -> None:
        topic = json.loads(statistics)["topics"].get(kafka.POSITIONS, {})
        for number, partition in topic.get("partitions", {}).items():
            if partition["consumer_lag"] >= 0:  # It's -1 for partitions of someone else.
                metrics.LAG.labels(self.name, number).set(partition["consumer_lag"])

    def forget_lag(self, consumer: Consumer, partitions: Sequence[TopicPartition]) -> None:
        """Whoever has these now counts them. Our numbers would stay the same forever."""
        for partition in partitions:
            with suppress(KeyError):
                metrics.LAG.remove(self.name, str(partition.partition))

    def handle(self, messages: Sequence[Message]) -> bool:
        """False when it was stopped before the work was done. Then someone has to do it again."""
        headers = [trace_headers(message) for message in messages]
        with span_for_messages(f"positions {self.name}", headers) as span:
            span.set_attribute("messaging.batch.message_count", len(messages))
            return self.handle_all(messages)

    def handle_all(self, messages: Sequence[Message]) -> bool:
        reports, unreadable = sort_messages(messages)
        if unreadable:
            logger.error("reports that nobody can read", extra={"count": len(unreadable)})
            self.unreadable.inc(len(unreadable))
            if self.name == "history":  # Once is enough.
                kafka.send(kafka.UNREADABLE, unreadable)
        fixes = [fix for report in reports for fix in report.fixes]
        if not fixes:
            return True
        if not self.do(fixes):
            return False
        metrics.POSITIONS.labels(self.name).inc(len(fixes))
        now = timezone.now()
        for report in reports:
            delay = (now - report.received_at).total_seconds()
            metrics.DELAY.labels(self.name).observe(max(0, delay))
        return True

    def do(self, fixes: Sequence[Fix]) -> bool:
        """Tries until it works. Going on without these positions would lose them."""
        for wait in [*PATIENCE, None]:
            try:
                with for_all_companies():
                    self.job(fixes)
                return True
            except Exception as error:
                self.failures.inc()
                if wait is None:
                    raise
                logger.warning(
                    "couldn't handle positions, trying again",
                    extra={"job": self.name, "error": repr(error), "seconds": wait},
                )
                # Whatever is wrong with this connection, the next try gets another one.
                connection.close()
                if self.stop.wait(wait):
                    return False
        return False

    def remember(self, consumer: Consumer) -> None:
        """Everything that was read so far is done."""
        try:
            consumer.commit(asynchronous=False)
        except KafkaException as error:
            # Someone else has these partitions now, and does the same positions again. That
            # does no harm, so there's nothing to repair.
            logger.warning("couldn't remember the place", extra={"error": str(error)})


def trace_headers(message: Message) -> dict[str, str]:
    pairs: Any = message.headers() or []
    return {key: value.decode() for key, value in pairs if value}


def sort_messages(messages: Sequence[Message]) -> tuple[list[Report], list[tuple[str, Any]]]:
    reports, unreadable = [], []
    for message in messages:
        if error := message.error():
            # The library repairs these by itself, such as a server that's gone for a moment.
            logger.warning("Kafka has a problem", extra={"error": str(error)})
            continue
        value = message.value()
        try:
            reports.append(read_report(value))
        except Unreadable as problem:
            logger.warning("not a report", extra={"error": str(problem)})
            unreadable.append(((message.key() or b"").decode(errors="replace"), value))
    return reports, unreadable
