"""Finds things for people, whatever is running.

The search engine only gives IDs and their order. What people see always comes from PostgreSQL,
which hides other companies' rows. So a mistake here can put things in a wrong order, but it can't
show someone else's data, or something that was deleted a second ago.
"""

import logging
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings
from django.db.models import QuerySet

from . import documents, engine
from .metrics import SEARCHES
from .models import Change, Kind

logger = logging.getLogger(__name__)

# Normally there are a few at most. But a new name for a category changes all items in it.
MOST_TOO_NEW = 1000


@dataclass(frozen=True)
class Found:
    """What matches, best first."""

    hits: list[tuple[Kind, int]] = field(default_factory=list)
    # Nothing matched, so these are only similar.
    is_guess: bool = False
    # Changed a moment ago. The engine will know in a few seconds whether these match, and
    # PostgreSQL knows it now.
    too_new: list[tuple[Kind, int]] = field(default_factory=list)

    def of(self, kind: Kind) -> list[int]:
        return [object_id for this, object_id in self.hits if this == kind]

    def with_new_ones(self, kind: Kind, matching: QuerySet[Any]) -> list[int]:
        """The engine's own order, and then what it doesn't know yet. `matching` is what
        PostgreSQL would find."""
        ids = self.of(kind)
        too_new = [object_id for this, object_id in self.too_new if this == kind]
        if too_new:
            found = matching.filter(pk__in=too_new).values_list("pk", flat=True)
            ids += [object_id for object_id in found if object_id not in ids]
        return ids


def find(
    company_id: int,
    words: str,
    kinds: Collection[Kind],
    *,
    only_public: bool = False,
    limit: int = 20,
) -> Found | None:
    """None when the search engine can't be asked. Then the caller asks PostgreSQL."""
    if not any(letter.isalnum() for letter in words):
        return Found()
    found = None
    if engine.is_configured() and not engine.breaker.is_paused:
        try:
            found = _ask_engine(company_id, words, kinds, only_public=only_public, limit=limit)
        except engine.EngineError as error:
            if error.is_down:
                engine.breaker.failed()
            logger.warning("the search engine doesn't answer", extra={"error": str(error)})
    SEARCHES.labels("postgresql" if found is None else "engine").inc()
    return found


def _ask_engine(
    company_id: int, words: str, kinds: Collection[Kind], *, only_public: bool, limit: int
) -> Found | None:
    def ask(*, is_guess: bool) -> list[tuple[Kind, int]]:
        query = documents.query_for(
            company_id, words, kinds, only_public=only_public, is_guess=is_guess, limit=limit
        )
        keys = engine.search(settings.SEARCH_INDEX, str(company_id), query)
        parts = [key.split(":") for key in keys]
        return [(Kind(kind), int(object_id)) for _, kind, object_id in parts]

    # First this, and then the engine: a change that's done in between is in the answer.
    changes = Change.objects.filter(company_id=company_id, kind__in=kinds).order_by("-pk")
    too_new = [
        (Kind(kind), object_id)
        for kind, object_id in changes.values_list("kind", "object_id")[:MOST_TOO_NEW]
    ]
    if hits := ask(is_guess=False):
        return Found(hits, too_new=too_new)
    if too_new:
        return None
    guesses = ask(is_guess=True)
    return Found(guesses, is_guess=bool(guesses))
