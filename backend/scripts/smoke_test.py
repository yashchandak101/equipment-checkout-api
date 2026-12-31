"""Uses a running stack from the outside, the way a client would.

    docker compose --profile demo up --build --detach
    python scripts/smoke_test.py

With everything that Kitroom can use:

    docker compose --env-file full.env up --build --detach
    python scripts/smoke_test.py --full

It can also check that the API copes without Redis:

    docker compose pause redis
    python scripts/smoke_test.py --redis-down

CI runs both on every push.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

SERVER = os.environ.get("SERVER", "http://localhost:8000")
RECEIVER = os.environ.get("RECEIVER", "http://receiver:9000/")


def call(
    method: str, path: str, body: Any = None, token: str = "", **headers: str
) -> tuple[int, Any]:
    request = urllib.request.Request(  # noqa: S310
        SERVER + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"} | headers,
    )
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            status, text = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, text = error.code, error.read()
    return status, json.loads(text) if text[:1] in (b"{", b"[") else text.decode()


def wait_for(what: str, check: Any, seconds: int = 120) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if check():
                print(f"ok    {what}")
                return
        except OSError:
            pass
        time.sleep(1)
    raise SystemExit(f"FAIL  {what} (waited {seconds} seconds)")


def expect(what: str, actual: Any, expected: Any) -> None:
    if actual != expected:
        raise SystemExit(f"FAIL  {what}: expected {expected!r}, got {actual!r}")
    print(f"ok    {what}")


def sign_in(name: str, company: str = "northlight-studios") -> str:
    body = {"email": f"{name}@{company}.example", "password": "demo-password"}
    status, answer = call("POST", "/api/v1/auth/token/", body)
    expect(f"{name} at {company} can sign in", status, 200)
    return answer["access"]


def main(redis_down: bool, is_full: bool) -> None:
    wait_for("the API is ready", lambda: call("GET", "/api/v1/health/ready/")[0] == 200)
    if redis_down:
        expect("Redis is down", call("GET", "/api/v1/health/ready/")[1]["redis"], "down")
    asha, rohan, manager = sign_in("asha"), sign_in("rohan"), sign_in("arjun")
    stranger = sign_in("arjun", "greenfield-survey")

    status, endpoint = call("POST", "/api/v1/webhooks/", {"url": RECEIVER}, manager)
    expect("a manager can add a webhook", status, 201)

    due = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    free = call("GET", "/api/v1/assets/?status=AVAILABLE", token=asha)[1]["results"]
    booked = call("GET", "/api/v1/reservations/?status=ACTIVE", token=manager)[1]["results"]
    free_tag = next(a for a in free if a["asset_tag"] not in {b["asset_tag"] for b in booked})
    body = {"asset_tag": free_tag["asset_tag"], "due_at": due}
    key = {"Idempotency-Key": str(uuid.uuid4())}
    started = time.monotonic()
    status, checkout = call("POST", "/api/v1/checkouts/", body, asha, **key)
    expect("a member can check out", (status, checkout.get("detail")), (201, None))
    expect("without a long wait", time.monotonic() - started < 3, True)
    status, repeated = call("POST", "/api/v1/checkouts/", body, asha, **key)
    expect("a retry gives the same answer", (status, repeated), (201, checkout))
    status, refusal = call("POST", "/api/v1/checkouts/", body, rohan)
    expect("nobody else gets the same item", (status, refusal["code"]), (409, "asset_unavailable"))
    path = f"/api/v1/checkouts/{checkout['id']}/return/"
    status, answer = call("POST", path, {}, stranger)
    expect("another company can't even see it", (status, answer["code"]), (404, "not_found"))
    expect("it can be returned", call("POST", path, {}, asha)[0], 200)
    expect("metrics are served", "checkouts_open" in call("GET", "/metrics")[1], True)
    if is_full:
        search = "/api/v1/search/?q=cannon"
        wait_for(
            "Elasticsearch forgives a typing mistake",
            lambda: call("GET", search, token=manager)[1]["is_guess"],
        )

    deliveries = f"/api/v1/webhook-deliveries/?endpoint={endpoint['id']}&status="
    if redis_down:
        waiting = call("GET", deliveries + "PENDING", token=manager)[1]["results"]
        expect("both webhooks wait safely in PostgreSQL", len(waiting), 2)
        return
    wait_for(
        "both webhooks arrived",
        lambda: len(call("GET", deliveries + "DELIVERED", token=manager)[1]["results"]) == 2,
        seconds=60,
    )
    pending = "/api/v1/webhook-deliveries/?status=PENDING"
    wait_for(
        "nothing is left waiting",
        lambda: call("GET", pending, token=manager)[1]["results"] == [],
        seconds=60,
    )


if __name__ == "__main__":
    main(redis_down="--redis-down" in sys.argv, is_full="--full" in sys.argv)
