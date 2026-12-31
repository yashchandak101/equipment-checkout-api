"""Positions in Cassandra, for thousands of trackers.

A tracker that reports every ten seconds writes three million rows a year. Ten thousand of them
write a thousand rows a second, day and night, and nobody reads most of them ever again. That's
what Cassandra is good at: writes go to any server, more servers take more writes, and old data
disappears by itself.

The price is that it answers one question only: "where was this tracker on this day?" So that's
what the table is made for. Everything else stays in PostgreSQL.
"""

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from functools import cached_property
from typing import Any

from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile, Session
from cassandra.concurrent import execute_concurrent_with_args
from cassandra.policies import (
    ConstantReconnectionPolicy,
    DCAwareRoundRobinPolicy,
    TokenAwarePolicy,
)
from cassandra.query import ConsistencyLevel
from django.conf import settings
from django.utils import timezone

from .base import KEEP_FOR, Fix

# One partition holds one day of one tracker: at most 8640 rows, so it never gets too large.
# Rows that expire together are also in files together, so whole files can be deleted.
TABLE = """
CREATE TABLE IF NOT EXISTS positions (
    tracker_id bigint,
    day date,
    measured_at timestamp,
    company_id bigint static,
    lat double,
    lon double,
    accuracy float,
    speed float,
    battery tinyint,
    PRIMARY KEY ((tracker_id, day), measured_at)
) WITH default_time_to_live = {seconds}
  AND compaction = {{
    'class': 'TimeWindowCompactionStrategy',
    'compaction_window_unit': 'DAYS',
    'compaction_window_size': 1
  }}
"""
INSERT = """
INSERT INTO positions
    (day, company_id, tracker_id, measured_at, lat, lon, accuracy, speed, battery)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
SELECT = """
SELECT company_id, tracker_id, measured_at, lat, lon, accuracy, speed, battery
FROM positions WHERE tracker_id = ? AND day = ? AND measured_at >= ? AND measured_at < ?
"""
DELETE = "DELETE FROM positions WHERE tracker_id = ? AND day = ?"
AT_ONCE = 64


class InCassandra:
    @cached_property
    def cluster(self) -> Cluster:
        choice = TokenAwarePolicy(DCAwareRoundRobinPolicy(settings.CASSANDRA_DATACENTER))
        # With three copies, two have to confirm. Then one server can be down, and what was just
        # written is still found.
        profile = ExecutionProfile(
            load_balancing_policy=choice,
            consistency_level=ConsistencyLevel.LOCAL_QUORUM,
            request_timeout=10,
        )
        user = settings.CASSANDRA_USER
        auth = PlainTextAuthProvider(user, settings.CASSANDRA_PASSWORD) if user else None
        return Cluster(
            settings.CASSANDRA_HOSTS,
            auth_provider=auth,
            execution_profiles={EXEC_PROFILE_DEFAULT: profile},
            # By default it waits longer and longer, up to ten minutes, and doesn't notice when
            # Cassandra is back.
            reconnection_policy=ConstantReconnectionPolicy(delay=5, max_attempts=None),
        )

    @cached_property
    def session(self) -> Session:
        return self.cluster.connect(settings.CASSANDRA_KEYSPACE)

    @cached_property
    def insert(self) -> Any:
        return self.session.prepare(INSERT)

    @cached_property
    def select(self) -> Any:
        return self.session.prepare(SELECT)

    @cached_property
    def delete(self) -> Any:
        return self.session.prepare(DELETE)

    def prepare(self) -> None:
        """Rows expire by themselves, so this only makes sure that there's a table."""
        session = self.cluster.connect()
        copies = {"class": "NetworkTopologyStrategy"} | {
            settings.CASSANDRA_DATACENTER: settings.CASSANDRA_COPIES
        }
        session.execute(
            f"CREATE KEYSPACE IF NOT EXISTS {settings.CASSANDRA_KEYSPACE}"
            f" WITH replication = {copies}"
        )
        session.set_keyspace(settings.CASSANDRA_KEYSPACE)
        session.execute(TABLE.format(seconds=int(KEEP_FOR.total_seconds())))

    def save(self, fixes: Sequence[Fix]) -> None:
        rows = [
            (
                day_of(fix.measured_at),
                fix.company_id,
                fix.tracker_id,
                fix.measured_at,
                fix.lat,
                fix.lon,
                fix.accuracy,
                fix.speed,
                fix.battery,
            )
            for fix in fixes
        ]
        # A row with the same tracker and time replaces the old one, so repeats do no harm.
        execute_concurrent_with_args(self.session, self.insert, rows, concurrency=AT_ONCE)

    def between(self, tracker_id: int, start: datetime, end: datetime) -> list[Fix]:
        questions = [(tracker_id, day, start, end) for day in days_between(start, end)]
        answers = execute_concurrent_with_args(
            self.session, self.select, questions, concurrency=AT_ONCE
        )
        # They come back in the order of the questions, and each day is sorted already.
        return [
            Fix(company_id, tracker, moment.replace(tzinfo=UTC), *rest)
            for _, rows in answers
            for company_id, tracker, moment, *rest in rows
        ]

    def forget(self, tracker_ids: Iterable[int]) -> None:
        now = timezone.now()
        days = days_between(now - KEEP_FOR, now + timedelta(days=1))
        gone = [(tracker_id, day) for tracker_id in tracker_ids for day in days]
        execute_concurrent_with_args(self.session, self.delete, gone, concurrency=AT_ONCE)


def day_of(moment: datetime) -> date:
    return moment.astimezone(UTC).date()


def days_between(start: datetime, end: datetime) -> list[date]:
    first, last = day_of(start), day_of(end)
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]
