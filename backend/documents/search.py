"""Finds the passages that answer a question.

Two searches run side by side, because each one misses what the other finds. Words are good at
names, such as "FX3" or "E-42". Meaning is good at questions that use other words than the manual.
A passage that's near the top in both is probably the right one.
"""

from collections import defaultdict
from functools import reduce
from operator import or_
from typing import Any, NamedTuple

from django.conf import settings
from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db import connection
from django.db.models import Case, F, Q, QuerySet, When
from pgvector.django import CosineDistance

from . import meaning
from .models import Document, Passage

FROM_EACH = 20
MOST_WORDS = 20
# From 0 (the same) to 2 (the opposite). Above this, it's about something else.
TOO_FAR = 0.75
# How much the first place counts more than the second. 60 is what most people use, since the
# paper that came up with this: "Reciprocal Rank Fusion", Cormack and others, 2009.
EVENNESS = 60


class Found(NamedTuple):
    passages: list[Passage]
    # Whether meaning counted too, or only words.
    by_meaning: bool


def find_passages(company_id: int, question: str, most: int = 5) -> Found:
    passages = Passage.objects.filter(
        company_id=company_id, document__status=Document.Status.READY
    ).select_related("document")
    lists = [by_words(passages, question)]
    numbers = meaning.of_question(question)
    if numbers:
        lists.append(by_meaning(passages, numbers))
    points: defaultdict[int, float] = defaultdict(float)
    found: dict[int, Passage] = {}
    for ranked in lists:
        for place, passage in enumerate(ranked, start=1):
            points[passage.pk] += 1 / (EVENNESS + place)
            found[passage.pk] = passage
    best = sorted(points, key=lambda number: (-points[number], number))[:most]
    return Found([found[number] for number in best], by_meaning=bool(numbers))


def by_words(passages: QuerySet[Passage], question: str) -> list[Passage]:
    """Any of the words, and the more different ones the better.

    PostgreSQL's own ranking only adds up. So a passage that says "battery" four times came before
    one with a battery and a drone. Now, it also counts how many of the words a passage has. That
    helped the most of everything we tried, see docs/assistant.md.
    """
    queries = [
        SearchQuery(f"'{word}'", config="simple", search_type="raw") for word in words_of(question)
    ]
    if not queries:
        return []
    # "How long can it fly?" is in the manual of the drone, which may not say "drone" there.
    has_it = [Q(words=query) | Q(document__title_words=query) for query in queries]
    share: Any = sum(Case(When(has, then=1.0), default=0.0) for has in has_it) / len(queries)
    anything = reduce(or_, queries)
    ranked = passages.filter(reduce(or_, has_it)).annotate(
        # Without F(), Django would turn the words back into text and take them apart again.
        rank=share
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


def by_meaning(passages: QuerySet[Passage], numbers: list[float]) -> list[Passage]:
    near = passages.filter(read_by=settings.EMBEDDINGS_MODEL).annotate(
        distance=CosineDistance("meaning", numbers)
    )
    return list(near.filter(distance__lt=TOO_FAR).order_by("distance")[:FROM_EACH])
