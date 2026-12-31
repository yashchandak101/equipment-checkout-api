"""Uses Kitroom in a cluster from the outside, and looks whether an update loses a request.

python deploy/kind/check.py            # Does everything work?
python deploy/kind/check.py --update   # And also while every pod is replaced?
"""

import json
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

DOMAIN = "kitroom.test"
WEB, API, TRACKERS = f"https://{DOMAIN}", f"https://api.{DOMAIN}", f"https://trackers.{DOMAIN}"
# The certificate is our own, and only for this test.
TRUST = ssl.create_default_context()
TRUST.check_hostname = False
TRUST.verify_mode = ssl.CERT_NONE


def call(method: str, url: str, body: Any = None, token: str = "") -> tuple[int, Any]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, headers, method=method)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=10, context=TRUST) as answer:  # noqa: S310
            status, text = answer.status, answer.read()
    except urllib.error.HTTPError as error:
        status, text = error.code, error.read()
    return status, json.loads(text) if text[:1] in (b"{", b"[") else text.decode()


def expect(what: str, actual: Any, expected: Any) -> None:
    if actual != expected:
        sys.exit(f"FAIL  {what}: expected {expected!r}, got {actual!r}")
    print(f"ok    {what}", flush=True)


def wait_for(what: str, check: Callable[[], bool], seconds: int = 60) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            print(f"ok    {what}", flush=True)
            return
        time.sleep(1)
    sys.exit(f"FAIL  {what} (waited {seconds} seconds)")


def open_demo() -> str:
    status, answer = call("POST", f"{API}/api/v1/demo/")
    expect("a visitor gets a demo company", status, 201)
    return str(answer["access"])


def use_it(token: str) -> dict[str, Any]:
    expect("the web app answers", call("GET", f"{WEB}/sign-in")[0], 200)
    free = call("GET", f"{API}/api/v1/assets/?status=AVAILABLE", token=token)[1]["results"]
    booked = call("GET", f"{API}/api/v1/reservations/?status=ACTIVE", token=token)[1]["results"]
    tags = {item["asset_tag"] for item in free} - {one["asset_tag"] for one in booked}
    due = (datetime.now(UTC) + timedelta(hours=5)).isoformat()
    body = {"asset_tag": min(tags), "due_at": due}
    status, answer = call("POST", f"{API}/api/v1/checkouts/", body, token)
    expect("an item can be checked out", (status, answer.get("detail")), (201, None))

    item = {"asset_tag": "K8S-1", "name": "Van", "category": "vehicles"}
    call("POST", f"{API}/api/v1/assets/", item | {"purchase_date": "2026-01-05"}, token)
    status, tracker = call("POST", f"{API}/api/v1/trackers/", {"asset_tag": "K8S-1"}, token)
    expect("an item gets a tracker", status, 201)
    wait_for("the gateway knows it", lambda: report(tracker) == 202, 40)

    def is_on_the_map() -> bool:
        pins = call("GET", f"{API}/api/v1/map/", token=token)[1]["pins"]
        return any(pin["tracker_id"] == tracker["id"] for pin in pins)

    wait_for("it's on the map", is_on_the_map)
    return dict(tracker)


def report(tracker: dict[str, Any]) -> int:
    position = {"at": datetime.now(UTC).isoformat(), "lat": 22.7, "lon": 75.8}
    return call("POST", f"{TRACKERS}/v1/positions", {"positions": [position]}, tracker["key"])[0]


def update_under_load(token: str, tracker: dict[str, Any]) -> None:
    """Replaces every pod while people work. Nobody may notice."""
    answers: dict[str, Counter[str]] = {}
    is_over = threading.Event()

    def keep_asking(what: str, ask: Callable[[], int], pause: float) -> None:
        seen = answers.setdefault(what, Counter())
        while not is_over.is_set():
            try:
                seen[str(ask())] += 1
            except OSError as error:
                seen[repr(error)] += 1
            is_over.wait(pause)

    work = {
        "the board": (lambda: call("GET", f"{API}/api/v1/board/", token=token)[0], 0.05),
        "pages": (lambda: call("GET", f"{WEB}/sign-in")[0], 0.1),
        "positions": (lambda: report(tracker), 1.1),
    }
    threads = [
        threading.Thread(target=keep_asking, args=(what, *how))
        for what, how in work.items()
        for _ in range(1 if what == "positions" else 3)
    ]
    for thread in threads:
        thread.start()
    time.sleep(5)
    started = time.monotonic()
    # Any setting will do. It's in every pod, so all of them start again.
    command = [
        *("helm", "upgrade", "kitroom", "deploy/helm/kitroom", "--reuse-values"),
        *("--set", f"settings.UPDATED_AT={int(time.time())}", "--wait", "--timeout", "8m"),
    ]
    subprocess.run(command, check=True, capture_output=True)  # noqa: S603
    print(f"      all pods are new after {time.monotonic() - started:.0f} seconds")
    time.sleep(10)
    is_over.set()
    for thread in threads:
        thread.join()
    for what, seen in answers.items():
        good = "202" if what == "positions" else "200"
        print(f"      {what}: {dict(seen)}")
        expect(f"{what}: {seen.total()} requests and no failure", set(seen), {good})


if __name__ == "__main__":
    visitor = open_demo()
    its_tracker = use_it(visitor)
    if "--update" in sys.argv:
        update_under_load(visitor, its_tracker)
