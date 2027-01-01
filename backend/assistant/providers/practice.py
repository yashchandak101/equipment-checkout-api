"""Not a language model at all. It looks for a few words in the question, and nothing else.

Like the practice bank in the shop, it's there so that everything can be tried without an account
anywhere. It uses the same tools in the same way, so tests can rely on it too. It knows questions
such as "Who has the FX3?", "What's late?", "Book a drone for Friday" and "How do I charge it?".
"""

import re
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from common.breaker import CircuitBreaker

from ..tools import FACTS, NOT_DONE
from . import Call, Message, Question, Reply, Request, Results

breaker = CircuitBreaker("practice", pause_seconds=0)
TAG = re.compile(r"\b[A-Z]{2,6}-\d{2,6}\b")
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
A_DAY = re.compile(
    rf"\b(today|tomorrow|{'|'.join(WEEKDAYS)}|(\d{{1,2}})\.? ({'|'.join(MONTHS)})[a-z]*)\b"
)
# What's left of "Could you book the FX3 for me on Friday, please?" is "fx3".
NOT_A_THING = set(
    re.findall(
        r"\w+",
        "a about all an and any are at available away back be been book booked borrow bring"
        " bringing by can check could do does due for free from get give got has have help i in"
        " is it its keep kept me my need now of on one or out overdue please reserve return s some"
        " take taken"
        " that the them there these they this those to until us want we what when where which who"
        " will with would you your item items thing things equipment like next day days week",
    )
)
# Questions like these are about rules and instructions, whatever words come after that.
ASKS_HOW = re.compile(
    r"^(how (?!many|much)|can i|may i|am i|is it ok|why|what (do|should|must|happens|if)|when)"
)


class Practice:
    name = "practice"
    model = "practice"
    host = None
    breaker = breaker

    def reply(self, request: Request, on_text: Callable[[str], None]) -> Reply:
        asked, found = this_turn(request.messages)
        now, question = time_and_question(asked)
        answer = think(question, found, now)
        if isinstance(answer, str):
            on_text(answer)
            return Reply(answer, provider=self.name)
        name, arguments = answer
        if not request.may_call or name not in {tool.name for tool in request.tools}:
            return Reply("I can't look that up for you.", provider=self.name)
        return Reply("", [Call(f"call_{len(found)}", name, arguments)], provider=self.name)


type Step = tuple[str, dict[str, Any]]


def this_turn(messages: Sequence[Message]) -> tuple[str, dict[str, Any]]:
    """The last question, and what the tools have said about it since then, by their names."""
    question, found = "", dict[str, Any]()
    for message in messages:
        match message:
            case Question(text):
                question, found = text, {}
            case Results(of):
                for call, outcome in of:
                    if outcome.is_error:
                        reason = outcome.text.removeprefix(NOT_DONE).partition(FACTS)[0]
                        found[call.name] = {"error": reason}
                    else:
                        found[call.name] = outcome.data or {"text": outcome.text}
    return question, found


def time_and_question(asked: str) -> tuple[datetime, str]:
    """Every question starts with its time. What someone did before that may be in front of it."""
    time = r"\w{3} \d{1,2} \w{3} \d{4}, \d\d:\d\d"
    parts = re.search(rf"\[({time})\. Next days: [^\]]*\]\n(.*)", asked, re.DOTALL)
    if parts is None:
        return datetime.now(), asked
    return datetime.strptime(parts[1], "%a %d %b %Y, %H:%M"), parts[2]


def think(question: str, found: dict[str, Any], now: datetime) -> str | Step:
    for result in found.values():
        if isinstance(result, dict) and "error" in result:
            return str(result["error"])
    lower = question.lower().strip()
    days = days_in(lower, now.date())
    if ASKS_HOW.match(lower):
        return from_the_manuals(question, found)
    if re.search(r"\b(book|reserve)\b", lower):
        return prepare_booking(question, found, days, now)
    if re.search(r"\b(return|bring\w* back|give back|brought back)\b", lower):
        return prepare_return(question, found)
    if re.search(r"\b(check out|take|borrow)\b", lower):
        return prepare_check_out(question, found, days, now)
    if re.search(r"\b(late|overdue)\b", lower):
        return list_things(found, {"only_late": True}, "late")
    if re.search(r"\b(do i have|have i got|my things|i have)\b", lower):
        return list_things(found, {"only_mine": True}, "with you")
    if days and re.search(r"\b(free|available)\b", lower):
        return what_is_free(question, found, days)
    if thing_in(question) and re.search(r"\b(who|where|free|available|have)\b", lower):
        return about_items(question, found)
    return from_the_manuals(question, found)


def days_in(lower: str, today: date) -> list[date]:
    days = []
    for match in A_DAY.finditer(lower):
        word = match[1]
        if word == "today":
            days.append(today)
        elif word == "tomorrow":
            days.append(today + timedelta(days=1))
        elif word in WEEKDAYS:
            ahead = (WEEKDAYS.index(word) - today.weekday() - 1) % 7 + 1
            days.append(today + timedelta(days=ahead))
        else:
            month = MONTHS.index(match[3]) + 1
            try:
                day = date(today.year, month, int(match[2]))
            except ValueError:
                continue  # There's no 31 February.
            days.append(day if day >= today else day.replace(year=today.year + 1))
    return days


def thing_in(question: str) -> str:
    """What the question is about. A tag, or the words that are left without the usual ones."""
    if tag := TAG.search(question):
        return tag[0]
    words = re.findall(r"[\w-]+", A_DAY.sub(" ", question.lower()))
    return " ".join(word for word in words if word not in NOT_A_THING)


def about_items(question: str, found: dict[str, Any]) -> str | Step:
    if "find_items" not in found:
        return "find_items", {"words": thing_in(question)}
    items = found["find_items"]["items"]
    if not items:
        return f"I can't find anything called {thing_in(question)}."
    return "\n".join(f"- {line_about(item)}" for item in items[:5])


def line_about(item: dict[str, Any]) -> str:
    name = f"{item['name']} ({item['tag']})"
    if "who_has_it" in item:
        holder = "You have it" if item["who_has_it"] == "you" else f"{item['who_has_it']} has it"
        late = ", and it's late" if item.get("is_late") else ""
        return f"{name}: {holder} until {item['due']}{late}."
    place = f", in {item['place']}" if "place" in item else ""
    return f"{name}: {item['status']}{place}."


def what_is_free(question: str, found: dict[str, Any], days: list[date]) -> str | Step:
    if "find_free_items" not in found:
        start, end = f"{days[0]}T09:00", f"{days[-1]}T18:00"
        return "find_free_items", {"words": thing_in(question), "start": start, "end": end}
    items = found["find_free_items"]["free_items"]
    if not items:
        return "Nothing like that is free then."
    names = "\n".join(f"- {item['name']} ({item['tag']})" for item in items)
    return f"These are free then:\n{names}"


def list_things(found: dict[str, Any], wanted: dict[str, Any], where: str) -> str | Step:
    if "list_check_outs" not in found:
        return "list_check_outs", wanted
    rows = found["list_check_outs"]["check_outs"]
    if not rows:
        return f"Nothing is {where}."
    count = found["list_check_outs"]["found"]
    lines = [
        f"- {row['item']}: {'you have' if row['who'] == 'you' else row['who'] + ' has'} it,"
        f" due {row['due']}"
        for row in rows[:10]
    ]
    return f"{count} {'thing is' if count == 1 else 'things are'} {where}:\n" + "\n".join(lines)


def best_item(items: list[dict[str, Any]]) -> dict[str, Any]:
    """A free one, if there is one."""
    return next((item for item in items if item["status"] == "free"), items[0])


def prepare_booking(
    question: str, found: dict[str, Any], days: list[date], now: datetime
) -> str | Step:
    if "book_item" in found:
        return "I've prepared the booking. Press the button if that's what you want."
    if "find_items" not in found:
        return "find_items", {"words": thing_in(question)}
    if not (items := found["find_items"]["items"]):
        return f"I can't find anything called {thing_in(question)}."
    first = days[0] if days else now.date() + timedelta(days=1)
    last = days[-1] if days else first
    start, end = f"{first}T09:00", f"{last}T18:00"
    return "book_item", {"tag": best_item(items)["tag"], "start": start, "end": end}


def prepare_check_out(
    question: str, found: dict[str, Any], days: list[date], now: datetime
) -> str | Step:
    if "check_out_item" in found:
        return "I've prepared the check-out. Press the button if that's what you want."
    if "find_items" not in found:
        return "find_items", {"words": thing_in(question)}
    if not (items := found["find_items"]["items"]):
        return f"I can't find anything called {thing_in(question)}."
    last = days[-1] if days else now.date() + timedelta(days=1)
    return "check_out_item", {"tag": best_item(items)["tag"], "until": f"{last}T18:00"}


def prepare_return(question: str, found: dict[str, Any]) -> str | Step:
    if "return_item" in found:
        return "I've prepared the return. Press the button if it's really back."
    if tag := TAG.search(question):
        return "return_item", {"tag": tag[0]}
    if "list_check_outs" not in found:
        return "list_check_outs", {"only_mine": True}
    wanted = thing_in(question).split()
    mine = [row["item"] for row in found["list_check_outs"]["check_outs"]]
    fitting = [item for item in mine if all(word in item.lower() for word in wanted)]
    if len(fitting) == 1 and (tag := TAG.search(fitting[0])):
        return "return_item", {"tag": tag[0]}
    return "Which one? You have: " + ", ".join(mine) if mine else "You don't have anything."


def from_the_manuals(question: str, found: dict[str, Any]) -> str | Step:
    """Quotes the sentences that share the most words with the question."""
    if "search_manuals" not in found:
        return "search_manuals", {"question": question[:300]}
    passages = found["search_manuals"]["passages"]
    if not passages:
        if "not_read_yet" in found["search_manuals"]:
            return "Some manuals are still being read. Ask me again in a minute."
        return "The manuals don't say anything about that."
    best = passages[0]
    # What the whole manual is about doesn't tell which sentence it is.
    wanted = starts_of(question) - starts_of(best["manual"])
    sentences = re.split(r"(?<=[.!?])\s+", best["text"])
    points = [len(wanted & starts_of(sentence)) for sentence in sentences]
    place = points.index(max(points))
    quote = " ".join(sentences[place : place + 2])
    heading = f", {best['heading']}" if "heading" in best else ""
    return f"{best['manual']}{heading}: {quote} [{best['number']}]"


def starts_of(text: str) -> set[str]:
    """The same for "last" and "lasts", and for "battery" and "batteries"."""
    return {word[:4] for word in re.findall(r"\w{4,}", text.lower())}
