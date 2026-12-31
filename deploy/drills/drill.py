"""Breaks one part of a running copy on purpose, and measures what happens.

    docker compose --env-file full.env up --build --detach
    python deploy/drills/drill.py kafka

It waits until someone would have been called, repairs the part, and checks that nothing was lost.
What we learned is in docs/operations/drills.md. Never run this where people work.
"""

import argparse
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, NamedTuple

PROMETHEUS = "http://localhost:9090"
ALERTMANAGER = "http://localhost:9093"
API = "http://localhost:8000"

ACCEPTED = 'sum(gateway_positions_total{result="accepted"})'
SAVED = 'sum(tracking_positions_total{reader="%s"})'


class Drill(NamedTuple):
    service: str
    alert: dict[str, str]
    # What grows until the part is back, and what's usual when everything works.
    waiting: str
    unit: str
    usual: int
    signal: str = "pause"


DRILLS = {
    # The gateway can't save positions, so it refuses them, and the trackers keep them.
    "kafka": Drill(
        "kafka",
        {"alertname": "PromiseIsBreaking", "promise": "positions-are-accepted"},
        # The trackers keep them, and nobody can count what's in their pockets.
        waiting="sum(tracking_lag)",
        unit="reports wait in Kafka",
        usual=50,
    ),
    # Only the history stands still.
    "cassandra": Drill(
        "cassandra",
        {"alertname": "PositionsAreStuck", "reader": "history"},
        waiting='sum(tracking_lag{reader="history"})',
        unit="reports wait for the history",
        usual=50,
    ),
    # Nobody sends webhooks any more, but check-outs go on.
    "worker": Drill(
        "worker",
        {"alertname": "SomethingIsDown", "job": "worker"},
        waiting="max(webhooks_lag_seconds)",
        unit="seconds since the oldest webhook was due",
        usual=5,
        signal="stop",
    ),
}


def compose(*arguments: str) -> None:
    command = ["docker", "compose", "--env-file", "full.env", *arguments]
    subprocess.run(command, check=True, capture_output=True)  # noqa: S603


def call(method: str, url: str, body: Any = None, token: str = "") -> tuple[int, Any]:
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, headers, method=method)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:  # noqa: S310
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as error:
        return error.code, None


def number(expression: str) -> float | None:
    query = urllib.parse.urlencode({"query": expression})
    result = call("GET", f"{PROMETHEUS}/api/v1/query?{query}")[1]["data"]["result"]
    return float(result[0]["value"][1]) if result else None


def is_ringing(alert: dict[str, str]) -> bool:
    """Alertmanager has it, and tells someone."""
    wanted = [("filter", f'{name}="{value}"') for name, value in alert.items()]
    return bool(call("GET", f"{ALERTMANAGER}/api/v2/alerts?{urllib.parse.urlencode(wanted)}")[1])


def wait_until(what: str, check: Callable[[], bool], at_most: int) -> None:
    started = time.monotonic()
    while time.monotonic() - started < at_most:
        try:
            if check():
                print(f"{time.monotonic() - started:6.0f} s  until {what}", flush=True)
                return
        except OSError:
            pass
        time.sleep(1)
    sys.exit(f"FAIL  {what}: not within {at_most} seconds")


@contextmanager
def people() -> Iterator[None]:
    """Someone looks at the board all the time, and someone else checks things out."""
    token = call("POST", f"{API}/api/v1/demo/")[1]["access"]
    # A session ends after a while, and an API key doesn't.
    can = {"name": "Drill", "permissions": ["act_for_others", "manage_assets"]}
    key = call("POST", f"{API}/api/v1/api-keys/", can, token)[1]["key"]
    person = call("GET", f"{API}/api/v1/me/", token=token)[1]["employee_code"]
    seen: Counter[str] = Counter()
    slowest: Counter[str] = Counter()
    is_over = threading.Event()

    def keep(what: str, action: Callable[[], int], pause: float) -> None:
        while not is_over.is_set():
            started = time.monotonic()
            try:
                status = action()
            except OSError as error:
                status = repr(error)
            seen[f"{what}: {status}"] += 1
            slowest[what] = max(slowest[what], round((time.monotonic() - started) * 1000))
            is_over.wait(pause)

    def lend() -> int:
        """Takes an item and brings it back. Both make a webhook."""
        due = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 36_000))
        body = {"asset_tag": "DRILL-1", "due_at": due, "employee_code": person}
        status, checkout = call("POST", f"{API}/api/v1/checkouts/", body, key)
        if checkout:
            call("POST", f"{API}/api/v1/checkouts/{checkout['id']}/return/", {}, key)
        return status

    item = {"asset_tag": "DRILL-1", "name": "Radio", "category": "audio"}
    call("POST", f"{API}/api/v1/assets/", item | {"purchase_date": "2026-01-05"}, key)
    hook = {"url": "http://receiver:9000/", "event_types": []}
    call("POST", f"{API}/api/v1/webhooks/", hook, token)
    threads = [
        threading.Thread(target=keep, args=one, daemon=True)
        for one in [
            (
                "looking at the board",
                lambda: call("GET", f"{API}/api/v1/board/", token=key)[0],
                0.5,
            ),
            ("checking out", lend, 5),
        ]
    ]
    for thread in threads:
        thread.start()
    try:
        yield
    finally:
        is_over.set()
        for thread in threads:
            thread.join()
        for what, count in sorted(seen.items()):
            print(f"{count:6}    {what}")
        for what, milliseconds in slowest.items():
            print(f"{milliseconds:6} ms the slowest {what}", flush=True)


def lost() -> float:
    """What the gateway has promised to keep, and one of the readers never got."""
    accepted = number(ACCEPTED) or 0
    return accepted - min(number(SAVED % "map") or 0, number(SAVED % "history") or 0)


def has_caught_up(drill: Drill) -> bool:
    left = number(drill.waiting)
    return left is not None and left < drill.usual


def run(name: str) -> None:
    drill = DRILLS[name]
    print(f"--- {name} ---")
    if is_ringing(drill.alert):
        sys.exit("FAIL  it rings already")
    before = lost()
    with people():
        time.sleep(30)
        compose(drill.signal, drill.service)
        try:
            wait_until("someone is called", lambda: is_ringing(drill.alert), 900)
            time.sleep(60)
            print(f"{number(drill.waiting) or 0:6.0f}    {drill.unit}", flush=True)
        finally:
            compose("unpause" if drill.signal == "pause" else "start", drill.service)
        wait_until("it caught up", lambda: has_caught_up(drill), 900)
        wait_until("the alert is over", lambda: not is_ringing(drill.alert), 2700)
    if name != "worker":
        # The trackers go on all the time, so a few are always on their way.
        wait_until("every position that was accepted is saved", lambda: lost() <= before + 20, 120)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", choices=DRILLS)
    run(parser.parse_args().name)
