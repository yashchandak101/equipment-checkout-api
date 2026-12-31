"""What the server knows, for run.sh."""

import json
import sys
import time
import urllib.request
import uuid

API = "http://localhost:8000/api/v1"


def call(path, body=None, token=None):
    request = urllib.request.Request(API + path, headers={"Content-Type": "application/json"})
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    data = None if body is None else json.dumps(body).encode()
    with urllib.request.urlopen(request, data, timeout=20) as answer:
        return json.load(answer)


manager = {"email": "arjun@northlight-studios.example", "password": "demo-password"}
token = call("/auth/token/", manager)["access"]
command, *rest = sys.argv[1:]

if command == "new-item":
    tag = f"PHN-{uuid.uuid4().hex[:6].upper()}"
    item = {"asset_tag": tag, "name": "Test camera", "category": "cameras"}
    item = call("/assets/", item | {"purchase_date": "2026-01-15"}, token)
    print(item["id"], item["label_code"])

if command == "expect":
    item_id, status, *more = rest
    photos = int(more[1]) if more else 0
    for _ in range(30):
        item = call(f"/assets/{item_id}/", token=token)
        latest = call(f"/checkouts/?asset_tag={item['asset_tag']}", token=token)["results"][:1]
        ready = [p for c in latest for p in c["photos"] if p["status"] == "READY"]
        if item["status"] == status and len(ready) >= photos:
            print(f"ok    the item is {status}, with {len(ready)} photos")
            break
        time.sleep(1)
    else:
        sys.exit(f"FAIL  the item is {item['status']}, with {len(ready)} photos")
