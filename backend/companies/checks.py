"""Refuses to run with a database role that row-level security doesn't apply to."""

from collections.abc import Sequence
from typing import Any

from django.core.checks import Error, Tags, register
from django.db import connection


@register(Tags.database)
def database_role_obeys_row_level_security(
    databases: Sequence[str] | None = None, **kwargs: Any
) -> list[Error]:
    if not databases:
        return []
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT current_user, rolsuper OR rolbypassrls FROM pg_roles"
            " WHERE rolname = current_user"
        )
        role, sees_everything = cursor.fetchone()
    if not sees_everything:
        return []
    return [
        Error(
            f'The database role "{role}" ignores row-level security.',
            hint="Use a role without SUPERUSER and BYPASSRLS. See deploy/postgres/roles.sql.",
            id="companies.E001",
        )
    ]
