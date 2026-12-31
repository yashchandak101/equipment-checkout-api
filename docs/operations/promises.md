# What we promise, and how we know

A promise is about what people notice, and not about servers. "The processor is at 90 percent" is
no problem by itself. "The board doesn't load" is one, whatever the processor says.

| Promise | Kept | A month allows | How it's measured |
| --- | --- | --- | --- |
| The API answers without an error | 99.9% | 43 minutes of outage, or 1 request in 1000 | Answers with a status below 500 |
| The API answers within half a second | 99% | 1 request in 100 | Without imports and exports of spreadsheets, which take as long as they take |
| The gateway takes every position that a known tracker sends | 99.9% | 1 report in 1000 | Answers with a status below 500 |
| A position is on the map within five seconds | 99% | 1 report in 100 | From the moment when the gateway got it until the pin has moved |
| No webhook waits for longer than a minute to be sent | 99.5% | 3.6 hours | Minutes in which the oldest webhook that's due is less than a minute late |

A refusal isn't an error. "Someone else has this item" is a correct answer, and so is "this key is
wrong". A tracker without a signal isn't one either. It sends its positions later, and the clock
only starts when they arrive.

## Why not 100 percent?

Because nobody could tell the difference, and it would cost a lot. A phone in a storeroom loses its
signal more often than one time in a thousand. What's left between the promise and 100 percent is
the **budget**. It pays for deployments, for experiments, and for bad luck.

- **There's budget left:** ship things.
- **It's nearly gone:** changes with a risk wait. Whatever used up the budget comes first.
- **It's gone:** only repairs, until the last thirty days look better.

Grafana's first page shows what's left.

## When someone is called

An alert doesn't ask "are there errors right now?". It asks how quickly the budget is being used up.

| How quickly | For | And still | Then |
| --- | --- | --- | --- |
| 14.4 times too fast (2% of the month within an hour) | 1 hour | in the last 5 minutes | someone is called |
| 6 times too fast (5% within six hours) | 6 hours | in the last 30 minutes | someone is called |
| 3 times too fast | 1 day | in the last 2 hours | a ticket |
| Faster than it lasts | 3 days | in the last 6 hours | a ticket |

The long window makes sure that it matters. The short one makes sure that it's still going on, so
the alert ends half an hour after the trouble at the latest. And one mistake never calls anyone: it takes at least
five, however quiet the night is.

This is the method from chapter 5 of Google's *The Site Reliability Workbook*. The rules are
written by [`promises.py`](../../deploy/monitoring/promises.py), and
[their tests](../../deploy/monitoring/prometheus/tests/promises_test.yml) play out a quiet day, an
outage, one mistake at night, and a slow week.

What to do when one of them rings is in the [runbooks](runbooks.md).
