"""Uses a running Kitroom from the outside, the way that people and trackers do.

python deploy/check.py --domain kitroom.test
    Does everything work?
python deploy/check.py --domain kitroom.test --while "helm upgrade ..."
    And does nobody notice while this command runs?
python deploy/check.py --domain kitroom.test --remember before.json
python deploy/check.py --domain kitroom.test --find before.json
    Is something that was there before still there? For backups.
"""

import argparse
import json
import shlex
import ssl
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

Json = dict[str, Any]
# Each of them asks twice a second. Nobody may ask more than 300 times a minute.
VISITORS = 10


def call(
    method: str, url: str, body: Any = None, token: str = "", kind: str = "application/json"
) -> tuple[int, Any]:
    headers = {"Content-Type": kind} | ({"Authorization": f"Bearer {token}"} if token else {})
    data = body if isinstance(body, bytes | None) else json.dumps(body).encode()
    request = urllib.request.Request(url, data, headers, method=method)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=60, context=TRUST) as answer:  # noqa: S310
            status, content = answer.status, answer.read()
    except urllib.error.HTTPError as error:
        status, content = error.code, error.read()
    return status, json.loads(content) if content[:1] in (b"{", b"[") else content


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


def open_demo() -> Json:
    status, answer = call("POST", f"{API}/api/v1/demo/")
    if status != 201:
        sys.exit(f"FAIL  a visitor gets a demo company: {status} {answer}")
    return dict(answer)


def check_out(token: str) -> Json:
    free = call("GET", f"{API}/api/v1/assets/?status=AVAILABLE", token=token)[1]["results"]
    booked = call("GET", f"{API}/api/v1/reservations/?status=ACTIVE", token=token)[1]["results"]
    tags = {item["asset_tag"] for item in free} - {one["asset_tag"] for one in booked}
    due = (datetime.now(UTC) + timedelta(hours=5)).isoformat()
    body = {"asset_tag": min(tags), "due_at": due}
    status, answer = call("POST", f"{API}/api/v1/checkouts/", body, token)
    expect("an item can be checked out", (status, answer.get("detail")), (201, None))
    return dict(answer)


def add_tracker(token: str) -> Json:
    item = {"asset_tag": "CHECK-1", "name": "Van", "category": "vehicles"}
    call("POST", f"{API}/api/v1/assets/", item | {"purchase_date": "2026-01-05"}, token)
    status, tracker = call("POST", f"{API}/api/v1/trackers/", {"asset_tag": "CHECK-1"}, token)
    expect("an item gets a tracker", status, 201)
    wait_for("the gateway knows it", lambda: report(tracker) == 202, 40)

    def is_on_the_map() -> bool:
        pins = call("GET", f"{API}/api/v1/map/", token=token)[1]["pins"]
        return any(pin["tracker_id"] == tracker["id"] for pin in pins)

    wait_for("it's on the map", is_on_the_map)
    return dict(tracker)


def report(tracker: Json) -> int:
    position = {"at": datetime.now(UTC).isoformat(), "lat": 22.7, "lon": 75.8}
    return call("POST", f"{TRACKERS}/v1/positions", {"positions": [position]}, tracker["key"])[0]


def picture() -> bytes:
    """A small blue square, as a PNG."""

    def part(name: bytes, content: bytes) -> bytes:
        check = zlib.crc32(name + content)
        return struct.pack(">I", len(content)) + name + content + struct.pack(">I", check)

    rows = zlib.compress(b"".join(b"\0" + b"\x25\x7d\xe0" * 64 for _ in range(64)))
    size = struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", size) + part(b"IDAT", rows) + part(b"IEND", b"")


def bring_back_with_photo(token: str, checkout: Json) -> None:
    content = picture()
    body = {"content_type": "image/png", "size": len(content)}
    photo = call("POST", f"{API}/api/v1/photos/", body, token)[1]
    status, _ = call("PUT", photo["upload_url"], content, kind="image/png")
    expect("a photo can be uploaded", status, 200)
    path = f"{API}/api/v1/checkouts/{checkout['id']}"
    status, _ = call("POST", f"{path}/return/", {"photos": [photo["id"]]}, token)
    expect("the item can be brought back", status, 200)
    wait_for("the photo is ready", lambda: has_photo(token, checkout["id"]))


def has_photo(token: str, checkout: int) -> bool:
    photos = call("GET", f"{API}/api/v1/checkouts/{checkout}/", token=token)[1]["photos"]
    if not photos or photos[0]["status"] != "READY":
        return False
    return bool(call("GET", photos[0]["small_url"])[0] == 200)


def find(memory: Json) -> None:
    """The same person can still sign in, and what they did is still there."""
    body = {"refresh": memory["refresh"]}
    status, answer = call("POST", f"{API}/api/v1/auth/token/refresh/", body)
    expect("whoever was signed in still is", status, 200)
    token = answer["access"]
    items = call("GET", f"{API}/api/v1/assets/?search=CHECK-1", token=token)[1]["results"]
    expect("the item is there", [item["asset_tag"] for item in items], ["CHECK-1"])
    expect("and the photo", has_photo(token, memory["checkout"]), True)
    wait_for("the old key of the tracker works", lambda: report(memory["tracker"]) == 202)


def while_running(command: str, tracker: Json) -> None:
    """Keeps working while something changes. Nobody may notice."""
    answers: dict[str, Counter[str]] = {}
    slowest: Counter[str] = Counter()
    is_over = threading.Event()

    def keep_asking(what: str, ask: Callable[[], int], pause: float) -> None:
        seen = answers.setdefault(what, Counter())
        while not is_over.is_set():
            started = time.monotonic()
            try:
                seen[str(ask())] += 1
            except OSError as error:
                seen[repr(error)] += 1
            slowest[what] = max(slowest[what], round((time.monotonic() - started) * 1000))
            is_over.wait(pause)

    def board_of(token: str) -> Callable[[], int]:
        return lambda: call("GET", f"{API}/api/v1/board/", token=token)[0]

    visitors = [open_demo()["access"] for _ in range(VISITORS)]
    work: list[tuple[str, Callable[[], int], float]] = [
        *(("the board", board_of(token), 0.5) for token in visitors),
        *(("pages", lambda: call("GET", f"{WEB}/sign-in")[0], 0.2) for _ in range(3)),
        ("positions", lambda: report(tracker), 1.1),
    ]
    threads = [threading.Thread(target=keep_asking, args=one) for one in work]
    for thread in threads:
        thread.start()
    time.sleep(5)
    started = time.monotonic()
    result = subprocess.run(shlex.split(command), capture_output=True, text=True, check=False)  # noqa: S603
    took = time.monotonic() - started
    time.sleep(10)
    is_over.set()
    for thread in threads:
        thread.join()
    if result.returncode:
        sys.exit(f"FAIL  {command}\n{result.stdout[-3000:]}\n{result.stderr[-3000:]}")
    print(f"      the change took {took:.0f} seconds")
    for what, seen in answers.items():
        print(f"      {what}: {dict(seen)}, the slowest took {slowest[what]} ms")
    for what, seen in answers.items():
        good = "202" if what == "positions" else "200"
        expect(f"{what}: {seen.total()} requests and no failure", set(seen), {good})


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--domain", required=True)
    options.add_argument("--while", dest="command")
    options.add_argument("--remember", type=Path)
    options.add_argument("--find", type=Path)
    chosen = options.parse_args()
    WEB, API = f"https://{chosen.domain}", f"https://api.{chosen.domain}"
    TRACKERS = f"https://trackers.{chosen.domain}"
    # In tests, the certificate is one of our own.
    TRUST = ssl.create_default_context()
    if chosen.domain.endswith(".test"):
        TRUST.check_hostname = False
        TRUST.verify_mode = ssl.CERT_NONE

    if chosen.find:
        find(json.loads(chosen.find.read_text()))
        sys.exit()
    expect("the web app answers", call("GET", f"{WEB}/sign-in")[0], 200)
    visitor = open_demo()
    print("ok    a visitor gets a demo company")
    its_checkout = check_out(visitor["access"])
    its_tracker = add_tracker(visitor["access"])
    if chosen.remember:
        bring_back_with_photo(visitor["access"], its_checkout)
        memory = {"refresh": visitor["refresh"], "checkout": its_checkout["id"]}
        chosen.remember.write_text(json.dumps(memory | {"tracker": its_tracker}))
    if chosen.command:
        while_running(chosen.command, its_tracker)
