"""Fills an empty database with twenty companies and years of history, for load testing.

One company is much bigger than the others, as in real life: it has half of everything.
The API keys it creates are predictable, so it only runs in debug mode.
"""

from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connection

from companies.tenancy import for_all_companies
from core.models import Asset

COMPANIES = 20
ACCOUNTS = 2_000
ASSETS = 50_000
EMPLOYEES = 5_000
OPEN_CHECKOUTS = 10_000

SQL = """
INSERT INTO companies_company
    (name, slug, timezone, items_per_person, longest_loan_days, created_at)
VALUES ('Load test ' || %(number)s, 'load-' || %(number)s, 'Asia/Kolkata', 5, 30, now());

INSERT INTO core_category (company_id, name, slug, shape)
SELECT currval('companies_company_id_seq'), initcap(slug), slug, 'case'
FROM unnest(ARRAY['cameras', 'laptops', 'sensors', 'vehicles']) slug;

INSERT INTO auth_user (username, password, first_name, last_name, email,
                       is_superuser, is_staff, is_active, date_joined)
SELECT 'load' || i, '!', '', '', '', false, false, true, now()
FROM generate_series(%(first_account)s, %(last_account)s) i;

INSERT INTO core_employee (company_id, employee_code, full_name, email, is_active, role, user_id)
SELECT currval('companies_company_id_seq'), 'EMP-' || lpad(i::text, 5, '0'), 'Employee ' || i,
       'employee' || i || '@example.com', true,
       CASE WHEN i <= greatest(%(accounts)s / 20, 1) THEN 'MANAGER' ELSE 'MEMBER' END,
       (SELECT id FROM auth_user
        WHERE i <= %(accounts)s AND username = 'load' || (%(first_account)s + i - 1))
FROM generate_series(1, %(employees)s) i;

-- The key of account 7 is "kr_load7". The table only holds hashes.
INSERT INTO companies_apikey
    (company_id, created_by_id, name, shown_as, key_hash, permissions, created_at)
SELECT e.company_id, e.id, 'Load test', left('kr_' || u.username, 9),
       encode(sha256(('kr_' || u.username)::bytea), 'hex'),
       ARRAY['act_for_others', 'view_reports'], now()
FROM core_employee e JOIN auth_user u ON u.id = e.user_id
WHERE e.company_id = currval('companies_company_id_seq');

INSERT INTO core_asset (company_id, asset_tag, label_code, name, category_id, status,
                        serial_number, purchase_date, created_at, updated_at)
SELECT currval('companies_company_id_seq'), 'LT-' || lpad(i::text, 6, '0'),
       'LT' || currval('companies_company_id_seq') || 'X' || i,
       (ARRAY['Sony A7 III', 'Dell XPS 15', 'LIDAR Scanner', 'Survey Van'])[1 + i %% 4]
           || ' #' || i,
       (SELECT min(id) FROM core_category
        WHERE company_id = currval('companies_company_id_seq')) + i %% 4,
       CASE WHEN i <= %(open)s THEN 'CHECKED_OUT' ELSE 'AVAILABLE' END,
       '', current_date - 400, now(), now()
FROM generate_series(1, %(assets)s) i;

-- Three years of finished check-outs, spread evenly over assets and people.
INSERT INTO core_checkout
    (company_id, asset_id, employee_id, checked_out_at, due_at, returned_at, condition_note)
SELECT currval('companies_company_id_seq'),
       first_asset + (i::bigint * 7919) %% %(assets)s,
       first_employee + (i::bigint * 104729) %% %(employees)s,
       t, t + interval '14 days', t + (1 + i %% 13) * interval '1 day', ''
FROM (SELECT min(id) AS first_asset FROM core_asset
      WHERE company_id = currval('companies_company_id_seq')) a,
     (SELECT min(id) AS first_employee FROM core_employee
      WHERE company_id = currval('companies_company_id_seq')) e,
     LATERAL (SELECT i, now() - interval '30 days'
                        - interval '3 years' * (1 - i / %(finished)s::float) AS t
              FROM generate_series(1, %(finished)s) i) s;

-- Open ones: two per person, about a third of them overdue.
INSERT INTO core_checkout
    (company_id, asset_id, employee_id, checked_out_at, due_at, returned_at, condition_note)
SELECT currval('companies_company_id_seq'), first_asset + i - 1,
       first_employee + i %% %(employees)s, now() - interval '12 days',
       now() - interval '10 days' + (i %% 30) * interval '1 day', NULL, ''
FROM (SELECT min(id) AS first_asset FROM core_asset
      WHERE company_id = currval('companies_company_id_seq')) a,
     (SELECT min(id) AS first_employee FROM core_employee
      WHERE company_id = currval('companies_company_id_seq')) e,
     generate_series(1, %(open)s) i;
"""


# The key of tracker 7 is "ktr_7_load". gateway/examples/flood.rs sends with these.
TRACKERS = """
WITH numbered AS (
    SELECT nextval('tracking_tracker_id_seq') AS id, company_id, asset_id
    FROM (SELECT company_id, id AS asset_id FROM core_asset ORDER BY id LIMIT %s) items
)
INSERT INTO tracking_tracker
    (id, company_id, asset_id, key_hash, is_active, is_announced, created_at)
SELECT id, company_id, asset_id, encode(sha256(('ktr_' || id || '_load')::bytea), 'hex'),
       true, false, now()
FROM numbered
RETURNING id;
"""


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--checkouts", type=int, default=2_000_000)
        parser.add_argument("--trackers", type=int, default=0, help="How many items have one")

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEBUG:
            raise CommandError("This creates accounts with known keys. Use it in debug mode.")
        with for_all_companies():
            if Asset.objects.exists():
                raise CommandError("Use an empty database, so that the results can be compared.")
            self.stdout.write("Adding data. Two million check-outs take a minute or two.")
            next_account = 1
            for number in range(1, COMPANIES + 1):
                numbers = self.size_of(number, options["checkouts"], next_account)
                next_account = numbers["last_account"] + 1
                with connection.cursor() as cursor:
                    for statement in SQL.split(";\n"):
                        if statement.strip():
                            cursor.execute(statement, numbers)
            with connection.cursor() as cursor:
                if options["trackers"]:
                    cursor.execute(TRACKERS, [options["trackers"]])
                    ids = [row[0] for row in cursor.fetchall()]
                    self.stdout.write(f"Trackers {min(ids)} to {max(ids)}.")
                cursor.execute("ANALYZE")
        self.stdout.write(f"Done: {COMPANIES} companies, {options['checkouts']:,} check-outs.")

    def size_of(self, number: int, checkouts: int, first_account: int) -> dict[str, int]:
        """The first company gets half of everything, and the others share the rest."""

        def share(total: int) -> int:
            return total // 2 if number == 1 else total // 2 // (COMPANIES - 1)

        return {
            "number": number,
            "accounts": share(ACCOUNTS),
            "first_account": first_account,
            "last_account": first_account + share(ACCOUNTS) - 1,
            "employees": share(EMPLOYEES),
            "assets": share(ASSETS),
            "open": share(OPEN_CHECKOUTS),
            "finished": share(checkouts - OPEN_CHECKOUTS),
        }
