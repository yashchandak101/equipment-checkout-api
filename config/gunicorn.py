"""Gunicorn settings for the web process: `gunicorn -c config/gunicorn.py config.wsgi`."""

import os

bind = os.environ.get("WEB_BIND", "0.0.0.0:8000")
worker_class = "gthread"
workers = int(os.environ.get("WEB_CONCURRENCY", "3"))
threads = int(os.environ.get("WEB_THREADS", "4"))
timeout = 30

# A web request should never hold a database connection for long. These apply
# only here, so migrations and background jobs can still take their time.
os.environ.setdefault("POSTGRES_STATEMENT_TIMEOUT_MS", "5000")
os.environ.setdefault("POSTGRES_LOCK_TIMEOUT_MS", "3000")
