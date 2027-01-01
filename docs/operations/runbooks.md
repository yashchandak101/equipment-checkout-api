# What to do when an alert rings

Every alert links to its part of this page. Each part has the same three questions: who notices,
where to look, and what helps.

**First, for any of them:** what changed? Most trouble comes from us. If a deployment went out in
the last hour, undo it first and look for the reason later: `helm rollback kitroom`, or in Argo CD
*History and rollback*. Migrations only add things until the version after next, so an older version
always runs with a newer database.

## api-answers

**Who notices:** everyone. Requests end with an error 500.

**Where to look:** Grafana, *The API*. Is it all pages, or one? The last chart has the errors
themselves, and every line has a link to its trace.

- **One page:** it's a mistake in the code. The log has the whole error. Undo the last deployment.
- **All pages, and `connection` in the errors:** PostgreSQL is away, or it has no connections left.
  See [connections-run-out](#connections-run-out).
- **`canceling statement due to statement timeout`:** a query got slow. The trace shows which one.
  Nothing runs for longer than five seconds, so one slow page can't take the others down with it.

## api-is-quick

**Who notices:** everyone, a little.

**Where to look:** *The API*, "The slowest pages". Then open a slow trace and look for the widest bar.

- **One query is slow:** `EXPLAIN (ANALYZE, BUFFERS)` it. Usually an index is missing, or
  PostgreSQL's idea of the data is old, and `ANALYZE` on that table helps at once.
- **Many short queries:** someone forgot a `prefetch_related`. The tests count queries, so the page
  probably has no such test yet.
- **Everything is a bit slow:** there's more work than processors. Kubernetes adds servers by
  itself, up to a limit. If it's at the limit, raise `programs.api.max`.

## positions-are-accepted

**Who notices:** nobody yet. The gateway only says "accepted" once Kafka has a position. Otherwise
the tracker keeps it and sends it again, for up to seven days.

**Where to look:** *Tracking*, "What the gateway answers". Then the gateway's log.

- **`not_saved`:** Kafka doesn't confirm. Is a broker away? With three brokers and two copies that
  have to confirm, one may be. If a disk is full, make it larger. Don't delete a topic to make
  room: it may have positions that nobody has read yet.
- **`busy`:** more requests at the same time than it takes. Add gateways. They don't know about
  each other, so more of them always help.
- **`not_ready`:** it has just started, and hasn't read the list of trackers yet. That takes a
  second. If it never ends, it can't reach Kafka.

## map-is-live

**Who notices:** whoever looks at a map. Pins stand still, and alerts come late.

**Where to look:** *Tracking*, "Reports waiting in Kafka".

- **Many are waiting, and more every minute:** there's more to do than the readers can. Start more
  of them. Up to twelve can share the work, because the topic has twelve partitions.
- **Many are waiting, and nobody reads:** look at the log of `positions-map`. See
  [positions-are-stuck](#positions-are-stuck).
- **After an outage:** it's catching up. New positions wait behind the old ones, so the map is late
  until it's done. There's nothing to do.

## webhooks-leave

**Who notices:** other companies' systems. They hear about changes late.

**Where to look:** *In the background*.

- **No jobs at all:** the worker or the scheduler is away. Webhooks wait in PostgreSQL, and none
  are lost.
- **Jobs wait in the quick queue:** there are too few workers. Add some.
- **Only one address is slow:** then this shouldn't ring, because every webhook is a job of its own
  and gives up after a few seconds.

## something-is-down

**Who notices:** maybe nobody. Most programs run more than once, and the others go on.

**Where to look:** `kubectl get pods`, then `kubectl describe pod` and
`kubectl logs --previous` of the one that isn't ready.

- **`OOMKilled`:** it needed more memory than it may have. Raise the limit now, and find out why
  later.
- **`CrashLoopBackOff`:** the last lines of its log say why. After a deployment: undo it.
- **`Pending`:** there's no server with enough room.

## plan-b

**Who notices:** almost nobody. Something doesn't answer that we can do without:

| Without | What still works | What's worse |
| --- | --- | --- |
| `redis` | Everything | Screens stop updating by themselves, and rate limits don't count |
| `queue` | Everything | Jobs start with the schedule, up to a minute later |
| `search` | Everything | PostgreSQL searches. It doesn't forgive typing mistakes |
| `embeddings` | Everything | Manuals are found by their words, and not by what they mean |
| `anthropic`, `openai-compatible` | Everything else | The other one answers, if there are two. If not, the assistant says that it can't |

**What helps:** repair it, but nobody has to get up for it. After ten seconds of silence, each
server stops asking and only tries again now and then. So this doesn't slow anyone down.

## positions-pile-up

**Who notices:** nobody yet, unless it's the map. Kafka keeps positions for seven days. If
[map-is-live](#map-is-live) rings too, start there.

**What helps:** if it's the history, look at Cassandra: `nodetool status` and
`nodetool compactionstats`. If it's healthy and only slow, start more readers, up to twelve.

## positions-are-stuck

**Who notices:** nobody, or whoever looks at the map.

A reader tries the same positions again and again, with longer and longer pauses. It never skips
them, because then they'd be lost. The log says why it can't save them.

- **PostgreSQL or Cassandra is away:** repair that. The reader goes on by itself.
- **Both are fine, and it always fails with the same error:** these positions have something that
  our code can't handle. Repair the code. Until then, only the partitions with such a position
  stand still.

## jobs-fail

**Where to look:** *In the background*, "What the worker says".

Every job can run twice without harm, and what has to be done is saved in PostgreSQL. So once the
reason is gone, the schedule picks everything up again. There's nothing to repeat by hand.

## connections-run-out

**Who notices:** soon everyone. Without a free connection, a request waits, and then it fails.

**Where to look:**

```sql
SELECT state, application_name, count(*), max(now() - state_change)
FROM pg_stat_activity GROUP BY 1, 2 ORDER BY 3 DESC;
```

- **Many are `idle in transaction`:** see [transaction-stays-open](#transaction-stays-open).
- **Many are `idle`:** there are more servers than connections. Every process of the API keeps up
  to four (`POSTGRES_POOL_SIZE`). Lower that, or put PgBouncer in between.

## transaction-stays-open

**Who notices:** nobody at first. But PostgreSQL can't clean up old rows while a transaction is
open, so every table grows and gets slower.

```sql
SELECT pid, now() - xact_start AS open_for, state, left(query, 100)
FROM pg_stat_activity WHERE xact_start < now() - interval '5 minutes';
```

Our own programs end theirs within seconds. So it's probably a person with a database tool, or a
backup. Ask before you end it with `pg_terminate_backend(pid)`.

## nobody-gets-in

This one comes from CloudWatch, which asks from outside. So it also rings when the whole cluster is
away, and Prometheus with it.

**Who notices:** everyone. Nothing opens.

**Where to look:** from the outside in. The first step that fails is the one to repair.

1. `dig +short api.kitroom.example.com`: no answer means that the address is gone. Did someone pay
   for the domain?
2. `curl -v https://api.kitroom.example.com/api/v1/health/live/`: an error about the certificate
   means that AWS couldn't renew it. For that, the record that it asked for has to stay in Route 53.
3. An error 502 or 503 comes from the load balancer: it has nobody to ask. `kubectl get pods` says
   why. If a new version can't start, the old one should have gone on. Undo it anyway.
4. `/health/ready/` says 503, and `/health/live/` says 200: the API runs, but PostgreSQL doesn't
   answer. Look at the database in RDS. With `size = "large"`, a second copy takes over by itself
   within a minute or two. Without one, wait until AWS has started it again.
5. All of that works: then it's between AWS and the people. Ask someone in another network, and look
   at the [state of AWS](https://health.aws.amazon.com/health/status).

## the-alarm-works

This one always rings. It goes to a service outside of our own servers that expects it every minute,
and calls someone when it stops. Because if Prometheus is down, everything looks quiet.
