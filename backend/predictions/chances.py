"""From clues to a chance. Only a few multiplications, so the API doesn't need scikit-learn."""

from collections.abc import Sequence
from typing import Any, TypedDict

import numpy as np
import pandas as pd


class Weights(TypedDict):
    """What was learned. It's saved as JSON, so people can read it too."""

    clues: list[str]
    average: list[float]
    spread: list[float]
    weight: list[float]
    start: float


def chances_of(clues: pd.DataFrame, weights: Weights | None) -> pd.Series:
    """The chance that each of them comes back late, at the moment when it was taken.

    Without weights it's the simple rule: as often as this person was late before.
    """
    if weights is None:
        return logistic(clues["holder_late"])
    return logistic(parts_of(clues, weights).sum(axis=1) + weights["start"])


def parts_of(clues: pd.DataFrame, weights: Weights) -> pd.DataFrame:
    """How much every clue adds or takes away, compared with an average check-out."""
    values = (clues[weights["clues"]] - weights["average"]) / weights["spread"]
    return values * weights["weight"]


def logistic(score: pd.Series) -> pd.Series:
    return 1 / (1 + np.exp(-score))


def while_still_out(chance: pd.Series, passed: pd.Series, still_out: Sequence[float]) -> pd.Series:
    """The chance now, for something that isn't back yet.

    Most people who are on time bring things back before the last hour. So the closer the end
    comes, the more likely it gets that this one is late. `still_out` says for how many of the
    punctual ones that was true, from the first moment to the last: this is Bayes' rule.
    """
    moments = np.linspace(0, 1, len(still_out))
    punctual = np.interp(passed.clip(0, 1), moments, still_out)
    return chance / (chance + (1 - chance) * punctual)


def reasons_for(clues: pd.Series, weights: Weights | None) -> list[dict[str, Any]]:
    """The two clues that make it more likely than usual, the strongest first."""
    if weights is None:
        strongest = ["holder_late"] if clues["holder_late_count"] else []
    else:
        parts = parts_of(clues.to_frame().T, weights).iloc[0].astype(float)
        parts = parts[parts > 0.1].sort_values(ascending=False)
        strongest = [str(name) for name in parts.index if can_say(str(name), clues)][:2]
    return [{"clue": name} | numbers_about(name, clues) for name in strongest]


def can_say(name: str, clues: pd.Series) -> bool:
    """Some clues only help the numbers, and would be odd to read."""
    if name in ("holder_late", "item_late", "category_late"):
        return bool(clues[f"{name}_count"] > 0)
    return name in ("days", "is_due_on_weekend", "holding")


def numbers_about(name: str, clues: pd.Series) -> dict[str, int]:
    if name.endswith("_late"):
        what = name.removesuffix("_late")
        return {"late": int(clues[f"{name}_count"]), "of": int(clues[f"{what}_count"])}
    if name in ("days", "holding"):
        return {"of": round(float(np.expm1(clues[name])))}
    return {}
