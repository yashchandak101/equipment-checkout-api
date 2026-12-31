"""What the gateway puts into Kafka, and how to read it."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .history import Fix


class Unreadable(Exception):
    """This isn't a report that this program understands."""


@dataclass(frozen=True)
class Report:
    """One request of one tracker, with the positions that made sense."""

    received_at: datetime
    fixes: Sequence[Fix]


def number(value: float | None) -> float | None:
    """JSON has no difference between 5 and 5.0, but PostgreSQL's driver refuses a mixture."""
    return None if value is None else float(value)


def read_report(value: bytes | None) -> Report:
    try:
        content: dict[str, Any] = json.loads(value or b"")
        if content["version"] != 1:
            raise Unreadable(f"version {content['version']}")
        company_id, tracker_id = int(content["company"]), int(content["tracker"])
        fixes = [
            Fix(
                company_id=company_id,
                tracker_id=tracker_id,
                measured_at=datetime.fromisoformat(position["at"]),
                lat=float(position["lat"]),
                lon=float(position["lon"]),
                accuracy=number(position.get("accuracy")),
                speed=number(position.get("speed")),
                battery=position.get("battery"),
            )
            for position in content["positions"]
        ]
        return Report(datetime.fromisoformat(content["received_at"]), fixes)
    except (KeyError, TypeError, ValueError) as error:
        raise Unreadable(repr(error)) from error
