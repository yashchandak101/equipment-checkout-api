"""What a place for old positions has to be able to do."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

# How long positions are kept. Where people drove is nobody's business forever.
KEEP_FOR = timedelta(days=90)


@dataclass(frozen=True, slots=True)
class Fix:
    """One position of one tracker."""

    company_id: int
    tracker_id: int
    measured_at: datetime
    lat: float
    lon: float
    accuracy: float | None = None
    speed: float | None = None
    battery: int | None = None


class History(Protocol):
    def prepare(self) -> None:
        """Makes room for the next days, and forgets what's too old. Runs every day."""

    def save(self, fixes: Sequence[Fix]) -> None:
        """Saving the same position twice must do no harm. That happens after every crash."""

    def between(self, tracker_id: int, start: datetime, end: datetime) -> list[Fix]:
        """In the order in which they were measured."""

    def forget(self, tracker_ids: Iterable[int]) -> None:
        """For a company that leaves."""
