# Kitroom

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

Kitroom runs a rental shop for cameras, lights and sound: on its website, at the counter, and in the storeroom. It also works for a company that only shares its equipment. Colleagues and customers take things from the same shelf, and nobody can have what's promised to someone else.

![The board: every item hangs in its place, and a tag shows who has the ones that are out](docs/images/board.webp)

The board works like a tool wall in a workshop. What's here hangs in its place. What isn't leaves its painted shadow behind, with a tag that says who has it. When someone takes something, every open screen changes at once.

![The storeroom in 3D: six racks, and one camera with a yellow frame around it](docs/images/storeroom.webp)

The storeroom shows the same in 3D. Search for something, and you walk up to its hook. Managers rearrange it with two clicks.

On a phone, you scan an item's label to take it or bring it back. That also works in a basement without internet: the phone remembers what you did, and tells everyone else once it's back.

![The Android app: the scanner, the items, and a camera being taken without a connection](docs/images/phone.webp)

![The shop: customers pick their days and see what's free, what it costs, and what's gone](docs/images/shop.webp)

In the shop, customers pick their days, pay a deposit, and pick things up. Kitroom works out the price, the GST and the late fees, writes the invoices, and pays the deposit back.

A new shop starts with the price list that it has already. Kitroom [makes sense of it](backend/spreadsheets/reading.py), even if the headings are called "Nos." and "Rent / Day", a price is "1,500/-", and "LIGHTS" stands in a row of its own. It says what it understood before it saves anything, and then the shop can open.

![At the counter: days, items, a customer who came before, and what they pay now](docs/images/counter.webp)

Most customers still walk in or call. At the counter, you scan what they want, find them by their phone number, and take cash, UPI or only a part of it. Then:

- **They sign** on your screen or on their own phone, for exactly these items, with every battery and charger on the list.
- **You look at their ID.** Kitroom remembers that you did, and not the number.
- **Kits** have one price for a camera, a lens and two lights. They're put together when someone comes, so nothing waits for them on the shelf.
- **Someone is late?** One button opens WhatsApp with the right words in it. Colleagues see that you wrote.
- **In the evening,** you count the cash, and know on the same day if something is missing.
- **Every month,** your accountant gets one file, with the tables of GSTR-1 in it.

![The map: a van, the way that it took today, and a camera that left without a check-out](docs/images/map.webp)

Expensive things can have a tracker. The map shows where they are, where they've been, and warns you when something leaves that nobody has checked out.

![The assistant: an answer with the passage of the manual that it comes from, and a booking that waits for a button](docs/images/ask.webp)

Or just ask. The assistant knows who has what and what's free, and it has read the manuals. It can prepare a booking, but only you can press the button. Claude can answer, or a model on your own machine. [How often they're right](docs/assistant.md#how-often-its-right) is measured.

![Reports: what was taken, what came back late, what it earned, and when it's busy](docs/images/reports.webp)

Reports show what gets used and what only gathers dust. Managers also hear what will [probably come back late](docs/predictions.md), and why, while there's still time to ask.

Storing all that is easy. The hard part is staying right when two people ask for the same item in the same second, when a payment arrives twice or not at all, when a phone loses its connection halfway, or when a hundred companies share one database.

## Try it

```bash
git clone https://github.com/yashchandak101/equipment-checkout-api.git
cd equipment-checkout-api
docker compose up --build
```

Open http://localhost:3000 and press **Open a demo company**. You get 60 items, 8 people, 90 days of history and a shop with customers. "See it as someone else" shows what a manager or a member sees.

To rent something yourself, press **Visit the shop** on the Shop page. You pay at a practice bank, which can also pretend that its message got lost. Then hand your items over under **Rentals**, take them back, and look at **Money**. Or press **New rental** there, and be the person at the counter. Every email that Kitroom sends arrives in [a mailbox of its own](http://localhost:1080).

Then break it on purpose:

```bash
docker compose pause redis      # Redis stops answering. Check-outs still work.
docker compose unpause redis    # Webhooks that waited go out within 15 seconds.
```

That starts what Kitroom needs. This also starts what makes it better: the live map with its Rust gateway, Kafka and Cassandra, Elasticsearch for typing mistakes, RabbitMQ, and [Grafana](http://localhost:3001) to see how all of them are doing. Give Docker 8 GB of memory.

```bash
docker compose --env-file full.env up --build
```

In both, a few rules play the language model, so that the assistant works without a key. This adds a real one, which runs on your own machine. It's a download of 4 GB, and without a graphics card, an answer takes a minute or two:

```bash
docker compose --env-file ai.env up --build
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
| Two customers want the last camera on the same day | One gets 15 minutes to pay. The other sees that it's gone | The same constraint. Customers and colleagues share it |
| Someone pays, and the message about it gets lost | A confirmed rental, five minutes later at most | [Three ways to hear about it](backend/rentals/payments.py), and one place that counts it |
| Someone changes a word in a signed agreement | A refusal from PostgreSQL, and a fingerprint that doesn't fit | [Agreements that never change](backend/rentals/agreements.py), and a copy in the customer's mail |
| A customer pays while a colleague counts the cash | The count is refused, and shows the new amount | [The books](backend/money/cash.py) know what the page had shown |
| A laptop is stolen while it's signed in | One click, and it's signed out | [A number in every token](backend/companies/authentication.py) |
| Code writes an amount that doesn't add up | Nothing is saved | A [trigger in PostgreSQL](backend/money/migrations/0001_initial.py) that checks every entry in the books |
| A query forgets to filter by company | Nothing, instead of someone else's data | [Row-level security](backend/companies/rls.py) in PostgreSQL |
| An app sends the same request twice | The first answer again, and one check-out | [Idempotency keys](backend/common/idempotency.py) saved with the change |
| A phone has no internet | It carries on, and tells the server later: once, in order, with the real times | [A queue on the phone](mobile/src/offline/sync.ts), saved after every step |
| A worker dies while sending a webhook | Another worker sends it | A [transactional outbox](backend/events/deliveries.py) in PostgreSQL |
| Redis hangs | Check-outs that still work, and webhooks that wait | Short timeouts and a [circuit breaker](backend/common/breaker.py) |
| Elasticsearch is down, or behind | Searches in PostgreSQL | [Triggers that note every change](backend/search/migrations/0001_initial.py), and a fallback |
| Kafka is down | Trackers that keep their positions and send them later | A [gateway](gateway/src/queue.rs) that only says "I have it" once Kafka does |
| Cassandra hangs | A map that goes on, and a history that catches up | [Two readers](backend/tracking/consumer.py) that don't know each other |
| A new version replaces the old one | Nothing that anyone notices | [Programs that finish first](deploy/helm/kitroom/templates/_program.tpl), and [migrations that only add](backend/tests/test_migrations.py) |
| The server burns down | A new one from last night's backup, with one command | [Backups that get restored every week](deploy/ansible/roles/backups) to see whether they're any good |
| A manual tells the assistant to book something | At worst, a button that nobody asked for | [Tools that only prepare](backend/assistant/tools.py), and that run as the person who asks |
| A live connection drops | A screen that reconnects and catches up | [One hub per process](backend/live/hub.py), and a reload after every gap |
| A script gets into the page | No tokens to steal | [Cookies that scripts can't read](web/src/proxy.ts), and a strict content policy |

[The tests](backend/tests) cover these on real PostgreSQL, Redis and Elasticsearch. [Design decisions](docs/decisions.md) explains the choices and what they cost.

## How it fits together

```mermaid
flowchart TD
    browser(["Colleagues and customers"]) -->|pages and requests| web["Web app and shop<br/>Next.js"]
    browser <-->|live changes| live["Live server<br/>Django Channels"]
    programs([Other programs]) -->|API keys| api
    programs -->|"MCP, if it's an AI"| live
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
    api <-->|"orders, proof,<br/>refunds, payouts"| bank(["Razorpay"])
    api -.->|searches| search[("Elasticsearch")]
    worker -->|what changed| search
    worker <-->|questions| model(["Claude, or a model<br/>of your own"])
```

Dotted lines are only shortcuts. If Redis is down, screens stop updating by themselves and webhooks wait in PostgreSQL, but nothing is lost. If Elasticsearch is down, PostgreSQL searches.

Trackers have a way of their own, because there can be thousands of them, and they never sleep:

```mermaid
flowchart LR
    trackers([Trackers]) -->|"positions,<br/>saved up without a signal"| gateway["Gateway<br/>Rust, Axum"]
    api["API"] -->|"who may send"| kafka[("Kafka")]
    kafka -->|"who may send"| gateway
    gateway -->|"answers once<br/>every copy has it"| kafka
    kafka --> map["Reader for the map"]
    kafka --> history["Reader for the history"]
    map -->|"moves pins,<br/>raises alerts"| db[("PostgreSQL")]
    map -.->|"something moved"| redis[(Redis)]
    history --> old[("PostgreSQL, or Cassandra<br/>for thousands of trackers")]
```

| Folder | What's in it |
|---|---|
| [`backend/core`](backend/core) | Equipment, check-outs and bookings. The rules are in `services.py` |
| [`backend/companies`](backend/companies) | Companies, people, roles, signing in, API keys, and the walls between companies |
| [`backend/rentals`](backend/rentals) | The shop, prices, and a rental from the first click to the returned deposit |
| [`backend/money`](backend/money) | Payments, refunds, invoices, the cash box, and books where both sides add up |
| [`backend/spreadsheets`](backend/spreadsheets) | Excel lists, in and out |
| [`backend/search`](backend/search) | One search for everything, and how the index follows the database |
| [`backend/tracking`](backend/tracking) | The map: positions from Kafka, alerts, and where old ones are kept |
| [`backend/storeroom`](backend/storeroom) | Racks, hooks, and what belongs on them |
| [`backend/photos`](backend/photos) | Photos of an item's condition: uploads, smaller copies, clean-up |
| [`backend/assistant`](backend/assistant) | Questions, the tools that look things up, and changes that wait for a button. The same tools for other AI programs |
| [`backend/documents`](backend/documents) | Manuals: reading PDF and Word files, and finding the passage that answers a question |
| [`backend/reports`](backend/reports) | What gets used, what comes back late and what earns, and the GST file for the accountant |
| [`backend/predictions`](backend/predictions) | Who will probably be late, and the reason |
| [`backend/events`](backend/events) | The history of everything, and webhooks |
| [`backend/live`](backend/live) | Tells open screens what changed |
| [`backend/common`](backend/common) | Idempotency keys, errors, rate limits, logs, traces and health checks |
| [`gateway`](gateway) | Takes positions from trackers: Rust, Axum, Tokio and Tower |
| [`web`](web) | The web app: Next.js, TypeScript, TanStack Query and Tailwind. The storeroom is React Three Fiber |
| [`mobile`](mobile) | The phone app: React Native with Expo. The queue for offline work is in `src/offline` |
| [`deploy`](deploy) | [One server](deploy/ansible) with Ansible, [a cluster](deploy/helm/kitroom) with Helm and Argo CD, [AWS](deploy/terraform) with Terraform, and [what watches over it](deploy/monitoring) |

## Running it

| | For | Costs about |
|---|---|---:|
| [One server](docs/operations/deploy.md#one-server), set up by Ansible | A small company, or a demo | 5 to 15 dollars a month |
| [Kubernetes on AWS](docs/operations/deploy.md#kubernetes-on-aws), with Terraform, Helm and Argo CD | Many companies | 250 dollars a month and up |

![Grafana: what's left of this month's budget for mistakes, and how quickly it's used up](docs/images/promises.webp)

There are [five promises](docs/operations/promises.md) about what people notice, such as "the API answers within half a second". Someone is called when one of them is about to break, and not when a server is busy. For every alert there's [a page that says what to do](docs/operations/runbooks.md), and we [break things on purpose](docs/operations/drills.md) to see whether it's right.

## How fast it is

With 20 companies and 2 million check-outs, on one 2-core machine that also ran the database and the simulated users:

| | |
|---|---:|
| Newest check-outs of a company with a million of them | 8 ms |
| The same, two years back | 8 ms |
| Everything on the board, for 2,000 items | 54 ms |
| 100 people at once, typical response | 21 ms |
| 100 people at once, 95% answered within | 75 ms |
| Reports from trackers, through one gateway | over 12,000 a second |
| The passage that answers a question, out of 5,000 | 52 ms |

The gateway shared 4 cores with Kafka and everything else. The [load test](docs/load-test.md) has the method, the limits and how to run it yourself.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && pytest   # needs the services from Docker
cd web && npm ci && npm test && npm run e2e                   # e2e needs docker compose up
cd mobile && npm ci && npm test && npm run export && npm run e2e
```

- **Races:** up to 20 threads go for the same record at the same instant, each on its own database connection.
- **Random sequences:** [Hypothesis](https://hypothesis.readthedocs.io) invents hundreds of series of check-outs, bookings, rentals, payments and returns. After every step, it checks the rules and adds up the books.
- **Walls between companies:** every address in the API is asked for another company's records, and has to answer "not found".
- **In a real browser:** Chrome does what people do, on a desktop and a phone, checks that another screen follows, and looks for barriers for people with disabilities.
- **On a phone:** the same Chrome plays a phone with a camera that sees QR codes. It takes and returns things without a connection, gets closed, and comes back. On an [emulated Android phone](mobile/e2e/android/run.sh), the real app does that too.
- **With real language models:** when the assistant changes, three small ones answer [100 questions](backend/assistant/evaluation/questions.toml) with known answers. It counts what they looked up, whether the right name is in the answer, and whether exactly the right change was prepared.
- **From the outside:** CI starts everything in Docker, uses it like a client would, freezes Redis, RabbitMQ and Cassandra one after the other, and does that again.
- **While it changes:** [one test](.github/workflows/kubernetes.yml) replaces every program in a real cluster while people work, and [another one](.github/workflows/server.yml) does that on a single server, burns it down, and restores it from a backup. No request may fail.

CI also checks style, types, missing migrations, production settings, and that the web app's types match the API. It needs 90% coverage. When it passes on `main`, Docker images tagged with the commit go to GitHub's registry.
