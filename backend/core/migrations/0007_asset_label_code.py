from django.db import migrations, models

import core.labels

FILL = f"""
SELECT set_config('app.all_companies', 'on', true);
UPDATE core_asset SET label_code = (
    SELECT string_agg(
        substr('{core.labels.ALPHABET}', 1 + floor(random() * {len(core.labels.ALPHABET)})::int, 1), ''
    )
    -- Mentioning the row makes PostgreSQL draw new letters for each one.
    FROM generate_series(1, {core.labels.LENGTH}) WHERE core_asset.id IS NOT NULL
);
SET CONSTRAINTS ALL IMMEDIATE;
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0006_category_shape")]

    operations = [
        migrations.AddField(
            "asset", "label_code", models.CharField(editable=False, max_length=16, null=True)
        ),
        migrations.RunSQL(FILL, migrations.RunSQL.noop),
        migrations.AlterField(
            "asset",
            "label_code",
            models.CharField(
                default=core.labels.new_label_code, editable=False, max_length=16, unique=True
            ),
        ),
    ]
