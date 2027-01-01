"""Uses a running stack from the outside, the way a client would.

    docker compose --profile demo up --build --detach
    python scripts/smoke_test.py

With everything that Kitroom can use:

    docker compose --env-file full.env up --build --detach
    python scripts/smoke_test.py --full

It can also check what happens while something is away. Check-outs need PostgreSQL and nothing
else, and the map stays live without its history:

    docker compose pause redis
    python scripts/smoke_test.py --redis-down
    docker compose pause rabbitmq
    python scripts/smoke_test.py --queue-down
    docker compose pause cassandra
    python scripts/smoke_test.py --cassandra-down
    docker compose unpause cassandra
    python scripts/smoke_test.py --cassandra-back

CI runs all of them on every push. And with a real language model, when the assistant changes:

    docker compose --env-file ai.env up --build --detach
    python scripts/smoke_test.py --ask
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

SERVER = os.environ.get("SERVER", "http://localhost:8000")
RECEIVER = os.environ.get("RECEIVER", "http://receiver:9000/")
KEEP_KEY_IN = Path(os.environ.get("KEEP_KEY_IN", "/tmp/kitroom-smoke-test-tracker"))  # noqa: S108


def call(
    method: str, path: str, body: Any = None, token: str = "", **headers: str
) -> tuple[int, Any]:
    request = urllib.request.Request(  # noqa: S310
        path if path.startswith("http") else SERVER + path,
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


def report(tracker: dict[str, Any], *places: tuple[float, float]) -> None:
    """Says where something was in the last seconds, the way a tracker does."""
    now = datetime.now(UTC)
    positions = [
        {"at": (now - timedelta(seconds=len(places) - n)).isoformat(), "lat": lat, "lon": lon}
        for n, (lat, lon) in enumerate(places)
    ]
    wait_for(
        "the gateway takes positions",
        lambda: (
            call("POST", tracker["address"], {"positions": positions}, tracker["key"])[0] == 202
        ),
        seconds=30,
    )


def pin_of(tracker: dict[str, Any], token: str) -> dict[str, Any]:
    pins = call("GET", "/api/v1/map/", token=token)[1]["pins"]
    return next((pin for pin in pins if pin["tracker_id"] == tracker["id"]), {})


def follow_a_tracker(manager: str) -> None:
    tag = f"TRK-{uuid.uuid4().hex[:8]}"
    item = {"asset_tag": tag, "name": "Test van", "category": "vehicles"}
    status, _ = call("POST", "/api/v1/assets/", item | {"purchase_date": "2026-01-05"}, manager)
    expect("an item can be added", status, 201)
    status, tracker = call("POST", "/api/v1/trackers/", {"asset_tag": tag}, manager)
    expect("and it gets a tracker", status, 201)
    refused = call("POST", tracker["address"], {"positions": []}, tracker["key"] + "x")
    expect("nobody else can send its positions", refused[0], 401)
    # Away from the storeroom, and nobody checked it out.
    report(tracker, (22.70, 75.85), (22.71, 75.86))
    wait_for("it's on the map", lambda: pin_of(tracker, manager).get("lat") == 22.71)
    report(tracker, (22.72, 75.87))
    wait_for("and there's an alert", lambda: pin_of(tracker, manager)["alerts"] == ["taken"])
    way = f"/api/v1/trackers/{tracker['id']}/track/"
    wait_for("its way is kept", lambda: call("GET", way, token=manager)[1]["measured"] == 3)
    KEEP_KEY_IN.write_text(json.dumps(tracker))


def without_cassandra(manager: str) -> None:
    tracker = json.loads(KEEP_KEY_IN.read_text())
    report(tracker, (22.80, 75.95))
    wait_for("the map is still live", lambda: pin_of(tracker, manager).get("lat") == 22.80)


def after_cassandra(manager: str) -> None:
    tracker = json.loads(KEEP_KEY_IN.read_text())
    way = f"/api/v1/trackers/{tracker['id']}/track/"
    wait_for(
        "the position from the outage is in the history",
        lambda: call("GET", way, token=manager)[1]["points"][-1]["lat"] == 22.80,
    )


def free_item(manager: str) -> str:
    """Nobody has it, and nobody has booked it."""
    free = call("GET", "/api/v1/assets/?status=AVAILABLE", token=manager)[1]["results"]
    booked = call("GET", "/api/v1/reservations/?status=ACTIVE", token=manager)[1]["results"]
    taken = {booking["asset_tag"] for booking in booked}
    return next(item["asset_tag"] for item in free if item["asset_tag"] not in taken)


def ask(question: str, token: str) -> dict[str, Any]:
    started = time.monotonic()
    status, turn = call("POST", "/api/v1/assistant/questions/", {"question": question}, token)
    expect(f"it takes the question: {question}", status, 202)
    address = f"/api/v1/assistant/turns/{turn['id']}/"
    answered = ("DONE", "FAILED", "STOPPED")
    wait_for("and answers", lambda: call("GET", address, token=token)[1]["status"] in answered, 900)
    turn = call("GET", address, token=token)[1]
    print(f"      {turn['answer']}\n      ({time.monotonic() - started:.0f} seconds)")
    expect("without a problem", turn["status"], "DONE")
    return turn


def talk_to_the_assistant() -> None:
    wait_for("the API is ready", lambda: call("GET", "/api/v1/health/ready/")[0] == 200)
    manager = sign_in("arjun")
    records = call("GET", "/api/v1/checkouts/?open=true", token=manager)[1]["results"]
    taken = next(record for record in records if record["employee_name"])
    answer = ask(f"Who has {taken['asset_tag']}?", manager)["answer"]
    expect("with the right person", taken["employee_name"].split()[0] in answer, True)
    tag = free_item(manager)
    turn = ask(f"Book {tag} for tomorrow", manager)
    expect("it prepares a change", [tag in p["summary"] for p in turn["proposals"]], [True])
    accept = f"/api/v1/assistant/proposals/{turn['proposals'][0]['id']}/accept/"
    expect("which a person can accept", call("POST", accept, {}, manager)[0], 200)


def main(redis_down: bool, queue_down: bool, is_full: bool) -> None:
    wait_for("the API is ready", lambda: call("GET", "/api/v1/health/ready/")[0] == 200)
    if redis_down:
        expect("Redis is down", call("GET", "/api/v1/health/ready/")[1]["redis"], "down")
    asha, rohan, manager = sign_in("asha"), sign_in("rohan"), sign_in("arjun")
    stranger = sign_in("arjun", "greenfield-survey")

    status, endpoint = call("POST", "/api/v1/webhooks/", {"url": RECEIVER}, manager)
    expect("a manager can add a webhook", status, 201)

    due = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    body = {"asset_tag": free_item(manager), "due_at": due}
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
        follow_a_tracker(manager)

    def webhooks(status: str) -> list[str]:
        """The ones about our check-out. A tracker causes other ones."""
        path = f"/api/v1/webhook-deliveries/?endpoint={endpoint['id']}&status={status}"
        rows = call("GET", path, token=manager)[1]["results"]
        types = [row["event_type"] for row in rows]
        return [name for name in types if name.startswith("checkout.")]

    if queue_down:
        expect("both webhooks wait safely in PostgreSQL", len(webhooks("PENDING")), 2)
        return
    wait_for("both webhooks arrived", lambda: len(webhooks("DELIVERED")) == 2, seconds=60)
    if redis_down:
        return
    pending = "/api/v1/webhook-deliveries/?status=PENDING"
    wait_for(
        "nothing is left waiting",
        lambda: call("GET", pending, token=manager)[1]["results"] == [],
        seconds=60,
    )


if __name__ == "__main__":
    if "--ask" in sys.argv:
        talk_to_the_assistant()
    elif "--cassandra-down" in sys.argv:
        without_cassandra(sign_in("arjun"))
    elif "--cassandra-back" in sys.argv:
        after_cassandra(sign_in("arjun"))
    else:
        main(
            redis_down="--redis-down" in sys.argv,
            queue_down="--queue-down" in sys.argv,
            is_full="--full" in sys.argv,
        )
