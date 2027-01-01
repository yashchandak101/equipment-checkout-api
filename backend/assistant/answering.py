"""From a question to an answer: the model and the tools take turns until it knows enough."""

import logging
import re
import time
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import connection
from django.db.models import Q
from django.utils import timezone

from common.errors import DomainError
from companies.access import access_for

from .metrics import ANSWER_SECONDS, ANSWERS, FIRST_WORD_SECONDS
from .models import Proposal, Turn
from .prompt import asked_at, system_prompt
from .providers import Call, Message, NobodyAnswers, Question, Reply, Request, Results, ask
from .tools import CannotUse, Outcome, Tool, Work, prepare, refused, rehearse, tools_for, use

logger = logging.getLogger(__name__)

# Most questions need two rounds: one to look something up, and one to answer. In the last two, it
# may only answer. Small models don't always listen, so there's a second chance.
MOST_ROUNDS = 7
MOST_CALLS = 12
LOOK_FIRST = "[You haven't read any manual yet. Use search_manuals, and then answer again.]"
NO_MORE = Outcome("You can't use tools any more. Answer with what you know by now.", is_error=True)
AGAIN = Outcome("You've just done that. Answer with what you know by now.", is_error=True)
# If a worker died in the middle, another one starts again after this long.
STUCK_AFTER = timedelta(seconds=2 * settings.ASSISTANT_SECONDS)
SAVE_EVERY = 0.4
# How an answer names a passage of a manual.
NUMBER = re.compile(r"\[(\d{1,2})\]")
# How many earlier questions it still knows about. More of them cost more for every new one.
REMEMBERED = 6


class Stopped(Exception):
    """The person doesn't want the answer any more."""


def claim(turn_id: str) -> Turn | None:
    """Only one worker answers a question, even if several hear about it."""
    now = timezone.now()
    is_stuck = Q(status=Turn.Status.WORKING, started_at__lt=now - STUCK_AFTER)
    claimed = Turn.objects.filter(Q(status=Turn.Status.WAITING) | is_stuck, pk=turn_id).update(
        status=Turn.Status.WORKING, started_at=now, answer="", steps=[]
    )
    if not claimed:
        return None
    Proposal.objects.filter(turn_id=turn_id, status=Proposal.Status.OPEN).delete()
    return Turn.objects.select_related("conversation__person__company").get(pk=turn_id)


def answer(turn: Turn) -> None:
    writer = Writer(turn)
    try:
        text = Answering(turn, writer).run()
        status = Turn.Status.DONE if text else Turn.Status.FAILED
    except Stopped:
        status = Turn.Status.STOPPED
    except NobodyAnswers:
        status = Turn.Status.FAILED
    except Exception:
        writer.finish(Turn.Status.FAILED)
        raise
    writer.finish(status)


class Writer:
    """Saves the answer while it's growing, a few times a second. The page looks there."""

    def __init__(self, turn: Turn) -> None:
        self.turn = turn
        self.saved_at = 0.0
        self.has_begun = False

    def write(self, text: str) -> None:
        self.turn.answer = text
        if not self.has_begun:
            self.has_begun = True
            waited = (timezone.now() - self.turn.created_at).total_seconds()
            FIRST_WORD_SECONDS.labels(self.turn.model or "unknown").observe(waited)
        if time.monotonic() - self.saved_at > SAVE_EVERY:
            self.save()
            let_go_of_the_database()

    def save(self, **more: Any) -> None:
        """Nobody changes the turn meanwhile, except someone who stops it."""
        turn = self.turn
        is_mine = Turn.objects.filter(pk=turn.pk, status=Turn.Status.WORKING).update(
            answer=turn.answer,
            steps=turn.steps,
            model=turn.model,
            tokens_in=turn.tokens_in,
            tokens_out=turn.tokens_out,
            **more,
        )
        self.saved_at = time.monotonic()
        if not is_mine:
            raise Stopped

    def finish(self, status: Turn.Status) -> None:
        turn = self.turn
        now = timezone.now()
        try:
            self.save(status=status, finished_at=now, sources=turn.sources, links=turn.links)
        except Stopped:
            status = Turn.Status.STOPPED
        model = turn.model or "none"
        ANSWERS.labels(model, status.value).inc()
        if status == Turn.Status.DONE:
            ANSWER_SECONDS.labels(model).observe((now - turn.created_at).total_seconds())


class Answering:
    def __init__(self, turn: Turn, writer: Writer) -> None:
        self.turn, self.writer = turn, writer
        self.work = Work(access_for(turn.conversation.person))
        self.tools = tools_for(self.work.access)
        self.calls = 0
        self.done: set[str] = set()

    def run(self) -> str:
        messages = what_was_said(self.turn, self.work)
        deadline = time.monotonic() + settings.ASSISTANT_SECONDS
        system = system_prompt(self.work)
        text, was_sent_back = "", False
        for left in reversed(range(MOST_ROUNDS)):
            may_call = left > 1 and self.calls < MOST_CALLS
            request = Request(system, messages, self.tools, may_call, deadline)
            let_go_of_the_database()
            reply, self.turn.model = ask(request, self.writer.write)
            self.turn.tokens_in += reply.tokens_in
            self.turn.tokens_out += reply.tokens_out
            text = reply.text
            if not reply.calls:
                if may_call and NUMBER.search(text) and not self.has_read and not was_sent_back:
                    # "I searched the manuals. [1]" And it hasn't.
                    was_sent_back = True
                    self.turn.answer = ""
                    messages += [reply, Question(LOOK_FIRST)]
                    continue
                break
            # What it says before it has looked isn't the answer yet.
            self.turn.answer = ""
            found = [(call, self.use(call) if may_call else NO_MORE) for call in reply.calls]
            messages += [reply, Results(found)]
        if not text and self.turn.proposals.exists():
            # Some models think that the button says it all.
            text = "It's ready. Press the button if that's what you want."
        self.turn.answer = text
        self.turn.sources = sources_of(text, self.work)
        self.turn.links = {tag: path for tag, path in self.work.links.items() if tag in text}
        return text

    @property
    def has_read(self) -> bool:
        return any(step["tool"] == "search_manuals" for step in self.turn.steps)

    def use(self, call: Call) -> Outcome:
        self.calls += 1
        try:
            tool, values = prepare(self.work.access, call.name, call.arguments)
        except CannotUse as problem:
            return Outcome(str(problem), is_error=True)
        # A small model that doesn't like an answer asks again, and again.
        if (same := f"{tool.name} {values.model_dump_json()}") in self.done:
            return AGAIN
        self.done.add(same)
        outcome = self.propose(tool, values) if tool.changes else use(self.work, tool, values)
        worked = not outcome.is_error
        step = {"tool": tool.name, "says": tool.step(values, worked=worked), "ok": worked}
        self.turn.steps = [*self.turn.steps, step]
        logger.debug("%s(%s): %s", tool.name, values.model_dump_json(), outcome.text[:200])
        self.writer.save()
        if tool.reminder and not outcome.is_error:
            return Outcome(f"{outcome.text}\n{tool.reminder}", data=outcome.data)
        return outcome

    def propose(self, tool: Tool[Any], values: Any) -> Outcome:
        """Checks whether it would work, and makes a button for it."""
        assert tool.plan  # noqa: S101  (only tools that change something come here)
        try:
            rehearse(self.work, (tool, values))
            summary = tool.plan(self.work, values)
        except DomainError as refusal:
            return refused(self.work, tool, values, refusal)
        self.forget_what_does_not_fit(tool, values)
        Proposal.objects.get_or_create(
            company_id=self.turn.company_id,
            turn=self.turn,
            tool=tool.name,
            arguments=values.model_dump(mode="json"),
            defaults={"summary": summary},
        )
        # Small models repeat what they read, so this is something that they can repeat.
        return Outcome(
            f"Nothing has changed yet. There's a button now: {summary}.\nTell them this, in their"
            " language: It's ready. Press the button if that's what you want."
        )

    def forget_what_does_not_fit(self, tool: Tool[Any], values: Any) -> None:
        """A model that books the same camera twice has changed its mind, and the last one counts.

        But "on Monday and on Thursday" are two bookings. So the question is whether both of them
        could really happen, and the services know that.
        """
        for earlier in self.turn.proposals.filter(status=Proposal.Status.OPEN):
            try:
                before = prepare(self.work.access, earlier.tool, earlier.arguments)
                rehearse(self.work, before, (tool, values))
            except CannotUse, DomainError:
                earlier.delete()


def let_go_of_the_database() -> None:
    """Models take seconds to answer. Until then, other threads can use this connection."""
    if not connection.in_atomic_block:  # Tests run in one.
        connection.close()


def what_was_said(turn: Turn, work: Work) -> list[Message]:
    """The last few questions and answers, what became of the buttons, and the new question."""
    earlier = turn.conversation.turns.filter(pk__lt=turn.pk, status=Turn.Status.DONE)
    known = reversed(earlier.prefetch_related("proposals").order_by("-pk")[:REMEMBERED])
    messages: list[Message] = []
    news = ""
    for before in known:
        question = asked_at(work, before.created_at, before.question)
        messages += [Question(news + question), Reply(before.answer)]
        news = "".join(f"[{decision(proposal)}]\n" for proposal in before.proposals.all())
    messages.append(Question(news + asked_at(work, turn.created_at, turn.question)))
    return messages


def decision(proposal: Proposal) -> str:
    match proposal.status:
        case Proposal.Status.DONE:
            return f"They pressed the button. {proposal.result}"
        case Proposal.Status.FAILED:
            return f"They pressed the button, but it didn't work. {proposal.result}"
        case Proposal.Status.REFUSED:
            return f"They didn't want this: {proposal.summary}"
    return f"They haven't pressed the button yet: {proposal.summary}"


def sources_of(text: str, work: Work) -> list[dict[str, Any]]:
    """The passages that the answer names. If it forgot to, all that it has read."""
    named = {int(number) for number in NUMBER.findall(text)}
    numbered = list(enumerate(work.passages, start=1))
    wanted = [(number, p) for number, p in numbered if number in named] or numbered
    return [
        {
            "number": number,
            "document_id": str(passage.document_id),
            "title": passage.document.title,
            "heading": passage.heading,
            "page": passage.page,
        }
        for number, passage in wanted
    ]
