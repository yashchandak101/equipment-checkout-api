# Design decisions

Each one gives the problem, the choice and what it costs.

- **Staying right:** [locks and constraints](#1-locks-explain-constraints-protect), [PostgreSQL only](#2-postgresql-only), [retries](#3-retry-records-live-in-the-same-transaction), [webhooks](#4-webhooks-wait-in-postgresql-not-in-redis)
- **Staying fast and up:** [cursors](#5-cursors-not-page-numbers), [working without Redis](#6-the-api-works-without-redis), [migrations](#7-migrations-dont-block-writes)
- **Many companies:** [one database, two walls](#8-many-companies-share-one-database-behind-two-walls), [API keys](#9-an-api-key-never-allows-more-than-its-maker)
- **The web app:** [tokens stay on the server](#10-the-browser-never-holds-a-token), [live screens](#11-live-messages-only-say-that-something-changed)
- **The phone:** [offline first](#12-a-phone-does-things-first-and-tells-the-server-later), [photos](#13-photos-never-pass-through-the-api)
- **Renting:** [identical items](#14-customers-rent-a-camera-not-camera-3), [the books](#15-every-rupee-is-written-down-twice), [payments](#16-there-are-three-ways-to-hear-about-a-payment), [links](#17-customers-get-a-link-not-an-account)
- **Searching:** [an index that can't leak](#18-the-search-engine-only-knows-the-order)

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

## 14. Customers rent "a camera", not camera 3

**Problem:** a company has five identical cameras. If every booking keeps the camera that it got first, the free days end up scattered. The calendar says that one camera is free on each day from Monday to Thursday, but it's a different one every day, so nobody can have it for all four.

**Choice:** until someone picks a camera up, their booking can move to another one. When a new booking doesn't fit, all of them are handed out again, in the order in which they start. When nothing has to stay where it is, that always finds a way if there is one. So the calendar tells the truth: if something is free on each of your days, you can have it.

The arithmetic is in a [module of its own](../backend/rentals/allocation.py), without a database. The database still has the last word: it refuses two bookings for one camera at the same time. It checks that after a whole statement and not after each row, so one statement can swap two bookings.

**Cost:** requests for the same product run one after the other, because they may move each other's bookings. Colleagues' own bookings don't move, since they chose that very item. With those in the way it can miss a solution, and then someone hears "not available" too early. In [a simulation](../backend/scripts/compare_allocation.py) with random customers and five cameras, moving bookings rents out 71.4% of the days instead of 69.6%.

## 15. Every rupee is written down twice

**Problem:** "how much of this money is ours?" sounds simple. But a customer pays rent, tax and a deposit in one amount, days before any of it is earned. Adding up a table of payments gives an answer that's wrong in a different way every day.

**Choice:** double-entry books, like accountants have used for 500 years. Every change says where money came from and where it went, and both sides add up to zero. When a customer pays, the provider owes us that amount, and we owe the customer a rental. When they pick it up, the rent becomes ours, the GST belongs to the government, and the deposit still belongs to the customer.

PostgreSQL checks each entry when the transaction ends, and refuses it if it doesn't add up. It also refuses to change or delete old ones, and invoices too. Whoever wants to correct something has to add another entry. Every entry has the name of what caused it, and that's unique, so nothing is booked twice.

**Cost:** more rows, and everyone who works on this has to learn what a posting is. All amounts are whole paise. A rental's own amounts are stored with it as well, for showing them quickly, and a test compares both after every random step.

## 16. There are three ways to hear about a payment

**Problem:** the customer pays on the provider's page, and we aren't there. Their browser should come back and say so. But people close the page, phones run out of battery, and messages get lost.

**Choice:** the browser brings back a proof with the provider's signature. The provider also sends a message to our server. And every five minutes, we ask the provider about rentals that are still waiting. These come in any order, twice, or not at all. All of them end in one function, which locks the rental and only counts the first.

If the money comes after the 15 minutes are over, the customer gets the items if they're still free, and otherwise all of the money back. Refunds wait in a queue that keeps trying, always with the same key, so the provider pays only once. Every night, Kitroom compares the provider's report with its own books and shows what's different, whatever the reason was.

**Why the money goes to the company's own account:** someone who holds other people's money needs a license. So each company connects its own Razorpay account, and its keys are encrypted before they're saved.

**Cost:** "paid" can show up a few minutes late. Demo companies use a practice bank with the same interface, and so do most tests. Razorpay's part is only tested against its documentation, not against the real service.

## 17. Customers get a link, not an account

**Problem:** nobody wants to make up a password to rent a tripod for two days.

**Choice:** a customer gets a link by email. It opens their rental, where they pay, cancel and find their invoice. The secret part of it is a signature that the server can check and nobody else can make. It isn't stored, so a stolen backup opens no rentals, and a reminder weeks later can include the link again.

**Cost:** whoever has the link has the rental. It only shows one rental, and refunds only ever go back to where the money came from, so there's little to steal. Changing the signing key breaks every link that's out there.

## 18. The search engine only knows the order

**Problem:** PostgreSQL finds "canon", but not "cannon", "24 70" for a 24-70mm lens, or a drone when someone types "UAV". Elasticsearch does. But now there are two copies of the data, and one of them knows nothing about who may see what.

**Choice:** Elasticsearch gives back IDs and their order, and nothing else. What people see is loaded from PostgreSQL, behind the same two walls as always. A mistake in a query can show things in a silly order, but not to the wrong company, and nothing that was deleted a second ago.

Triggers in PostgreSQL note what changed, in the same transaction. So no code can forget it, and neither can someone who repairs data by hand. A worker updates the index every five seconds. When the index's definition changes, the worker builds a new index next to the old one, and moves the name over when it's complete.

**Cost:** one more server to run, so it's optional. Without it, or while it's down, PostgreSQL searches: no typing mistakes, but no gap either. The same happens when nothing was found and the index is behind, so you always find what you've just added.

## What it doesn't do

- **The dates in the shop are whole days.** Renting something for an afternoon costs a day.
- **One currency and one country.** Prices are in rupees, and the taxes are India's GST, at 18% for everything.

- **Webhook receivers share workers.** One that's slow to answer can delay the others. Separate queues per receiver would fix that.
- **Workers don't have metrics of their own.** `/metrics` reads the webhook backlog from the database instead, which is what an alert would need.
- **The board stops at 2,000 items.** A larger company gets the first 2,000 and a link to the full list.
