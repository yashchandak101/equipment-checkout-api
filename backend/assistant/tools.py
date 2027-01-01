"""What the assistant can do. Other AI programs get the same tools, see mcp_server.py.

A tool is a function with a description and a few inputs. It goes through the same services as
the app, as the person who's asking. So it can never see or do more than they could themselves.

There are two kinds. Some only look things up, and run whenever the model wants. The others change
something. The assistant can only prepare those, and a person decides.
"""

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import cached_property
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    ValidationError,
    ValidationInfo,
    WithJsonSchema,
)

from common.errors import DomainError
from common.tracing import tracer
from companies.access import Access
from companies.models import Company
from companies.roles import Can
from core.models import Asset
from documents.models import Passage

from .metrics import TOOLS_USED

logger = logging.getLogger(__name__)


class Input(BaseModel):
    """What a tool needs to know. The descriptions are for the model."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
AHEAD = {"today": 0, "tomorrow": 1, "day after tomorrow": 2}
A_DAY = re.compile(
    rf"(?:on |this |next )?(?P<day>{'|'.join([*WEEKDAYS, *AHEAD])}|\d{{4}}-\d\d-\d\d)"
    r"(?:,? (?:at )?(?P<hour>\d{1,2})(?::(?P<minute>\d\d))? ?(?P<half>am|pm)?)?"
)


def _in_words(hour: int) -> BeforeValidator:
    """ "friday" or "tomorrow 14:00". Models are good at copying, and bad at calendars."""

    def read(value: object, info: ValidationInfo) -> object:
        found = A_DAY.fullmatch(value.strip().lower()) if isinstance(value, str) else None
        if not found:
            return value
        today: date = (info.context or {}).get("today") or timezone.localdate()
        start = info.data.get("start")
        day = day_called(found["day"], today, start.date() if start else today)
        hours = int(found["hour"] or hour)
        if found["half"]:
            hours = hours % 12 + (12 if found["half"] == "pm" else 0)
        return datetime.combine(day, time(hours, int(found["minute"] or 0)))

    return BeforeValidator(read)


def day_called(name: str, today: date, start: date) -> date:
    """The next one with that name. And "Wednesday to Thursday" never ends before it starts."""
    if name in AHEAD:
        return today + timedelta(days=AHEAD[name])
    if name not in WEEKDAYS:
        return date.fromisoformat(name)
    day = today + timedelta(days=(WEEKDAYS.index(name) - today.weekday() - 1) % 7 + 1)
    return day if day >= start else day + timedelta(days=7)


# Someone who only says a day doesn't mean midnight.
A_TEXT = WithJsonSchema({"type": "string"})
Start = Annotated[datetime, _in_words(9), A_TEXT]
End = Annotated[datetime, _in_words(18), A_TEXT]


@dataclass
class Work:
    """One question, while it's being answered: whose it is, and what came up so far."""

    access: Access
    now: datetime = field(default_factory=timezone.now)
    # Tags of items, and where they lead.
    links: dict[str, str] = field(default_factory=dict)
    passages: list[Passage] = field(default_factory=list)

    @cached_property
    def company(self) -> Company:
        return self.access.person.company

    @cached_property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.company.timezone)

    def moment(self, wanted: datetime) -> datetime:
        """People and models say times as they are on the wall, without a time zone."""
        return wanted if wanted.tzinfo else wanted.replace(tzinfo=self.zone)

    def text(self, moment: datetime) -> str:
        return f"{moment.astimezone(self.zone):%a %-d %b %Y, %H:%M}"

    def period(self, start: datetime, end: datetime) -> str:
        first, last = start.astimezone(self.zone), end.astimezone(self.zone)
        if first.date() == last.date():
            return f"on {first:%a %-d %b %Y} from {first:%H:%M} to {last:%H:%M}"
        return f"from {self.text(start)} to {self.text(end)}"

    def name_of(self, item: Asset) -> str:
        self.links[item.asset_tag] = f"/equipment/{item.pk}"
        return f"{item.name} ({item.asset_tag})"

    def number_of(self, passage: Passage) -> int:
        """The same passage keeps its number, also when it's found again."""
        for number, known in enumerate(self.passages, start=1):
            if known.pk == passage.pk:
                return number
        self.passages.append(passage)
        return len(self.passages)


@dataclass(frozen=True)
class Tool[I: Input]:
    name: str
    title: str
    description: str
    input: type[I]
    # Gives back what it found, or what it did, for the model to read.
    run: Callable[[Work, I], Any]
    # What it's doing, for the person who's waiting: "Looked at CAM-001", or "book CAM-001".
    says: Callable[[I], str]
    needs: Can | None = None
    # Only for tools that change something: what will happen, in words.
    plan: Callable[[Work, I], str] | None = None
    # What to know if it can't be done, such as who has the item, and until when.
    facts: Callable[[Work, I], str] | None = None
    # Models forget what they were told at the start. So this stands right below what they read.
    reminder: str = ""
    # Some parts are only there if a company has switched them on.
    is_there: Callable[[Company], bool] = lambda company: True

    @property
    def changes(self) -> bool:
        return self.plan is not None

    def step(self, values: I, *, worked: bool) -> str:
        """Small models like to say that they've booked something, also when they couldn't. This
        line stands above the answer, and doesn't come from the model."""
        if not self.changes:
            return self.says(values)
        return f"{'Prepared to' if worked else "Couldn't"} {self.says(values)}"

    @cached_property
    def schema(self) -> dict[str, Any]:
        """As JSON Schema, without the parts that only cost tokens."""
        return _without_titles(self.input.model_json_schema())


def _without_titles(schema: Any) -> Any:
    if isinstance(schema, list):
        return [_without_titles(part) for part in schema]
    if not isinstance(schema, dict):
        return schema
    return {
        key: {name: _without_titles(field) for name, field in value.items()}
        if key == "properties"
        else _without_titles(value)
        for key, value in schema.items()
        if key != "title"
    }


TOOLS: dict[str, Tool[Any]] = {}
# In front of the reason why something can't be done, and between that and what may help.
NOT_DONE = "This didn't work, and nothing has changed. "
FACTS = " This is what we know about it: "


def register(tool: Tool[Any]) -> None:
    TOOLS[tool.name] = tool


def tools_for(access: Access) -> list[Tool[Any]]:
    """The model doesn't even hear about the ones that this person may not use."""
    company = access.person.company
    return [
        tool
        for tool in TOOLS.values()
        if (tool.needs is None or access.can(tool.needs)) and tool.is_there(company)
    ]


@dataclass(frozen=True)
class Outcome:
    """What the model gets to read. Mistakes too, because it can often correct them."""

    text: str
    is_error: bool = False
    # The same as the text, for programs.
    data: dict[str, Any] | None = None


class CannotUse(Exception):
    """There's no such tool for this person, or its inputs make no sense."""


def prepare(access: Access, name: str, arguments: Any) -> tuple[Tool[Any], Any]:
    """The tool and its checked inputs. Models make up names and forget fields."""
    tool = next((tool for tool in tools_for(access) if tool.name == name), None)
    if tool is None:
        raise CannotUse(f"There's no tool called {name}.")
    zone = ZoneInfo(access.person.company.timezone)
    try:
        return tool, tool.input.model_validate(
            arguments, context={"today": timezone.localdate(timezone=zone)}
        )
    except ValidationError as error:
        raise CannotUse(_explain(error)) from error


def _explain(error: ValidationError) -> str:
    problems = [
        f"{'.'.join(str(part) for part in one['loc']) or 'input'}: {one['msg']}"
        for one in error.errors()[:5]
    ]
    return f"These inputs don't work. {'; '.join(problems)}"


def use(work: Work, tool: Tool[Any], values: Any) -> Outcome:
    """Runs a tool, and turns whatever happens into something that a model can read."""
    with tracer.start_as_current_span(
        f"execute_tool {tool.name}",
        attributes={"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": tool.name},
    ):
        try:
            found = tool.run(work, values)
        except DomainError as refusal:
            TOOLS_USED.labels(tool.name, "refused").inc()
            return refused(work, tool, values, refusal)
        except Exception:
            # One broken tool shouldn't end the conversation.
            logger.exception("a tool of the assistant failed", extra={"tool": tool.name})
            TOOLS_USED.labels(tool.name, "failed").inc()
            return Outcome("This doesn't work at the moment.", is_error=True)
    TOOLS_USED.labels(tool.name, "worked").inc()
    return Outcome(found) if isinstance(found, str) else Outcome(as_json(found), data=found)


def refused(work: Work, tool: Tool[Any], values: Any, refusal: DomainError) -> Outcome:
    facts = tool.facts(work, values) if tool.facts else ""
    return Outcome(f"{NOT_DONE if tool.changes else ''}{refusal}{facts}", is_error=True)


def as_json(found: Any) -> str:
    return json.dumps(found, ensure_ascii=False, separators=(",", ":"))


class _NotReally(Exception):
    pass


def rehearse(work: Work, *steps: tuple[Tool[Any], Any]) -> None:
    """Does all of it for real, and takes it back. Raises a DomainError if it wouldn't work.

    So a proposal is checked by the same rules as the change itself, and there's no second copy
    of those rules that could be wrong.
    """
    try:
        with transaction.atomic():
            for tool, values in steps:
                tool.run(work, values)
            raise _NotReally
    except _NotReally:
        pass
