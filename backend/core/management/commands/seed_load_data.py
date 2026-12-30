"""Fills an empty database with years of history, for load testing.

The accounts it creates have predictable tokens, so it only runs in debug mode.
"""

from typing import Any

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connection

from core.access import MANAGERS
from core.models import Asset

ASSETS = 50_000
EMPLOYEES = 5_000
OPEN_CHECKOUTS = 10_000
ACCOUNTS = 2_000
MANAGER_ACCOUNTS = 100

SQL = """
INSERT INTO auth_user (username, password, first_name, last_name, email,
                       is_superuser, is_staff, is_active, date_joined)
SELECT 'load' || i, '!', '', '', '', false, false, true, now()
FROM generate_series(1, %(accounts)s) i;

INSERT INTO authtoken_token (key, user_id, created)
SELECT md5(username) || '00000000', id, now() FROM auth_user WHERE username LIKE 'load%%';

INSERT INTO core_employee (employee_code, full_name, email, is_active, user_id)
SELECT 'EMP-' || lpad(i::text, 5, '0'), 'Employee ' || i, 'employee' || i || '@example.com', true,
       (SELECT id FROM auth_user WHERE username = 'load' || i)
FROM generate_series(1, %(employees)s) i;

INSERT INTO core_asset (asset_tag, name, category, status, purchase_date, created_at, updated_at)
SELECT 'LT-' || lpad(i::text, 6, '0'),
       (ARRAY['Sony A7 III', 'Canon R5', 'Dell XPS 15', 'MacBook Pro 16',
              'LIDAR Scanner', 'Thermal Camera', 'Survey Van', 'Survey Drone'])[1 + i %% 8]
           || ' #' || i,
       (ARRAY['CAMERA', 'CAMERA', 'LAPTOP', 'LAPTOP',
              'SENSOR', 'SENSOR', 'VEHICLE', 'VEHICLE'])[1 + i %% 8],
       CASE WHEN i <= %(open)s THEN 'CHECKED_OUT' ELSE 'AVAILABLE' END,
       current_date - 400, now(), now()
FROM generate_series(1, %(assets)s) i;

-- Three years of finished check-outs, spread evenly over assets and people.
INSERT INTO core_checkout
    (asset_id, employee_id, checked_out_at, due_at, returned_at, condition_note)
SELECT first_asset + (i::bigint * 7919) %% %(assets)s,
       first_employee + (i::bigint * 104729) %% %(employees)s,
       t, t + interval '14 days', t + (1 + i %% 13) * interval '1 day', ''
FROM (SELECT min(id) AS first_asset FROM core_asset) a,
     (SELECT min(id) AS first_employee FROM core_employee) e,
     LATERAL (SELECT i, now() - interval '30 days'
                        - interval '3 years' * (1 - i / %(finished)s::float) AS t
              FROM generate_series(1, %(finished)s) i) s;

-- Open ones: two per person, about a third of them overdue.
INSERT INTO core_checkout
    (asset_id, employee_id, checked_out_at, due_at, returned_at, condition_note)
SELECT first_asset + i - 1, first_employee + i %% %(employees)s, now() - interval '12 days',
       now() - interval '10 days' + (i %% 30) * interval '1 day', NULL, ''
FROM (SELECT min(id) AS first_asset FROM core_asset) a,
     (SELECT min(id) AS first_employee FROM core_employee) e,
     generate_series(1, %(open)s) i;
"""


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--checkouts", type=int, default=2_000_000)

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEBUG:
            raise CommandError("This creates accounts with known tokens. Use it in debug mode.")
        if Asset.objects.exists():
            raise CommandError("Use an empty database, so that the results can be compared.")
        self.stdout.write("Adding data. Two million check-outs take about a minute.")
        numbers = {
            "accounts": ACCOUNTS,
            "employees": EMPLOYEES,
            "assets": ASSETS,
            "open": OPEN_CHECKOUTS,
            "finished": options["checkouts"] - OPEN_CHECKOUTS,
        }
        with connection.cursor() as cursor:
            for statement in SQL.split(";\n"):
                if statement.strip():
                    cursor.execute(statement, numbers)
            cursor.execute("VACUUM ANALYZE")
        managers = User.objects.filter(
            username__in=[f"load{i}" for i in range(1, MANAGER_ACCOUNTS + 1)]
        )
        Group.objects.get(name=MANAGERS).user_set.add(*managers)
        self.stdout.write(f"Done: {options['checkouts']:,} check-outs and {ASSETS:,} assets.")
