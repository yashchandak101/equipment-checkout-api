# Kitroom

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

Kitroom keeps track of the equipment that a company shares: cameras, laptops, survey gear, vans. People check items out, return them and book them ahead. Everyone sees what's out, who has it and what's late.

![The board: every item hangs in its place, and a tag shows who has the ones that are out](docs/images/board.webp)

The board works like a tool wall in a workshop. What's here hangs in its place. What isn't leaves its painted shadow behind, with a tag that says who has it. When someone takes something, every open screen changes at once.

On a phone, you scan an item's label to take it or bring it back. That also works in a basement without internet: the phone remembers what you did, and tells everyone else once it's back.

Storing all that is easy. The hard part is staying right when two people ask for the same item in the same second, when a phone loses its connection halfway, when a server dies, or when a hundred companies share one database.

## Try it

```bash
git clone https://github.com/yashchandak101/equipment-checkout-api.git
cd equipment-checkout-api
docker compose up --build
```

Open http://localhost:3000 and press **Open a demo company**. You get 60 items, 8 people and 90 days of history to play with. "See it as someone else" shows what a manager or a member sees.

Then break it on purpose:

```bash
docker compose pause redis      # Redis stops answering. Check-outs still work.
docker compose unpause redis    # Webhooks that waited go out within 15 seconds.
```

The API has [its own pages](http://localhost:8000/api/v1/docs/), where you can try every request.

**On an Android phone:** download the app from the latest [Android run](../../actions/workflows/android.yml), under "Artifacts". Start Kitroom with your computer's address, so that the phone can find it on your Wi-Fi:

```bash
KITROOM_HOST=192.168.1.20 docker compose up --build
```

Open the web app at that address, press your name and choose "Use it on your phone". The app scans the code and you're signed in. Print some labels under **Equipment**, scan one, and try it again in airplane mode.

## What it guarantees

| When this happens | You get | Because of |
|---|---|---|
| 20 people ask for the same item at once | One check-out and 19 clear refusals | Row locks, backed by a [unique index](backend/core/models.py) |
| Two bookings overlap | A refusal from PostgreSQL itself | An [exclusion constraint](backend/core/models.py) on item and time |
| A query forgets to filter by company | Nothing, instead of someone else's data | [Row-level security](backend/companies/rls.py) in PostgreSQL |
| An app sends the same request twice | The first answer again, and one check-out | [Idempotency keys](backend/common/idempotency.py) saved with the change |
| A phone has no internet | It carries on, and tells the server later: once, in order, with the real times | [A queue on the phone](mobile/src/offline/sync.ts), saved after every step |
| A worker dies while sending a webhook | Another worker sends it | A [transactional outbox](backend/events/deliveries.py) in PostgreSQL |
| Redis hangs | Check-outs that still work, and webhooks that wait | Short timeouts and a [circuit breaker](backend/common/breaker.py) |
| A live connection drops | A screen that reconnects and catches up | [One hub per process](backend/live/hub.py), and a reload after every gap |
| A script gets into the page | No tokens to steal | [Cookies that scripts can't read](web/src/proxy.ts), and a strict content policy |

[The tests](backend/tests) cover these on real PostgreSQL and Redis. [Design decisions](docs/decisions.md) explains the choices and what they cost.

## How it fits together

```mermaid
flowchart TD
    browser([Browser]) -->|pages and requests| web["Web app<br/>Next.js"]
    browser <-->|live changes| live["Live server<br/>Django Channels"]
    programs([Other programs]) -->|API keys| api
    web -->|adds the access token| api["API<br/>Django REST Framework"]
    phone(["Phone app<br/>React Native"]) -->|"what happened,<br/>now or two days ago"| api
    phone -->|photos| s3[("S3")]
    worker -->|smaller copies| s3
    api -->|"check-out, event and webhook,<br/>all in one transaction"| db[("PostgreSQL<br/>row-level security")]
    api -.->|"something changed"| redis[(Redis)]
    redis -.-> live
    redis -.->|wake up| worker["Workers<br/>Celery"]
    worker <-->|"claim what's due,<br/>save the result"| db
    worker -->|signed webhooks| other([Other systems])
```

Dotted lines are only shortcuts. If Redis is down, screens stop updating by themselves and webhooks wait in PostgreSQL, but nothing is lost.

| Folder | What's in it |
|---|---|
| [`backend/core`](backend/core) | Equipment, check-outs and bookings. The rules are in `services.py` |
| [`backend/companies`](backend/companies) | Companies, people, roles, API keys, and the walls between companies |
| [`backend/photos`](backend/photos) | Photos of an item's condition: uploads, smaller copies, clean-up |
| [`backend/events`](backend/events) | The history of everything, and webhooks |
| [`backend/live`](backend/live) | Tells open screens what changed |
| [`backend/common`](backend/common) | Idempotency keys, errors, rate limits, logs and health checks |
| [`web`](web) | The web app: Next.js, TypeScript, TanStack Query and Tailwind |
| [`mobile`](mobile) | The phone app: React Native with Expo. The queue for offline work is in `src/offline` |
| [`deploy`](deploy) | What a server needs |

## How fast it is

With 20 companies and 2 million check-outs, on one 2-core machine that also ran the database and the simulated users:

| | |
|---|---:|
| Newest check-outs of a company with a million of them | 8 ms |
| The same, two years back | 8 ms |
| Everything on the board, for 2,000 items | 54 ms |
| 100 people at once, typical response | 21 ms |
| 100 people at once, 95% answered within | 75 ms |

The [load test](docs/load-test.md) has the method, the limits and how to run it yourself.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && pytest   # needs PostgreSQL, Redis and storage
cd web && npm ci && npm test && npm run e2e                   # e2e needs docker compose up
cd mobile && npm ci && npm test && npm run export && npm run e2e
```

- **Races:** up to 20 threads go for the same record at the same instant, each on its own database connection.
- **Random sequences:** [Hypothesis](https://hypothesis.readthedocs.io) invents hundreds of series of check-outs, returns and bookings, and checks the rules after every step.
- **Walls between companies:** every address in the API is asked for another company's records, and has to answer "not found".
- **In a real browser:** Chrome does what people do, on a desktop and a phone, checks that another screen follows, and looks for barriers for people with disabilities.
- **On a phone:** the same Chrome plays a phone with a camera that sees QR codes. It takes and returns things without a connection, gets closed, and comes back. On an [emulated Android phone](mobile/e2e/android/run.sh), the real app does that too.
- **From the outside:** CI starts everything in Docker, uses it like a client would, freezes Redis, and does that again.

CI also checks style, types, missing migrations, production settings, and that the web app's types match the API. It needs 90% coverage. When it passes on `main`, Docker images tagged with the commit go to GitHub's registry.
