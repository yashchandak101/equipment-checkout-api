# Who will probably be late

Managers see what's due in the next seven days and will probably come back late, with the reason: "7
in 10. Brought 31 of 85 back late before." So they can ask before the next person stands there
without a camera. A company has to switch it on.

## How it works

For every check-out there are [eight clues](../backend/predictions/clues.py), such as how often this
person was late before, for how many days they have it, and whether it's due on a weekend. Every
night, a worker [learns](../backend/predictions/learning.py) how much each clue counts, with a
logistic regression. What comes out is a dozen numbers, which are saved in PostgreSQL as text.

As time passes, the chance grows: most people who are on time bring things back before the last hour.
How many of them do is counted too, and the rest is
[Bayes' rule](../backend/predictions/chances.py).

## Whether it's any good

**No clue may know the future.** That's the usual mistake with predictions, and it makes them look great
until someone uses them. [A test](../backend/tests/test_predictions.py) picks a moment, deletes
everything that happened afterwards, and checks that every clue stays the same.

**It's tested on what it hasn't seen.** The newest fifth of all check-outs is kept aside. The result is on
the page, in words: how many warnings there would have been, how many were right, and how many it
would have missed.

**It has to beat a simple rule:** as often as this person was late before. If it doesn't, the rule stays.

**We know how good it could be at best.** Nobody knows that for real people. So this uses made-up
check-outs, where we made the real chances ourselves. The first number says how often a late one
gets a higher chance than a punctual one (guessing gets 0.5, more is better). The second one says how
surprised it was (less is better).

| Check-outs | People | Rule | Model | Trees | Best possible |
|---:|---:|---:|---:|---:|---:|
| 500 | 8 | 0.662 / 0.428 | 0.715 / 0.420 | 0.569 / 0.542 | 0.735 / 0.410 |
| 2,000 | 30 | 0.761 / 0.448 | 0.792 / 0.431 | 0.770 / 0.450 | 0.792 / 0.425 |
| 10,000 | 100 | 0.735 / 0.446 | 0.778 / 0.421 | 0.778 / 0.421 | 0.793 / 0.412 |
| 100,000 | 800 | 0.742 / 0.440 | 0.791 / 0.409 | 0.792 / 0.409 | 0.798 / 0.404 |

"Trees" is gradient boosting, which is usually the strongest for tables like this. With a lot of data
it's as good as the model, and with little it's much worse. And it can't say why. So the simpler one
stays.

`python manage.py compare_late_models` makes this table again.

## What it must not become

It's a guess about people, so it stays small on purpose. Only managers see it. It never refuses
anything, and nobody gets fewer things because of it. Each company learns only from its own
check-outs. The clues have no names in them, no age and no gender, and no department.

It has only ever seen made-up people. How well it does with real ones, nobody knows yet, and that's
why the page shows how it did in your company.
