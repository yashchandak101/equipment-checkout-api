"""Measures how often the assistant does the right thing, with the model from the settings.

    LLM_URL=http://localhost:11434/v1 LLM_MODEL=qwen3.5:4b python manage.py evaluate_assistant

It builds a small company with known facts, asks 100 questions, and looks at the tools, the answers
and the changes that were prepared. Nothing of it stays in the database.
"""

import logging
import time
from argparse import ArgumentParser
from typing import Any, NamedTuple

from django.core.management.base import BaseCommand
from django.db import transaction

from assistant import answering
from assistant.evaluation.cases import Case, problems_with, read_cases
from assistant.evaluation.scene import Scene, set_the_scene
from assistant.models import Conversation, Turn
from assistant.providers import configured
from companies.tenancy import for_all_companies


class Calls(logging.Handler):
    """Hears what the model asked the tools, and what they said."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.heard: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.heard.append(record.getMessage())


class Result(NamedTuple):
    case: Case
    is_right: bool
    seconds: float
    tokens: int


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--only", help="One group, or a part of a question.")
        parser.add_argument("--needs", type=float, default=0, help="Fail below this share.")

    def handle(self, *args: Any, only: str | None, needs: float, **options: Any) -> None:
        cases = [
            case for case in read_cases() if not only or only == case.group or only in case.says[-1]
        ]
        self.stdout.write(f"{configured()[0].model}, {len(cases)} questions")
        results = []
        with for_all_companies(), transaction.atomic():
            scene = set_the_scene()
            for case in cases:
                # What one question has prepared or asked must not help the next one.
                with transaction.atomic():
                    results.append(self.measure(scene, case))
                    transaction.set_rollback(True)
            transaction.set_rollback(True)
        self.sum_up(results)
        share = share_of(results)
        if share < needs:
            raise SystemExit(f"Only {share:.0%} are right, and {needs:.0%} have to be.")

    def measure(self, scene: Scene, case: Case) -> Result:
        calls, logger = Calls(), logging.getLogger(answering.__name__)
        logger.addHandler(calls)
        logger.setLevel(logging.DEBUG)
        logger.propagate = False
        start = time.perf_counter()
        try:
            turn = self.ask(scene, case)
        finally:
            logger.removeHandler(calls)
            logger.propagate = True
        seconds = (time.perf_counter() - start) / len(case.says)
        problems = problems_with(case, scene, turn)
        mark = "ok   " if not problems else "WRONG"
        self.stdout.write(f"{mark} {seconds:5.1f} s  {' / '.join(case.says)}")
        if problems:
            self.stdout.write(f"        {'; '.join(problems)}")
            for call in calls.heard:
                self.stdout.write(f"        used: {' '.join(call.split())[:300]}")
            self.stdout.write(f"        said: {' '.join(turn.answer.split())[:300]}")
        self.stdout.flush()
        return Result(case, not problems, seconds, turn.tokens_in + turn.tokens_out)

    def ask(self, scene: Scene, case: Case) -> Turn:
        conversation = Conversation.objects.create(
            company=scene.company, person=scene.people[case.who], title=case.says[0]
        )
        for question in case.says:
            turn = Turn.objects.create(
                company=scene.company, conversation=conversation, question=question
            )
            claimed = answering.claim(str(turn.pk))
            assert claimed  # noqa: S101
            answering.answer(claimed)
        turn.refresh_from_db()
        return turn

    def sum_up(self, results: list[Result]) -> None:
        """New questions apart, because the instructions were written with the others in mind."""
        self.stdout.write(f"\n{'':12} {'known':>10} {'new':>10}")
        for group in dict.fromkeys(result.case.group for result in results):
            self.row(group, [result for result in results if result.case.group == group])
        self.row("together", results)
        seconds = sorted(result.seconds for result in results)
        tokens = sum(result.tokens for result in results) // max(1, len(results))
        self.stdout.write(
            f"{share_of(results):.0%} are right. Half of the answers took less than"
            f" {seconds[len(seconds) // 2]:.1f} s, and nine of ten less than"
            f" {seconds[len(seconds) * 9 // 10]:.1f} s. {tokens} tokens for each."
        )

    def row(self, name: str, results: list[Result]) -> None:
        cells = []
        for is_new in (False, True):
            mine = [result.is_right for result in results if result.case.is_new is is_new]
            cells.append(f"{sum(mine)} of {len(mine)}" if mine else "-")
        self.stdout.write(f"{name:12} {cells[0]:>10} {cells[1]:>10}")


def share_of(results: list[Result]) -> float:
    return sum(result.is_right for result in results) / max(1, len(results))
