"""The program that pretends to be the trackers of demo companies."""

import json
from datetime import timedelta
from itertools import pairwise

import pytest
from django.utils import timezone
from hypothesis import given
from hypothesis import strategies as st

from companies.demo import create_demo_company
from companies.models import digest
from core.models import Asset, CheckOut
from core.services import return_checkout
from events.models import Event
from tracking import kafka
from tracking.geometry import Place, meters_between
from tracking.management.commands.simulate_trackers import Simulator
from tracking.models import Alert, Tracker, Zone
from tracking.pretend import DEPOTS, Pretended, Trip, demo_key, demo_trackers, is_pretended
from tracking.reports import read_report
from tracking.services import replace_key
from tracking.watching import watch

DEPOT = DEPOTS["Warehouse"]


class TestTrips:
    @given(st.integers(0, 10_000), st.booleans(), st.floats(0, 200_000))
    def test_nobody_flies(self, seed, comes_back, seconds):
        """Whatever the moment, the next ten seconds take it a believable distance further."""
        trip = Trip(seed, DEPOT, comes_back=comes_back)
        (here, speed), (there, _) = trip.at(seconds), trip.at(seconds + 10)
        assert meters_between(here, there) < 45 / 3.6 * 10 + 1
        assert 0 <= speed <= 45
        assert meters_between(here, DEPOT) < 10_000

    @given(st.integers(0, 10_000))
    def test_everyone_comes_home(self, seed):
        trip = Trip(seed, DEPOT)
        assert trip.at(0)[0] == trip.at(trip.takes)[0] == DEPOT
        assert timedelta(minutes=30) < timedelta(seconds=trip.takes) < timedelta(hours=8)
        assert all(a.ends == b.starts and a.target == b.origin for a, b in pairwise(trip.legs))

    @given(st.integers(0, 1000), st.floats(0, 100_000))
    def test_the_past_has_every_corner(self, seed, seconds):
        """With only one position a minute, the lines on the map would cut across the houses."""
        trip = Trip(seed, DEPOT)
        until = trip.next_corner(seconds)
        assert until > 0
        assert trip.leg_at(seconds) == trip.leg_at(seconds + until * 0.99)
        assert trip.leg_at(seconds) != trip.leg_at(seconds + until + 0.01)

    @given(st.integers(0, 10_000))
    def test_what_is_gone_stays_gone(self, seed):
        trip = Trip(seed, DEPOT, comes_back=False)
        place, speed = trip.at(1_000_000)
        assert speed == 0
        assert meters_between(place, DEPOT) > 4500
        # And it's outside of the depot by the time that someone notices.
        assert meters_between(trip.at(120)[0], DEPOT) > 300


@pytest.mark.django_db
class TestTheDemo:
    @pytest.fixture(autouse=True)
    def with_kafka(self, settings, monkeypatch):
        settings.KAFKA_SERVERS = "somewhere:9092"
        monkeypatch.setattr(kafka, "send", lambda topic, messages: None)

    @pytest.fixture
    def company(self):
        return create_demo_company().company

    def test_has_something_on_the_road_and_something_missing(self, company):
        [alert] = Alert.objects.all()
        assert (alert.kind, alert.asset.status) == ("taken", "AVAILABLE")
        assert Event.objects.filter(type="alert.started").count() == 1
        assert Tracker.objects.count() == 12
        assert Zone.objects.count() == 3
        vehicles = Asset.objects.filter(asset_tag__startswith="VEH", status="CHECKED_OUT")
        assert vehicles.exists()

    def test_the_tracker_agrees_with_the_story(self, company):
        """It says that the missing item is away. Otherwise the alert would end right away."""
        for tracker in demo_trackers():
            report = Pretended.of(tracker).report(timezone.now())
            place = Place(report["lat"], report["lon"])
            is_away = meters_between(DEPOTS[tracker.asset.location.name], place) > 300
            if tracker.open_alerts:
                assert is_away
            elif not tracker.asset.open_checkouts:
                assert not is_away

    def test_bringing_it_back_brings_it_back(self, company):
        tracker = next(t for t in demo_trackers() if t.asset.open_checkouts)
        assert Pretended.of(tracker).trip
        return_checkout(CheckOut.objects.get(asset=tracker.asset, returned_at=None).pk)
        tracker = next(t for t in demo_trackers() if t.pk == tracker.pk)
        assert Pretended.of(tracker).trip is None

    def test_a_new_key_makes_it_a_real_tracker(self, company):
        tracker = Tracker.objects.first()
        assert tracker.key_hash == digest(demo_key(tracker.pk))
        assert is_pretended(replace_key(tracker.pk)[0]) is False
        assert tracker.pk not in {t.pk for t in demo_trackers()}

    def test_only_demo_companies_are_pretended(self, company, settings):
        assert len(demo_trackers()) == 12
        company.erase_after = None
        company.save()
        assert demo_trackers() == []


class FakeGateway:
    """Accepts what the real one would accept, and remembers it."""

    def __init__(self):
        self.reports, self.status = [], 202

    def request(self, method, address, body, headers):
        if self.status == 202:
            _, tracker_id, _ = headers["Authorization"].removeprefix("Bearer ").split("_")
            self.reports.append((int(tracker_id), json.loads(body)["positions"]))
        return type("Answer", (), {"status": self.status})


@pytest.mark.django_db
class TestTheSimulator:
    @pytest.fixture
    def simulator(self, settings, monkeypatch):
        settings.KAFKA_SERVERS = "somewhere:9092"
        monkeypatch.setattr(kafka, "send", lambda topic, messages: None)
        create_demo_company()
        simulator = Simulator("http://gateway")
        simulator.http = FakeGateway()
        return simulator

    def test_tells_the_past_first_and_then_only_what_is_new(self, simulator):
        assert simulator.step() == 12
        first = simulator.http.reports
        assert all(len(positions) <= 400 for _, positions in first)
        reported = {tracker_id: positions for tracker_id, positions in first}
        moved = [any(p["speed"] for p in positions) for positions in reported.values()]
        assert sum(moved) >= 2, "nobody was on the road"
        simulator.http.reports = []
        assert simulator.step() == 12
        assert [len(positions) for _, positions in simulator.http.reports] == [1] * 12

    def test_starts_again_where_it_was_refused(self, simulator):
        simulator.http.status = 401
        assert simulator.step() == 0
        simulator.http.status = 202
        assert simulator.step() == 12
        assert sum(len(positions) for _, positions in simulator.http.reports) > 1000

    def test_everything_together_leaves_one_alert(self, simulator):
        """Through the same code as real positions, except for Kafka."""
        simulator.step()
        for tracker_id, positions in simulator.http.reports:
            company_id = Tracker.objects.get(pk=tracker_id).company_id
            report = {
                "version": 1,
                "tracker": tracker_id,
                "company": company_id,
                "received_at": timezone.now().isoformat(),
                "positions": positions,
            }
            for fix in read_report(json.dumps(report).encode()).fixes:
                watch([fix])
        assert [alert.kind for alert in Alert.objects.filter(ended_at=None)] == ["taken"]
        assert Alert.objects.count() == 1
