"""What is known about a check-out at the moment when someone takes the item.

The rule that matters most here: a clue may only use what had already happened at that moment.
Otherwise the past gets easy to predict and the future doesn't, and nobody notices until much
later.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

COLUMNS = [
    "id",
    "holder",
    "is_customer",
    "category_id",
    "asset_id",
    "checked_out_at",
    "due_at",
    "returned_at",
]
CLUES = [
    # How often this person, this item and this category came back late before, as log-odds.
    "holder_late",
    "item_late",
    "category_late",
    # Less than nothing is known about someone new, and that's a clue as well.
    "holder_known",
    "days",
    "is_due_on_weekend",
    "holding",
    "is_customer",
]
# Yes or no, as 1 or 0.
FLAGS = ["is_due_on_weekend", "is_customer"]
# One late return out of one doesn't mean "always late". A new person starts as if they had
# brought back this many things, and as late as everyone else.
PRIOR = 5
# After this many, one more says nothing new about a person.
WELL_KNOWN = 20


def outcomes_of(checkouts: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Adds whether each one was late, and since when that's certain.

    Something that isn't back after its due date is late, whatever happens next. So that's known
    from then on, and not only once it comes back.
    """
    table = checkouts.copy()
    returned = table["returned_at"].fillna(pd.Timestamp(now) + pd.Timedelta(days=36500))
    table["is_late"] = returned > table["due_at"]
    known_at = table["due_at"].where(table["is_late"], returned)
    table["known_at"] = known_at.where(known_at <= pd.Timestamp(now))
    return table


def clues_for(checkouts: pd.DataFrame, now: datetime, zone: str) -> pd.DataFrame:
    """One row for each check-out, in the same order. It needs the history before them too."""
    table = outcomes_of(checkouts, now).reset_index(drop=True)
    everyone = history_of(table, [])
    usual = (everyone["late"] + 1) / (everyone["count"] + PRIOR * 2)

    clues = pd.DataFrame(index=table.index)
    for name, key in [("holder", "holder"), ("item", "asset_id"), ("category", "category_id")]:
        before = history_of(table, [key])
        share = (before["late"] + PRIOR * usual) / (before["count"] + PRIOR)
        clues[f"{name}_late"] = np.log(share / (1 - share))
        # Not for the prediction, but for explaining it: "4 of 10 came back late".
        clues[f"{name}_late_count"] = before["late"].astype(int)
        clues[f"{name}_count"] = before["count"].astype(int)
    # This one grows with every day. Without a limit, next month's numbers would be larger than
    # any that it learned from.
    clues["holder_known"] = np.log1p(clues["holder_count"].clip(upper=WELL_KNOWN))
    clues["days"] = np.log1p(length_of(table).dt.total_seconds() / 86400)
    due_day = table["due_at"].dt.tz_convert(ZoneInfo(zone)).dt.day_of_week
    clues["is_due_on_weekend"] = (due_day >= 5).astype(float)
    clues["holding"] = np.log1p(held_by_the_same(table))
    clues["is_customer"] = table["is_customer"].astype(float)
    return clues


def length_of(table: pd.DataFrame) -> pd.Series:
    return table["due_at"] - table["checked_out_at"]


def history_of(table: pd.DataFrame, by: Sequence[str]) -> pd.DataFrame:
    """For each check-out: how many earlier ones had ended by then, and how many of them late."""
    ended = table.dropna(subset=["known_at"]).sort_values("known_at", kind="stable")
    groups: Any = ended.groupby(list(by)) if by else ended
    late = ended["is_late"].astype(int)
    counted = ended[["known_at", *by]].assign(
        count=(groups.cumcount() + 1) if by else np.arange(1, len(ended) + 1),
        late=late.groupby([ended[key] for key in by]).cumsum() if by else late.cumsum(),
    )
    return look_up(table, counted, "known_at", by)


def held_by_the_same(table: pd.DataFrame) -> pd.Series:
    """How many other things the same person had at that moment."""

    def happened_before(column: str) -> pd.Series:
        events = table.dropna(subset=[column]).sort_values(column, kind="stable")
        counted = events[[column, "holder"]].assign(
            count=events.groupby("holder").cumcount() + 1, late=0
        )
        return look_up(table, counted, column, ["holder"])["count"]

    return happened_before("checked_out_at") - happened_before("returned_at")


def look_up(
    table: pd.DataFrame, counted: pd.DataFrame, moment: str, by: Sequence[str]
) -> pd.DataFrame:
    """The last count strictly before each check-out, and zero if there is none."""
    asked = table[["checked_out_at", *by]].sort_values("checked_out_at", kind="stable")
    found = pd.merge_asof(
        asked.reset_index(),
        counted.rename(columns={moment: "moment"}),
        left_on="checked_out_at",
        right_on="moment",
        by=list(by) or None,
        allow_exact_matches=False,
    )
    return found.set_index("index")[["count", "late"]].reindex(table.index).fillna(0)
