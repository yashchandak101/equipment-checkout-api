# Design decisions

Each one gives the problem, the choice and what it costs.

## 1. Locks explain, constraints protect

**Problem:** two people check out the same asset in the same second.

**Choice:** `check_out()` locks the asset row, then the employee row, and checks the rules while it holds both. The second request waits for the first, sees the new status and gets a clear answer: `asset_unavailable`.

Locks only work if every piece of code remembers to take them. So the database also has a partial unique index that allows one open check-out per asset. A script, an admin page or a future bug can't get past it.

**Cost:** requests for the same asset run one after the other. Requests for different assets don't affect each other. Every function locks in the same order, so they can't deadlock.

## 2. PostgreSQL only

**Problem:** two bookings for one asset must never overlap. Checking first and inserting later leaves a gap between the two steps.

**Choice:** an exclusion constraint on the asset and the time range. PostgreSQL has the operators for this built in, and it holds at any level of traffic.

**Cost:** no SQLite, not even for tests. That's also a gain, because the tests now run on the same database as production. Version 1 had to skip its most important test on SQLite.

## 3. Retry records live in the same transaction

**Problem:** a phone sends a check-out and loses its connection. Should it send it again?

**Choice:** the app adds an `Idempotency-Key` header. The key, the check-out and the answer are saved in one transaction, so either all of them exist or none do. If two copies arrive together, the unique constraint makes the second one wait and then gives it the first answer.

**Why not Redis:** the key and the check-out would be two separate writes. A crash between them leaves either a check-out without a key, or a key without a check-out.

**Cost:** one more insert and update for each request that uses a key. A nightly task deletes keys after 24 hours.

## 4. Webhooks wait in PostgreSQL, not in Redis

**Problem:** other systems need to know about every check-out. Saving it and then queueing a message means that a crash in between loses the message, and nobody notices.

**Choice:** the event and its deliveries are saved with the check-out (the transactional outbox pattern). Workers take due deliveries with `FOR UPDATE SKIP LOCKED`. Celery only wakes them up sooner, and a schedule runs every 15 seconds in case that fails.

A worker doesn't hold a lock while it waits for someone else's server. It claims a delivery for two minutes. If it dies, another worker takes over once the claim runs out. If it was only slow, its claim number no longer matches, so it can't overwrite the newer result.

**Cost:** a webhook can arrive twice, and not always in order. Each one has an ID to spot repeats and a timestamp to sort by.

## 5. Cursors, not page numbers

**Problem:** with 2 million check-outs, page 1 took over a second and page 50,000 took almost three. PostgreSQL had to sort the table, count it and skip a million rows.

**Choice:** each page links to the rows after the last one shown. With an index in the same order, every page takes about 5 ms.

**Cost:** you can't jump to page 37 or show a page count. For a history that you scroll through or filter, that's fine.

Assets kept page numbers at first, since 50,000 rows seemed small. Then the load test showed that counting them took 69% of all database time, so they use cursors too.

## 6. The API works without Redis

**Problem:** with Redis frozen, so that it accepts connections but never answers, every check-out hung. The queue library has no read timeout by default.

**Choice:** nothing in a request may depend on Redis. Calls to it have short timeouts, and a circuit breaker skips them for 10 seconds after one fails. Now one request per process waits for half a second, and the others don't notice.

**Cost:** rate limits are off while Redis is down, including the one on signing in. That's better than refusing every check-out. CI freezes Redis on every push to make sure this stays true.

## 7. Migrations don't block writes

**Problem:** adding five indexes and two rules to 2 million rows the way Django does by default blocked every check-out for 2.5 seconds.

**Choice:** indexes are built `CONCURRENTLY`, and rules are added as `NOT VALID` and validated afterwards. The slowest write during the migration took 0.3 seconds.

**Cost:** the migration can't run in one transaction. If it fails halfway, someone has to remove an unfinished index before running it again.

## What it doesn't do

- **One company only.** Several companies would need a tenant on every table and in every query.
- **Webhook receivers share workers.** One that's slow to answer can delay the others. Separate queues per receiver would fix that.
- **Workers don't have metrics of their own.** `/metrics` reads the webhook backlog from the database instead, which is what an alert would need.
