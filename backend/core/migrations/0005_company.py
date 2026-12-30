import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q

from companies.rls import protect, same_company, unique_with_company

ROLES = [("OWNER", "Owner"), ("MANAGER", "Manager"), ("MEMBER", "Member")]
OLD_CATEGORIES = {
    "CAMERA": ("Cameras", "cameras"),
    "LAPTOP": ("Laptops", "laptops"),
    "SENSOR": ("Sensors", "sensors"),
    "VEHICLE": ("Vehicles", "vehicles"),
}
OWNED = ["asset", "employee", "checkout", "reservation", "overduenotice"]


def company_field(**options):
    return models.ForeignKey(
        db_index=False,
        editable=False,
        on_delete=django.db.models.deletion.PROTECT,
        related_name="+",
        to="companies.company",
        **options,
    )


def key_to(target, related_name, **options):
    options.setdefault("on_delete", django.db.models.deletion.PROTECT)
    return models.ForeignKey(
        db_constraint=False, related_name=related_name, to=f"core.{target}", **options
    )


def big_id():
    return models.BigAutoField(
        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
    )


def move_into_a_company(apps, schema_editor):
    """Everything that existed before belongs to one company."""
    Asset = apps.get_model("core", "Asset")
    Employee = apps.get_model("core", "Employee")
    if not Asset.objects.exists() and not Employee.objects.exists():
        return

    company = apps.get_model("companies", "Company").objects.create(
        name="My company", slug="my-company"
    )
    for name in OWNED:
        apps.get_model("core", name).objects.update(company=company)
    for old, (name, slug) in OLD_CATEGORIES.items():
        category = apps.get_model("core", "Category").objects.create(
            company=company, name=name, slug=slug
        )
        Asset.objects.filter(old_category=old).update(category=category)

    # Managers used to be a group of accounts. Now it's a role that someone has in a company.
    Group = apps.get_model("auth", "Group")
    managers = apps.get_model("auth", "User").objects.filter(groups__name="Equipment managers")
    for number, user in enumerate(managers.order_by("id")):
        role = "MANAGER" if number else "OWNER"
        if not Employee.objects.filter(user=user).update(role=role):
            Employee.objects.create(
                company=company,
                user=user,
                role=role,
                employee_code=f"MGR-{user.pk:03}",
                full_name=f"{user.first_name} {user.last_name}".strip() or user.username,
                email=user.email or f"{user.username}@example.com",
            )
    Group.objects.filter(name="Equipment managers").delete()


class Migration(migrations.Migration):
    """One installation can now serve many companies.

    It runs in one transaction and locks these tables until it's done. That's fine for a
    change that happens once: on 2 million check-outs it took 40 seconds. Compare
    0003, which adds rules to the same table without blocking anyone.
    """

    dependencies = [
        ("companies", "0001_company"),
        ("core", "0004_reservation"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Category",
            fields=[
                ("id", big_id()),
                ("name", models.CharField(max_length=60)),
                ("slug", models.SlugField(max_length=60)),
                ("company", company_field()),
            ],
            options={"ordering": ["name"], "verbose_name_plural": "categories"},
        ),
        migrations.CreateModel(
            name="Location",
            fields=[
                ("id", big_id()),
                ("name", models.CharField(max_length=120)),
                ("address", models.CharField(blank=True, max_length=300)),
                ("company", company_field()),
            ],
            options={"ordering": ["name"]},
        ),
        # New columns, empty for now.
        *[migrations.AddField(name, "company", company_field(null=True)) for name in OWNED],
        migrations.AddField(
            "employee",
            "role",
            models.CharField(choices=ROLES, default="MEMBER", max_length=16),
        ),
        migrations.AddField("asset", "serial_number", models.CharField(blank=True, max_length=64)),
        migrations.AddField(
            "asset", "location", key_to("location", "assets", blank=True, null=True)
        ),
        migrations.RenameField("asset", "category", "old_category"),
        migrations.AddField("asset", "category", key_to("category", "assets", null=True)),
        # Tags, codes and emails only have to be unique within a company from here on.
        migrations.AlterField("asset", "asset_tag", models.CharField(max_length=32)),
        migrations.AlterField("employee", "employee_code", models.CharField(max_length=16)),
        migrations.AlterField("employee", "email", models.EmailField(max_length=254)),
        migrations.AlterField(
            "employee",
            "user",
            models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="employees",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(move_into_a_company, migrations.RunPython.noop),
        # PostgreSQL can't change a table while checks on its new values are still waiting.
        migrations.RunSQL("SET CONSTRAINTS ALL IMMEDIATE", migrations.RunSQL.noop),
        *[migrations.AlterField(name, "company", company_field()) for name in OWNED],
        migrations.AlterField("asset", "category", key_to("category", "assets")),
        migrations.RemoveField("asset", "old_category"),
        # These keys are replaced by ones that include the company, further down.
        migrations.AlterField("checkout", "asset", key_to("asset", "checkouts")),
        migrations.AlterField(
            "checkout", "employee", key_to("employee", "checkouts", db_index=False)
        ),
        migrations.AlterField("reservation", "asset", key_to("asset", "reservations")),
        migrations.AlterField(
            "reservation", "employee", key_to("employee", "reservations", db_index=False)
        ),
        migrations.AlterField(
            "reservation", "checkout", key_to("checkout", "reservations", blank=True, null=True)
        ),
        migrations.AlterField(
            "overduenotice",
            "checkout",
            key_to("checkout", "notices", on_delete=django.db.models.deletion.CASCADE),
        ),
        migrations.AlterModelOptions("checkout", {"ordering": ["-checked_out_at", "-id"]}),
        *[
            migrations.AddConstraint(
                model, models.UniqueConstraint(fields=["company", field], name=name)
            )
            for model, field, name in [
                ("asset", "asset_tag", "asset_tag_per_company"),
                ("category", "slug", "category_slug_per_company"),
                ("location", "name", "location_name_per_company"),
                ("employee", "employee_code", "employee_code_per_company"),
                ("employee", "email", "employee_email_per_company"),
            ]
        ],
        migrations.AddConstraint(
            "employee",
            models.UniqueConstraint(
                fields=["company", "user"],
                condition=Q(user__isnull=False),
                name="one_place_per_account_and_company",
            ),
        ),
        migrations.RemoveIndex("checkout", "checkout_newest"),
        migrations.RemoveIndex("checkout", "checkout_open_by_due"),
        migrations.AddIndex(
            "checkout",
            models.Index(
                fields=["company", "-checked_out_at", "-id"], name="checkout_company_newest"
            ),
        ),
        migrations.AddIndex(
            "checkout",
            models.Index(
                fields=["company", "due_at", "id"],
                condition=Q(returned_at__isnull=True),
                name="checkout_open_by_company_due",
            ),
        ),
        migrations.AddIndex(
            "reservation",
            models.Index(fields=["company", "starts_at", "id"], name="reservation_by_company"),
        ),
        *[
            unique_with_company(f"core_{table}")
            for table in ["asset", "category", "location", "employee", "checkout"]
        ],
        same_company("core_asset", "category_id", "core_category"),
        same_company("core_asset", "location_id", "core_location"),
        same_company("core_checkout", "asset_id", "core_asset"),
        same_company("core_checkout", "employee_id", "core_employee"),
        same_company("core_reservation", "asset_id", "core_asset"),
        same_company("core_reservation", "employee_id", "core_employee"),
        same_company("core_reservation", "checkout_id", "core_checkout"),
        same_company("core_overduenotice", "checkout_id", "core_checkout", on_delete="CASCADE"),
        *[protect(f"core_{table}") for table in [*OWNED, "category", "location"]],
        # Static tokens are gone. API keys replace them.
        migrations.RunSQL("DROP TABLE IF EXISTS authtoken_token", migrations.RunSQL.noop),
    ]
