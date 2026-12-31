from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd
from django.core.management.base import BaseCommand

from predictions.clues import outcomes_of
from predictions.learning import TEST_SHARE, learn, marks_for
from predictions.pretend import pretend

SIZES = [(500, 8), (2_000, 30), (10_000, 100), (100_000, 800)]


class Command(BaseCommand):
    help = "Learns from made-up check-outs, and compares it with the best that anyone could do."

    def handle(self, *args: Any, **options: Any) -> None:
        now = datetime(2026, 12, 31, tzinfo=UTC)
        self.stdout.write("| Check-outs | People | Rule | Model | Trees | Best possible |")
        self.stdout.write("|---:|---:|---:|---:|---:|---:|")
        for count, people in SIZES:
            table = pretend(count, people=people, now=now)
            started = datetime.now(UTC)
            lesson = learn(table.drop(columns="chance"), now, "UTC")
            took = (datetime.now(UTC) - started) / timedelta(seconds=1)
            if lesson is None:
                continue
            over = outcomes_of(table, now)
            over = over[over["due_at"] <= pd.Timestamp(now)]
            unseen = over.iloc[int(len(over) * (1 - TEST_SHARE)) :]
            best = marks_for(unseen["chance"], unseen["is_late"])
            marks = [lesson.report[name] for name in ("rule", "model", "trees")] + [best]
            cells = " | ".join(f"{mark['auc']:.3f} / {mark['log_loss']:.3f}" for mark in marks)
            self.stdout.write(f"| {count:,} | {people} | {cells} |")
            self.stderr.write(f"{took:.1f} s, uses the {lesson.report['uses']}")
