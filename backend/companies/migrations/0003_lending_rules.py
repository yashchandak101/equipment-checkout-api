import django.core.validators
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [
        ("companies", "0002_invitation_and_api_key"),
    ]

    operations = [
        migrations.AddField(
            model_name="company",
            name="items_per_person",
            field=models.PositiveSmallIntegerField(
                default=5,
                help_text="How many items one person can have at the same time.",
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(100),
                ],
            ),
        ),
        migrations.AddField(
            model_name="company",
            name="longest_loan_days",
            field=models.PositiveSmallIntegerField(
                default=30,
                help_text="For how long an item can be taken or booked.",
                validators=[
                    django.core.validators.MinValueValidator(1),
                    django.core.validators.MaxValueValidator(365),
                ],
            ),
        ),
    ]
