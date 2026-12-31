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
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, NamedTuple

PROMETHEUS = "http://localhost:9090"
ALERTMANAGER = "http://localhost:9093"
API = "http://localhost:8000"


class Drill(NamedTuple):
    service: str
    alert: dict[str, str]
    # What still has to work in the meantime, as a number that Prometheus knows.
    goes_on: str
    # What has to be zero again afterwards.
    caught_up: str
    signal: str = "pause"


DRILLS = {
    # The gateway can't save positions, so it refuses them, and the trackers keep them.
    "kafka": Drill(
        "kafka",
        {"alertname": "PromiseIsBreaking", "promise": "positions-are-accepted"},
        goes_on='sum(rate(http_request_duration_seconds_count{job="api",status="200"}[1m]))',
        caught_up="sum(tracking_lag)",
    ),
    # Only the history stands still.
    "cassandra": Drill(
        "cassandra",
        {"alertname": "PositionsAreStuck", "reader": "history"},
        goes_on='sum(rate(tracking_positions_total{reader="map"}[1m]))',
        caught_up='sum(tracking_lag{reader="history"})',
    ),
    # Nobody sends webhooks any more, but check-outs go on.
    "worker": Drill(
        "worker",
        {"alertname": "SomethingIsDown", "job": "worker"},
        goes_on='sum(rate(http_request_duration_seconds_count{job="api",status="200"}[1m]))',
        caught_up="max(webhooks_lag_seconds)",
        signal="stop",
    ),
}


def compose(*arguments: str) -> None:
    command = ["docker", "compose", "--env-file", "full.env", *arguments]
    subprocess.run(command, check=True, capture_output=True)  # noqa: S603


def fetch(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=10) as response:  # noqa: S310
        return json.load(response)


def number(expression: str) -> float | None:
    query = urllib.parse.urlencode({"query": expression})
    result = fetch(f"{PROMETHEUS}/api/v1/query?{query}")["data"]["result"]
    return float(result[0]["value"][1]) if result else None


def is_ringing(alert: dict[str, str]) -> bool:
    """Alertmanager has it, and tells someone."""
    wanted = [("filter", f'{name}="{value}"') for name, value in alert.items()]
    return bool(fetch(f"{ALERTMANAGER}/api/v2/alerts?{urllib.parse.urlencode(wanted)}"))


def wait_until(what: str, check: Callable[[], bool], at_most: int) -> float:
    started = time.monotonic()
    while time.monotonic() - started < at_most:
        try:
            if check():
                seconds = time.monotonic() - started
                print(f"{seconds:6.0f} s  {what}", flush=True)
                return seconds
        except OSError:
            pass
        time.sleep(1)
    sys.exit(f"FAIL  {what}: not within {at_most} seconds")


@contextmanager
def visitors() -> Iterator[None]:
    """Someone who looks at the board twice a second, all the time."""
    code = (
        "import time, urllib.request\n"
        "while True:\n"
        "    try: urllib.request.urlopen('" + API + "/api/v1/health/ready/', timeout=2).read()\n"
        "    except OSError: pass\n"
        "    time.sleep(0.5)"
    )
    process = subprocess.Popen([sys.executable, "-c", code])  # noqa: S603
    try:
        yield
    finally:
        process.terminate()


def run(name: str) -> None:
    drill = DRILLS[name]
    print(f"--- {name} ---")
    if is_ringing(drill.alert):
        sys.exit("FAIL  it rings already")
    with visitors():
        compose(drill.signal, drill.service)
        try:
            wait_until("someone is called", lambda: is_ringing(drill.alert), 900)
            going = number(drill.goes_on) or 0
            print(f"{going:6.1f} /s what doesn't need it still goes on", flush=True)
            if not going:
                sys.exit("FAIL  that should have gone on")
        finally:
            compose("unpause" if drill.signal == "pause" else "start", drill.service)
        wait_until("it caught up", lambda: (number(drill.caught_up) or 0) < 5, 600)
        wait_until("the alert is over", lambda: not is_ringing(drill.alert), 1200)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", choices=DRILLS)
    run(parser.parse_args().name)
