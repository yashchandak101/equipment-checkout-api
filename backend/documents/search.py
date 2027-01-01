"""Finds the passages that answer a question.

Two searches run side by side, because each one misses what the other finds. Meaning is good at
questions that use other words than the manual, and that's most of them. Words are good at names,
such as "CG-A20".

So the meaning decides, and a passage that also has the words comes a little nearer. At first, both
had the same say. That's what most people do, and it was wrong here: the right passage came first
less often than with the meaning alone. The numbers are in docs/assistant.md.
"""

from functools import reduce
from operator import or_
from typing import Any, NamedTuple

from django.conf import settings
from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db import connection
from django.db.models import Case, F, FloatField, Q, QuerySet, Value, When
from pgvector.django import CosineDistance

from . import meaning
from .models import Document, Passage

FROM_EACH = 20
MOST_WORDS = 20
# How much nearer a passage comes if it has all the words of the question. It was the best number
# for three different models.
WORDS_COUNT = 0.15


class Found(NamedTuple):
    passages: list[Passage]
    # Whether meaning counted too, or only words.
    by_meaning: bool


class Candidate(NamedTuple):
    passage: Passage
    # The part of the question's words that it has, from 0 to 1.
    share: float
    distance: float


def find_passages(company_id: int, question: str, most: int = 5) -> Found:
    passages = Passage.objects.filter(
        company_id=company_id, document__status=Document.Status.READY
    ).select_related("document")
    numbers = meaning.of_question(question)
    if not numbers:
        return Found(by_words(passages, question)[:most], by_meaning=False)
    found = nearest_first(candidates(passages, question, numbers), WORDS_COUNT)
    close = [candidate.passage for candidate in found if is_close(candidate)]
    return Found(close[:most], by_meaning=True)


def is_close(candidate: Candidate) -> bool:
    """Better no answer than one about something else.

    A passage with all the words stays. A name such as "Ni-MH" doesn't mean much to a model.
    """
    return candidate.distance < meaning.model().too_far or candidate.share == 1


def nearest_first(found: list[Candidate], words_count: float) -> list[Candidate]:
    return sorted(found, key=lambda c: (c.distance - words_count * c.share, c.passage.pk))


def candidates(passages: QuerySet[Passage], question: str, numbers: list[float]) -> list[Candidate]:
    """The best ones of both searches. Each one knows how good it is for the other search, too."""
    both = passages.annotate(
        share=share_of(words_of(question)),
        # Nobody knows what a new passage means yet. Until then, it's just near enough.
        distance=Case(
            When(read_by=settings.EMBEDDINGS_MODEL, then=CosineDistance("meaning", numbers)),
            default=Value(meaning.model().too_far - 0.01),
            output_field=FloatField(),
        ),
    )
    found = {passage.pk: passage for passage in by_words(both, question)}
    found |= {passage.pk: passage for passage in by_meaning(both, numbers)}
    rows: list[Any] = list(found.values())
    return [Candidate(row, row.share, row.distance) for row in rows]


def by_words(passages: QuerySet[Passage], question: str) -> list[Passage]:
    """Any of the words, and the more different ones the better.

    PostgreSQL's own ranking only adds up. So a passage that says "battery" four times came before
    one with a battery and a drone. Now, it also counts how many of the words a passage has. That
    helped the most of everything we tried, see docs/assistant.md.
    """
    words = words_of(question)
    if not words:
        return []
    anything = reduce(or_, map(query_for, words))
    ranked = passages.filter(reduce(or_, map(has, words))).annotate(
        # Without F(), Django would turn the words back into text and take them apart again.
        rank=share_of(words)
        * (SearchRank(F("words"), anything) + SearchRank(F("document__title_words"), anything))
    )
    return list(ranked.order_by("-rank", "pk")[:FROM_EACH])


def words_of(question: str) -> list[str]:
    """As PostgreSQL knows them: "charging" is "charg", and it leaves out "the" and "is"."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT tsvector_to_array(to_tsvector('english', %s))", [question])
        words: list[str] = cursor.fetchone()[0]
    # Only letters and digits, because these become part of a query.
    return [word for word in words if word.isalnum()][:MOST_WORDS]


def query_for(word: str) -> SearchQuery:
    return SearchQuery(f"'{word}'", config="simple", search_type="raw")


def has(word: str) -> Q:
    """ "How long can it fly?" is in the manual of the drone, which may not say "drone" there."""
    return Q(words=query_for(word)) | Q(document__title_words=query_for(word))


def share_of(words: list[str]) -> Any:
    """Which part of these words a passage has."""
    if not words:
        return Value(0.0)
    return sum(Case(When(has(word), then=1.0), default=0.0) for word in words) / len(words)


def by_meaning(passages: QuerySet[Passage], numbers: list[float]) -> list[Passage]:
    near = passages.filter(read_by=settings.EMBEDDINGS_MODEL)
    return list(near.order_by(CosineDistance("meaning", numbers))[:FROM_EACH])
