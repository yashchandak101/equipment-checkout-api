import django.db.models.deletion
import django.utils.timezone
import uuid
from django.db import migrations, models

from companies.rls import protect, same_company


class Migration(migrations.Migration):
    dependencies = [
        ("companies", "0003_lending_rules"),
        ("core", "0007_asset_label_code"),
    ]

    operations = [
        migrations.CreateModel(
            name="Photo",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid7, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "moment",
                    models.CharField(
                        blank=True,
                        choices=[("TAKEN", "When it was taken"), ("RETURNED", "When it came back")],
                        max_length=16,
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("WAITING", "Not ready yet"),
                            ("READY", "Ready"),
                            ("BROKEN", "Not a picture"),
                        ],
                        default="WAITING",
                        max_length=16,
                    ),
                ),
                ("width", models.PositiveIntegerField(null=True)),
                ("height", models.PositiveIntegerField(null=True)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                (
                    "added_by",
                    models.ForeignKey(
                        db_constraint=False,
                        db_index=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="core.employee",
                    ),
                ),
                (
                    "checkout",
                    models.ForeignKey(
                        db_constraint=False,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="photos",
                        to="core.checkout",
                    ),
                ),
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
            options={
                "ordering": ["id"],
                "indexes": [
                    models.Index(
                        condition=models.Q(("status", "WAITING")),
                        fields=["created_at"],
                        name="photo_waiting",
                    )
                ],
            },
        ),
        same_company("photos_photo", "checkout_id", "core_checkout", on_delete="CASCADE"),
        same_company("photos_photo", "added_by_id", "core_employee"),
        protect("photos_photo"),
    ]
