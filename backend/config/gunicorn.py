"""Gunicorn settings for the web process: `gunicorn -c config/gunicorn.py config.wsgi`."""

import os
import tempfile
from typing import Any

bind = os.environ.get("WEB_BIND", "0.0.0.0:8000")
worker_class = "gthread"
workers = int(os.environ.get("WEB_CONCURRENCY", "3"))
threads = int(os.environ.get("WEB_THREADS", "4"))
timeout = 30
# Whoever stands in front of us keeps connections open, to use them again. It has to be the first
# one to close them. If we were, it would sometimes send a request into a closed connection, and a
# visitor would see an error for no reason. Amazon's load balancers wait for 60 seconds.
keepalive = 75
# Nobody steers it from inside of a container, where it couldn't write that file anyway.
control_socket_disable = True

# A web request should never hold a database connection for long. These apply
# only here, so migrations and background jobs can still take their time.
os.environ.setdefault("POSTGRES_STATEMENT_TIMEOUT_MS", "5000")
os.environ.setdefault("POSTGRES_LOCK_TIMEOUT_MS", "3000")

# Workers write their metrics here so that /metrics can add them all up.
os.environ.setdefault("PROMETHEUS_MULTIPROC_DIR", tempfile.mkdtemp(prefix="metrics-"))


def child_exit(server: Any, worker: Any) -> None:
    from prometheus_client import multiprocess

    multiprocess.mark_process_dead(worker.pid)
