import django.contrib.postgres.fields
import django.db.models.deletion
from django.db import migrations, models

from companies.rls import protect, same_company, unique_with_company

TYPES = [
    ("checkout.created", "Checked out"),
    ("checkout.returned", "Returned"),
    ("checkout.overdue", "Overdue"),
    ("reservation.created", "Booked"),
    ("reservation.cancelled", "Booking cancelled"),
    ("reservation.expired", "Booking not collected"),
    ("asset.maintenance_finished", "Maintenance finished"),
    ("asset.added", "Added"),
    ("asset.changed", "Changed"),
    ("assets.imported", "Imported from a file"),
    ("company.created", "Company created"),
    ("person.added", "Person added"),
    ("person.invited", "Person invited"),
    ("person.joined", "Person joined"),
    ("person.changed", "Person changed"),
    ("api_key.created", "API key created"),
    ("api_key.revoked", "API key revoked"),
]
OWNED = ["event", "webhookendpoint", "webhookdelivery"]


def company_field(**options):
    return models.ForeignKey(
        db_index=False,
        editable=False,
        on_delete=django.db.models.deletion.PROTECT,
        related_name="+",
        to="companies.company",
        **options,
    )


FILL = """
-- The history refuses changes. This is the one time it gets a new column.
ALTER TABLE events_event DISABLE TRIGGER events_are_append_only;
UPDATE events_event e SET company_id = a.company_id, person_id =
    (SELECT p.id FROM core_employee p WHERE p.user_id = e.actor_id AND p.company_id = a.company_id)
    FROM core_asset a WHERE a.id = e.asset_id;
ALTER TABLE events_event ENABLE TRIGGER events_are_append_only;
UPDATE events_webhookendpoint SET company_id = (SELECT min(id) FROM companies_company);
UPDATE events_webhookdelivery d SET company_id = e.company_id
    FROM events_event e WHERE e.id = d.event_id;
SET CONSTRAINTS ALL IMMEDIATE;
"""


# The history stays append-only, with one exception: deleting a whole company that asked for it.
ALLOW_ERASING = """
CREATE OR REPLACE FUNCTION refuse_event_changes() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE'
       AND current_setting('app.erase_company', true) = OLD.company_id::text THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'events are append-only, so % was refused', TG_OP
        USING ERRCODE = 'restrict_violation';
END $$;
"""


class Migration(migrations.Migration):
    dependencies = [("companies", "0001_company"), ("core", "0005_company"), ("events", "0001_initial")]

    operations = [
        *[migrations.AddField(name, "company", company_field(null=True)) for name in OWNED],
        # The actor becomes a person at the company, and no longer an account.
        migrations.AddField(
            "event",
            "person",
            models.ForeignKey(
                db_constraint=False,
                db_index=False,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="core.employee",
            ),
        ),
        migrations.RunSQL("SELECT set_config('app.all_companies', 'on', true)", migrations.RunSQL.noop),
        migrations.RunSQL(FILL, migrations.RunSQL.noop),
        migrations.RemoveField("event", "actor"),
        migrations.RenameField("event", "person", "actor"),
        *[migrations.AlterField(name, "company", company_field()) for name in OWNED],
        migrations.AlterField(
            "event",
            "asset",
            models.ForeignKey(
                db_constraint=False,
                db_index=False,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="events",
                to="core.asset",
            ),
        ),
        migrations.AlterField(
            "webhookdelivery",
            "event",
            models.ForeignKey(
                db_constraint=False,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="deliveries",
                to="events.event",
            ),
        ),
        migrations.AlterField(
            "webhookdelivery",
            "endpoint",
            models.ForeignKey(
                db_constraint=False,
                db_index=False,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="deliveries",
                to="events.webhookendpoint",
            ),
        ),
        migrations.AlterField("event", "type", models.CharField(choices=TYPES, max_length=40)),
        migrations.AlterField(
            "webhookendpoint",
            "event_types",
            django.contrib.postgres.fields.ArrayField(
                base_field=models.CharField(choices=TYPES, max_length=40),
                blank=True,
                default=list,
                help_text="Leave this empty to receive every type.",
                size=None,
            ),
        ),
        migrations.AddIndex(
            "event", models.Index(fields=["company", "-id"], name="event_company_newest")
        ),
        migrations.AddIndex(
            "webhookendpoint", models.Index(fields=["company", "id"], name="endpoint_by_company")
        ),
        migrations.AddIndex(
            "webhookdelivery",
            models.Index(fields=["company", "-id"], name="delivery_company_newest"),
        ),
        migrations.RunSQL(ALLOW_ERASING, migrations.RunSQL.noop),
        unique_with_company("events_event"),
        unique_with_company("events_webhookendpoint"),
        same_company("events_event", "asset_id", "core_asset"),
        same_company("events_event", "actor_id", "core_employee"),
        same_company("events_webhookdelivery", "event_id", "events_event"),
        same_company(
            "events_webhookdelivery", "endpoint_id", "events_webhookendpoint", on_delete="CASCADE"
        ),
        *[protect(f"events_{table}") for table in OWNED],
    ]
