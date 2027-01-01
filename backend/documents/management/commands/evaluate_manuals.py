"""Measures how well the search finds the right part of a manual.

    python manage.py evaluate_manuals
    python manage.py evaluate_manuals --misses

There are 13 short manuals that are easy to mix up, and 83 questions. For each one, someone has
written down which part answers it, and 12 have no answer at all. Most of them use other words than
the manual. With an embedding model, it also shows what other settings of the search would do.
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
from documents.search import Candidate

HERE = Path(__file__).parents[2]
KINDS = ["same", "other", "name"]
OTHER_WEIGHTS = [0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.5, 1]
OTHER_LIMITS = [0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75]


class Expected(NamedTuple):
    kind: str
    question: str
    manual: str
    heading: str

    def is_it(self, passage: Passage) -> bool:
        return (passage.document.title, passage.heading) == (self.manual, self.heading)


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--misses", action="store_true", help="Also list what went wrong.")

    def handle(self, *args: Any, misses: bool, **options: Any) -> None:
        rows = json.loads((HERE / "evaluation" / "questions.json").read_text())["questions"]
        everything = [Expected(*row) for row in rows]
        questions = [expected for expected in everything if expected.kind in KINDS]
        without = [expected.question for expected in everything if expected.kind not in KINDS]
        # Nothing of this stays.
        with transaction.atomic():
            company = Company.objects.create(name="Evaluation", slug="evaluation")
            with for_company(company.pk):
                passages = self.add_manuals(company)
                self.measure("words", lambda q: search.by_words(passages, q), questions, misses)
                if meaning.is_configured():
                    self.measure_meaning(passages, questions, without, misses)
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

    def measure_meaning(
        self,
        passages: QuerySet[Passage],
        questions: list[Expected],
        without: list[str],
        misses: bool,
    ) -> None:
        # The model answers once for each question. All the settings work with the same numbers.
        found = {
            question: search.candidates(passages, question, meaning.of_question(question) or [])
            for question in [*(expected.question for expected in questions), *without]
        }

        def best(question: str, words_count: float) -> list[Passage]:
            ranked = search.nearest_first(found[question], words_count)
            return [candidate.passage for candidate in ranked]

        def as_used(question: str) -> list[Passage]:
            ranked = search.nearest_first(found[question], search.WORDS_COUNT)
            return [candidate.passage for candidate in ranked if search.is_close(candidate)]

        self.measure("meaning", lambda q: best(q, 0), questions, misses)
        self.measure("both", as_used, questions, misses)
        quiet = sum(not as_used(question) for question in without)
        self.stdout.write(f"           none   {quiet} of {len(without)} find nothing")
        self.stdout.write("\nhow much the words count")
        for weight in OTHER_WEIGHTS:
            places = [place_of(e, best(e.question, weight)) for e in questions]
            self.stdout.write(f"  {weight:4}  {sum_up(places)}")
        self.compare_limits(questions, [found[q] for q in without], found)
        self.stdout.write("\nright one: distance and share, then the three nearest others")
        for expected in questions:
            self.stdout.write(f"  {details(found[expected.question], expected)}")
        for question in without:
            nobody = Expected("none", question, "", "")
            self.stdout.write(f"  {details(found[question], nobody)}")

    def compare_limits(
        self,
        questions: list[Expected],
        without: list[list[Candidate]],
        found: dict[str, list[Candidate]],
    ) -> None:
        self.stdout.write("\nhow far is too far: right ones that stay, questions without an answer")
        for limit in OTHER_LIMITS:

            def stays(candidate: Candidate, limit: float = limit) -> bool:
                return candidate.distance < limit or candidate.share == 1

            stay = sum(
                any(stays(c) and e.is_it(c.passage) for c in found[e.question]) for e in questions
            )
            quiet = sum(not any(stays(c) for c in rows) for rows in without)
            self.stdout.write(
                f"  {limit:4}  {stay} of {len(questions)}, {quiet} of {len(without)} find nothing"
            )

    def measure(
        self,
        name: str,
        find: Callable[[str], list[Passage]],
        questions: list[Expected],
        misses: bool,
    ) -> None:
        places = [place_of(expected, find(expected.question)) for expected in questions]
        self.stdout.write(f"{name:8} {sum_up(places)}")
        for kind in KINDS:
            mine = [p for p, q in zip(places, questions, strict=True) if q.kind == kind]
            first, good = (sum(1 for place in mine if place and place <= most) for most in (1, 3))
            self.stdout.write(
                f"           {kind:6} {first} first, {good} in the first three, of {len(mine)}"
            )
        if misses:
            for place, expected in zip(places, questions, strict=True):
                if place != 1:
                    self.stdout.write(f"  {place or '-':>2}  {expected.question}")


def place_of(expected: Expected, found: list[Passage]) -> int | None:
    for place, passage in enumerate(found, start=1):
        if expected.is_it(passage):
            return place
    return None


def sum_up(places: list[int | None]) -> str:
    first, in_three, in_five = (
        sum(1 for place in places if place and place <= most) / len(places) for most in (1, 3, 5)
    )
    points = sum(1 / place for place in places if place) / len(places)
    return (
        f"first: {first:4.0%}  in the first three: {in_three:4.0%}"
        f"  in the first five: {in_five:4.0%}  mean reciprocal rank: {points:.2f}"
    )


def details(found: list[Candidate], expected: Expected) -> str:
    near = sorted(found, key=lambda candidate: candidate.distance)
    right = [f"{c.distance:.2f} {c.share:.2f}" for c in near if expected.is_it(c.passage)]
    others = [f"{c.distance:.2f} {c.share:.2f}" for c in near if not expected.is_it(c.passage)]
    return f"{' '.join(right) or '-':9} | {' | '.join(others[:3]):35}  {expected.question}"
