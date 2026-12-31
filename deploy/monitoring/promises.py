"""Writes prometheus/rules/promises.yml. What the promises mean is in docs/operations/promises.md.

    python deploy/monitoring/promises.py

Every promise is a share of things that have to go well over thirty days. What may go wrong is
its budget. The alerts look at how quickly that budget is being used up, over a long time and
over a short one. So a bad minute wakes nobody, an outage does within minutes, and the alert ends
half an hour after the trouble at the latest. This is the method from Google's "The Site Reliability
Workbook", chapter 5.
"""

from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).parent
RULES = HERE / "prometheus" / "rules" / "promises.yml"
WINDOWS = ["5m", "30m", "1h", "2h", "6h", "1d", "3d"]
INTERVAL = 30  # Seconds between two looks
A_MONTH = 30 * 24 * 3600 // INTERVAL


class Promise(NamedTuple):
    name: str
    text: str
    kept: float  # Percent
    # How often something happened, and how often it went wrong. {window} is one of the above.
    all: str
    bad: str


def per_second(metric: str) -> str:
    return f"sum(rate({metric}[{{window}}]))"


# Health checks, and Prometheus itself, ask every few seconds. They aren't visitors.
VISITORS = 'job="api",route!~"health-.*|metrics"'
# Reading or writing a spreadsheet with thousands of rows takes as long as it takes.
QUICK = 'job="api",route!~"health-.*|metrics|asset-(import|export)|demo"'
PROMISES = [
    Promise(
        "api-answers",
        "The API answers without an error",
        99.9,
        all=per_second(f"http_request_duration_seconds_count{{{VISITORS}}}"),
        bad=per_second(f'http_request_duration_seconds_count{{{VISITORS},status=~"5.."}}'),
    ),
    Promise(
        "api-is-quick",
        "The API answers within half a second",
        99,
        all=per_second(f"http_request_duration_seconds_count{{{QUICK}}}"),
        bad=per_second(f"http_request_duration_seconds_count{{{QUICK}}}")
        + " - "
        + per_second(f'http_request_duration_seconds_bucket{{{QUICK},le="0.5"}}'),
    ),
    Promise(
        "positions-are-accepted",
        "The gateway takes every position that a known tracker sends",
        99.9,
        all=per_second("gateway_request_seconds_count"),
        bad=per_second('gateway_request_seconds_count{status=~"5.."}'),
    ),
    Promise(
        "map-is-live",
        "A position is on the map within five seconds",
        99,
        all=per_second('tracking_delay_seconds_count{reader="map"}'),
        bad=per_second('tracking_delay_seconds_count{reader="map"}')
        + " - "
        + per_second('tracking_delay_seconds_bucket{reader="map",le="5.0"}'),
    ),
    # This one counts time and not webhooks. If a minute has a webhook that waits too long, the
    # whole minute is bad.
    Promise(
        "webhooks-leave",
        "No webhook waits for longer than a minute to be sent",
        99.5,
        all="vector(1 / 60)",
        bad='avg_over_time((max(webhooks_lag_seconds{job="api"}) > bool 60)[{window}:1m]) / 60',
    ),
]

# How many times too fast the budget disappears. At 14.4, an hour costs two percent of a month.
URGENT = [("1h", "5m", 14.4), ("6h", "30m", 6)]
NOT_URGENT = [("1d", "2h", 3), ("3d", "6h", 1)]
# One mistake never wakes anyone, however quiet the night is.
FEWEST = 5
SECONDS = {"1h": 3600, "6h": 6 * 3600, "1d": 24 * 3600, "3d": 3 * 24 * 3600}


def too_fast(pairs: list[tuple[str, str, float]]) -> str:
    return "\n          or\n".join(
        f"          (promise:errors:ratio_rate{long} > on (promise) ({factor} * promise:allowed)\n"
        f"           and on (promise)\n"
        f"           promise:errors:ratio_rate{short} > on (promise) ({factor} * promise:allowed)\n"
        f"           and on (promise)\n"
        f"           promise:errors:rate{long} * {SECONDS[long]} >= {FEWEST})"
        for long, short, factor in pairs
    )


def recording(record: str, promise: str, expression: str) -> list[str]:
    return [
        f"      - record: promise:{record}",
        f"        labels: {{promise: {promise}}}",
        f"        expr: {expression}",
    ]


def rules() -> str:
    lines = ["# Written by deploy/monitoring/promises.py. Change it there.", "groups:"]
    for promise in PROMISES:
        name = promise.name
        lines += [f"  # {promise.text}, {promise.kept} percent of the time.", f"  - name: {name}"]
        lines += [f"    interval: {INTERVAL}s", "    rules:"]
        lines += recording("allowed", name, f"vector({(100 - promise.kept) / 100:.4g})")
        for window in WINDOWS:
            everything = promise.all.replace("{window}", window)
            bad = promise.bad.replace("{window}", window)
            # Without any traffic nothing went wrong, and 0 / 0 is not a number.
            lines += recording(f"errors:rate{window}", name, f"({bad}) or vector(0)")
            lines += recording(
                f"errors:ratio_rate{window}",
                name,
                f'promise:errors:rate{window}{{promise="{name}"}} / on () ({everything} > 0)'
                " or vector(0)",
            )
        # Reading every number of thirty days again and again would be too much work, so this only
        # adds up the numbers from above. It divides by a whole month, also in the first days.
        # Otherwise one mistake in the first minute would use up everything.
        everything = promise.all.replace("{window}", "5m")
        lines += recording("all:rate5m", name, f"({everything}) or vector(0)")
        lines += recording(
            "errors:ratio_rate30d",
            name,
            f'sum(sum_over_time(promise:errors:rate5m{{promise="{name}"}}[30d])) / {A_MONTH}'
            f' / (sum(avg_over_time(promise:all:rate5m{{promise="{name}"}}[30d])) > 0)'
            " or vector(0)",
        )
        lines += recording(
            "budget_left",
            name,
            f'1 - promise:errors:ratio_rate30d{{promise="{name}"}}'
            f' / promise:allowed{{promise="{name}"}}',
        )
    lines += ["  - name: promises", "    rules:"]
    for alert, severity, pairs, advice in [
        ("PromiseIsBreaking", "page", URGENT, "Look at it now"),
        ("PromiseIsSlipping", "ticket", NOT_URGENT, "Look at it this week"),
    ]:
        lines += [
            f"      - alert: {alert}",
            "        expr: |",
            too_fast(pairs),
            f"        labels: {{severity: {severity}}}",
            "        annotations:",
            f'          summary: "{{{{ $labels.promise }}}}: {{{{ $value | humanizePercentage }}}}'
            f' goes wrong. {advice}."',
            '          runbook: "docs/operations/runbooks.md#{{ $labels.promise }}"',
        ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    RULES.write_text(rules())
    print(f"wrote {RULES.relative_to(HERE)}")
