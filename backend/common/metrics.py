"""Counters that each process keeps. config/metrics.py serves them."""

from prometheus_client import Counter, Histogram

HTTP_SECONDS = Histogram(
    "http_request_duration_seconds",
    "Time taken to answer a request",
    ["method", "route", "status"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
REFUSED = Counter(
    "requests_refused_total", "Requests that a business rule refused, by reason", ["code"]
)
TASK_SECONDS = Histogram(
    "task_duration_seconds",
    "Time taken by a background job",
    ["task", "state"],
    buckets=(0.01, 0.05, 0.1, 0.5, 1, 5, 10, 30, 60, 300),
)
OUTAGES = Counter(
    "outages_total", "Times that we stopped asking something, because it didn't answer", ["system"]
)
