# Load test

## Setup

- **Data:** 2 million check-outs over three years, 50,000 assets, 5,000 employees and 2,000 accounts. 10,000 check-outs are open, a third of them overdue.
- **Machine:** one virtual server with 2 cores (2.3 GHz) and 7 GB of memory. It ran the API, PostgreSQL 16, Redis and the simulated users together, so they competed for the same two cores.
- **API:** 3 Gunicorn processes with 4 threads each. PostgreSQL used its default settings.
- **Version 1** is commit `2b67bba`, with its own settings: 3 processes without threads. Both versions had the same data and the same traffic.

## One request at a time

Middle value of 10 to 40 requests.

| Request | Version 1 | Now |
|---|---:|---:|
| Newest check-outs | 1,082 ms | 5 ms |
| Check-outs, 1 million rows back | 2,850 ms | 5 ms |
| Overdue report | 102 ms, 762 KB | 5 ms, 4 KB a page |
| Asset search | 28 ms | 4 ms |
| Available assets | 14 ms | 5 ms |
| One asset with its holder | 10 ms | 5 ms |
| One employee's totals | 10 ms | 5 ms |

What made the difference:

- **An index in the order of the list, and cursors.** PostgreSQL reads 21 rows instead of sorting 2 million.
- **Small indexes for open check-outs.** They hold 10,000 rows and stay small, however long the history gets.
- **Pages for the overdue report.** Version 1 sent all 3,673 rows at once.
- **A connection pool.** Version 1 opened a new database connection for every request.

## 40 managers at once

They list check-outs, open the overdue report, look up assets and people, and lend items.

| | Version 1 | Now (three runs) |
|---|---:|---:|
| Requests answered per second | 2.5 | 45 to 46 |
| Typical response | 15 s | 10 ms |
| 95% answered within | 19 s | 20 to 22 ms |
| Errors | 0 | 0 |

Version 1 couldn't keep up, so requests waited in line. The new version answered everything these 40 people asked for, so this doesn't show its limit. The next test does.

## A realistic mix

Nine in ten are members who browse, check out, return and book. The others are managers.

| People | Requests per second | Typical | 95% within | 99% within | Errors |
|---:|---:|---:|---:|---:|---:|
| 50 | 57 | 13 ms | 30 ms | 380 ms | 0 |
| 100 | 114 | 15 to 17 ms | 45 to 48 ms | 84 to 140 ms | 0 |
| 150 | 169 | 20 ms | 78 ms | 170 ms | 0 |
| 200 | 203 | 96 ms | 340 ms | 560 ms | 0 |
| 250 | 199 | 390 ms | 790 ms | 1,000 ms | 0 |

The limit on this machine is about 200 requests a second. Both cores are fully busy by then, mostly with Python. More web processes on more cores is the next step.

Afterwards, a check of the whole database found no asset with two open check-outs, and every asset's status was right.

## Changing the table while it's in use

A script kept writing to the check-out table while the migration ran on 2 million rows. Three runs each.

| Migration | Took | Longest wait for a write |
|---|---:|---:|
| The one Django generates | 5.2 to 5.9 s | 2.4 to 2.6 s |
| The one in this repository | 6.3 to 6.7 s | 0.2 to 0.3 s |

## Run it yourself

You need PostgreSQL and Redis, an empty database, and `.env` copied from `.env.example`.

```bash
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py seed_load_data        # about a minute

gunicorn -c config/gunicorn.py config.wsgi
locust -f loadtest/locustfile.py --host http://localhost:8000 --headless -u 100 -r 50 -t 60s --reset-stats
```

Your numbers will differ with your hardware. Compare runs on the same machine.
