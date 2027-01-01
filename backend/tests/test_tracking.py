"""Trackers, from the gateway's messages to the map."""

import json
import threading
import time
from contextlib import contextmanager
from datetime import timedelta
from uuid import uuid4

import pytest
from confluent_kafka import Consumer, TopicPartition
from django.core.management import CommandError, call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from companies.erase import erase_company
from core.models import CheckOut
from events.models import Event
from tracking import consumer as consuming
from tracking import kafka, watching
from tracking.consumer import Worker
from tracking.history import Fix
from tracking.history.postgresql import InPostgresql
from tracking.management.commands import prepare_tracking
from tracking.metrics import LAG
from tracking.models import Alert, Position, Tracker, Whereabouts, Zone
from tracking.reports import Unreadable, read_report
from tracking.services import add_tracker, replace_key, switch
from tracking.tasks import find_silent_trackers, tell_gateways
from tracking.tracks import track_of
from tracking.watching import watch

from .factories import api, home, make_asset, make_company, make_manager, make_member

pytestmark = pytest.mark.django_db
INDORE = (22.7196, 75.8577)
FAR = (22.8196, 75.8577)  # 11 kilometers north.


@pytest.fixture(autouse=True)
def quiet_kafka(monkeypatch, settings):
    """Remembers what would be sent. Only the tests at the end need a real one."""
    settings.KAFKA_SERVERS = "somewhere:9092"
    sent = []
    monkeypatch.setattr(kafka, "send", lambda topic, messages: sent.extend(messages))
    watching._last_told.clear()
    return sent


@pytest.fixture
def van():
    return make_asset(asset_tag="VAN-1", name="Van")


@pytest.fixture
def tracker(van):
    return add_tracker(van)[0]


@pytest.fixture
def base():
    return Zone.objects.create(
        company=home(), name="Office", kind=Zone.Kind.HOME, lat=22.7196, lon=75.8577, radius=500
    )


def fix(tracker, place, ago=0, **more):
    moment = timezone.now() - timedelta(seconds=ago)
    return Fix(tracker.company_id, tracker.pk, moment, *place, **more)


def open_alerts():
    return set(Alert.objects.filter(ended_at=None).values_list("kind", flat=True))


def check_out(asset, employee=None):
    due = timezone.now() + timedelta(days=1)
    manager = make_manager()
    answer = api(manager).post(
        "/api/v1/checkouts/", {"asset_tag": asset.asset_tag, "due_at": due.isoformat()}
    )
    assert answer.status_code == 201, answer.json()
    return CheckOut.objects.get(pk=answer.json()["id"])


class TestPins:
    def test_the_newest_position_wins_in_any_order(self, tracker):
        watch([fix(tracker, INDORE, ago=30, battery=80), fix(tracker, FAR, ago=60)])
        watch([fix(tracker, FAR, ago=90)])
        pin = Whereabouts.objects.get()
        assert ((pin.lat, pin.lon), pin.battery) == (INDORE, 80)
        watch([fix(tracker, FAR, ago=10)])
        pin.refresh_from_db()
        # It didn't mention the battery this time, so we keep what we know.
        assert ((pin.lat, pin.lon), pin.battery) == (FAR, 80)

    def test_a_tracker_that_is_off_or_unknown_or_of_someone_else_moves_nothing(self, tracker):
        other = make_company()
        now = timezone.now()
        switch(tracker.pk, on=False)
        watch([fix(tracker, INDORE), Fix(home().pk, 999_999, now, *INDORE)])
        switch(tracker.pk, on=True)
        watch([Fix(other.pk, tracker.pk, now, *INDORE)])
        assert not Whereabouts.objects.exists()

    def test_doing_it_twice_does_no_harm(self, tracker, base):
        fixes = [fix(tracker, FAR, ago=5)]
        for _ in range(4):
            watch(fixes)
        assert Whereabouts.objects.get().taken == 1
        assert open_alerts() == set()

    def test_many_trackers_cost_as_many_queries_as_one(self, base, django_assert_num_queries):
        """Or the map falls behind as soon as there are a few thousand of them."""
        trackers = [add_tracker(make_asset())[0] for _ in range(20)]
        watch([fix(tracker, INDORE, ago=5) for tracker in trackers])
        with CaptureQueriesContext(connection) as one:
            watch([fix(trackers[0], INDORE, ago=4)])
        with django_assert_num_queries(len(one)):
            watch([fix(tracker, INDORE) for tracker in trackers])

    def test_open_maps_hear_it_once_a_second_at_most(self, tracker, monkeypatch):
        told = []

        class Pipe:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def publish(self, channel, message):
                told.append((channel, json.loads(message)))

            def execute(self):
                pass

        monkeypatch.setattr(watching.client, "pipeline", lambda **_: Pipe())
        for ago in (30, 20, 10):
            watch([fix(tracker, INDORE, ago=ago)])
        # The message doesn't say where anything is. Everyone in the company gets it.
        assert told == [(f"live:{home().pk}", {"type": "trackers.moved"})]


class TestAlerts:
    def test_a_van_that_leaves_without_a_check_out(self, tracker, base, van):
        watch([fix(tracker, FAR, ago=20)])
        assert open_alerts() == set()
        watch([fix(tracker, FAR, ago=10)])
        assert open_alerts() == {"taken"}
        watch([fix(tracker, FAR, ago=5)])
        assert Alert.objects.count() == 1
        [event] = Event.objects.filter(type="alert.started")
        assert (event.asset_id, event.data["alert"]) == (van.pk, "taken")

        watch([fix(tracker, INDORE, ago=1)])
        assert open_alerts() == set()
        assert Event.objects.filter(type="alert.ended").count() == 1

    def test_checking_it_out_ends_the_alert_with_the_next_position(self, tracker, base, van):
        watch([fix(tracker, FAR, ago=20)])
        watch([fix(tracker, FAR, ago=10)])
        check_out(van)
        watch([fix(tracker, FAR, ago=5)])
        assert open_alerts() == set()

    def test_old_news_raises_no_alarm(self, tracker, base):
        """The van was away an hour ago, when someone had it. The tracker only had no signal."""
        watch([fix(tracker, FAR, ago=3600)])
        watch([fix(tracker, FAR, ago=3000)])
        assert Whereabouts.objects.get().lat == FAR[0]
        assert open_alerts() == set()

    def test_leaving_the_area_where_it_is_allowed(self, tracker, van):
        Zone.objects.create(
            company=home(), name="City", kind="limit", lat=INDORE[0], lon=INDORE[1], radius=5000
        )
        check_out(van)
        watch([fix(tracker, FAR, ago=20)])
        watch([fix(tracker, FAR, ago=10)])
        assert open_alerts() == {"too_far"}

    def test_zones_of_other_companies_mean_nothing_here(self, tracker):
        Zone.objects.create(
            company=make_company(), name="Elsewhere", kind="home", lat=0, lon=0, radius=100
        )
        watch([fix(tracker, FAR, ago=20)])
        watch([fix(tracker, FAR, ago=10)])
        assert open_alerts() == set()

    def test_silence_only_matters_when_someone_has_it(self, tracker, van):
        watch([fix(tracker, INDORE, ago=3600)])
        find_silent_trackers()
        assert open_alerts() == set()
        check_out(van)
        find_silent_trackers()
        find_silent_trackers()
        assert open_alerts() == {"silent"}
        assert Event.objects.filter(type="alert.started").count() == 1
        watch([fix(tracker, INDORE)])
        assert open_alerts() == set()

    def test_silence_is_noticed_every_time(self, tracker, van):
        """Also when an earlier silence is over, and something else is wrong right now."""
        check_out(van)
        watch([fix(tracker, INDORE, ago=7200)])
        find_silent_trackers()
        watch([fix(tracker, INDORE, ago=7100, battery=5)])
        watch([fix(tracker, INDORE, ago=1, battery=5)])
        assert open_alerts() == {"battery"}
        Whereabouts.objects.update(measured_at=timezone.now() - timedelta(hours=1))
        find_silent_trackers()
        assert open_alerts() == {"battery", "silent"}

    def test_switching_the_tracker_off_ends_its_alerts(self, tracker, base):
        watch([fix(tracker, FAR, ago=20)])
        watch([fix(tracker, FAR, ago=10)])
        switch(tracker.pk, on=False)
        assert open_alerts() == set()


class TestTellingTheGateways:
    def test_they_hear_about_every_change_once(self, tracker, quiet_kafka):
        tell_gateways()
        tell_gateways()
        [(key, content)] = quiet_kafka
        assert key == str(tracker.pk)
        assert content == {
            "id": tracker.pk,
            "company": tracker.company_id,
            "key_hash": tracker.key_hash,
        }
        quiet_kafka.clear()
        replace_key(tracker.pk)
        tell_gateways()
        switch(tracker.pk, on=False)
        tell_gateways()
        [(_, newer), (_, gone)] = quiet_kafka
        assert newer["key_hash"] != content["key_hash"]
        assert gone is None

    def test_a_change_while_kafka_works_is_sent_next_time(self, tracker, monkeypatch):
        def someone_changes_it(topic, messages):
            Tracker.objects.filter(pk=tracker.pk).update(key_hash="f" * 64, is_announced=False)

        monkeypatch.setattr(kafka, "send", someone_changes_it)
        tell_gateways()
        assert Tracker.objects.get().is_announced is False

    def test_when_kafka_is_down_it_waits(self, tracker, monkeypatch):
        def fail(topic, messages):
            raise kafka.NotSent("nobody there")

        monkeypatch.setattr(kafka, "send", fail)
        tell_gateways()
        assert Tracker.objects.get().is_announced is False

    def test_a_company_that_leaves_takes_its_trackers_along(self, tracker, quiet_kafka):
        store = InPostgresql()
        store.prepare()
        store.save([fix(tracker, INDORE)])
        company_id = home().pk
        erase_company(company_id)
        assert (str(tracker.pk), None) in quiet_kafka
        assert not Position.objects.filter(company_id=company_id).exists()


class TestTheMap:
    @pytest.fixture
    def manager(self):
        return api(make_manager())

    def test_shows_where_things_are_and_who_has_them(self, manager, tracker, base, van):
        assert manager.get("/api/v1/map/").json()["pins"] == []
        watch([fix(tracker, INDORE, speed=12.5, battery=70)])
        [pin] = manager.get("/api/v1/map/").json()["pins"]
        assert (pin["asset_tag"], pin["lat"], pin["battery"]) == ("VAN-1", INDORE[0], 70)
        assert pin["holder_name"] is None
        checkout = check_out(van)
        [pin] = manager.get("/api/v1/map/").json()["pins"]
        assert pin["holder_name"] == checkout.employee.full_name
        assert manager.get("/api/v1/map/").json()["zones"][0]["name"] == "Office"

    def test_is_quick_with_many_items(self, manager, django_assert_max_num_queries):
        for number in range(12):
            tracker, _ = add_tracker(make_asset(asset_tag=f"T-{number}"))
            watch([fix(tracker, INDORE)])
        with django_assert_max_num_queries(12):
            assert len(manager.get("/api/v1/map/").json()["pins"]) == 12

    def test_is_only_for_those_who_may_track(self, tracker):
        member = api(make_member())
        for path in ("map/", "trackers/", "zones/", "alerts/", f"trackers/{tracker.pk}/track/"):
            assert member.get(f"/api/v1/{path}").status_code == 403

    def test_a_key_is_shown_once(self, manager, van):
        answer = manager.post("/api/v1/trackers/", {"asset_tag": "VAN-1"})
        assert answer.status_code == 201
        tracker = answer.json()
        assert tracker["key"].startswith(f"ktr_{tracker['id']}_")
        assert tracker["address"].endswith("/v1/positions")
        again = manager.get(f"/api/v1/trackers/{tracker['id']}/").json()
        assert "key" not in again
        second = manager.post("/api/v1/trackers/", {"asset_tag": "VAN-1"})
        assert (second.status_code, second.json()["code"]) == (409, "already_tracked")

        newer = manager.post(f"/api/v1/trackers/{tracker['id']}/new-key/").json()
        assert newer["key"] != tracker["key"]

    def test_an_item_can_get_another_tracker_once_the_first_is_off(self, manager, tracker, van):
        off = manager.patch(f"/api/v1/trackers/{tracker.pk}/", {"is_active": False})
        assert off.json()["is_active"] is False
        assert manager.post("/api/v1/trackers/", {"asset_tag": "VAN-1"}).status_code == 201
        back_on = manager.patch(f"/api/v1/trackers/{tracker.pk}/", {"is_active": True})
        assert back_on.json()["code"] == "already_tracked"

    def test_without_kafka_there_are_no_trackers(self, manager, van, settings):
        settings.KAFKA_SERVERS = ""
        answer = manager.post("/api/v1/trackers/", {"asset_tag": "VAN-1"})
        assert (answer.status_code, answer.json()["code"]) == (503, "no_tracking")
        assert manager.get("/api/v1/me/").json()["has_tracking"] is False

    def test_zones_can_be_drawn_and_moved(self, manager):
        zone = {"name": "Office", "kind": "home", "lat": 22.7, "lon": 75.8, "radius": 300}
        created = manager.post("/api/v1/zones/", zone)
        assert created.status_code == 201
        pk = created.json()["id"]
        assert manager.patch(f"/api/v1/zones/{pk}/", {"radius": 400}).json()["radius"] == 400
        assert manager.post("/api/v1/zones/", zone).json()["code"] == "name_taken"
        assert manager.post("/api/v1/zones/", {**zone, "name": "X", "lat": 91}).status_code == 400
        assert manager.delete(f"/api/v1/zones/{pk}/").status_code == 204

    def test_the_first_one_who_looks_at_an_alert_is_remembered(self, tracker, base):
        watch([fix(tracker, FAR, ago=20)])
        watch([fix(tracker, FAR, ago=10)])
        first, second = make_manager(full_name="First"), make_manager(full_name="Second")
        [alert] = api(first).get("/api/v1/alerts/?is_open=true").json()["results"]
        for person in (first, second):
            seen = api(person).post(f"/api/v1/alerts/{alert['id']}/seen/").json()
            assert seen["seen_by"] == "First"
        assert api(first).get("/api/v1/alerts/?is_open=false").json()["results"] == []


class TestHistory:
    """The same for PostgreSQL and, on GitHub, for Cassandra."""

    @pytest.fixture(params=["postgresql", "cassandra"])
    def store(self, request, settings, monkeypatch):
        if request.param == "postgresql":
            store = InPostgresql()
        elif settings.CASSANDRA_HOSTS_FOR_TESTS:
            from tracking.history.cassandra import InCassandra

            settings.CASSANDRA_HOSTS = settings.CASSANDRA_HOSTS_FOR_TESTS
            settings.CASSANDRA_COPIES = 1
            settings.CASSANDRA_KEYSPACE = "kitroom_test"
            store = InCassandra()
        else:
            pytest.skip("Set CASSANDRA_HOSTS to a running Cassandra.")
        store.prepare()
        monkeypatch.setattr("tracking.views.history", lambda: store)
        monkeypatch.setattr("tracking.services.history", lambda: store)
        yield store
        store.forget(Tracker.objects.values_list("pk", flat=True))

    def test_gives_back_what_it_got_in_order(self, store, tracker):
        now = timezone.now().replace(microsecond=0)
        fixes = [
            Fix(home().pk, tracker.pk, now - timedelta(hours=n), 22.5, 75.5, 5.0, None, 50)
            for n in range(60)
        ]
        store.save(fixes)
        store.save(fixes[:10])  # Kafka gave them to us twice.
        since = now - timedelta(hours=50)
        found = store.between(tracker.pk, since, now)
        assert found == sorted(fixes[1:51], key=lambda fix: fix.measured_at)
        assert store.between(tracker.pk + 1, since, now) == []

    def test_forgets_a_company_that_leaves(self, store, tracker):
        store.save([fix(tracker, INDORE, ago=60), fix(tracker, INDORE, ago=100_000)])
        store.forget([tracker.pk])
        now = timezone.now()
        assert store.between(tracker.pk, now - timedelta(days=5), now) == []

    def test_a_trip_becomes_a_line(self, store, tracker):
        store.save(
            [fix(tracker, (22.70 + n / 1000, 75.85), ago=3000 - 30 * n) for n in range(100)]
            # Not in the same millisecond as another one. Cassandra would only keep the last.
            + [fix(tracker, (25.0, 80.0), ago=1515, accuracy=5000.0)]
        )
        track = api(make_manager()).get(f"/api/v1/trackers/{tracker.pk}/track/").json()
        assert track["measured"] == 101
        assert track["kilometers"] == pytest.approx(11.0, abs=0.1)
        assert {point["lon"] for point in track["points"]} == {75.85}

    def test_a_trip_can_only_be_so_long(self, store, tracker):
        manager = api(make_manager())
        address = f"/api/v1/trackers/{tracker.pk}/track/"
        too_long = manager.get(address, {"since": "2026-01-01T00:00:00Z"})
        backwards = manager.get(
            address, {"since": "2026-01-02T00:00:00Z", "until": "2026-01-01T00:00:00Z"}
        )
        assert too_long.json()["code"] == backwards.json()["code"] == "invalid_period"


class TestDays:
    """How PostgreSQL's table is cut into days."""

    def test_there_is_room_for_late_and_early_positions(self, tracker):
        store = InPostgresql()
        store.prepare()
        store.prepare()  # Every day, and with every deploy.
        today = timezone.now().date()
        assert store.days() >= {today - timedelta(days=8), today, today + timedelta(days=3)}

    def test_old_days_disappear_as_a_whole(self, tracker):
        store = InPostgresql()
        store.prepare()
        old = (timezone.now() - timedelta(days=100)).date()
        store._add(old)
        assert old in store.days()
        store.prepare()
        assert old not in store.days()

    def test_one_day_can_not_be_read_past_the_policy(self, tracker):
        """The policy belongs to the whole table. Without this, a part of it would be open."""
        store = InPostgresql()
        store.prepare()
        store.save([fix(tracker, INDORE)])
        name = f"tracking_position_{timezone.now().astimezone(tz=None):%Y%m%d}"
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM tracking_position")
            assert cursor.fetchone()[0] == 1
            cursor.execute(
                "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class"
                " WHERE relname LIKE 'tracking_position_2%' AND relkind = 'r'"
            )
            parts = cursor.fetchall()
        assert len(parts) >= 12
        assert all(on and forced for _, on, forced in parts), name

    def test_a_long_trip_is_thinned_out(self, tracker):
        now = timezone.now()
        fixes = [
            Fix(1, 1, now + timedelta(seconds=n), 22 + (n % 7) / 1000, 75 + n / 10_000)
            for n in range(20_000)
        ]
        track = track_of(fixes)
        assert (track.measured, len(track.points)) == (20_000, 500)
        assert (track.points[0], track.points[-1]) == (fixes[0], fixes[-1])
        assert track_of([]).points == []


class TestPreparing:
    def test_waits_for_a_kafka_that_is_still_starting(self, monkeypatch, capsys):
        tries = []

        def slow_start(copies):
            tries.append(copies)
            if len(tries) < 3:
                raise OSError("nobody there")
            return ["positions.v1"]

        monkeypatch.setattr(prepare_tracking, "PAUSE", 0)
        monkeypatch.setattr(kafka, "create_topics", slow_start)
        call_command("prepare_tracking")
        assert len(tries) == 3
        assert "New topics: positions.v1" in capsys.readouterr().out

    def test_a_new_kafka_hears_about_every_tracker_again(self, tracker, monkeypatch, quiet_kafka):
        tell_gateways()
        quiet_kafka.clear()
        monkeypatch.setattr(kafka, "create_topics", lambda copies: [])
        call_command("prepare_tracking")
        tell_gateways()
        assert quiet_kafka == []
        monkeypatch.setattr(kafka, "create_topics", lambda copies: [kafka.TRACKERS])
        call_command("prepare_tracking")
        tell_gateways()
        assert [key for key, _ in quiet_kafka] == [str(tracker.pk)]

    def test_after_a_backup_was_restored_every_tracker_is_told_again(
        self, tracker, monkeypatch, quiet_kafka
    ):
        tell_gateways()
        quiet_kafka.clear()
        monkeypatch.setattr(kafka, "create_topics", lambda copies: [])
        call_command("prepare_tracking", "--again")
        tell_gateways()
        assert [key for key, _ in quiet_kafka] == [str(tracker.pk)]

    def test_gives_up_and_says_why(self, monkeypatch):
        def fail(copies):
            raise OSError("nobody there")

        monkeypatch.setattr(kafka, "create_topics", fail)
        with pytest.raises(CommandError, match="Kafka isn't ready: nobody there"):
            call_command("prepare_tracking", wait=-1)

    def test_has_nothing_to_do_without_kafka(self, settings, capsys):
        settings.KAFKA_SERVERS = ""
        call_command("prepare_tracking")
        assert "nothing to prepare" in capsys.readouterr().out


def message_of(tracker, place, ago=0, **more):
    now = timezone.now()
    return {
        "version": 1,
        "tracker": tracker.pk,
        "company": tracker.company_id,
        "received_at": now.isoformat(),
        "positions": [
            {
                "at": (now - timedelta(seconds=ago)).isoformat(),
                "lat": place[0],
                "lon": place[1],
                **more,
            }
        ],
    }


class TestReadingReports:
    def test_what_the_gateway_writes(self):
        """The same text as in the gateway's own test, so both stay in step."""
        report = read_report(
            b'{"version":1,"tracker":12,"company":3,"received_at":"2027-01-10T12:00:00.5Z",'
            b'"positions":[{"at":"2027-01-10T11:59:58Z","lat":22.7,"lon":75.8,"battery":80}]}'
        )
        [fix] = report.fixes
        assert (fix.company_id, fix.tracker_id, fix.lat, fix.battery) == (3, 12, 22.7, 80)
        assert (fix.speed, fix.accuracy) == (None, None)
        assert report.received_at.microsecond == 500_000

    def test_whole_numbers_become_decimal_ones(self):
        """Otherwise one tracker that rounds its speed would stop everyone's positions."""
        report = read_report(
            b'{"version":1,"tracker":12,"company":3,"received_at":"2027-01-10T12:00:00Z",'
            b'"positions":[{"at":"2027-01-10T11:59:58Z","lat":22,"lon":75,"speed":5}]}'
        )
        [fix] = report.fixes
        assert [type(value) for value in (fix.lat, fix.lon, fix.speed)] == [float] * 3

    @pytest.mark.parametrize(
        "text", [None, b"", b"[]", b"{}", b'{"version":2}', b'{"version":1,"tracker":"x"}', b"\xff"]
    )
    def test_anything_else_is_unreadable(self, text):
        with pytest.raises(Unreadable):
            read_report(text)


class FakeMessage:
    def __init__(self, value, key=b"1"):
        self._value, self._key = value, key

    def error(self):
        return None

    def value(self):
        return self._value

    def key(self):
        return self._key

    def headers(self):
        return [("traceparent", b"00-" + b"1" * 32 + b"-" + b"1" * 16 + b"-01"), ("empty", None)]


class TestTheConsumer:
    def test_tries_again_until_it_works(self, tracker, monkeypatch):
        monkeypatch.setattr(consuming, "PATIENCE", [0, 0, 0])
        tries = []

        def fails_twice(fixes):
            tries.append(fixes)
            if len(tries) < 3:
                raise OSError("Cassandra is away")

        worker = Worker("map", threading.Event())
        worker.job = fails_twice
        message = FakeMessage(json.dumps(message_of(tracker, INDORE)).encode())
        assert worker.handle([message]) is True
        assert len(tries) == 3

    def test_waits_for_hours_if_it_has_to(self, tracker, monkeypatch):
        monkeypatch.setattr(consuming, "PATIENCE", [1, 2, 30])
        waits = []
        worker = Worker("map", threading.Event())
        monkeypatch.setattr(worker, "rest", waits.append)

        def works_after_an_hour(fixes):
            if sum(waits) < 3600:
                raise OSError("Cassandra is away")

        worker.job = works_after_an_hour
        message = FakeMessage(json.dumps(message_of(tracker, INDORE)).encode())
        assert worker.handle([message]) is True
        assert waits[:5] == [1, 2, 30, 30, 30]

    def test_stops_at_once_when_asked_to(self, tracker):
        stop = threading.Event()
        worker = Worker("map", stop)

        def fail(fixes):
            stop.set()
            raise OSError

        worker.job = fail
        message = FakeMessage(json.dumps(message_of(tracker, INDORE)).encode())
        # Nothing was saved, so Kafka has to give it to someone else.
        assert worker.handle([message]) is False

    def test_what_nobody_can_read_is_put_aside(self, tracker, quiet_kafka):
        done = []
        for job in ("map", "history"):
            worker = Worker(job, threading.Event())
            worker.job = done.append
            good = FakeMessage(json.dumps(message_of(tracker, INDORE)).encode())
            assert worker.handle([FakeMessage(b"nonsense", b"7"), good]) is True
        assert len(done) == 2
        assert quiet_kafka == [("7", b"nonsense")]


@pytest.fixture
def topic(settings, monkeypatch):
    """A new topic in a Kafka that's really there."""
    if not settings.KAFKA_SERVERS_FOR_TESTS:
        pytest.skip("Set KAFKA_SERVERS to a running Kafka.")
    monkeypatch.undo()
    settings.KAFKA_SERVERS = settings.KAFKA_SERVERS_FOR_TESTS
    name = f"positions.test-{uuid4()}"
    monkeypatch.setattr(consuming.kafka, "POSITIONS", name)
    monkeypatch.setitem(kafka.PARTITIONS, name, 2)
    monkeypatch.setitem(kafka.SETTINGS, name, {})
    kafka.create_topics()
    return name


@contextmanager
def running(worker):
    thread = threading.Thread(target=worker.run)
    thread.start()
    try:
        yield
    finally:
        worker.stop.set()
        thread.join(timeout=20)


def wait_until(check):
    for _ in range(200):
        if check():
            return True
        time.sleep(0.1)
    return False


@pytest.mark.django_db(transaction=True)
class TestWithARealKafka:
    def test_from_the_topic_to_the_map(self, topic, van):
        tracker, _ = add_tracker(van)
        reports = [message_of(tracker, INDORE, ago=n) for n in range(5, 0, -1)]
        kafka.send(topic, [(str(tracker.pk), report) for report in reports])

        with running(Worker("map", threading.Event())):
            assert wait_until(Whereabouts.objects.exists)

        assert Whereabouts.objects.get().tracker_id == tracker.pk
        # It remembered how far it got, so nobody does this again.
        same_group = Consumer(kafka.connection() | {"group.id": "kitroom-map"})
        places = same_group.committed([TopicPartition(topic, n) for n in range(2)], timeout=10)
        assert sum(place.offset for place in places if place.offset > 0) == 5
        same_group.close()

    def test_counts_what_waits_while_the_work_fails(self, topic, monkeypatch, van):
        monkeypatch.setattr(consuming, "PATIENCE", [0.2])
        monkeypatch.setattr(consuming, "COUNT_EVERY", 0.1)
        tracker, _ = add_tracker(van)
        is_back, done = threading.Event(), []

        def save(fixes):
            if not is_back.is_set():
                raise OSError("Cassandra is away")
            done.extend(fixes)

        def waiting():
            numbers = [sample for metric in LAG.collect() for sample in metric.samples]
            return sum(n.value for n in numbers if n.labels["reader"] == "history")

        def report():
            kafka.send(topic, [(str(tracker.pk), message_of(tracker, INDORE))])

        worker = Worker("history", threading.Event())
        worker.job = save
        report()
        with running(worker):
            assert wait_until(lambda: waiting() == 1)
            # It has its hands full, and still hears about the next ones.
            report()
            report()
            assert wait_until(lambda: waiting() == 3)
            assert done == []
            is_back.set()
            assert wait_until(lambda: waiting() == 0)
        assert len(done) == 3
