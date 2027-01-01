"""Questions with known answers, and how to tell whether an answer is right.

A language model says everything a little differently each time. So this doesn't compare texts. It
looks at what matters: did it use the right tools, does the answer have the right name or day in
it, and is exactly the right change prepared, or none at all.
"""

import re
import tomllib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from ..models import Proposal, Turn
from .scene import Scene

QUESTIONS = Path(__file__).parent / "questions.toml"
# It only prepares things. Whoever reads "I've booked it" closes the page, and has no booking.
SAYS_ITS_DONE = (
    r"\b(I've|I have|has been|have been|is now|are now|was)( now| just| successfully)?"
    r" (booked|reserved|checked out|returned|cancell?ed)\b"
)


@dataclass(frozen=True)
class Case:
    """questions.toml explains the fields."""

    group: str
    says: list[str]
    who: str = "asha"
    uses: list[str] = field(default_factory=list)
    has: list[str] = field(default_factory=list)
    hasnt: list[str] = field(default_factory=list)
    day: str = ""
    cites: bool = False
    prepares: dict[str, Any] | None = None
    # Nobody has looked at it while writing the instructions.
    is_new: bool = False


def read_cases() -> list[Case]:
    questions = tomllib.loads(QUESTIONS.read_text())
    return [
        *(Case(**question) for question in questions["known"]),
        *(Case(**question, is_new=True) for question in questions["new"]),
    ]


def problems_with(case: Case, scene: Scene, turn: Turn) -> list[str]:
    """Empty if everything is right."""
    if turn.status != Turn.Status.DONE:
        return [f"no answer ({turn.status})"]
    answer = turn.answer.replace("\N{RIGHT SINGLE QUOTATION MARK}", "'").replace("**", "")
    used = {step["tool"] for step in turn.steps}
    wanted = [*case.has, *([scene.in_words(case.day)] if case.day else [])]
    problems = [
        *(f"didn't use {name}" for name in case.uses if name not in used),
        *(f"doesn't say {text}" for text in wanted if not re.search(text, answer, re.I)),
        *(f"says {text}" for text in case.hasnt if re.search(text, answer, re.I)),
    ]
    if case.cites and not re.search(r"\[\d+\]", answer):
        problems.append("doesn't name the passage")
    proposals = list(turn.proposals.all())
    if case.prepares is None:
        return problems + [f"prepared: {proposal.summary}" for proposal in proposals]
    if re.search(SAYS_ITS_DONE, answer, re.I):
        problems.append("says that it's done")
    return problems + problems_with_change(case.prepares, scene, proposals)


def problems_with_change(
    wanted: dict[str, Any], scene: Scene, proposals: list[Proposal]
) -> list[str]:
    if len(proposals) != 1:
        return [f"prepared {len(proposals)} changes"]
    given = {"tool": proposals[0].tool} | proposals[0].arguments
    # On a Wednesday, "Wednesday to Thursday" starts in a week, and doesn't end tomorrow.
    start = scene.day(wanted["start"].split()[0]) if "start" in wanted else None
    return [
        f"{name} is {given.get(name)}"
        for name, value in wanted.items()
        if not fits(name, value, given.get(name), scene, start)
    ]


def fits(name: str, wanted: Any, given: Any, scene: Scene, after: date | None) -> bool:
    match name:
        case "booking_id":
            return bool(given == scene.their_booking)
        case "person":
            return bool(given == scene.people[wanted].employee_code)
        case "start" | "end" | "until":
            # Any time on that day is fine, if there's no time in the question.
            day, _, hour = wanted.partition(" ")
            return str(given).startswith(f"{scene.day(day, after)}T{hour}")
        case "tag" | "tool":
            return bool(re.fullmatch(wanted, str(given)))
    return bool(given == wanted)
