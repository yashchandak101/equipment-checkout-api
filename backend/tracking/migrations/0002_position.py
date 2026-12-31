import django.db.models.deletion
from django.db import migrations, models

from companies.rls import protect

# One part for each day, see history/postgresql.py. So "delete everything that's older than 90
# days" means dropping a table, which takes a moment, instead of deleting millions of rows.
TABLE = """
CREATE TABLE tracking_position (
    company_id bigint NOT NULL,
    tracker_id bigint NOT NULL,
    measured_at timestamptz NOT NULL,
    lat double precision NOT NULL,
    lon double precision NOT NULL,
    accuracy real,
    speed real,
    battery smallint,
    PRIMARY KEY (tracker_id, measured_at)
) PARTITION BY RANGE (measured_at);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("companies", "0005_track_items"),
        ("tracking", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            TABLE,
            "DROP TABLE tracking_position;",
            state_operations=[
                migrations.CreateModel(
                    name="Position",
                    fields=[
                        (
                            "pk",
                            models.CompositePrimaryKey(
                                "tracker_id",
                                "measured_at",
                                blank=True,
                                editable=False,
                                primary_key=True,
                                serialize=False,
                            ),
                        ),
                        ("tracker_id", models.BigIntegerField()),
                        ("measured_at", models.DateTimeField()),
                        ("lat", models.FloatField()),
                        ("lon", models.FloatField()),
                        ("accuracy", models.FloatField(null=True)),
                        ("speed", models.FloatField(null=True)),
                        ("battery", models.PositiveSmallIntegerField(null=True)),
                        (
                            "company",
                            models.ForeignKey(
                                db_index=False,
                                editable=False,
                                on_delete=django.db.models.deletion.PROTECT,
                                related_name="+",
                                to="companies.company",
                            ),
                        ),
                    ],
                )
            ],
        ),
        protect("tracking_position"),
    ]
