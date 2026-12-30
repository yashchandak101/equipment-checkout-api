# Equipment Check-Out API

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

An API for companies that lend equipment to their staff, such as cameras, laptops, sensors and vans. People check items out, return them and book them ahead. Managers see what's overdue and who had what.

Storing that is easy. The hard part is staying right when two people ask for the same item in the same second, when a phone loses its connection halfway, or when a server dies.

Built with Python 3.14, Django 6.1, Django REST Framework, PostgreSQL 16, Redis, Celery and Docker.

## What it guarantees

| When this happens | You get | Because of |
|---|---|---|
| 20 people ask for the same item at once | One check-out and 19 clear refusals | Row locks, backed by a [unique index](core/models.py) |
| Two bookings overlap | A refusal from PostgreSQL itself | An [exclusion constraint](core/models.py) on asset and time |
| An app sends the same request twice | The first answer again, and one check-out | [Idempotency keys](common/idempotency.py) saved with the change |
| A worker dies while sending a webhook | Another worker sends it | A [transactional outbox](events/deliveries.py) in PostgreSQL |
| Redis hangs | Check-outs that still work, and webhooks that wait | Short timeouts and a [circuit breaker](common/breaker.py) |
| A webhook points at an internal address | Nothing is sent | An [address check](events/transport.py) that also stops DNS tricks |
| Someone asks for a colleague's records | "Not found" | [Access rules](core/access.py) in every query |

[The tests](tests) cover every row, on real PostgreSQL and Redis. [Design decisions](docs/decisions.md) explains the choices and what they cost.

## How fast it is

With 2 million check-outs, on one 2-core machine that also ran the database and the simulated users:

| | Version 1 | Now |
|---|---:|---:|
| Newest check-outs | 1,082 ms | 5 ms |
| Check-outs 1 million rows back | 2,850 ms | 5 ms |
| Typical response with 40 people at once | 15 s | 10 ms |
| Longest blocked write while upgrading the table | 2.6 s | 0.3 s |

A realistic mix from 100 people runs at 114 requests a second, with 95% answered within 48 ms and no errors. The [load test](docs/load-test.md) has the method, the limits and how to run it yourself.

## How it fits together

```mermaid
flowchart TD
    app([App or kiosk]) -->|check out| api[API]
    api -->|"check-out, event and webhook,<br/>all in one transaction"| db[(PostgreSQL)]
    api -.->|wake up| redis[(Redis)]
    scheduler[Scheduler] -->|every 15 seconds| redis
    redis --> worker[Worker]
    worker <-->|"claim what's due,<br/>save the result"| db
    worker -->|signed webhook| other([Other systems])
```

The dotted line is only a shortcut. If Redis is down, webhooks wait in PostgreSQL and go out once it's back.

| Folder | What's in it |
|---|---|
| `core` | Assets, employees, check-outs and bookings. The rules are in `services.py` |
| `events` | The history of every asset, and webhooks |
| `common` | Idempotency keys, errors, rate limits, logs and health checks |
| `loadtest` | Simulated users, and a test that writes during a migration |

## Try it

```bash
git clone https://github.com/yashchandak101/equipment-checkout-api.git
cd equipment-checkout-api
docker compose up --build
```

Open http://localhost:8000/api/v1/docs/. It starts with demo data and four accounts: `asha`, `rohan`, `priya` and `manager`, all with the password `demo-password`. Send one to `POST /auth/token/`, then press Authorize and paste the `access` token.

Then break it on purpose:

```bash
docker compose pause redis      # Redis stops answering. Check-outs still work.
docker compose unpause redis    # Webhooks that waited go out within 15 seconds.
```

## Endpoints

Everything is under `/api/v1/`.

| | |
|---|---|
| `POST /auth/token/`, `/auth/token/refresh/` | Sign in, or stay signed in |
| `GET /assets/`, `/assets/{id}/` | Find assets and see who has one |
| `GET /assets/{id}/schedule/` | When an asset is taken |
| `GET /checkouts/`, `POST /checkouts/` | See check-outs, or check something out |
| `POST /checkouts/{id}/return/` | Return it |
| `GET /reservations/`, `POST /reservations/` | See bookings, or book ahead |
| `POST /reservations/{id}/cancel/` | Cancel a booking |
| `GET /employees/{code}/summary/` | One person's totals |
| **Managers only** | |
| `POST /assets/`, `/assets/{id}/finish-maintenance/` | Add an asset, or put it back in use |
| `GET /assets/{id}/history/` | Everything that happened to an asset |
| `GET /reports/overdue/` | What's late, longest first |
| `/webhooks/`, `/webhook-deliveries/` | Tell other systems, and see what arrived |
| **For machines** | |
| `GET /health/live/`, `/health/ready/` | Restart it? Send it traffic? |
| `GET /metrics` (not under `/api/v1/`) | Numbers for Prometheus |

Members act for themselves. Managers can act for anyone.

Every error has the same shape ([RFC 9457](https://www.rfc-editor.org/rfc/rfc9457)), with a `code` that programs can rely on:

```json
{
  "title": "Conflict",
  "status": 409,
  "code": "asset_reserved",
  "detail": "This asset is booked from 14 Jan 2027, 09:00 UTC."
}
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest          # needs PostgreSQL and Redis, see .env.example
```

- **Races:** up to 20 threads go for the same record at the same instant, each on its own database connection.
- **Random sequences:** [Hypothesis](https://hypothesis.readthedocs.io) invents hundreds of series of check-outs, returns and bookings, and checks the rules after every step.
- **From the outside:** CI starts the whole stack in Docker and uses it like a client would. Then it freezes Redis and does that again.

CI also checks style, types, missing migrations and production settings, and needs 90% coverage. When it passes on `main`, a Docker image tagged with the commit goes to GitHub's registry.
