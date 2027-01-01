"""Measures how often the assistant does the right thing, with the model from the settings.

    LLM_URL=http://localhost:11434/v1 LLM_MODEL=qwen3.5:4b python manage.py evaluate_assistant

It builds a small company with known facts, asks 41 questions, and looks at the tools, the answers
and the changes that were prepared. Nothing of it stays in the database.
"""

import time
from argparse import ArgumentParser
from collections import defaultdict
from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction

from assistant import answering
from assistant.evaluation import CASES, Case, Scene, problems_with, set_the_scene
from assistant.models import Conversation, Turn
from assistant.providers import configured
from companies.tenancy import for_all_companies


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--only", help="One group, or a part of a question.")
        parser.add_argument("--needs", type=float, default=0, help="Fail below this share.")

    def handle(self, *args: Any, only: str | None, needs: float, **options: Any) -> None:
        cases = [case for case in CASES if not only or only == case.group or only in case.says[-1]]
        self.stdout.write(f"{configured()[0].model}, {len(cases)} questions")
        passed: defaultdict[str, list[bool]] = defaultdict(list)
        seconds, tokens = [], 0
        with for_all_companies(), transaction.atomic():
            scene = set_the_scene()
            for case in cases:
                start = time.perf_counter()
                # What one question has prepared or asked must not help the next one.
                with transaction.atomic():
                    turn = self.ask(scene, case)
                    problems = problems_with(case, scene, turn)
                    transaction.set_rollback(True)
                seconds.append((time.perf_counter() - start) / len(case.says))
                tokens += turn.tokens_in + turn.tokens_out
                passed[case.group].append(not problems)
                self.tell(case, turn, problems, seconds[-1])
            transaction.set_rollback(True)
        self.sum_up(passed, seconds, tokens)
        share = share_of([result for group in passed.values() for result in group])
        if share < needs:
            raise SystemExit(f"Only {share:.0%} are right, and {needs:.0%} have to be.")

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

    def tell(self, case: Case, turn: Turn, problems: list[str], seconds: float) -> None:
        mark = "ok   " if not problems else "WRONG"
        self.stdout.write(f"{mark} {seconds:5.1f} s  {' / '.join(case.says)}")
        if problems:
            self.stdout.write(f"        {'; '.join(problems)}")
            self.stdout.write(f"        used: {', '.join(s['says'] for s in turn.steps) or '-'}")
            self.stdout.write(f"        said: {' '.join(turn.answer.split())[:300]}")
        self.stdout.flush()

    def sum_up(self, passed: dict[str, list[bool]], seconds: list[float], tokens: int) -> None:
        self.stdout.write("")
        for group, results in passed.items():
            self.stdout.write(f"{group:12} {sum(results):2} of {len(results)}")
        everything = [result for group in passed.values() for result in group]
        half = sorted(seconds)[len(seconds) // 2]
        self.stdout.write(
            f"{'together':12} {sum(everything):2} of {len(everything)}"
            f" ({share_of(everything):.0%}), half within {half:.1f} s,"
            f" {tokens // max(1, len(seconds))} tokens for each"
        )


def share_of(results: list[bool]) -> float:
    return sum(results) / max(1, len(results))
