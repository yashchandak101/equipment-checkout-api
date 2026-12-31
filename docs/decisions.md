# Design decisions

Each one gives the problem, the choice and what it costs.

- **Staying right:** [locks and constraints](#1-locks-explain-constraints-protect), [PostgreSQL only](#2-postgresql-only), [retries](#3-retry-records-live-in-the-same-transaction), [webhooks](#4-webhooks-wait-in-postgresql-not-in-redis)
- **Staying fast and up:** [cursors](#5-cursors-not-page-numbers), [working without Redis](#6-the-api-works-without-redis), [migrations](#7-migrations-dont-block-writes)
- **Many companies:** [one database, two walls](#8-many-companies-share-one-database-behind-two-walls), [API keys](#9-an-api-key-never-allows-more-than-its-maker)
- **The web app:** [tokens stay on the server](#10-the-browser-never-holds-a-token), [live screens](#11-live-messages-only-say-that-something-changed)

## 1. Locks explain, constraints protect

**Problem:** two people check out the same asset in the same second.

**Choice:** `check_out()` locks the asset row, then the employee row, and checks the rules while it holds both. The second request waits for the first, sees the new status and gets a clear answer: `asset_unavailable`.

Locks only work if every piece of code remembers to take them. So the database also has a partial unique index that allows one open check-out per asset. A script, an admin page or a future bug can't get past it.

**Cost:** requests for the same asset run one after the other. Requests for different assets don't affect each other. Every function locks in the same order, so they can't deadlock.

## 2. PostgreSQL only

**Problem:** two bookings for one asset must never overlap. Checking first and inserting later leaves a gap between the two steps.

**Choice:** an exclusion constraint on the asset and the time range. PostgreSQL has the operators for this built in, and it holds at any level of traffic.

**Cost:** no SQLite, not even for tests. That's also a gain, because the tests now run on the same database as production. The first version had to skip its most important test on SQLite.

## 3. Retry records live in the same transaction

**Problem:** a phone sends a check-out and loses its connection. Should it send it again?

**Choice:** the app adds an `Idempotency-Key` header. The key, the check-out and the answer are saved in one transaction, so either all of them exist or none do. If two copies arrive together, the unique constraint makes the second one wait and then gives it the first answer.

**Why not Redis:** the key and the check-out would be two separate writes. A crash between them leaves either a check-out without a key, or a key without a check-out.

**Cost:** one more insert and update for each request that uses a key. A nightly task deletes keys after 4 days, which is longer than a phone can be offline.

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

## 8. Many companies share one database, behind two walls

**Problem:** a single forgotten filter would show one company's records to another. In a product for many companies, that's the worst bug there is.

**Choice:** the first wall is the code: every view starts from its own company's records. The second is PostgreSQL's row-level security. Each connection says which company it works for, and the database hides all other rows. Until a connection has said so, it sees no rows at all, so a mistake shows up as missing data and never as someone else's.

Foreign keys include the company too. A check-out can't point at another company's camera, whatever the code does.

**Why not a database per company:** it's the stronger wall, but every migration would run hundreds of times, and connections couldn't be shared. For small companies that's a lot of cost for little gain. A company that needs its own database can still get its own installation.

**Cost:** about a tenth of the throughput, for telling PostgreSQL who's asking. Row-level security also makes the planner guess worse. A list of late items took 20 ms because PostgreSQL misjudged a join, and 7 ms after the list loaded its page first and the items on it afterwards. It protects against our own mistakes, not against someone who can already run SQL: the app itself chooses the company.

## 9. An API key never allows more than its maker

**Problem:** keys outlive the reasons for making them. Someone creates one with full access, then loses their role or leaves, and the key keeps working.

**Choice:** what a key may do is worked out on every request: what it was given, and what its maker may still do now, whichever is less. When its maker leaves the company, the key stops. The table only holds a hash of each key, so a leaked backup gives none away.

**Cost:** one database lookup for every request, where a signed token would need none. It means that revoking works at once.

## 10. The browser never holds a token

**Problem:** a token in the page's storage can be read by any script that gets into the page, for example through a compromised package.

**Choice:** the web app's own server keeps both tokens in cookies that scripts can't read. It passes the browser's requests on to the API and adds the token on the way. It also renews tokens shortly before they run out, so no page has to deal with that, and it refuses changes that another website asks for.

Two tabs often renew at the same moment with the same token, and a renewal token only works once. So for 20 seconds the API gives the same answer to the same token, instead of signing the second tab out.

**Cost:** every request makes one more hop, about 3 ms. Other programs skip it and use the API directly.

## 11. Live messages only say that something changed

**Problem:** when someone returns a camera, everyone else's board should show it. Sending the new data over the live connection means checking again who may see what, and a screen that missed one message would stay wrong.

**Choice:** a message says "camera 7 is available", and nothing about who did it. The board changes at once, and the rest is loaded from the API, with its usual rules. Each screen waits a random moment first, so a thousand of them don't ask in the same instant. After any gap, a screen simply loads everything again.

Browsers can't send a header when they open a WebSocket, and a token in the address would end up in log files. So the page first asks for a ticket that only opens a live connection, and only within 30 seconds.

**Cost:** one extra request per change and screen. In return, there's one set of access rules instead of two.

## 12. A phone does things first and tells the server later

**Problem:** equipment rooms are in basements and warehouses. An app that waits for the server is useless there.

**Choice:** whatever you do is saved on the phone first, and that's when it's done as far as you're concerned. A queue sends it later, seconds or up to three days after, in the order in which it happened and with the times at which it happened.

- Every change has its own key, which is also its idempotency key. If the answer gets lost, sending the change again does nothing twice.
- Returning something that was also taken offline has to say which check-out it ends, and that number doesn't exist yet. So the return waits for the check-out, and gets the number from its answer.
- Everything is saved after each step. The phone can lose its connection, its battery or the app at any moment, and the next run carries on from there.
- A change that breaks the server eight times is put aside, so it can't hold up the ones behind it.

**Why not synchronize two databases:** these are requests that a rule can refuse, not documents to merge. If two people take the same camera offline, one of them has to hear "no", and only the server can decide that.

**Cost:** the phone can show something that turns out not to be true. Then it keeps the change and says why it was refused. The server also has to believe a phone about the time, so someone could date a check-out back by up to three days.

## 13. Photos never pass through the API

**Problem:** a photo takes a minute to send over a bad connection, and would hold one of the API's few threads for all that time.

**Choice:** the API signs an address for one file, with its exact type and size, and the phone sends the file straight to S3. A worker then draws two smaller copies and deletes the original. Drawing it again also removes where the photo was taken, and anything hidden in the file. Photos that nobody used are erased after a day.

**Cost:** two steps instead of one, and a photo only shows up a few seconds later. On your own machine you need something that speaks the language of S3.

## What it doesn't do

- **Webhook receivers share workers.** One that's slow to answer can delay the others. Separate queues per receiver would fix that.
- **Workers don't have metrics of their own.** `/metrics` reads the webhook backlog from the database instead, which is what an alert would need.
- **The board stops at 2,000 items.** A larger company gets the first 2,000 and a link to the full list.
