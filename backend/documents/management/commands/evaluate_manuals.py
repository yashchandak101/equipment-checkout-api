"""Measures how well the search finds the right part of a manual.

    python manage.py evaluate_manuals
    python manage.py evaluate_manuals --misses

There are 13 short manuals that are easy to mix up, and 62 questions. For each one, someone has
written down which part answers it. Two thirds of them use other words than the manual.
"""

import json
from argparse import ArgumentParser
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import QuerySet

from companies.models import Company
from companies.tenancy import for_company
from documents import meaning, search, services
from documents.models import Document, Passage

HERE = Path(__file__).parents[2]


class Expected(NamedTuple):
    kind: str
    question: str
    manual: str
    heading: str


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--misses", action="store_true", help="Also list what went wrong.")

    def handle(self, *args: Any, misses: bool, **options: Any) -> None:
        rows = json.loads((HERE / "evaluation" / "questions.json").read_text())["questions"]
        questions = [Expected(*row) for row in rows]
        # Nothing of this stays.
        with transaction.atomic():
            company = Company.objects.create(name="Evaluation", slug="evaluation")
            with for_company(company.pk):
                passages = self.add_manuals(company)
                for name, find in self.searches(company, passages).items():
                    self.measure(name, find, questions, misses=misses)
            transaction.set_rollback(True)

    def add_manuals(self, company: Company) -> QuerySet[Passage]:
        for file in sorted([*HERE.glob("examples/*.md"), *HERE.glob("evaluation/manuals/*.md")]):
            content = file.read_bytes()
            title = content.decode().split("\n", 1)[0].removeprefix("# ")
            document = Document.objects.create(
                company=company, title=title, kind=Document.Kind.TEXT, size=len(content)
            )
            services.cut_up(document, content)
        while meaning.is_configured() and services.find_meanings():
            pass
        passages = Passage.objects.filter(company=company).select_related("document")
        self.stdout.write(f"{Document.objects.count()} manuals, {passages.count()} passages")
        return passages

    def searches(
        self, company: Company, passages: QuerySet[Passage]
    ) -> dict[str, Callable[[str], list[Passage]]]:
        found = {"words": lambda question: search.by_words(passages, question)}
        if meaning.is_configured():
            found["meaning"] = lambda question: search.by_meaning(
                passages, meaning.of_question(question) or []
            )
            found["both"] = lambda question: (
                search.find_passages(company.pk, question, most=10).passages
            )
        return found

    def measure(
        self,
        name: str,
        find: Callable[[str], list[Passage]],
        questions: list[Expected],
        *,
        misses: bool,
    ) -> None:
        places = [place_of(expected, find(expected.question)) for expected in questions]
        first, in_three, in_five = (
            sum(1 for place in places if place and place <= most) / len(places)
            for most in (1, 3, 5)
        )
        points = sum(1 / place for place in places if place) / len(places)
        self.stdout.write(
            f"{name:8} first: {first:4.0%}  in the first three: {in_three:4.0%}"
            f"  in the first five: {in_five:4.0%}  mean reciprocal rank: {points:.2f}"
        )
        for kind in ("same", "other", "name"):
            mine = [p for p, q in zip(places, questions, strict=True) if q.kind == kind]
            good = sum(1 for place in mine if place and place <= 3)
            self.stdout.write(f"           {kind:6} {good} of {len(mine)} in the first three")
        if misses:
            for place, expected in zip(places, questions, strict=True):
                if place != 1:
                    self.stdout.write(f"  {place or '-':>2}  {expected.question}")


def place_of(expected: Expected, found: list[Passage]) -> int | None:
    for place, passage in enumerate(found, start=1):
        if (passage.document.title, passage.heading) == (expected.manual, expected.heading):
            return place
    return None
