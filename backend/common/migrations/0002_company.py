import django.db.models.deletion
from django.db import migrations, models

from companies.rls import protect


class Migration(migrations.Migration):
    dependencies = [("companies", "0001_company"), ("common", "0001_initial")]

    operations = [
        # These answers only live for 24 hours, so there's nothing worth moving over.
        migrations.RunSQL("DELETE FROM common_idempotencyrecord", migrations.RunSQL.noop),
        migrations.RunSQL("SET CONSTRAINTS ALL IMMEDIATE", migrations.RunSQL.noop),
        migrations.RemoveConstraint("idempotencyrecord", "one_answer_per_user_and_key"),
        migrations.AddField(
            "idempotencyrecord",
            "company",
            models.ForeignKey(
                db_index=False,
                editable=False,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="companies.company",
            ),
            preserve_default=False,
        ),
        migrations.AddConstraint(
            "idempotencyrecord",
            models.UniqueConstraint(
                fields=["company", "user", "key"], name="one_answer_per_company_user_and_key"
            ),
        ),
        protect("common_idempotencyrecord"),
    ]
