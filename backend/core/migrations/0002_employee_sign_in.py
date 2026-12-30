import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="employee",
            name="user",
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="employee",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterModelOptions(
            name="checkout",
            options={
                "ordering": ["-checked_out_at", "-id"],
                "permissions": [
                    ("act_for_others", "Can check out, return and book for other employees"),
                    ("view_reports", "Can see reports about all employees"),
                ],
            },
        ),
        # These three only change Django's side. The columns stay as they are.
        migrations.AlterField(
            model_name="asset",
            name="asset_tag",
            field=models.CharField(max_length=32, unique=True),
        ),
        migrations.AlterField(
            model_name="checkout",
            name="checked_out_at",
            field=models.DateTimeField(default=django.utils.timezone.now, editable=False),
        ),
        migrations.AlterField(
            model_name="employee",
            name="employee_code",
            field=models.CharField(max_length=16, unique=True),
        ),
    ]
