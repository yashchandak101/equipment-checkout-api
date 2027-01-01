# Load test

## Setup

- **Data:** 20 companies with 2 million check-outs over three years, 50,000 items, 5,000 people and 2,000 accounts. One company is much bigger than the others, as in real life: it has half of everything. 10,000 items are out, a third of them late.
- **Machine:** one virtual server with 2 cores (2.3 GHz) and 7 GB of memory. It ran the API, PostgreSQL 16, Redis and the simulated users together, so they competed for the same two cores.
- **API:** 3 Gunicorn processes with 4 threads each. PostgreSQL used its default settings.

## One request at a time

Middle value of 25 requests, for the company with a million check-outs.

| Request | Time | Size |
|---|---:|---:|
| Newest check-outs | 8 ms | 5 KB |
| Check-outs from two years ago | 8 ms | 6 KB |
| Late items | 7 ms | 4 KB |
| Search for an item | 7 ms | 5 KB |
| One item and who has it | 7 ms | under 1 KB |
| One person's totals | 5 ms | under 1 KB |
| Numbers for the dashboard | 12 ms | under 1 KB |
| The board, with 2,000 items | 54 ms | 337 KB |

The first version of this project served one company, without these indexes. Its newest check-outs took 1,082 ms, and a page from far back took 2,850 ms. What made the difference:

- **An index in the order of the list, and cursors.** PostgreSQL reads 21 rows instead of sorting a million.
- **Small indexes for items that are out.** They hold 10,000 rows and stay small, however long the history gets.
- **A connection pool.** The first version opened a new database connection for every request.

## Many people at once

One in twenty is a manager. They browse, look at items, check out, return, book and cancel, and the managers open the report of late items. Each row is one minute.

| People | Requests per second | Typical | 95% within | 99% within | Errors |
|---:|---:|---:|---:|---:|---:|
| 50 | 57 | 16 ms | 140 ms | 380 ms | 0 |
| 100 | 111 | 21 ms | 75 ms | 520 ms | 0 |
| 150 | 156 | 47 ms | 230 ms | 820 ms | 0 |
| 200 | 181 | 190 ms | 580 ms | 1,000 ms | 0 |
| 250 | 186 | 280 ms | 1,300 ms | 1,600 ms | 0 |

The limit on this machine is about 185 requests a second. Both cores are fully busy by then, mostly with Python. More processes on more cores is the next step.

With one company and without row-level security, the limit was about 200. So keeping companies apart costs about a tenth.

Afterwards, a check of the whole database found every item's status right, and no check-out that mixed two companies.

## Reports from trackers

[A flood](../gateway/examples/flood.rs) of small reports from 20,000 trackers, with one position in each, against one gateway and a real Kafka. All of it ran on one GitHub machine with 4 cores, together with the other 22 programs. These machines aren't all alike: the first number of each pair is from the slower one, and the second from the faster one.

| At the same time | Accepted per second | Half within | 99% within |
|---:|---:|---:|---:|
| 64 | 8,600 to 10,400 | 6 to 7 ms | 13 to 21 ms |
| 256 | 12,300 to 20,100 | 12 to 19 ms | 32 to 52 ms |
| 1,024 | 10,900 to 17,700 | 54 to 87 ms | 144 to 238 ms |

"Accepted" means that Kafka has it. With 1,024 at the same time, the gateway also told one in seven to try again later, right away, instead of letting everyone wait. The trackers keep these positions and send them again. It used 7 MB of memory.

Ten thousand trackers that report every ten seconds are 1,000 reports a second.

Then the readers have to keep up. This is how quickly one of each worked through 600,000 reports that were waiting in Kafka, on the same machine:

| Reader | At first | Now |
|---|---:|---:|
| The map, in PostgreSQL | 825 a second | 6,200 a second |
| The history, in Cassandra | 3,300 a second | 3,500 a second |

So at first, the map couldn't have followed ten thousand trackers. For every single report, it asked PostgreSQL whether that tracker has an open alert, and nearly none has. Now it asks once for all 500 reports of a batch. A test counts these questions.

## Changing a table while it's in use

A script kept writing to the check-out table while a migration added indexes and rules to 2 million rows. Three runs each.

| Migration | Took | Longest wait for a write |
|---|---:|---:|
| The one Django generates | 5.2 to 5.9 s | 2.4 to 2.6 s |
| The one in this repository (`core/0003`) | 6.3 to 6.7 s | 0.2 to 0.3 s |

Moving 2 million check-outs into their company (`core/0005`) took 40 seconds and does block the table. It only runs once.

## Run it yourself

You need PostgreSQL and Redis, an empty database, and `backend/.env` copied from `backend/.env.example`.

```bash
cd backend
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py seed_load_data        # about a minute

gunicorn -c config/gunicorn.py config.wsgi
locust -f loadtest/locustfile.py --host http://localhost:8000 --headless -u 100 -r 50 -t 60s --reset-stats
```

Your numbers will differ with your hardware. Compare runs on the same machine.
