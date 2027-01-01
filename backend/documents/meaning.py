"""What a text means, as numbers. "How do I charge it?" is close to "Connect the power adapter".

The numbers come from any server that speaks OpenAI's language, such as Ollama, which can run on
the same machine. Without one, documents are found by their words only.
"""

import logging
from collections.abc import Sequence
from typing import NamedTuple

import urllib3
from django.conf import settings

from common.breaker import CircuitBreaker

from .models import NUMBERS, Passage

logger = logging.getLogger(__name__)

breaker = CircuitBreaker("embeddings", pause_seconds=30)
http = urllib3.PoolManager(maxsize=4)
AT_ONCE = 32


class Model(NamedTuple):
    # Some models want to know what a text is for. This is how their makers wrote it.
    question: str
    passage: str
    # A distance goes from 0 (the same) to 2 (the opposite). Farther away than this, a passage is
    # about something else. We measured it, see docs/assistant.md.
    too_far: float


MODELS = {
    "embeddinggemma": Model(
        question="task: search result | query: {question}",
        passage="title: {title} | text: {text}",
        too_far=0.6,
    ),
    "qwen3-embedding": Model(
        question="Instruct: Given a question, find the passage of a manual that answers it\n"
        "Query: {question}",
        passage="{title}\n{text}",
        too_far=0.6,
    ),
    "nomic-embed-text": Model(
        question="search_query: {question}",
        passage="search_document: {title}\n{text}",
        too_far=0.45,
    ),
}
OTHERS = Model(question="{question}", passage="{title}\n{text}", too_far=0.75)


class NoMeaning(Exception):
    """The server is away, or it said something odd."""


def is_configured() -> bool:
    return bool(settings.EMBEDDINGS_URL)


def of_passages(passages: Sequence[Passage]) -> list[list[float]]:
    """For a worker, which has time. The title tells what "it" is."""
    template = model().passage
    texts = [
        template.format(title=p.document.title, text=f"{p.heading}\n{p.text}".strip())
        for p in passages
    ]
    found: list[list[float]] = []
    for start in range(0, len(texts), AT_ONCE):
        found += ask(texts[start : start + AT_ONCE], timeout=120)
    return found


def of_question(text: str) -> list[float] | None:
    """For someone who's waiting. None if it takes too long, so that words have to do."""
    if not is_configured() or breaker.is_paused:
        return None
    try:
        return ask([model().question.format(question=text)], timeout=4)[0]
    except NoMeaning as error:
        breaker.failed()
        logger.warning("no embeddings, so only words count for now", extra={"error": str(error)})
        return None


def model() -> Model:
    for name, known in MODELS.items():
        if settings.EMBEDDINGS_MODEL.startswith(name):
            return known
    return OTHERS


def ask(texts: list[str], timeout: float) -> list[list[float]]:
    headers = {"Authorization": f"Bearer {settings.EMBEDDINGS_KEY}"}
    try:
        answer = http.request(
            "POST",
            f"{settings.EMBEDDINGS_URL}/embeddings",
            json={"model": settings.EMBEDDINGS_MODEL, "input": texts},
            headers=headers if settings.EMBEDDINGS_KEY else {},
            timeout=urllib3.Timeout(connect=2, read=timeout),
            retries=False,
        )
        if answer.status != 200:
            raise NoMeaning(f"status {answer.status}")
        rows = sorted(answer.json()["data"], key=lambda row: row["index"])
        numbers = [shorten(row["embedding"]) for row in rows]
    except (urllib3.exceptions.HTTPError, ValueError, KeyError, TypeError) as error:
        raise NoMeaning(repr(error)) from error
    if len(numbers) != len(texts):
        raise NoMeaning(f"{len(numbers)} answers for {len(texts)} texts")
    return numbers


def shorten(numbers: list[float]) -> list[float]:
    """The first ones, scaled so that their length is 1 again."""
    if len(numbers) < NUMBERS:
        raise NoMeaning(f"this model only makes {len(numbers)} numbers, and we need {NUMBERS}")
    first = numbers[:NUMBERS]
    length = sum(number * number for number in first) ** 0.5
    return [number / length for number in first] if length else first
