# Design decisions

Each one gives the problem, the choice and what it costs.

- **Staying right:** [locks and constraints](#1-locks-explain-constraints-protect), [PostgreSQL only](#2-postgresql-only), [retries](#3-retry-records-live-in-the-same-transaction), [webhooks](#4-webhooks-wait-in-postgresql-not-in-redis)
- **Staying fast and up:** [cursors](#5-cursors-not-page-numbers), [working without Redis](#6-the-api-works-without-redis), [migrations](#7-migrations-dont-block-writes)
- **Many companies:** [one database, two walls](#8-many-companies-share-one-database-behind-two-walls), [API keys](#9-an-api-key-never-allows-more-than-its-maker)
- **The web app:** [tokens stay on the server](#10-the-browser-never-holds-a-token), [live screens](#11-live-messages-only-say-that-something-changed), [signing out everywhere](#41-signing-out-everywhere-is-a-number)
- **The phone:** [offline first](#12-a-phone-does-things-first-and-tells-the-server-later), [photos](#13-photos-never-pass-through-the-api)
- **Renting:** [photos](#42-a-photo-has-an-address-that-stays-the-same), [identical items](#14-customers-rent-a-camera-not-camera-3), [the books](#15-every-rupee-is-written-down-twice), [payments](#16-there-are-three-ways-to-hear-about-a-payment), [links](#17-customers-get-a-link-not-an-account), [kits](#36-a-kit-is-a-recipe-and-not-a-box)
- **At the counter:** [signatures](#34-nobody-signs-what-they-couldnt-read), [IDs](#35-four-characters-of-an-id-are-enough), [WhatsApp](#37-whatsapp-opens-with-the-text-and-a-person-sends-it), [tax](#38-the-tax-belongs-to-the-bill-and-not-to-the-item), [the accountant](#39-the-accountants-file-comes-from-what-cant-change), [the cash box](#40-what-is-missing-gets-an-entry-of-its-own)
- **Searching:** [an index that can't leak](#18-the-search-engine-only-knows-the-order)
- **Tracking:** [the gateway](#19-the-gateway-has-no-database), [two readers](#20-the-map-and-the-history-read-on-their-own), [old positions](#21-old-positions-are-kept-where-theyre-cheap)
- **Running it:** [queues](#22-a-refund-doesnt-wait-behind-a-hundred-photos), [who gets called](#23-someone-is-called-for-a-broken-promise-not-for-a-busy-server), [new versions](#24-a-new-version-replaces-the-old-one-without-a-gap), [one server](#25-a-small-company-gets-one-server-and-not-a-small-cluster)
- **The storeroom:** [a picture that nobody needs](#26-nobody-needs-the-3d-picture)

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

## 19. The gateway has no database

**Problem:** ten thousand trackers that report every ten seconds are a thousand requests a second, day and night. The API manages about 185 on two cores, and it would look up a key in PostgreSQL for each of them. A slow database would then also stop the trackers, and they can't wait for long.

**Choice:** a small program of its own, written in Rust, takes positions and does nothing else. The API writes every tracker into a Kafka topic that keeps the newest version of each one. The gateway reads that topic when it starts and then follows it, so it knows all trackers without asking anyone. A tracker that's switched off in the web app is refused a moment later.

It answers "I have it" only once every copy of Kafka has the position. If Kafka doesn't answer, or too many requests wait already, it says "try again later" at once, and the tracker keeps its positions. So the only place where a position can be lost is a tracker with a full memory.

**Cost:** another language, and another program to run. It takes [more than 12,000 reports a second](load-test.md) and 7 MB of memory, so one of them goes a long way. Two run anyway, so that one can be replaced.

## 20. The map and the history read on their own

**Problem:** the map has to follow within seconds. The history only has to be complete. If one program did both, a slow history would hold up the map.

**Choice:** both read the same topic, each at its own pace, as two consumer groups. All positions of one tracker are in the same partition, so they stay in order. A reader says how far it got only after its work is saved. If it dies in between, the next one does the last few again. That's harmless: a pin only moves if the position is newer, and the history has one row for each moment.

An alert needs two positions in a row. Once can be a bad signal between tall buildings.

**Cost:** the positions are read twice. Twelve partitions mean that at most twelve programs can share the work, and changing that number later moves trackers to other partitions.

## 21. Old positions are kept where they're cheap

**Problem:** a thousand rows a second are 31 billion a year, and hardly anyone ever looks at them. In PostgreSQL they'd push everything else out of its memory.

**Choice:** for a few hundred trackers, PostgreSQL is fine. The table has one part for each day. After 90 days, that part is dropped, which takes a moment instead of deleting millions of rows. For thousands, the same positions go to Cassandra. Its table answers exactly one question, "where was this tracker on this day?", and old data disappears by itself. Both have the same interface, and the same tests run on both.

**Cost:** Cassandra can't answer other questions, such as "who was near this place yesterday?". That would need another table, made for that question.

## 22. A refund doesn't wait behind a hundred photos

**Problem:** drawing a photo takes seconds. When someone uploads a hundred of them, everything else in the same queue waits.

**Choice:** there are two queues, one for jobs that people wait for and one for heavy ones. In a cluster, each has workers of its own. Redis can hold the queues, or RabbitMQ, which keeps every job on several disks. But neither is where the truth is. A refund, a webhook or a photo to draw is a row in PostgreSQL, and a schedule looks for forgotten ones every few seconds or minutes. The queue only makes it quicker.

**Cost:** that schedule asks PostgreSQL all the time, mostly for nothing. It uses small indexes that only hold what's due.

## 23. Someone is called for a broken promise, not for a busy server

**Problem:** alerts for "the processor is at 90 percent" ring when nobody notices anything, and stay quiet while every request fails quickly. After a few weeks, nobody listens any more.

**Choice:** there are [five promises](operations/promises.md) about what people notice, such as "the API answers within half a second, 99 percent of the time". What's left to 100 percent is a budget for mistakes. An alert rings when the budget disappears too quickly, measured over a long and a short time together. The rules are tested like code: one test plays an outage, another one a slow week, and a third one a single mistake at three in the morning, which wakes nobody.

**Cost:** thresholds that nobody can explain at first sight, so there's [a page about them](operations/promises.md). And with few visitors, one failed request is a lot of percent, so it takes at least five.

## 24. A new version replaces the old one without a gap

**Problem:** for some minutes, old and new programs work side by side. Kubernetes also takes a pod off the list and stops it in the same moment, while others still send requests to it.

**Choice:** a stopped program keeps answering for eight more seconds, and then finishes what it's doing. A new one only gets requests once it says that it's ready. Migrations run first and may [only add things](../backend/tests/test_migrations.py), because the old programs still use the tables. If the new version doesn't start, the old one simply stays.

Whoever stands in front of a program must also be the first to close an unused connection. Gunicorn closed them after 2 seconds, and the web app used them for 4. So about once in ten test runs, a request went into a connection that had just been closed, and a page broke. Now the programs wait for 75 seconds, which is longer than anyone in front of them.

[A test](../.github/workflows/kubernetes.yml) replaces every pod in a real cluster while people work: 1,187 requests, and none failed.

**Cost:** renaming a column takes three versions instead of one.

## 25. A small company gets one server, and not a small cluster

**Problem:** a cluster on AWS costs 250 dollars a month before anyone uses it. Most companies with 60 cameras don't need one.

**Choice:** [Ansible](operations/deploy.md#one-server) sets up a single server with the same programs, for less than ten dollars. A new version is built and tried before anyone depends on it. While the programs are replaced, Caddy lets requests wait for up to a minute, so a visitor sees a slow page and no error. In the test, 1,547 requests came during an update, and none failed.

Every night, the database, the photos and the keys are saved somewhere else. And every week, the last backup is restored next to the real database and compared with it, because a backup that nobody has ever restored is only a hope.

**Cost:** if the server burns down, everything since last night is gone, and someone has to run one command to make a new one. [The test](../.github/workflows/server.yml) does exactly that.

## 26. Nobody needs the 3D picture

**Problem:** a storeroom in 3D shows at once where something hangs. But it's useless for someone who can't see it, slow on an old phone, and as large as the rest of the web app.

**Choice:** it's an extra. Everything in it also works without it: moving an item is a form with three fields, and a list below the picture says the same in words. The code for it is only loaded on that page. It draws only when something has changed, so a page that's just open costs no battery. All items with the same shape are drawn in one go, so a thousand cameras cost about as much as one.

Two items swap their places in one transaction. The first version locked only the two racks that it needed. A test with many swaps at once found that this can get stuck, when someone else moves the same item to a third rack in that moment. Now every change locks all racks of the company, for a few milliseconds.

**Cost:** two ways to do the same thing, and both need tests.

## 27. Reports are counted when someone asks

**Problem:** "What do we use, and what earns?" needs every check-out of a whole year. Usually, a table is filled every night for that. Then the numbers are wrong until tomorrow, and wrong forever when someone corrects old data and forgets the table.

**Choice:** PostgreSQL counts when someone opens the page. For a company with a million check-outs, a year takes less than half a second on two cores. The answer is remembered for ten minutes. Pandas does what SQL is bad at, such as months in which nothing happened, or the days on which every camera was out at the same time. The Excel file is written by a worker, so nobody waits for a page to load.

**Cost:** a company ten times as large would wait for five seconds. That's when a table with one row for each item and day starts to pay off.

## 28. A guess has to say why, and beat a simple rule

**Problem:** a warning that someone will be late is about a person. A wrong one is unfair, and one that nobody can explain is worse.

**Choice:** a small model with eight clues that can say why, instead of a large one that can't. [We compared them](predictions.md): with a lot of data, the large one is better by one thousandth. Every company learns from its own check-outs only, and has to switch it on. The model is used only if it beats "as often as this person was late before", on check-outs that it hasn't seen.

What was learned is saved as a dozen numbers. So the API doesn't need scikit-learn, which takes 80 MB in every process, and nobody has to open a file that could run code.

**Cost:** with fewer than 200 check-outs there's only the simple rule. And so far, it has only seen made-up people.

## 29. Two searches for one question, and no special index

**Problem:** "Can I fly in a storm?" should find the paragraph that says "not if the wind is stronger than 10 meters per second". The two have no word in common. But a search by meaning alone misses names, such as "FX3" or "E-42".

**Choice:** both run. The meaning decides, and a passage that also has the words comes a little nearer. At first, both had the same say, as most guides recommend. [Measured with a real model](assistant.md#how-well-it-finds-things-in-manuals), that was worse than the meaning alone. Files are cut into passages of a few paragraphs, and an embedding model turns each one into 256 numbers, which PostgreSQL keeps with pgvector. There's no index for vectors. An index makes a search in millions of vectors quick by giving only *nearly* the best ones, and each of our searches is about one company. Comparing all 5,000 passages of a large one takes 21 ms and always finds the best.

Measuring that found a mistake in the other half. The search by words took half a second, because Django turned the saved words back into text and took them apart again, for every row. That also lost the extra weight of headings. Now it takes 15 ms.

Without an embedding server, or while it's away, the words have to do.

**Cost:** the PostgreSQL server needs the pgvector extension, and an administrator has to add it.

## 30. The assistant prepares, and a person decides

**Problem:** a language model is wrong now and then. It also reads what anyone can write, such as the name of an item. If it could change things, someone would talk it into something.

**Choice:** [its tools](../backend/assistant/tools.py) run as the person who asks, so it never sees or does more than they could. The ones that change something don't do it. The worker tries it for real, takes it back, and saves what it would do as a button with a sentence on it. The sentence comes from the program, and not from the model. After an hour the button is gone, because by then "return the camera" could mean the next person's.

**Cost:** one more click, even for something as small as a booking.

## 31. A language model that's only a few rules

**Problem:** the demo and the tests need an assistant that works without a key, costs nothing, and says the same every time.

**Choice:** [a practice model](../backend/assistant/providers/practice.py). It understands a few kinds of sentences, and uses the same tools and buttons as a real one. So everything around the model is tested on every push: the queue, the rights, the buttons and the page. What real models make of it is [measured apart from that](assistant.md#how-often-its-right).

**Cost:** it gets only a quarter of the questions right. Someone who tries the demo could think that this is all there is, so the page says what it is.

## 32. Answers have a worker of their own, with threads

**Problem:** an answer takes between two seconds and two minutes, and nearly all of that is waiting. In an ordinary worker, four people with a question would stop all webhooks.

**Choice:** a queue of their own, and a worker with 16 threads. While a model thinks, its thread gives the database connection back. So three connections were enough for 24 questions at once. The answer is saved a few times a second, and the page looks there twice a second. A WebSocket would show each word a little earlier. But like this, any worker and any server will do, and someone who closes the page finds the answer when they come back.

**Cost:** two small requests a second while someone waits.

## 33. Other AI programs get the same tools

**Problem:** people who work with Claude Code all day don't want to open another page to ask who has the camera.

**Choice:** [the live server speaks MCP](../backend/assistant/mcp_server.py), and offers the same tools with the same checks. A program connects with an API key, and can do what the key may. Nothing is kept between two requests, so there can be as many servers as we like.

**Cost:** there are no buttons, so we have to trust the other program to ask its person. Every tool says whether it changes something, and whatever happens is in the history, with a name.

## 34. Nobody signs what they couldn't read

**Problem:** when a camera for ₹3,40,000 doesn't come back, a signature is worth something only if the shop can show what was signed.

**Choice:** the server writes the agreement, with the serial number of every item and every battery that goes along. The page shows it, and sends a fingerprint of the text back with the signature. If the text has changed in between, because someone took another camera from the shelf, the signature is refused, and they read it again. The whole text is saved with it. PostgreSQL refuses every change afterwards, and the customer gets the same fingerprint by email. So neither side can change a word.

Handing over and signing are one transaction. There's never an item outside without a signature, if the shop wants one.

**Cost:** a drawn signature is proof, but it isn't the electronic signature that India's law means, which goes through Aadhaar. A shop with very expensive things should ask a lawyer.

## 35. Four characters of an ID are enough

**Problem:** shops copy IDs, in case someone disappears. Thousands of copies in one database are what a thief looks for.

**Choice:** someone at the counter looks at the ID. Kitroom keeps what kind it was, the last four characters, and who looked. A photo is possible. It's erased thirty days after the last rental, its address works for five minutes, and everyone who opens one is in the history.

**Cost:** if the police ask after two months, there are only four characters and a phone number.

## 36. A kit is a recipe, and not a box

**Problem:** a shop wants one price for a camera, a lens and two lights. If that's a box on the shelf, the camera in it can't be rented by itself, and the shop loses money on both.

**Choice:** a kit only says what belongs in it. It's free for as long as everything in it is, and bookings move between identical items to make room, as [for everything else](#14-customers-rent-a-camera-not-camera-3). What was in the kit is saved with the rental, so changing the kit later changes nobody's booking.

Three questions have an answer that someone could argue about. One lens that's late costs what the lens costs, and all of it never costs more than the kit. In the reports, the rent of a kit is split between its things by what they cost one by one, so a popular kit shows that it's the camera that should be bought again. And a kit can't be in another kit, because nobody at a counter can think that through.

**Cost:** someone has to put it together every time.

## 37. WhatsApp opens with the text, and a person sends it

**Problem:** in India, people read WhatsApp and not their email. Sending it automatically takes an account with Meta, approved texts, and money for every message.

**Choice:** a button opens WhatsApp with the right number and the right text for this moment: that it should have been back yesterday, or that ₹4,124 are still open. A person presses "Send". Kitroom writes down that it was done, so two colleagues don't both call the same customer.

**Cost:** nobody gets a WhatsApp message at night. Emails go out by themselves.

## 38. The tax belongs to the bill, and not to the item

**Problem:** renting something out has the same GST rate as selling it. So a camera has 18% and a drone has 5%, and both can be on one bill, with a discount for all of it. And ₹1,178.82 is an amount that nobody can pay in cash.

**Choice:** every bill is a few amounts, one for each rate. The tax is computed once for each of them, because that's what the invoice says. Computing it for each line and adding up would be wrong by a few paise. A discount is split between the lines in proportion, without losing a paisa. Then the total is rounded to whole rupees, and the difference has its own line on the invoice and its own account in the books. Late fees and cancellations are bills too, so they follow the same rules.

The bill is saved with the rental. A new rate from the government is for new rentals.

**Cost:** the shop has to know its rates. Kitroom only knows what's usual.

## 39. The accountant's file comes from what can't change

**Problem:** every month, a shop tells the tax office what it sold. If someone corrects a customer's address in January, the numbers for December mustn't change.

**Choice:** [the file](../backend/reports/gst.py) is made from the invoices, which keep everything as it was on that day and never change. It has the tables of GSTR-1 with the columns of the government's own tool.

The hard part is money that comes before the invoice. GST on a service is due in the month when the money comes in, and the invoice comes when the customer picks the camera up. So the file needs to know what had been paid ahead on the last evening of each month. Nobody saves that. The books can say it for any moment in the past, because their entries only get more.

**Cost:** it's a file for an accountant, and not a button that files it. That takes an account as a tax service provider, and a person who's responsible.

## 40. What is missing gets an entry of its own

**Problem:** in the evening, the cash box has ₹50 less than it should. Correcting the number hides it. Not correcting it means that it's wrong tomorrow too.

**Choice:** the books say what should be in it. Someone counts, and the difference is written down with their name. The next day starts with what's really there. If a customer pays while someone counts, the count is refused: the page sends along what it had shown, and that isn't true any more. Otherwise, ₹500 would look like too much, and be missing tomorrow.

**Cost:** it only helps if someone counts every day.

## 41. Signing out everywhere is a number

**Problem:** a laptop is stolen while it's signed in. A token works until it runs out, and nobody can take it back. That's the price for tokens that aren't on any list.

**Choice:** every account has a number, and every token carries it. A new password or "Sign out everywhere" makes it one higher, and all older tokens stop working at once. That costs nothing extra: every request looks the person up anyway, to see if they still work here. Live connections close after half an hour at most, and ask again.

The second step is the usual code from an app. Ten wrong ones close the door for everyone, also for someone who guesses from a thousand addresses. Each code works once.

**Cost:** someone who loses their phone and the ten recovery codes needs [a person with access to the server](operations/deploy.md#someone-cant-sign-in-any-more).

## 42. A photo has an address that stays the same

**Problem:** every file in the storage has a signed address, which is a new one every time and stops working after an hour. That's right for a scratch on a lens. In a shop, it means that a phone loads the same twenty photos again on every page, and that a link to a camera, sent to a friend, shows no picture tomorrow.

**Choice:** a product's photo has [an address of its own](../backend/rentals/shop_views.py), which never changes and only leads on to the file. Browsers may remember for half an hour where it led. So the API answers with a few bytes, the storage sends the picture, and a page that someone has seen before loads nothing. Only photos that the shop wants to show have such an address. Nobody can ask for an ID that way.

**Cost:** one more request for every photo that a browser sees for the first time.

## What it doesn't do

- **The dates in the shop are whole days.** Renting something for an afternoon costs a day.
- **One currency and one country.** Prices are in rupees, and the taxes are India's GST.
- **It files nothing.** It writes the file for the accountant, and the accountant files it. E-invoices, which larger companies need, aren't there either.
- **Only Android has an app.** The web app works on an iPhone, but not without a connection.
- **Webhook receivers share workers.** One that's slow to answer can delay the others. Separate queues per receiver would fix that.
- **AWS is only tested on paper.** Terraform's tests check what it would build, but it has never built anything. That costs money every hour.
- **The board stops at 2,000 items.** A larger company gets the first 2,000 and a link to the full list.
