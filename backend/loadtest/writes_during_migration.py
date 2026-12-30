"""Shows how long check-outs are blocked while a migration runs.

It writes to the check-out table without a break, runs `manage.py migrate` in the
middle, and reports the slowest write. Use a database with a lot of check-outs:

    python -m loadtest.writes_during_migration
"""

import os
import subprocess
import sys
import threading
import time

import psycopg


def connect() -> psycopg.Connection:
    return psycopg.connect(
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.environ["POSTGRES_HOST"],
        port=os.environ.get("POSTGRES_PORT", "5432"),
        autocommit=True,
    )


def write_until(stop: threading.Event, waits: list[float]) -> None:
    with connect() as connection:
        connection.execute("SELECT set_config('app.all_companies', 'on', false)")
        asset = connection.execute(
            "SELECT company_id, id FROM core_asset WHERE status = 'AVAILABLE'"
            " ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert asset, "seed the database first"  # noqa: S101
        company_id, asset_id = asset
        while not stop.is_set():
            started = time.perf_counter()
            connection.execute(
                """
                INSERT INTO core_checkout (company_id, asset_id, employee_id, checked_out_at,
                                           due_at, returned_at, condition_note)
                SELECT %s, %s, min(id), now(), now() + interval '1 day', now(), ''
                FROM core_employee WHERE company_id = %s
                """,
                (company_id, asset_id, company_id),
            )
            waits.append(time.perf_counter() - started)
            time.sleep(0.005)


def main() -> None:
    stop, waits = threading.Event(), list[float]()
    writer = threading.Thread(target=write_until, args=(stop, waits))
    writer.start()
    time.sleep(2)
    started = time.perf_counter()
    command = [sys.executable, "manage.py", "migrate", "--noinput"]
    result = subprocess.run(command, capture_output=True, text=True)  # noqa: S603
    took = time.perf_counter() - started
    time.sleep(1)
    stop.set()
    writer.join()
    print(f"migration: {'done' if result.returncode == 0 else 'FAILED'} in {took:.1f} s")
    print(f"writes: {len(waits)}, slowest {max(waits) * 1000:.0f} ms")
    if result.returncode:
        print(result.stderr[-2000:])


if __name__ == "__main__":
    main()
