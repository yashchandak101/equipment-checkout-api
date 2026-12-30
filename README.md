# Equipment Check-Out API

A REST API for tracking equipment that employees check out and return. It stops two people taking the same item, limits how much one person can hold, and flags anything overdue.

Built with Django, Django REST Framework, PostgreSQL, Celery and Redis.

## Rules it enforces

- An asset can only be checked out while it's available. A second request for it gets a `409`.
- Only active employees can check things out, up to 3 open check-outs each.
- The due date must be in the future and no more than 30 days away.
- A returned item becomes available again, or goes to maintenance if the return says it needs it.
- An hourly job records at most one notice per overdue check-out per day, however often it runs.

## How check-outs stay safe under concurrency

`POST /checkouts/` locks the asset row and then the employee row with `SELECT ... FOR UPDATE`, inside one transaction. If two requests arrive together for the same asset, the second waits for the first to commit, re-reads the status and gets a `409`. Locking the employee row protects the 3-item limit in the same way.

`TestCheckOutConcurrency` checks this on a real PostgreSQL database. Two threads with separate connections request the same asset, and exactly one must succeed. SQLite can't lock rows, so the test is skipped there.

## Quick start with Docker

```bash
git clone <repository-url> equipment-checkout-api
cd equipment-checkout-api
cp .env.example .env          # the defaults work for local use

docker compose up --build -d
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py seed_demo_data   # optional, safe to run again
```

This starts the web app, PostgreSQL, Redis, a Celery worker and Celery Beat. The API is at `http://localhost:8000/api/v1/`, with interactive docs at `/api/v1/docs/`.

### Without Docker

SQLite is enough to explore the API and run most of the tests:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

export USE_SQLITE=1
python manage.py migrate
python manage.py seed_demo_data
python manage.py runserver
```

## Endpoints

All paths are under `/api/v1/`.

| Method and path | What it does |
|---|---|
| `POST /assets/` | Creates an asset |
| `GET /assets/` | Lists assets, 20 per page. Filters: `?status=`, `?category=`, `?search=` (name or asset tag) |
| `GET /assets/{id}/` | Shows one asset, including who holds it now |
| `POST /checkouts/` | Checks out an asset. Body: `{asset_tag, employee_code, due_at}` |
| `GET /checkouts/`, `GET /checkouts/{id}/` | Lists check-outs, or shows one |
| `POST /checkouts/{id}/return/` | Returns an asset. Body: `{condition_note, needs_maintenance}` |
| `GET /employees/{employee_code}/summary/` | Four figures for one employee, in a single aggregate query |
| `GET /reports/overdue/` | Open check-outs past their due date, most overdue first |
| `GET /health/` | Reports whether the database is reachable. No login needed |
| `POST /auth/token/`, `POST /auth/token/refresh/` | Gets or refreshes a JWT |
| `GET /schema/`, `GET /docs/` | OpenAPI schema and Swagger UI |

## Authentication

Every endpoint except `/health/` needs a login. Two methods work side by side.

**JWT:**

```bash
curl -X POST -H "Content-Type: application/json" \
  -d '{"username": "<user>", "password": "<pass>"}' \
  http://localhost:8000/api/v1/auth/token/
# -> {"access": "...", "refresh": "..."}

curl -H "Authorization: Bearer <access>" http://localhost:8000/api/v1/assets/
```

**Static token:**

```bash
docker compose exec web python manage.py drf_create_token <username>

curl -H "Authorization: Token <key>" http://localhost:8000/api/v1/assets/
```

## Rate limits

| Who or what | Limit |
|---|---|
| Signed-in user | 300 requests a minute |
| Anonymous | 30 requests a minute |
| `POST /checkouts/` | 20 a minute per user |

Going over a limit returns `429` with a `Retry-After` header.

## Tests

```bash
USE_SQLITE=1 python -m pytest core/tests -v              # fast, skips the concurrency test
docker compose exec web python -m pytest core/tests -v   # everything, on PostgreSQL
```

The 26 tests cover the check-out rules, concurrency, the overdue report and its query count, the hourly job, rate limits, JWT login and the OpenAPI schema.

## CI/CD

**`ci.yml`** runs on every pull request and every push to `main`. It lints the code, runs the tests against PostgreSQL 16 and Redis 7, fails if a migration is missing, and checks that the Docker image builds.

**`cd.yml`** runs only after CI passes on `main`. It publishes the image to GitHub Container Registry, tagged with the commit SHA, then migrates and deploys over SSH.

The migrate and deploy steps need a server address and SSH key in the repository secrets. Until those are set, they print a warning and skip, so deployment hasn't been tested on a real server yet.

## Design decisions

- **One source of truth for who holds an asset.** `current_holder` comes from the open check-out instead of a second field on the asset, at the cost of one indexed query.
- **The database prevents duplicate notices.** A unique constraint on check-out and date makes the hourly job safe to retry, even if two workers run it at once.
- **Overdue means strictly past the due date.** The report sorts by the oldest due date first.
- **The health check returns `503` when the database is down**, so monitoring tools can act on the status code alone.
- **Demo data is safe to load twice.** Each demo check-out carries a `SEED:` marker, because its dates are relative to today and can't identify it.
