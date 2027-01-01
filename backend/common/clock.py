"""What time it is, for code that writes down when something happened.

That's now, except in a demo. A demo company has three months behind it, and its rentals went
through the same rules as real ones. Nobody can change the books, the invoices or the history
afterwards, not even the demo. So it says what day it is, and then rents something.

This only counts for the code that's called inside of `pretending`, and never for other requests.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta
from uuid import UUID, uuid7

from django.utils import timezone

_ago: ContextVar[timedelta] = ContextVar("ago", default=timedelta())


def now() -> datetime:
    return timezone.now() - _ago.get()


def new_id() -> UUID:
    """Starts with the time, so that the newest one is always the largest."""
    milliseconds = _ago.get() // timedelta(milliseconds=1)
    return UUID(int=uuid7().int - (milliseconds << 80))


@contextmanager
def pretending(moment: datetime) -> Iterator[None]:
    """The time goes on from there, so that what happens first is also the older one."""
    before = _ago.set(timezone.now() - moment)
    try:
        yield
    finally:
        _ago.reset(before)
