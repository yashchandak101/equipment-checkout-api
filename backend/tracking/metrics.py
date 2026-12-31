from prometheus_client import Counter, Gauge, Histogram

POSITIONS = Counter("tracking_positions_total", "Positions that were handled", ["job"])
UNREADABLE = Counter("tracking_unreadable_total", "Reports that nobody can read", ["job"])
FAILURES = Counter("tracking_failures_total", "Times that a job had to try again", ["job"])
LAG = Gauge(
    "tracking_lag", "Reports that wait in Kafka for a job, by partition", ["job", "partition"]
)
DELAY = Histogram(
    "tracking_delay_seconds",
    "From the moment when the gateway got a position until the job was done with it",
    ["job"],
    buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 300, 3600),
)
