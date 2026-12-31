# Drills

An alert that never rang may not work, and a backup that was never restored is only a hope. So we
break things on purpose, and measure what happens.

[A script](../../deploy/drills/drill.py) starts everything, lets people check things out and look at
the board, breaks one part, and waits until someone would have been called. Then it repairs the part
and checks that nothing was lost. [GitHub runs it](../../.github/workflows/drills.yml) whenever the
script changes. These are the results of 31 December 2026, on one machine with 4 cores:

| Broken | What people noticed | Someone is called after | Waiting by then | Caught up after |
| --- | --- | ---: | ---: | ---: |
| Kafka stops answering | Pins on the map stand still. All 379 check-outs and 3,694 looks at the board worked, and the slowest took 0.2 s | 31 s | Trackers keep their positions | at once |
| Cassandra stops answering | The way that something took today isn't there. The map itself goes on | 5 min | 2,664 reports | 57 s |
| Every worker is gone | Webhooks and emails come late | 3 min | 4 minutes of webhooks | 13 s |

In all three, every position that the gateway had accepted was saved in the end.

![Without Kafka for two minutes: the gateway says "try again later" instead of "accepted", and then all of it arrives](../images/drill.webp)

Two more drills are part of other tests:

- [One server](../../.github/workflows/server.yml) gets an update while people work, then a broken
  version, and then it burns down. A new one starts from the last backup, with the same people, items
  and photos.
- [A cluster](../../.github/workflows/kubernetes.yml) replaces every program while people work, starts
  more copies when it gets busy, and refuses a version that doesn't start.

## What we learned

**Without Cassandra, the reader gave up.** It tried for three minutes, and then the program ended.
On a server something starts it again, but on a laptop nothing did. It never gives up now, and tries
every half a minute.

**It noticed too late that Cassandra was back.** The driver tries to reconnect less and less often, up
to every ten minutes. Now it's every five seconds.

**The number of waiting reports stood still while they piled up.** It came from the Kafka library, which
only learns about new messages while it takes some. So exactly when the number mattered, it was
wrong. Now the reader asks Kafka itself.

**An alert goes on for half an hour after Kafka is back.** That's right: there are two windows, one for
sudden trouble and one for slow trouble, and the slow one looks back half an hour. Someone who isn't
sure whether it's over looks at the dashboard, not at the alert.

**A new version made one page in ten fail.** The API closed idle connections after two seconds, and the
web app used them for four. Whoever stands in front has to hang up first, so now that's always the
one with the shorter time.

**The cheapest kind of server couldn't start it.** The test had only ever run with a newer Docker
Compose than the one in Ubuntu 24.04, which refuses to wait for a program without a health check. The
test now uses that one, on an Intel and an ARM processor.

## Do one yourself

```bash
docker compose --env-file full.env up --build --detach --wait
sleep 300                                   # The alerts have to know what normal looks like.
python deploy/drills/drill.py cassandra     # Or kafka, or worker.
```

Watch it at <http://localhost:3001>. Never run this where people work.
