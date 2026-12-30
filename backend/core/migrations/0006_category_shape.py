from django.db import migrations, models

from core.shapes import Shape, shape_for


def guess_shapes(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.all_companies', 'on', true)")
    for category in apps.get_model("core", "Category").objects.all():
        category.shape = shape_for(category.name)
        category.save(update_fields=["shape"])


class Migration(migrations.Migration):
    dependencies = [("core", "0005_company")]

    operations = [
        migrations.AddField(
            "category",
            "shape",
            models.CharField(choices=Shape.choices, default=Shape.CASE, max_length=16),
        ),
        migrations.RunPython(guess_shapes, migrations.RunPython.noop),
    ]
