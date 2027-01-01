"""Finds the passages that answer a question.

Two searches run side by side, because each one misses what the other finds. Words are good at
names, such as "FX3" or "E-42". Meaning is good at questions that use other words than the manual.
A passage that's near the top in both is probably the right one.
"""

import re
from collections import defaultdict
from typing import NamedTuple

from django.conf import settings
from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db.models import F, Q, QuerySet
from pgvector.django import CosineDistance

from . import meaning
from .models import Document, Passage

FROM_EACH = 20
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
    """Any of the words, and the more of them the better. PostgreSQL leaves out "the" and "is"."""
    words = re.findall(r"\w+", question)[:40]
    if not words:
        return []
    query = SearchQuery(" | ".join(words), config="english", search_type="raw")
    # "How long can the drone fly?" is in the manual of the drone, which may not say "drone" at all.
    ranked = passages.filter(Q(words=query) | Q(document__title_words=query)).annotate(
        # Without F(), Django would turn the words back into text and take them apart again.
        rank=SearchRank(F("words"), query) + SearchRank(F("document__title_words"), query)
    )
    return list(ranked.order_by("-rank", "pk")[:FROM_EACH])


def by_meaning(passages: QuerySet[Passage], numbers: list[float]) -> list[Passage]:
    near = passages.filter(read_by=settings.EMBEDDINGS_MODEL).annotate(
        distance=CosineDistance("meaning", numbers)
    )
    return list(near.filter(distance__lt=TOO_FAR).order_by("distance")[:FROM_EACH])
