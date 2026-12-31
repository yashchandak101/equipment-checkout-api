"""Where trackers have been.

A few hundred trackers fit into PostgreSQL. Thousands of them are what Cassandra is made for.
Both do the same here, and a setting decides.
"""

from functools import cache

from django.conf import settings

from .base import KEEP_FOR, Fix, History

__all__ = ["KEEP_FOR", "Fix", "History", "history"]


@cache
def history() -> History:
    if settings.CASSANDRA_HOSTS:
        from .cassandra import InCassandra

        return InCassandra()
    from .postgresql import InPostgresql

    return InPostgresql()
