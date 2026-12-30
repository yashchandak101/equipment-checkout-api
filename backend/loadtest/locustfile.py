"""Simulates people at twenty companies using the API. Fill the database first:

python manage.py seed_load_data
locust -f loadtest/locustfile.py --host http://localhost:8000
"""

import itertools
import random
from datetime import UTC, datetime, timedelta
from typing import Any

from locust import FastHttpUser, between, task

ACCOUNTS = 1_900  # The seed makes a few more than this.
accounts = itertools.cycle(random.sample(range(1, ACCOUNTS), ACCOUNTS - 1))


def in_days(days: float) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


class Person(FastHttpUser):
    """Signs in with an API key and finds out where they work."""

    wait_time = between(0.5, 1.5)

    def on_start(self) -> None:
        self.client.auth_header = f"Bearer kr_load{next(accounts)}"
        self.me = self.client.get("/api/v1/me/", name="who am I").json()
        numbers = self.client.get("/api/v1/dashboard/", name="dashboard").json()["assets"]
        self.assets = sum(numbers.values())
        # The seeded check-outs hold the first tags, so the others are free.
        self.first_free = min(self.assets // 5 + 1, self.assets)
        page = self.client.get("/api/v1/assets/?page_size=100", name="browse assets").json()
        self.asset_ids = [asset["id"] for asset in page["results"]]

    def free_asset(self) -> str:
        return f"LT-{random.randint(self.first_free, self.assets):06}"  # noqa: S311

    def write(self, name: str, path: str, body: dict[str, Any], expected: set[int]) -> Any:
        """Counts a refusal such as "someone else just took it" as a normal answer."""
        with self.client.post(path, json=body, name=name, catch_response=True) as response:
            if response.status_code in expected:
                response.success()
            return response.json() if response.status_code < 300 else None

    def borrow_and_return(self, **who: str) -> None:
        body = {"asset_tag": self.free_asset(), "due_at": in_days(3), **who}
        checkout = self.write("check out", "/api/v1/checkouts/", body, {201, 409})
        if checkout:
            path = f"/api/v1/checkouts/{checkout['id']}/return/"
            self.write("return", path, {}, {200})

    @task(4)
    def browse(self) -> None:
        category = random.choice(["cameras", "laptops", "sensors", "vehicles"])  # noqa: S311
        path = f"/api/v1/assets/?status=AVAILABLE&category={category}"
        self.client.get(path, name="browse assets")

    @task(4)
    def look_at_an_asset(self) -> None:
        self.client.get(f"/api/v1/assets/{random.choice(self.asset_ids)}/", name="one asset")  # noqa: S311

    @task(3)
    def checkouts(self) -> None:
        self.client.get("/api/v1/checkouts/", name="list check-outs")

    @task(1)
    def dashboard(self) -> None:
        self.client.get("/api/v1/dashboard/", name="dashboard")

    @task(1)
    def summary(self) -> None:
        path = f"/api/v1/employees/{self.me['employee_code']}/summary/"
        self.client.get(path, name="employee summary")

    @task(1)
    def overdue(self) -> None:
        if self.me["permissions"]:
            self.client.get("/api/v1/reports/overdue/", name="overdue report")

    @task(2)
    def borrow(self) -> None:
        self.borrow_and_return()

    @task(1)
    def book_and_cancel(self) -> None:
        start = random.uniform(1, 60)  # noqa: S311
        body = {
            "asset_tag": self.free_asset(),
            "starts_at": in_days(start),
            "ends_at": in_days(start + 2),
        }
        booking = self.write("book", "/api/v1/reservations/", body, {201, 409})
        if booking:
            self.write("cancel", f"/api/v1/reservations/{booking['id']}/cancel/", {}, {200})
