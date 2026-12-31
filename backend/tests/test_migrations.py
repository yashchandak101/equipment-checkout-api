"""An update replaces one server after the other. For a few minutes, old ones work with the new
tables. So a migration may only add things that the old code doesn't have to know about.

To rename a column: add the new one and fill both, use only the new one, and then remove the old
one. That's three versions, and nobody notices any of them.
"""

import re

import pytest
from django.apps import apps
from django.db import models
from django.db.migrations import AddField, AlterField, DeleteModel, Migration, RemoveField
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.operations import CreateModel, RenameField, RenameModel
from django.db.models import NOT_PROVIDED

# These were there before anyone used Kitroom, so there were no old servers.
BEFORE_ANYONE = {
    "common": 2,
    "companies": 5,
    "core": 8,
    "events": 4,
    "money": 1,
    "photos": 1,
    "rentals": 1,
    "search": 1,
    "tracking": 2,
}


def problems_of(migration: Migration) -> list[str]:
    """What the old code would trip over. A migration can have a reason why it's fine anyway."""
    if getattr(migration, "safe_because", ""):
        return []
    problems = []
    for operation in migration.operations:
        if isinstance(operation, RemoveField | RenameField | RenameModel | DeleteModel):
            problems.append(f"{operation.describe()}: the old code still uses it")
        if isinstance(operation, AddField | AlterField) and needs_a_value(operation.field):
            problems.append(
                f"{operation.describe()}: the old code doesn't fill it, so give it a"
                " db_default or allow null"
            )
    return problems


def needs_a_value(field: models.Field) -> bool:
    return not field.null and field.db_default is NOT_PROVIDED and not field.many_to_many


OURS = {app.label for app in apps.get_app_configs() if "site-packages" not in app.path}
MIGRATIONS = [
    migration
    for (app, name), migration in sorted(MigrationLoader(None).disk_migrations.items())
    if app in OURS and int(re.match(r"\d+", name)[0]) > BEFORE_ANYONE.get(app, 0)
]


def test_old_servers_can_work_with_the_new_tables():
    problems = {str(one): found for one in MIGRATIONS if (found := problems_of(one))}
    assert problems == {}


def test_the_list_above_is_right():
    newest = {}
    for app, name in MigrationLoader(None).disk_migrations:
        if app in OURS:
            newest[app] = max(newest.get(app, 0), int(re.match(r"\d+", name)[0]))
    assert BEFORE_ANYONE.keys() == newest.keys()
    assert all(newest[app] >= number for app, number in BEFORE_ANYONE.items())


@pytest.mark.parametrize(
    ("operation", "is_safe"),
    [
        (CreateModel("Thing", [("id", models.AutoField(primary_key=True))]), True),
        (AddField("asset", "color", models.TextField(null=True)), True),
        (AddField("asset", "color", models.TextField(db_default="")), True),
        # Django fills the old rows, and then forgets the default.
        (AddField("asset", "color", models.TextField(default="")), False),
        (AlterField("asset", "color", models.TextField()), False),
        (RemoveField("asset", "color"), False),
        (RenameField("asset", "color", "paint"), False),
        (DeleteModel("asset"), False),
    ],
    ids=lambda value: value.describe() if hasattr(value, "describe") else None,
)
def test_what_counts_as_safe(operation, is_safe):
    migration = Migration("0099_test", "core")
    migration.operations = [operation]
    assert (problems_of(migration) == []) is is_safe
    migration.safe_because = "nobody uses it any more"
    assert problems_of(migration) == []
