from typing import Any

from django.core.management.base import CommandError
from django.db import transaction
from django.db.migrations.operations.base import Operation
from django.db.utils import DatabaseError


class NeedsExtension(Operation):
    """Makes sure that PostgreSQL has an extension, or says who can add it.

    Our own role may not add this one, and that's right. So an administrator does it once, for
    example with deploy/postgres/roles.sql.
    """

    reversible = True

    def __init__(self, name: str) -> None:
        self.name = name

    def state_forwards(self, app_label: str, state: Any) -> None:
        pass

    def database_forwards(self, app_label: str, schema: Any, from_state: Any, to: Any) -> None:
        with schema.connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_extension WHERE extname = %s", [self.name])
            if cursor.fetchone():
                return
            try:
                with transaction.atomic():
                    cursor.execute(f"CREATE EXTENSION {schema.quote_name(self.name)}")
            except DatabaseError as error:
                raise CommandError(
                    f"PostgreSQL doesn't have the extension {self.name} yet. An administrator can"
                    f" add it to this database: CREATE EXTENSION {self.name};"
                ) from error

    def database_backwards(self, app_label: str, schema: Any, from_state: Any, to: Any) -> None:
        pass  # Someone else may use it too.

    def describe(self) -> str:
        return f"Needs the extension {self.name}"
