"""Writes grafana/dashboards/*.json. Five pages, from "is everything fine?" to "what exactly?"

    python deploy/monitoring/dashboards.py

Every line has the same color wherever it appears, more is darker, and red only ever means that
something is wrong. No chart has two scales.
"""

import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
FOLDER = HERE / "grafana" / "dashboards"

BLUE, ORANGE, AQUA, YELLOW, PINK = "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"
QUIET, GOOD, WARNING, WRONG = "#a9b4b0", "#0aac23", "#fbb315", "#dc3c3d"
# Half of all requests, almost all, and nearly every single one.
PERCENTILES = {"half": "#84b9f3", "95 of 100": BLUE, "99 of 100": "#0f4a96"}
PROMETHEUS = {"type": "prometheus", "uid": "prometheus"}
LOKI = {"type": "loki", "uid": "loki"}

Json = dict[str, Any]
Line = tuple[str, str, str]  # Its name, its color, and what to ask Prometheus.


def query(expression: str, name: str = "", number: int = 0, *, instant: bool = False) -> Json:
    return {
        "refId": chr(ord("A") + number),
        "expr": expression,
        "legendFormat": name or "__auto",
        "instant": instant,
        "range": not instant,
        "datasource": PROMETHEUS,
    }


def color_of(name: str, color: str) -> Json:
    value = {"mode": "fixed", "fixedColor": color}
    return {
        "matcher": {"id": "byName", "options": name},
        "properties": [{"id": "color", "value": value}],
    }


def levels(*steps: tuple[float | None, str]) -> Json:
    return {
        "mode": "absolute",
        "steps": [{"value": value, "color": color} for value, color in steps],
    }


def lines(
    title: str,
    series: list[Line],
    *,
    unit: str,
    about: str = "",
    limit: float | None = None,
    width: int = 12,
) -> Json:
    custom: Json = {
        "lineWidth": 2,
        "fillOpacity": 0,
        "showPoints": "never",
        "spanNulls": 60_000,
        "gradientMode": "none",
        "axisSoftMin": 0,
        "thresholdsStyle": {"mode": "off" if limit is None else "dashed"},
    }
    return {
        "type": "timeseries",
        "title": title,
        "description": about,
        # Grafana gives a third of the space to the table below, and cuts off what doesn't fit.
        "size": (width, max(8, 2 * len(series) + 1)),
        "datasource": PROMETHEUS,
        "targets": [query(ask, name, n) for n, (name, _, ask) in enumerate(series)],
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "min": 0,
                "custom": custom,
                "color": {"mode": "palette-classic"},
                "thresholds": levels((None, "transparent"), (limit or 0, WRONG)),
            },
            "overrides": [color_of(name, color) for name, color, _ in series if color],
        },
        "options": {
            "tooltip": {"mode": "multi", "sort": "desc"},
            # The numbers are also there as text, for whoever can't tell the lines apart.
            "legend": {
                "showLegend": True,
                "displayMode": "table",
                "placement": "bottom",
                "calcs": ["lastNotNull", "max"],
            },
        },
    }


def number(
    title: str,
    ask: str,
    *,
    unit: str = "short",
    about: str = "",
    steps: list[tuple[float | None, str]] | None = None,
    width: int = 6,
) -> Json:
    return {
        "type": "stat",
        "title": title,
        "description": about,
        "size": (width, 4),
        "datasource": PROMETHEUS,
        "targets": [query(ask)],
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "decimals": None if unit in ("short", "none") else 1,
                "color": {"mode": "thresholds"},
                "thresholds": levels(*(steps or [(None, "text")])),
                "noValue": "0",
            },
            "overrides": [],
        },
        "options": {
            "colorMode": "value" if steps else "none",
            "graphMode": "area" if not steps else "none",
            "textMode": "value",
            "reduceOptions": {"calcs": ["lastNotNull"]},
        },
    }


def ranking(title: str, ask: str, by: str, *, unit: str, about: str = "", width: int = 12) -> Json:
    """Bars next to each other, the longest one first. `by` is the label that they're named by."""
    is_count = unit == "none"
    return {
        "type": "bargauge",
        "title": title,
        "description": about,
        "size": (width, 9),
        "datasource": PROMETHEUS,
        "targets": [query(f"sort_desc(topk(10, {ask} > 0))", f"{{{{{by}}}}}", instant=True)],
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "min": 0,
                "decimals": 0 if is_count else None,
                # Otherwise a single bar has no name.
                "displayName": f"${{__field.labels.{by}}}",
                "color": {"mode": "fixed", "fixedColor": BLUE},
                "noValue": "Nothing",
            },
            "overrides": [],
        },
        "options": {
            "orientation": "horizontal",
            "displayMode": "basic",
            "valueMode": "text",
            "showUnfilled": False,
            "namePlacement": "left",
            "sizing": "manual",
            "minVizHeight": 12,
            "maxVizHeight": 26,
            "reduceOptions": {"calcs": ["lastNotNull"]},
        },
    }


def percentiles(title: str, buckets: str, **more: Any) -> Json:
    shares = zip(PERCENTILES.items(), [0.5, 0.95, 0.99], strict=True)
    series = [
        (name, color, f"histogram_quantile({share}, sum by (le) (rate({buckets}[2m])))")
        for (name, color), share in shares
    ]
    return lines(title, series, unit="s", **more)


def logs(title: str, ask: str, about: str = "") -> Json:
    return {
        "type": "logs",
        "title": title,
        "description": about,
        "size": (24, 9),
        "datasource": LOKI,
        "targets": [{"refId": "A", "expr": ask, "datasource": LOKI}],
        "options": {
            "showTime": True,
            "wrapLogMessage": True,
            "enableLogDetails": True,
            "sortOrder": "Descending",
        },
    }


PROMISES = {
    "api-answers": ("The API answers", BLUE),
    "api-is-quick": ("The API is quick", ORANGE),
    "positions-are-accepted": ("Positions are accepted", AQUA),
    "map-is-live": ("The map is live", YELLOW),
    "webhooks-leave": ("Webhooks leave", PINK),
}


def promises() -> list[Json]:
    budget = {
        "type": "bargauge",
        "title": "What's left of this month's budget",
        "description": (
            "Every promise allows a few mistakes. At 100% there were none in the last thirty days,"
            " and below 0% the promise is broken. See docs/operations/promises.md."
        ),
        "size": (12, 10),
        "datasource": PROMETHEUS,
        "targets": [
            query(f'promise:budget_left{{promise="{name}"}}', text, n)
            for n, (name, (text, _)) in enumerate(PROMISES.items())
        ],
        "fieldConfig": {
            "defaults": {
                "unit": "percentunit",
                "min": 0,
                "max": 1,
                "decimals": 1,
                "color": {"mode": "thresholds"},
                "thresholds": levels((None, WRONG), (0.0001, WARNING), (0.25, GOOD)),
            },
            "overrides": [],
        },
        "options": {
            "orientation": "horizontal",
            "displayMode": "basic",
            "valueMode": "text",
            "showUnfilled": True,
            "namePlacement": "left",
            "reduceOptions": {"calcs": ["lastNotNull"]},
        },
    }
    alerts = {
        "type": "alertlist",
        "title": "What needs someone",
        "size": (12, 10),
        "options": {
            "viewMode": "list",
            "groupMode": "default",
            "groupBy": [],
            "maxItems": 20,
            "sortOrder": 1,
            "dashboardAlerts": False,
            "alertName": "",
            "alertInstanceLabelFilter": '{severity!="heartbeat"}',
            "datasource": "Prometheus",
            "stateFilter": {
                "firing": True,
                "pending": True,
                "noData": False,
                "normal": False,
                "error": True,
            },
        },
    }
    speed = lines(
        "How quickly the budgets are used up",
        [
            (
                text,
                color,
                f'promise:errors:ratio_rate1h{{promise="{name}"}}'
                f' / promise:allowed{{promise="{name}"}}',
            )
            for name, (text, color) in PROMISES.items()
        ],
        unit="short",
        limit=14.4,
        width=24,
        about=(
            "At 1, the budget lasts exactly a month. At 14.4, the dashed line, two percent of it"
            " are gone within an hour, and someone gets a call."
        ),
    )
    return [budget, alerts, speed]


# Without health checks, as in promises.py.
VISITORS = 'job="api",route!~"health-.*|metrics"'
ANSWERS = "http_request_duration_seconds_count{" + VISITORS
OF_THE_API = "http_request_duration_seconds_bucket{" + VISITORS + "}"


def the_api() -> list[Json]:
    return [
        number("Requests a second", f"sum(rate({ANSWERS}}}[2m]))", unit="reqps"),
        number(
            "Errors",
            f'sum(rate({ANSWERS},status=~"5.."}}[5m])) / sum(rate({ANSWERS}}}[5m])) or vector(0)',
            unit="percentunit",
            steps=[(None, "text"), (0.001, WRONG)],
            about="The share that ended with a 500. A refusal is not an error.",
        ),
        number(
            "PostgreSQL's connections",
            "max(postgresql_connections) / max(postgresql_connections_allowed)",
            unit="percentunit",
            steps=[(None, "text"), (0.8, WRONG)],
        ),
        number("Screens that listen", 'sum(live_screens{job="live"})'),
        lines(
            "Answers",
            [
                ("fine", QUIET, f'sum(rate({ANSWERS},status=~"[23].."}}[1m]))'),
                ("refused", BLUE, f'sum(rate({ANSWERS},status=~"4.."}}[1m])) or vector(0)'),
                ("failed", WRONG, f'sum(rate({ANSWERS},status=~"5.."}}[1m])) or vector(0)'),
            ],
            unit="reqps",
        ),
        percentiles(
            "How long an answer takes",
            OF_THE_API,
            limit=0.5,
            about="The dashed line is what we promise for 99 of 100.",
        ),
        ranking(
            "The slowest pages",
            f"histogram_quantile(0.95, sum by (le, route) (rate({OF_THE_API}[15m])))",
            "route",
            unit="s",
            about="95 of 100 requests are quicker than this. The last 15 minutes.",
        ),
        ranking(
            "Why requests were refused",
            "round(sum by (code) (increase(requests_refused_total[1h])))",
            "code",
            unit="none",
            about="In the last hour. Many of the same kind can mean that a button misleads people.",
        ),
        lines(
            "The oldest open transaction",
            [("seconds", BLUE, "max(postgresql_oldest_transaction_seconds)")],
            unit="s",
            about="While one is open, PostgreSQL can't clean up. It should never be minutes.",
        ),
        lines(
            "Times that something didn't answer",
            [
                (name, color, f'sum(increase(outages_total{{system="{name}"}}[1m])) or vector(0)')
                for name, color in [("redis", BLUE), ("queue", ORANGE), ("search", AQUA)]
            ],
            unit="none",
            about="The API goes on without these three. People may not even notice.",
        ),
        logs("Errors", '{service=~"api|live|worker|scheduler"} | json | level="ERROR"'),
    ]


def tracking() -> list[Json]:
    readers = [("map", BLUE), ("history", AQUA)]
    return [
        number("Trackers that may send", "max(gateway_trackers)"),
        number("Positions a second", 'sum(rate(gateway_positions_total{result="accepted"}[2m]))'),
        number(
            "Reports waiting for the map",
            'sum(tracking_lag{reader="map"})',
            steps=[(None, "text"), (5000, WRONG)],
        ),
        number(
            "Reports waiting for the history",
            'sum(tracking_lag{reader="history"})',
            steps=[(None, "text"), (5000, WRONG)],
            about="It can wait for a week without losing anything.",
        ),
        lines(
            "What the gateway answers",
            [
                ("accepted", QUIET, 'sum(rate(gateway_request_seconds_count{status="202"}[1m]))'),
                (
                    "refused",
                    BLUE,
                    'sum(rate(gateway_request_seconds_count{status=~"4.."}[1m])) or vector(0)',
                ),
                (
                    "try again later",
                    WRONG,
                    'sum(rate(gateway_request_seconds_count{status=~"5.."}[1m])) or vector(0)',
                ),
            ],
            unit="reqps",
        ),
        percentiles(
            "How long the gateway takes",
            "gateway_request_seconds_bucket",
            about="Five of these milliseconds are on purpose: it waits for more reports, and"
            " then sends them to Kafka together.",
        ),
        lines(
            "From the gateway until it's done, for 95 of 100",
            [
                (
                    name,
                    color,
                    "histogram_quantile(0.95, sum by (le)"
                    f' (rate(tracking_delay_seconds_bucket{{reader="{name}"}}[2m])))',
                )
                for name, color in readers
            ],
            unit="s",
            limit=5,
            about="The dashed line is what we promise for the map.",
        ),
        lines(
            "Reports waiting in Kafka",
            [
                (name, color, f'sum(tracking_lag{{reader="{name}"}}) or vector(0)')
                for name, color in readers
            ],
            unit="none",
            about="If only one of them grows, only that one is in trouble. That's why there are"
            " two.",
        ),
        ranking(
            "Positions that weren't taken",
            'round(sum by (result) (increase(gateway_positions_total{result!="accepted"}[1h])))',
            "result",
            unit="none",
            about="In the last hour, by reason.",
        ),
        lines(
            "Times that a job had to try again",
            [
                (
                    name,
                    color,
                    f'sum(increase(tracking_failures_total{{reader="{name}"}}[1m])) or vector(0)',
                )
                for name, color in readers
            ],
            unit="none",
        ),
    ]


def background() -> list[Json]:
    queues = [("quick", BLUE), ("slow", AQUA)]
    done = "task_duration_seconds_count"
    return [
        number("Jobs a second", f"sum(rate({done}[2m]))", unit="ops"),
        number(
            "Jobs that fail",
            f'sum(rate({done}{{state="FAILURE"}}[15m])) / sum(rate({done}[15m])) or vector(0)',
            unit="percentunit",
            steps=[(None, "text"), (0.01, WARNING), (0.2, WRONG)],
        ),
        number("Webhooks to send", "max(webhooks_pending)"),
        number(
            "Webhooks that nobody took",
            "max(webhooks_dead)",
            about="We tried for days. Someone can send them again in the settings.",
        ),
        lines(
            "Jobs that wait for a worker",
            [
                (
                    name,
                    color,
                    f'sum(rabbitmq_detailed_queue_messages_ready{{queue="{name}"}}) or vector(0)',
                )
                for name, color in queues
            ],
            unit="none",
            about="Photos and other long jobs wait in the slow queue, so nothing else has to.",
        ),
        lines(
            "How late the oldest webhook is",
            [("seconds", BLUE, "max(webhooks_lag_seconds)")],
            unit="s",
            limit=60,
            about="The dashed line is what we promise.",
        ),
        ranking(
            "The slowest jobs",
            "histogram_quantile(0.95, sum by (le, task) (rate(task_duration_seconds_bucket[15m])))",
            "task",
            unit="s",
            about="95 of 100 are quicker than this. The last 15 minutes.",
        ),
        ranking(
            "The most frequent jobs",
            f"round(sum by (task) (increase({done}[1h])))",
            "task",
            unit="none",
            about="In the last hour.",
        ),
        logs("What the worker says", '{service="worker"} | json | level=~"WARNING|ERROR"'),
    ]


def assistant() -> list[Json]:
    answers = "assistant_answers_total"
    finished = f'sum(increase({answers}{{status!="STOPPED"}}[1h]))'
    return [
        number("Questions in the last hour", f"round(sum(increase({answers}[1h])))"),
        number(
            "Without an answer",
            f'sum(increase({answers}{{status="FAILED"}}[1h])) / ({finished} > 0) or vector(0)',
            unit="percentunit",
            steps=[(None, "text"), (0.05, WARNING), (0.2, WRONG)],
        ),
        number(
            "Until the first word",
            "histogram_quantile(0.5, sum by (le) (rate(assistant_first_word_seconds_bucket[1h])))",
            unit="s",
            about="For half of the questions, in the last hour.",
        ),
        number(
            "Until the whole answer",
            "histogram_quantile(0.5, sum by (le) (rate(assistant_answer_seconds_bucket[1h])))",
            unit="s",
        ),
        lines(
            "What the models read and write",
            [
                (
                    name,
                    color,
                    f'sum(rate(assistant_tokens_total{{kind="{name}"}}[5m])) * 60 or vector(0)',
                )
                for name, color in (("read", BLUE), ("wrote", ORANGE))
            ],
            unit="none",
            about="In tokens a minute. This is what costs money.",
        ),
        ranking(
            "Tools that they use",
            "round(sum by (tool) (increase(assistant_tools_total[1h])))",
            "tool",
            unit="none",
            about="In the last hour.",
        ),
        ranking(
            "What people do with the buttons",
            "round(sum by (decision) (increase(assistant_proposals_total[1h])))",
            "decision",
            unit="none",
            about="In the last hour. If many are refused, the assistant misunderstands people.",
        ),
        lines(
            "Questions that wait for a worker",
            [
                (
                    "waiting",
                    BLUE,
                    'sum(rabbitmq_detailed_queue_messages_ready{queue="assistant"}) or vector(0)',
                )
            ],
            unit="none",
        ),
    ]


def dashboard(uid: str, title: str, about: str, panels: list[Json]) -> Json:
    rows: list[list[Json]] = [[]]
    for panel in panels:
        if sum(other["size"][0] for other in rows[-1]) + panel["size"][0] > 24:
            rows.append([])
        rows[-1].append(panel)
    y = 0
    for row in rows:
        x, height = 0, max(panel["size"][1] for panel in row)
        for panel in row:
            width, _ = panel.pop("size")
            panel["gridPos"] = {"x": x, "y": y, "w": width, "h": height}
            x += width
        y += height
    for number_, panel in enumerate(panels, start=1):
        panel["id"] = number_
    return {
        "uid": uid,
        "title": title,
        "description": about,
        "tags": ["kitroom"],
        "schemaVersion": 41,
        "refresh": "10s",
        "time": {"from": "now-1h", "to": "now"},
        "timezone": "browser",
        "graphTooltip": 1,  # One line through all charts at the same moment.
        "links": [
            {
                "type": "dashboards",
                "tags": ["kitroom"],
                "title": "Kitroom",
                "keepTime": True,
                "asDropdown": False,
            }
        ],
        "panels": panels,
    }


ALL = [
    dashboard("promises", "1. Promises", "Is everything fine?", promises()),
    dashboard("api", "2. The API", "What people notice", the_api()),
    dashboard("tracking", "3. Tracking", "From a tracker to the map", tracking()),
    dashboard("background", "4. In the background", "Jobs, queues and webhooks", background()),
    dashboard("assistant", "5. The assistant", "Questions, and what answers cost", assistant()),
]


if __name__ == "__main__":
    for one in ALL:
        path = FOLDER / f"{one['uid']}.json"
        path.write_text(json.dumps(one, indent=2, ensure_ascii=False) + "\n")
        print(f"wrote {path.relative_to(HERE)}")
