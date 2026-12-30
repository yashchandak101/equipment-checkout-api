"""Which company's data the code may touch right now.

Two walls keep companies apart:

1. Every query filters by company.
2. PostgreSQL hides other companies' rows (row-level security, see rls.py), even
   from a query that forgot to filter.

This module drives the second wall. It tells the database connection which company
it's working for. Until someone does, the connection sees no company's rows at all,
so a mistake shows up as missing data and never as someone else's data.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, NamedTuple

from django.db import DatabaseError, connection
from psycopg.pq import TransactionStatus

if TYPE_CHECKING:
    from .models import CompanyOwned


class Scope(NamedTuple):
    company_id: int | None = None
    all_companies: bool = False


NOBODY = Scope()
EVERYBODY = Scope(all_companies=True)
current_scope: ContextVar[Scope] = ContextVar("current_scope", default=NOBODY)

SET_SCOPE = (
    "SELECT set_config('app.company_id', %s, false), set_config('app.all_companies', %s, false)"
)


def _switch_to(scope: Scope) -> None:
    current_scope.set(scope)
    raw: Any = connection.connection
    if raw is None:
        return  # There's no connection yet. It gets the scope when it opens, see below.
    if raw.info.transaction_status == TransactionStatus.INERROR:
        # The transaction failed, and PostgreSQL refuses every statement until it's rolled
        # back. Rolling back also restores the scope from before it.
        return
    try:
        _tell(connection)
    except DatabaseError:
        connection.close()  # It broke. The next one gets the scope when it opens.


def _tell(database: Any) -> None:
    scope = current_scope.get()
    with database.cursor() as cursor:
        cursor.execute(
            SET_SCOPE, [str(scope.company_id or ""), "on" if scope.all_companies else ""]
        )


def on_new_connection(connection: Any, **kwargs: Any) -> None:
    """Runs every time a connection opens or comes out of the pool.

    So a connection that someone else used before never keeps their company, and one that
    was lost and replaced in the middle of a request doesn't forget ours.
    """
    _tell(connection)


def enter_company(company_id: int) -> None:
    """Works for one company until the request ends. RequestContextMiddleware leaves it."""
    _switch_to(Scope(company_id))


def enter_company_of[Found: CompanyOwned](find: Callable[[], Found | None]) -> Found | None:
    """Looks for something in every company, then works for the company that it belongs to."""
    before = current_scope.get()
    _switch_to(EVERYBODY)
    found = None
    try:
        found = find()
    finally:
        _switch_to(Scope(found.company_id) if found else before)
    return found


@contextmanager
def _temporarily(scope: Scope) -> Iterator[None]:
    before = current_scope.get()
    _switch_to(scope)
    try:
        yield
    finally:
        _switch_to(before)


def for_company(company_id: int) -> Any:
    """`with for_company(id):` for jobs and commands that work for one company."""
    return _temporarily(Scope(company_id))


def for_all_companies() -> Any:
    """`with for_all_companies():` lifts the second wall. Keep the uses few and easy to find.

    Signing in needs it, to look up which companies someone belongs to. So do the
    scheduled jobs that sweep every company, and the admin site.
    """
    return _temporarily(EVERYBODY)


@contextmanager
def starting_from_nobody() -> Iterator[None]:
    """Runs one request. It inherits no company from before, and leaves none behind."""
    before = current_scope.get()
    if before != NOBODY:
        _switch_to(NOBODY)
    try:
        yield
    finally:
        if connection.in_atomic_block:  # Only in tests.
            _switch_to(before)
        else:
            # Back to the pool. Whoever takes it next sets the scope again, so there's no
            # need to ask the database to forget this one.
            connection.close()
            current_scope.set(before)
