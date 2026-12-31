"""Asks Prometheus and Loki everything that the dashboards ask, and complains about empty charts.

    python deploy/monitoring/check_dashboards.py

A renamed number breaks nothing else, so without this nobody notices until they need the chart.
"""

import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).parent / "grafana" / "dashboards"
PROMETHEUS = os.environ.get("PROMETHEUS", "http://localhost:9090")
LOKI = os.environ.get("LOKI", "http://localhost:3100")
# These are only there while something is wrong, and that's fine.
MAY_BE_EMPTY = {
    "Positions that weren't taken",
    "Errors",
    "What the worker says",
}


def fetch(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=20) as response:  # noqa: S310
        return json.load(response)["data"]


def ask(address: str, **parameters: str) -> list[object]:
    return list(fetch(f"{address}?{urllib.parse.urlencode(parameters)}")["result"])


def empty_charts() -> list[str]:
    empty = []
    known = set(fetch(f"{PROMETHEUS}/api/v1/label/__name__/values"))
    for path in sorted(FOLDER.glob("*.json")):
        for panel in json.loads(path.read_text())["panels"]:
            for target in panel.get("targets", []):
                where = f"{path.stem}: {panel['title']}"
                expression = target["expr"]
                if target["datasource"]["type"] == "loki":
                    since = str(time.time_ns() - 3600 * 10**9)
                    found = ask(f"{LOKI}/loki/api/v1/query_range", query=expression, start=since)
                else:
                    found = ask(f"{PROMETHEUS}/api/v1/query", query=expression)
                    # Many of these say "or 0", so they always find something.
                    unknown = names_in(expression) - known
                    empty += [f"{where}: there's no {name}" for name in sorted(unknown)]
                if not found and panel["title"] not in MAY_BE_EMPTY:
                    empty.append(f"{where}: {expression}")
    return empty


def names_in(expression: str) -> set[str]:
    """What Prometheus calls the numbers: words with a "{" or "[" behind them, or in brackets."""
    return set(re.findall(r"\b([a-z]\w*(?::\w+)*)(?=[{\[])", expression)) | set(
        re.findall(r"\(([a-z]+(?:_[a-z]+)+)\)", expression)
    )


if __name__ == "__main__":
    # The first numbers need two visits of Prometheus.
    deadline = time.monotonic() + float(os.environ.get("WAIT", "60"))
    while (empty := empty_charts()) and time.monotonic() < deadline:
        time.sleep(5)
    if empty:
        sys.exit("These charts are empty:\n" + "\n".join(empty))
    print("ok    every chart has something to show")
