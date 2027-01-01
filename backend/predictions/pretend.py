"""Made-up check-outs, for which we know the real chance of being late.

With real data, nobody can say how good a prediction could be at best. Here we can: we made the
rules ourselves. So this shows whether the learning finds what's there to be found.
"""

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from .clues import COLUMNS


def pretend(
    count: int, *, people: int = 40, seed: int = 1, now: datetime | None = None
) -> pd.DataFrame:
    """With one more column than real ones have: `chance`, which nobody could know."""
    dice = np.random.default_rng(seed)
    now = now or datetime(2026, 12, 31, tzinfo=UTC)
    # Most people are punctual, and a few hardly ever are.
    habit = np.log((habits := dice.beta(1.0, 6.0, people).clip(0.01, 0.9)) / (1 - habits))
    of_category = dice.normal(0, 0.3, 6)
    category_of_item = dice.integers(0, 6, 200)

    who = dice.integers(0, people, count)
    item = dice.integers(0, 200, count)
    days = dice.choice([1, 2, 3, 5, 7, 14], count)
    start = pd.Timestamp(now - timedelta(days=365)) + pd.to_timedelta(
        np.sort(dice.uniform(0, 365, count)), unit="D"
    )
    # Everything is due at noon, UTC.
    due = start.normalize() + pd.to_timedelta(days, unit="D") + pd.Timedelta(hours=12)
    is_weekend = due.day_of_week >= 5
    score = habit[who] + of_category[category_of_item[item]] + 0.12 * (days - 3) + 0.7 * is_weekend
    chance = 1 / (1 + np.exp(-score))
    is_late = dice.uniform(size=count) < chance
    length = due - start
    # Punctual people come back somewhere in the last part, and the others some days later.
    returned = np.where(
        is_late,
        due + pd.to_timedelta(dice.exponential(1.5, count) + 0.02, unit="D"),
        start + length * dice.beta(4, 1.5, count),
    )
    table = pd.DataFrame(
        {
            "id": np.arange(1, count + 1),
            "holder": [f"e{number}" for number in who],
            "is_customer": False,
            "category_id": category_of_item[item],
            "asset_id": item,
            "checked_out_at": start,
            "due_at": due,
            "returned_at": pd.to_datetime(returned, utc=True),
            "chance": chance,
        }
    )
    # Some of them aren't back yet.
    table["returned_at"] = table["returned_at"].where(table["returned_at"] <= pd.Timestamp(now))
    return table[[*COLUMNS, "chance"]]
