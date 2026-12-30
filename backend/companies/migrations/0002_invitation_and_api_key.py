import django.contrib.postgres.fields
import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models

from companies.rls import protect, same_company


class Migration(migrations.Migration):
    dependencies = [("companies", "0001_company"), ("core", "0005_company")]

    operations = [
        migrations.CreateModel(
            name="Invitation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("token_hash", models.CharField(editable=False, max_length=64, unique=True)),
                ("expires_at", models.DateTimeField()),
                ("accepted_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now, editable=False)),
                ("company", models.ForeignKey(db_index=False, editable=False, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="companies.company")),
                ("employee", models.ForeignKey(db_constraint=False, on_delete=django.db.models.deletion.CASCADE, related_name="invitations", to="core.employee")),
            ],
            options={
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="ApiKey",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=60)),
                ("shown_as", models.CharField(editable=False, max_length=16)),
                ("key_hash", models.CharField(editable=False, max_length=64, unique=True)),
                ("permissions", django.contrib.postgres.fields.ArrayField(base_field=models.CharField(choices=[("act_for_others", "Check out, return and book for other people"), ("manage_assets", "Add, change and import equipment"), ("manage_people", "Add people and invite them"), ("view_reports", "See reports and history for the whole company"), ("manage_webhooks", "Send events to other systems"), ("manage_company", "Change roles, API keys and company settings")], max_length=32), blank=True, default=list)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now, editable=False)),
                ("last_used_at", models.DateTimeField(blank=True, null=True)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("created_by", models.ForeignKey(db_constraint=False, on_delete=django.db.models.deletion.CASCADE, related_name="api_keys", to="core.employee")),
                ("company", models.ForeignKey(db_index=False, editable=False, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="companies.company")),
            ],
            options={
                "ordering": ["-id"],
                "indexes": [models.Index(fields=["company", "-id"], name="api_key_newest")],
            },
        ),
        same_company("companies_invitation", "employee_id", "core_employee", on_delete="CASCADE"),
        same_company("companies_apikey", "created_by_id", "core_employee", on_delete="CASCADE"),
        protect("companies_invitation"),
        protect("companies_apikey"),
    ]
