"""The language models that can answer.

Each service speaks a language of its own. These classes translate, so that the rest of the
assistant only knows questions, replies and results. Which ones are used is a setting. If one is
away, the next one takes over, in the middle of an answer if it has to.
"""

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from django.conf import settings

from common.breaker import CircuitBreaker
from common.tracing import tracer

from ..metrics import TOKENS
from ..tools import Outcome, Tool

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Question:
    """What a person says."""

    text: str


@dataclass(frozen=True)
class Call:
    """A tool that the model wants to use."""

    id: str
    name: str
    arguments: Any


@dataclass(frozen=True)
class Reply:
    """What the model says, or which tools it wants to use first."""

    text: str
    calls: list[Call] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    # The same in the provider's own words. Some want them back exactly as they were.
    provider: str = ""
    raw: Any = None


@dataclass(frozen=True)
class Results:
    """What the tools found."""

    of: list[tuple[Call, Outcome]]


type Message = Question | Reply | Results


@dataclass(frozen=True)
class Request:
    system: str
    messages: Sequence[Message]
    tools: Sequence[Tool[Any]]
    # In the last round it has to answer with what it knows.
    may_call: bool = True
    # When to give up, by time.monotonic().
    deadline: float = float("inf")


class ProviderError(Exception):
    """This one can't answer now. Another one might."""


class Provider(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def model(self) -> str: ...
    @property
    def breaker(self) -> CircuitBreaker: ...
    @property
    def host(self) -> str | None:
        """Where questions are sent. None if they stay here."""

    def reply(self, request: Request, on_text: Callable[[str], None]) -> Reply:
        """Calls `on_text` with all of the text so far, again and again while it's growing."""


def configured() -> list[Provider]:
    """The ones that can be asked, in this order."""
    from .anthropic import Anthropic
    from .openai import OpenAICompatible
    from .practice import Practice

    found: list[Provider] = []
    if settings.ANTHROPIC_API_KEY:
        found.append(Anthropic())
    if settings.LLM_URL:
        found.append(OpenAICompatible())
    return found or [Practice()]


class NobodyAnswers(Exception):
    """All of them are away."""


def ask(request: Request, on_text: Callable[[str], None]) -> tuple[Reply, str]:
    """The reply, and which model it came from."""
    for provider in configured():
        if provider.breaker.is_paused:
            continue
        with tracer.start_as_current_span(
            f"chat {provider.model}",
            attributes={
                "gen_ai.operation.name": "chat",
                "gen_ai.provider.name": provider.name,
                "gen_ai.request.model": provider.model,
            },
        ) as span:
            try:
                reply = provider.reply(request, on_text)
            except ProviderError as error:
                span.record_exception(error)
                provider.breaker.failed()
                logger.warning(
                    "a language model doesn't answer",
                    extra={"provider": provider.name, "error": str(error)},
                )
                if time.monotonic() > request.deadline:
                    break
                continue
            span.set_attribute("gen_ai.usage.input_tokens", reply.tokens_in)
            span.set_attribute("gen_ai.usage.output_tokens", reply.tokens_out)
        TOKENS.labels(provider.model, "read").inc(reply.tokens_in)
        TOKENS.labels(provider.model, "wrote").inc(reply.tokens_out)
        return reply, provider.model
    raise NobodyAnswers()
