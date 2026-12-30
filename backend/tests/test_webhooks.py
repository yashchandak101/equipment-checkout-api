import json
import socket
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.utils import timezone
from kombu.exceptions import OperationalError
from standardwebhooks import Webhook, WebhookVerificationError

from core import services
from events import transport
from events.deliveries import CLAIM_FOR, MAX_ATTEMPTS, claim_due, deliver
from events.models import WebhookDelivery, WebhookEndpoint

from .factories import api, home, in_days, make_asset, make_employee, make_member
from .test_races import all_at_once

pytestmark = pytest.mark.django_db

URL = "/api/v1/webhooks/"
Status = WebhookDelivery.Status


class Receiver:
    """A small web server that remembers what it was sent."""

    def __init__(self):
        self.received, self.answers = [], []
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                receiver.received.append((dict(self.headers), body))
                self.send_response(receiver.answers.pop(0) if receiver.answers else 200)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/hooks?from=equipment"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def receiver(settings):
    settings.WEBHOOK_ALLOW_INTERNAL = True
    receiver = Receiver()
    yield receiver
    receiver.server.shutdown()
    receiver.server.server_close()


def check_out():
    return services.check_out(
        home().pk,
        asset_tag=make_asset().asset_tag,
        employee_code=make_employee().employee_code,
        due_at=in_days(2),
    )


def run_worker():
    claimed = claim_due()
    for delivery_id, claim in claimed:
        deliver(delivery_id, claim)
    return len(claimed)


def make_due():
    WebhookDelivery.objects.update(next_attempt_at=timezone.now())


class TestSending:
    def test_the_receiver_can_verify_it_with_a_standard_library(self, manager, receiver):
        secret = manager.post(URL, {"url": receiver.url}).json()["secret"]
        checkout = check_out()

        run_worker()

        [(headers, body)] = receiver.received
        event = Webhook(secret).verify(body, headers)
        assert event["type"] == "checkout.created"
        assert event["data"]["checkout_id"] == checkout.pk
        assert headers["webhook-id"] == event["id"]
        with pytest.raises(WebhookVerificationError):
            Webhook(secret).verify(body.replace(b"checkout.created", b"checkout.returned"), headers)

    def test_only_sends_the_types_an_endpoint_asked_for(self, manager, receiver):
        manager.post(URL, {"url": receiver.url, "event_types": ["checkout.returned"]})
        checkout = check_out()
        services.return_checkout(checkout.pk)

        run_worker()

        assert [json.loads(body)["type"] for _, body in receiver.received] == ["checkout.returned"]

    def test_a_disabled_endpoint_keeps_its_queue_until_it_is_enabled(self, manager, receiver):
        endpoint = manager.post(URL, {"url": receiver.url}).json()
        check_out()
        manager.patch(f"{URL}{endpoint['id']}/", {"is_active": False})
        assert run_worker() == 0

        manager.patch(f"{URL}{endpoint['id']}/", {"is_active": True})

        assert run_worker() == 1
        assert len(receiver.received) == 1

    def test_a_new_secret_replaces_the_old_one(self, manager, receiver):
        endpoint = manager.post(URL, {"url": receiver.url}).json()
        new_secret = manager.post(f"{URL}{endpoint['id']}/rotate-secret/").json()["secret"]
        check_out()
        run_worker()

        [(headers, body)] = receiver.received
        assert Webhook(new_secret).verify(body, headers)
        with pytest.raises(WebhookVerificationError):
            Webhook(endpoint["secret"]).verify(body, headers)
        assert "secret" not in manager.get(f"{URL}{endpoint['id']}/").json()


class TestFailures:
    def test_retries_later_after_an_error(self, manager, receiver):
        manager.post(URL, {"url": receiver.url})
        receiver.answers = [500]
        check_out()

        run_worker()

        delivery = WebhookDelivery.objects.get()
        assert (delivery.status, delivery.attempts) == (Status.PENDING, 1)
        assert delivery.last_error == "The endpoint answered 500."
        assert run_worker() == 0  # Not due yet.

        make_due()
        run_worker()

        delivery.refresh_from_db()
        assert (delivery.status, delivery.attempts) == (Status.DELIVERED, 2)

    def test_gives_up_in_the_end_and_can_be_sent_again(self, manager, receiver):
        manager.post(URL, {"url": receiver.url})
        receiver.answers = [503] * MAX_ATTEMPTS
        check_out()
        for _ in range(MAX_ATTEMPTS):
            make_due()
            run_worker()

        delivery = WebhookDelivery.objects.get()
        assert (delivery.status, delivery.attempts) == (Status.DEAD, MAX_ATTEMPTS)
        make_due()
        assert run_worker() == 0

        failed = manager.get("/api/v1/webhook-deliveries/?status=DEAD").json()["results"]
        manager.post(f"/api/v1/webhook-deliveries/{failed[0]['id']}/retry/")
        run_worker()

        delivery.refresh_from_db()
        assert delivery.status == Status.DELIVERED

    def test_an_endpoint_that_cannot_be_reached_counts_as_a_failure(self, manager, receiver):
        manager.post(URL, {"url": "http://127.0.0.1:1/"})
        check_out()

        run_worker()

        delivery = WebhookDelivery.objects.get()
        assert delivery.status == Status.PENDING
        assert "NewConnectionError" in delivery.last_error

    def test_another_worker_takes_over_after_a_crash(self, manager, receiver):
        manager.post(URL, {"url": receiver.url})
        check_out()
        [(delivery_id, old_claim)] = claim_due()  # This worker dies before sending.
        assert claim_due() == []

        WebhookDelivery.objects.update(next_attempt_at=timezone.now() - timedelta(seconds=1))
        [(_, new_claim)] = claim_due()
        deliver(delivery_id, new_claim)
        deliver(delivery_id, old_claim)  # It wasn't dead after all, only slow.

        assert len(receiver.received) == 1
        assert WebhookDelivery.objects.get().status == Status.DELIVERED

    def test_a_delivery_that_keeps_crashing_workers_is_given_up(self, manager, receiver):
        manager.post(URL, {"url": receiver.url})
        check_out()
        WebhookDelivery.objects.update(attempts=MAX_ATTEMPTS)

        run_worker()

        assert WebhookDelivery.objects.get().status == Status.DEAD
        assert receiver.received == []

    @pytest.mark.django_db(transaction=True)
    def test_check_outs_still_work_when_redis_is_down(self, manager, receiver, monkeypatch):
        manager.post(URL, {"url": receiver.url})
        calls = []

        def unreachable(*args, **kwargs):
            calls.append(args)
            raise OperationalError("Connection refused")

        monkeypatch.setattr("events.services.current_app.send_task", unreachable)
        member = make_member()

        for _ in range(2):
            data = {"asset_tag": make_asset().asset_tag, "due_at": in_days(2).isoformat()}
            assert api(member).post("/api/v1/checkouts/", data).status_code == 201

        assert len(calls) == 1  # The second request already knew, so it didn't wait for Redis.
        assert run_worker() == 2  # What the schedule does a few seconds later.
        assert len(receiver.received) == 2

    @pytest.mark.django_db(transaction=True)
    def test_workers_never_take_the_same_delivery(self, manager, receiver):
        manager.post(URL, {"url": receiver.url})
        for _ in range(30):
            check_out()

        batches = all_at_once([lambda: claim_due(limit=10)] * 5)

        taken = [delivery_id for batch in batches for delivery_id, _ in batch]
        assert len(taken) == len(set(taken)) == 30


class TestAddresses:
    @pytest.mark.parametrize(
        "address",
        [
            "127.0.0.1",
            "10.0.0.5",
            "169.254.169.254",
            "::1",
            "fd00::1",
            "::ffff:10.0.0.5",
            "64:ff9b::a9fe:a9fe",
            "0.0.0.0",
        ],
    )
    def test_never_sends_to_our_own_network(self, address, monkeypatch):
        # A harmless looking name can still point to an internal address.
        monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 443))])
        WebhookEndpoint.objects.create(company=home(), url="https://innocent.example/")
        check_out()

        run_worker()

        delivery = WebhookDelivery.objects.get()
        assert delivery.status == Status.DEAD
        assert delivery.last_error == "innocent.example isn't a public address"

    def test_connects_to_the_address_it_checked(self, monkeypatch):
        """The DNS answer changes right after the check. We must not look it up again."""
        answers = ["93.184.215.14", "10.0.0.5"]
        monkeypatch.setattr(
            socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (answers.pop(0), 443))]
        )
        connected_to = {}

        class FakePool:
            def __init__(self, host, port, **options):
                connected_to.update(host=host, **options)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def request(self, method, path, **options):
                connected_to.update(headers=options["headers"], redirect=options["redirect"])
                return type("Response", (), {"status": 200})()

        monkeypatch.setattr(transport, "HTTPSConnectionPool", FakePool)

        assert transport.post("https://innocent.example/hook", b"{}", {}) == 200
        assert connected_to["host"] == "93.184.215.14"
        assert connected_to["server_hostname"] == "innocent.example"
        assert connected_to["headers"]["Host"] == "innocent.example"
        assert connected_to["redirect"] is False

    @pytest.mark.parametrize(
        "url",
        [
            "http://shop.example/",
            "https://me:secret@shop.example/",
            "https:///no-host",
            "https://shop.example:port/",
            "ftp://shop.example/",
            "not an address",
        ],
    )
    def test_refuses_an_unsafe_or_broken_address(self, manager, url):
        response = manager.post(URL, {"url": url})
        assert response.status_code == 400
        assert "url" in response.json()["errors"]

    def test_accepts_a_local_name_when_that_is_turned_on(self, manager, settings):
        settings.WEBHOOK_ALLOW_INTERNAL = True
        assert manager.post(URL, {"url": "http://receiver:9000/"}).status_code == 201


def test_addresses_are_listed_without_their_secrets(manager):
    created = manager.post(URL, {"url": "https://shop.example/"}).json()

    [listed] = manager.get(URL).json()["results"]

    assert listed["id"] == created["id"]
    assert "secret" not in listed


def test_only_managers_can_manage_webhooks():
    member = api(make_member())
    assert member.get(URL).status_code == 403
    assert member.post(URL, {"url": "https://shop.example/"}).status_code == 403
    assert member.get("/api/v1/webhook-deliveries/").status_code == 403


def test_a_claim_lasts_longer_than_one_attempt_can_take():
    assert CLAIM_FOR.total_seconds() > transport.TIMEOUT.connect_timeout + 5 + 30
