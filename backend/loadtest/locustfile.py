"""Simulates people using the API. Fill the database first:

    python manage.py seed_load_data
    locust -f loadtest/locustfile.py --host http://localhost:8000

`Manager` only uses requests that version 1 of this API also had, so the two versions
can be compared. `Member` is a realistic mix for the current version.
"""

import hashlib
import itertools
import random
from datetime import UTC, datetime, timedelta
from typing import Any

from locust import FastHttpUser, between, task

ASSETS = 50_000
OPEN_CHECKOUTS = 10_000
MANAGERS = 100
ACCOUNTS = 2_000

manager_numbers = itertools.cycle(range(1, MANAGERS + 1))
member_numbers = itertools.cycle(range(MANAGERS + 1, ACCOUNTS + 1))


def in_days(days: float) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


class Person(FastHttpUser):
    abstract = True
    number = 0

    def sign_in_as(self, number: int) -> None:
        token = hashlib.md5(f"load{number}".encode(), usedforsecurity=False).hexdigest()
        self.number = number
        self.client.auth_header = f"Token {token}00000000"

    def free_asset(self) -> str:
        return f"LT-{random.randint(OPEN_CHECKOUTS + 1, ASSETS):06}"  # noqa: S311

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


class Manager(Person):
    wait_time = between(0.5, 1.5)
    weight = 1

    def on_start(self) -> None:
        self.sign_in_as(next(manager_numbers))

    @task(4)
    def newest_checkouts(self) -> None:
        self.client.get("/api/v1/checkouts/", name="list check-outs")

    @task(2)
    def overdue(self) -> None:
        self.client.get("/api/v1/reports/overdue/", name="overdue report")

    @task(3)
    def look_up_an_asset(self) -> None:
        self.client.get(f"/api/v1/assets/{random.randint(1, ASSETS)}/", name="one asset")  # noqa: S311

    @task(2)
    def summary(self) -> None:
        code = f"EMP-{random.randint(1, 5000):05}"  # noqa: S311
        self.client.get(f"/api/v1/employees/{code}/summary/", name="employee summary")

    @task(2)
    def lend(self) -> None:
        self.borrow_and_return(employee_code=f"EMP-{random.randint(1, 5000):05}")  # noqa: S311


class Member(Person):
    wait_time = between(0.5, 1.5)
    weight = 9

    def on_start(self) -> None:
        self.sign_in_as(next(member_numbers))

    @task(4)
    def browse(self) -> None:
        category = random.choice(["CAMERA", "LAPTOP", "SENSOR", "VEHICLE"])  # noqa: S311
        path = f"/api/v1/assets/?status=AVAILABLE&category={category}"
        self.client.get(path, name="browse assets")

    @task(4)
    def look_at_an_asset(self) -> None:
        self.client.get(f"/api/v1/assets/{random.randint(1, ASSETS)}/", name="one asset")  # noqa: S311

    @task(3)
    def my_checkouts(self) -> None:
        self.client.get("/api/v1/checkouts/", name="my check-outs")

    @task(1)
    def my_summary(self) -> None:
        path = f"/api/v1/employees/EMP-{self.number:05}/summary/"
        self.client.get(path, name="employee summary")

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
