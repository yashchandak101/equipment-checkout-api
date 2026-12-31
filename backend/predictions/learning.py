"""Finding out from the past who comes back late, and whether that's any better than guessing.

Only workers load scikit-learn. What it finds are a few numbers, which are saved as text. So the
API can use them without the library, anyone can read them, and there's no file that could run
someone else's code when it's opened.
"""

from datetime import datetime
from typing import Any, NamedTuple

import numpy as np
import pandas as pd

from .chances import Weights, chances_of
from .clues import CLUES, FLAGS, clues_for, length_of, outcomes_of

# With less than this, a rule that everyone understands is just as good.
ENOUGH, ENOUGH_LATE = 200, 20
# The newest part is kept aside, to test on something that it hasn't seen.
TEST_SHARE = 0.2
# From this chance on, it's worth a warning.
WARN_FROM = 0.3
STEPS = 20


class Lesson(NamedTuple):
    # Empty if the simple rule did just as well.
    weights: Weights | None
    still_out: list[float]
    report: dict[str, Any]


def learn(checkouts: pd.DataFrame, now: datetime, zone: str) -> Lesson | None:
    """None if there's too little to learn from."""
    checkouts = checkouts.sort_values("checked_out_at", kind="stable", ignore_index=True)
    table = outcomes_of(checkouts, now)
    # Only what should be back by now. The others aren't finished, except for those that came
    # back early, and with only these it would look as if nobody was late any more.
    is_over = table["due_at"] <= pd.Timestamp(now)
    clues = clues_for(checkouts, now, zone)[is_over]
    is_late, table = table["is_late"][is_over], table[is_over]
    if len(table) < ENOUGH or is_late.sum() < ENOUGH_LATE:
        return None

    test_from = table["checked_out_at"].iloc[int(len(table) * (1 - TEST_SHARE))]
    is_test = table["checked_out_at"] >= test_from
    # What wasn't over by then couldn't have been learned by then.
    is_training = table["due_at"] < test_from
    report: dict[str, Any] = {
        "learned_from": int(is_training.sum()),
        "tested_on": int(is_test.sum()),
        "late": int(is_late[is_test].sum()),
    }
    if min(is_late[is_training].nunique(), is_late[is_test].nunique()) < 2:
        return None

    weights = fit(clues[is_training], is_late[is_training])
    said = {
        "rule": chances_of(clues[is_test], None),
        "model": chances_of(clues[is_test], weights),
    }
    report |= {name: marks_for(chance, is_late[is_test]) for name, chance in said.items()}
    # Would something that nobody can explain be so much better that it's worth it?
    report["trees"] = marks_for(
        trees(clues[is_training], is_late[is_training], clues[is_test]), is_late[is_test]
    )
    is_better = report["model"]["log_loss"] < report["rule"]["log_loss"]
    report["uses"] = "model" if is_better else "rule"
    return Lesson(
        # It passed the test, so now it may learn from everything.
        weights=fit(clues, is_late) if is_better else None,
        still_out=how_long_punctual_ones_take(table[~is_late]),
        report=report,
    )


def fit(clues: pd.DataFrame, is_late: pd.Series) -> Weights:
    from sklearn.linear_model import LogisticRegression

    average, spread = clues[CLUES].mean(), clues[CLUES].std().replace(0, 1)
    # Rare things have a tiny spread. Dividing by it would turn three customers who were late into
    # a certainty about the fourth.
    spread[FLAGS] = 1
    model = LogisticRegression().fit((clues[CLUES] - average) / spread, is_late)
    return {
        "clues": CLUES,
        "average": numbers(average),
        "spread": numbers(spread),
        "weight": numbers(model.coef_[0]),
        "start": round(float(model.intercept_[0]), 5),
    }


def trees(clues: pd.DataFrame, is_late: pd.Series, unseen: pd.DataFrame) -> pd.Series:
    from sklearn.ensemble import HistGradientBoostingClassifier

    model = HistGradientBoostingClassifier(
        max_iter=150, learning_rate=0.05, max_leaf_nodes=8, min_samples_leaf=20, random_state=1
    )
    model.fit(clues[CLUES], is_late)
    return pd.Series(model.predict_proba(unseen[CLUES])[:, 1], index=unseen.index)


def marks_for(chance: pd.Series, is_late: pd.Series) -> dict[str, Any]:
    from sklearn.metrics import log_loss, roc_auc_score

    warned = chance >= WARN_FROM
    return {
        # How often a late one gets a higher chance than a punctual one. Guessing gets 0.5.
        "auc": round(float(roc_auc_score(is_late, chance)), 3),
        # How surprised it was. Less is better.
        "log_loss": round(float(log_loss(is_late, chance)), 4),
        "warned": int(warned.sum()),
        "right": int((warned & is_late).sum()),
        "said": round(float(chance.mean()), 3),
        "was": round(float(is_late.mean()), 3),
    }


def how_long_punctual_ones_take(punctual: pd.DataFrame) -> list[float]:
    """How many of them were still out after 0%, 5%, 10% and so on of their time."""
    passed = (punctual["returned_at"] - punctual["checked_out_at"]) / length_of(punctual)
    steps = np.linspace(0, 1, STEPS + 1)
    # There's always one more that takes until the last second, so nothing is ever certain.
    shares = [(float((passed > step).sum()) + 1) / (len(passed) + 1) for step in steps]
    return [round(share, 4) for share in shares]


def numbers(values: Any) -> list[float]:
    return [round(float(value), 5) for value in values]
