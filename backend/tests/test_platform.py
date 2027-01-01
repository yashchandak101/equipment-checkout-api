import json
import logging
import socket
import threading
import time

import pytest
from celery import current_app
from django.core.cache import cache
from django.core.management import call_command
from django.db import OperationalError, connection, transaction
from kombu.exceptions import OperationalError as QueueError

from common.logs import JsonFormatter
from companies.tenancy import for_all_companies
from core.models import Asset, CheckOut

from .factories import api, in_days, make_asset, make_checkout, make_member
from .test_races import all_at_once

pytestmark = pytest.mark.django_db


class TestSignIn:
    def sign_in(self, member, password="a-long-test-password", **headers):
        data = {"email": member.email, "password": password}
        return api(None).post("/api/v1/auth/token/", data, headers=headers)

    def test_the_token_works(self):
        member = make_member()
        access = self.sign_in(member).json()["access"]

        response = api(None).get("/api/v1/assets/", headers={"Authorization": f"Bearer {access}"})

        assert response.status_code == 200

    def test_a_refresh_token_works_once(self):
        refresh = {"refresh": self.sign_in(make_member()).json()["refresh"]}

        assert api(None).post("/api/v1/auth/token/refresh/", refresh).status_code == 200
        cache.clear()  # Twenty seconds later.
        second = api(None).post("/api/v1/auth/token/refresh/", refresh)

        assert second.status_code == 401
        assert second.json()["code"] == "token_not_valid"

    @pytest.mark.django_db(transaction=True)
    def test_ten_tabs_refresh_at_the_same_moment(self):
        refresh = {"refresh": self.sign_in(make_member()).json()["refresh"]}

        answers = all_at_once([lambda: api(None).post("/api/v1/auth/token/refresh/", refresh)] * 10)

        assert {a.status_code for a in answers} == {200}
        assert len({a.json()["refresh"] for a in answers}) == 1

    def test_guessing_passwords_is_slowed_down(self):
        member = make_member()
        # A made-up X-Forwarded-For must not count as a different visitor.
        statuses = [
            self.sign_in(member, "wrong", **{"X-Forwarded-For": f"203.0.113.{n}"}).status_code
            for n in range(11)
        ]
        assert statuses == [401] * 10 + [429]


class TestRateLimits:
    def test_check_outs_have_their_own_limit(self):
        member = api(make_member())
        data = {"asset_tag": "NO-SUCH", "due_at": in_days(1).isoformat()}

        responses = [member.post("/api/v1/checkouts/", data) for _ in range(21)]

        assert [r.status_code for r in responses] == [404] * 20 + [429]
        wait = int(responses[-1].headers["Retry-After"])
        assert wait > 0
        assert responses[-1].json()["detail"].endswith(f"try again in {wait} seconds.")
        assert member.get("/api/v1/checkouts/").status_code == 200

    def test_nobody_is_locked_out_when_redis_is_down(self, settings):
        cache = settings.CACHES["default"] | {"LOCATION": "redis://localhost:1/0"}
        settings.CACHES = {"default": cache}

        assert api(make_member()).get("/api/v1/assets/").status_code == 200


class TestFrozenRedis:
    """A server that accepts connections and never answers is worse than one that is down."""

    @pytest.fixture
    def frozen_url(self):
        with socket.create_server(("127.0.0.1", 0)) as server:
            yield f"redis://127.0.0.1:{server.getsockname()[1]}/0"

    def test_only_the_first_request_waits(self, settings, frozen_url):
        settings.CACHES = {"default": settings.CACHES["default"] | {"LOCATION": frozen_url}}
        member = api(make_member())
        waits = []
        for _ in range(3):
            started = time.monotonic()
            assert member.get("/api/v1/assets/").status_code == 200
            waits.append(time.monotonic() - started)

        assert waits[0] < 2
        assert max(waits[1:]) < 0.3

    def test_waking_a_worker_gives_up_quickly(self, frozen_url):
        outcome = []

        def wake():
            connection = current_app.connection_for_write(frozen_url)
            try:
                current_app.send_task("any.task", connection=connection, retry=False)
            except QueueError as error:
                outcome.append(error)

        # In a thread, so that this test fails instead of hanging if the timeout is missing.
        thread = threading.Thread(target=wake, daemon=True)
        thread.start()
        thread.join(timeout=5)

        assert len(outcome) == 1


class TestErrors:
    def test_every_error_has_the_same_shape(self, manager):
        errors = [
            manager.get("/api/v1/nothing-here/"),
            manager.get("/api/v1/checkouts/999999/"),
            manager.delete("/api/v1/checkouts/"),
            manager.post("/api/v1/checkouts/", {}),
        ]
        assert [e.status_code for e in errors] == [404, 404, 405, 400]
        for error in errors:
            assert error.headers["Content-Type"] == "application/problem+json"
            assert {"title", "status", "code", "detail"} <= set(error.json())
        assert set(errors[-1].json()["errors"]) == {"asset_tag", "due_at"}

    def test_a_crash_is_logged_in_full_but_not_shown(self, monkeypatch, caplog):
        def crash(*args, **kwargs):
            raise RuntimeError("a bug with private details")

        monkeypatch.setattr("core.services.check_out", crash)
        client = api(make_member())
        client.raise_request_exception = False

        data = {"asset_tag": "CAM-1", "due_at": in_days(1).isoformat()}
        response = client.post("/api/v1/checkouts/", data)

        assert response.status_code == 500
        assert response.json()["code"] == "server_error"
        assert "private details" not in response.content.decode()
        assert "RuntimeError: a bug with private details" in caplog.text

    @pytest.mark.django_db(transaction=True)
    def test_a_long_wait_for_a_lock_becomes_try_again(self):
        asset, member = make_asset(), make_member()
        locked, done = threading.Event(), threading.Event()

        def hold_the_lock():
            with for_all_companies(), transaction.atomic():
                Asset.objects.select_for_update().get(pk=asset.pk)
                locked.set()
                done.wait(timeout=10)
            connection.close()

        holder = threading.Thread(target=hold_the_lock)
        holder.start()
        locked.wait(timeout=10)
        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout = '100ms'")
        try:
            response = api(member).post(
                "/api/v1/checkouts/",
                {"asset_tag": asset.asset_tag, "due_at": in_days(1).isoformat()},
            )
        finally:
            done.set()
            holder.join()
            # The request gave its impatient connection back to the pool. Without this, some
            # later test gets it.
            connection.close()
            connection.close_pool()

        assert response.status_code == 503
        assert response.json()["code"] == "busy"
        assert response.headers["Retry-After"] == "1"
        assert CheckOut.objects.count() == 0


class TestHealth:
    def test_live_and_ready(self):
        assert api(None).get("/api/v1/health/live/").json() == {"status": "ok"}
        ready = api(None).get("/api/v1/health/ready/")
        assert ready.json() == {"status": "ok", "database": "ok", "redis": "ok"}

    def test_not_ready_without_the_database_and_says_nothing_private(self, monkeypatch):
        def refuse(*args, **kwargs):
            raise OperationalError("could not connect to db-prod-1.internal")

        with monkeypatch.context() as patched:
            patched.setattr("common.health.connection.cursor", refuse)
            response = api(None).get("/api/v1/health/ready/")

        assert response.status_code == 503
        assert "db-prod-1" not in response.content.decode()

    def test_still_ready_without_redis(self, settings):
        cache = settings.CACHES["default"] | {"LOCATION": "redis://localhost:1/0"}
        settings.CACHES = {"default": cache}

        response = api(None).get("/api/v1/health/ready/")

        assert response.status_code == 200
        assert response.json()["redis"] == "down"

    def test_the_container_can_check_itself(self, settings):
        """The Dockerfile's health check uses localhost, whatever the public name is."""
        assert "localhost" in settings.ALLOWED_HOSTS
        settings.ALLOWED_HOSTS = ["localhost", "equipment.example.com"]
        path = "/api/v1/health/live/"
        assert api(None).get(path, headers={"Host": "localhost:8000"}).status_code == 200
        assert api(None).get(path, headers={"Host": "evil.example"}).status_code == 400


class TestRequestId:
    def test_uses_a_safe_id_from_the_caller(self):
        response = api(None).get("/api/v1/health/live/", headers={"X-Request-ID": "mobile-app-42"})
        assert response.headers["X-Request-ID"] == "mobile-app-42"

    @pytest.mark.parametrize("unsafe", ["", "short", "x" * 65, 'a" forged="line', "tab\tinside12"])
    def test_replaces_anything_else(self, unsafe):
        response = api(None).get("/api/v1/health/live/", headers={"X-Request-ID": unsafe})
        assert response.headers["X-Request-ID"] != unsafe
        assert len(response.headers["X-Request-ID"]) == 32

    def test_the_access_log_is_valid_json(self, caplog):
        member = make_member()
        with caplog.at_level(logging.INFO, logger="access"):
            api(member).get("/api/v1/assets/", headers={"X-Request-ID": "mobile-app-42"})

        [entry] = [json.loads(JsonFormatter().format(r)) for r in caplog.records]
        assert entry["route"] == "asset-list"
        assert entry["status"] == 200
        assert entry["user_id"] == member.user.pk
        assert entry["company_id"] == member.company_id
        assert entry["duration_ms"] > 0


class TestMetrics:
    def test_needs_the_token(self, settings):
        settings.METRICS_TOKEN = ""
        assert api(None).get("/metrics").status_code == 404
        settings.METRICS_TOKEN = "metrics-token"
        assert api(None).get("/metrics").status_code == 401

    def test_shows_requests_refusals_and_what_is_overdue(self, settings):
        settings.METRICS_TOKEN = "metrics-token"
        member = make_member()
        make_checkout(make_asset(), member, checked_out_at=in_days(-9), due_at=in_days(-1))
        data = {"asset_tag": "NO-SUCH", "due_at": in_days(1).isoformat()}
        api(member).post("/api/v1/checkouts/", data)

        headers = {"Authorization": "Bearer metrics-token"}
        text = api(None).get("/metrics", headers=headers).content.decode()

        assert "checkouts_overdue 1.0" in text
        assert "webhooks_lag_seconds 0.0" in text
        assert 'requests_refused_total{code="not_found"}' in text
        assert 'route="checkout-list",status="404"' in text


def test_the_api_description_is_complete(capsys):
    call_command("spectacular", "--validate", "--fail-on-warn")
    schema = capsys.readouterr().out
    assert "Idempotency-Key" in schema
    assert "/api/v1/assets/{id}/schedule/" in schema
