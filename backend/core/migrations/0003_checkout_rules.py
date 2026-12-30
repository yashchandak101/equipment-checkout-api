import django.db.models.deletion
from django.contrib.postgres.operations import (
    AddConstraintNotValid,
    AddIndexConcurrently,
    RemoveIndexConcurrently,
    ValidateConstraint,
)
from django.db import migrations, models
from django.db.models import F, Q

STILL_OUT = Q(returned_at__isnull=True)


class Migration(migrations.Migration):
    """Adds rules and indexes to check-outs while people keep using the API.

    This is the table that grows, so no step may lock it for long. Indexes are
    built CONCURRENTLY. The two checks start as NOT VALID, which only applies them
    to new rows, and existing rows are verified afterwards without blocking
    writes. None of this can run inside a transaction, hence `atomic = False`.
    """

    atomic = False

    dependencies = [("core", "0002_employee_sign_in")]

    operations = [
        AddIndexConcurrently(
            "checkout", models.Index(fields=["-checked_out_at", "-id"], name="checkout_newest")
        ),
        AddIndexConcurrently(
            "checkout",
            models.Index(
                fields=["employee", "-checked_out_at", "-id"], name="checkout_employee_newest"
            ),
        ),
        AddIndexConcurrently(
            "checkout",
            models.Index(fields=["due_at", "id"], condition=STILL_OUT, name="checkout_open_by_due"),
        ),
        AddIndexConcurrently(
            "checkout",
            models.Index(
                fields=["employee"], condition=STILL_OUT, name="checkout_open_by_employee"
            ),
        ),
        # Django has no concurrent version of AddConstraint for a partial unique
        # index, so the SQL is written out here.
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddConstraint(
                    "checkout",
                    models.UniqueConstraint(
                        fields=["asset"], condition=STILL_OUT, name="one_open_checkout_per_asset"
                    ),
                )
            ],
            database_operations=[
                migrations.RunSQL(
                    "CREATE UNIQUE INDEX CONCURRENTLY one_open_checkout_per_asset"
                    " ON core_checkout (asset_id) WHERE returned_at IS NULL",
                    "DROP INDEX CONCURRENTLY one_open_checkout_per_asset",
                )
            ],
        ),
        AddConstraintNotValid(
            "checkout",
            models.CheckConstraint(
                condition=Q(due_at__gt=F("checked_out_at")), name="checkout_due_after_start"
            ),
        ),
        AddConstraintNotValid(
            "checkout",
            models.CheckConstraint(
                condition=STILL_OUT | Q(returned_at__gte=F("checked_out_at")),
                name="checkout_returned_after_start",
            ),
        ),
        ValidateConstraint("checkout", "checkout_due_after_start"),
        ValidateConstraint("checkout", "checkout_returned_after_start"),
        # The indexes above replace these three.
        RemoveIndexConcurrently("checkout", "core_checko_returne_90a9c0_idx"),
        RemoveIndexConcurrently("checkout", "core_checko_due_at_21f5da_idx"),
        migrations.AlterField(
            model_name="checkout",
            name="employee",
            field=models.ForeignKey(
                db_index=False,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="checkouts",
                to="core.employee",
            ),
        ),
    ]
