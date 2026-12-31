"""Looks for traces that went through several programs, and for the log lines that belong to them.

python deploy/monitoring/check_traces.py
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from typing import Any

TEMPO = os.environ.get("TEMPO", "http://localhost:3200")
LOKI = os.environ.get("LOKI", "http://localhost:3100")
WAYS = {
    "from the API through the queue to the worker": ("api", "worker"),
    "from the gateway through Kafka to the map": ("gateway", "positions-map"),
}


def ask(address: str, **parameters: str) -> Any:
    url = f"{address}?{urllib.parse.urlencode(parameters)}"
    with urllib.request.urlopen(url, timeout=20) as response:  # noqa: S310
        return json.load(response)


def trace_between(first: str, last: str) -> str | None:
    query = f'{{resource.service.name="{first}"}} >> {{resource.service.name="{last}"}}'
    traces = ask(f"{TEMPO}/api/search", q=query, limit="1").get("traces")
    return str(traces[0]["traceID"]).zfill(32) if traces else None


def lines_about(trace_id: str) -> int:
    query = f'{{service=~".+"}} |= "{trace_id}"'
    since = str(time.time_ns() - 3600 * 10**9)
    streams = ask(f"{LOKI}/loki/api/v1/query_range", query=query, start=since)["data"]["result"]
    return sum(len(stream["values"]) for stream in streams)


def check() -> list[str]:
    problems = []
    for what, (first, last) in WAYS.items():
        trace_id = trace_between(first, last)
        if not trace_id:
            problems.append(f"no trace {what}")
        elif first == "api" and not lines_about(trace_id):
            problems.append(f"no line in the logs about the trace {what}")
    return problems


if __name__ == "__main__":
    deadline = time.monotonic() + 60
    while (problems := check()) and time.monotonic() < deadline:
        time.sleep(5)
    if problems:
        sys.exit("\n".join(problems))
    for what in WAYS:
        print(f"ok    a trace {what}")
