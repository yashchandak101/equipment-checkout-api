import django.db.models.functions.datetime
from django.db import migrations, models

from companies.rls import protect

NOTE_IT = """
CREATE FUNCTION note_for_search() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    it record;
BEGIN
    IF TG_OP = 'DELETE' THEN it := OLD; ELSE it := NEW; END IF;
    INSERT INTO search_change (company_id, kind, object_id)
        VALUES (it.company_id, TG_ARGV[0], it.id);
    RETURN NULL;
END $$;
"""
# For names that are part of other documents: the kind, its table, and the column in it.
NOTE_OTHERS = """
CREATE FUNCTION note_others_for_search() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    EXECUTE format(
        'INSERT INTO search_change (company_id, kind, object_id)
             SELECT company_id, %L, id FROM %I WHERE company_id = $1 AND %I = $2',
        TG_ARGV[0], TG_ARGV[1], TG_ARGV[2]
    ) USING NEW.company_id, NEW.id;
    RETURN NULL;
END $$;
"""


def is_changed(columns: list[str]) -> str:
    return " OR ".join(f"OLD.{column} IS DISTINCT FROM NEW.{column}" for column in columns)


def note(table: str, kind: str, columns: list[str]) -> migrations.RunSQL:
    """Only for the columns that are in the document. An item's status changes all day."""
    return migrations.RunSQL(
        f"""
        CREATE TRIGGER note_for_search AFTER INSERT OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION note_for_search('{kind}');
        CREATE TRIGGER note_change_for_search AFTER UPDATE ON {table}
            FOR EACH ROW WHEN ({is_changed(columns)})
            EXECUTE FUNCTION note_for_search('{kind}');
        """,
        f"""
        DROP TRIGGER note_for_search ON {table};
        DROP TRIGGER note_change_for_search ON {table};
        """,
    )


def note_others(table: str, columns: list[str], kind: str, other: str, key: str) -> migrations.RunSQL:
    name = f"note_{kind}s_for_search"
    return migrations.RunSQL(
        f"""
        CREATE TRIGGER {name} AFTER UPDATE ON {table}
            FOR EACH ROW WHEN ({is_changed(columns)})
            EXECUTE FUNCTION note_others_for_search('{kind}', '{other}', '{key}');
        """,
        f"DROP TRIGGER {name} ON {table};",
    )


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("companies", "0001_company"),
        ("core", "0008_rentals"),
        ("rentals", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Change",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("company_id", models.BigIntegerField()),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("item", "Item"),
                            ("product", "Product"),
                            ("person", "Person"),
                            ("rental", "Rental"),
                        ],
                        max_length=8,
                    ),
                ),
                ("object_id", models.BigIntegerField()),
                (
                    "created_at",
                    models.DateTimeField(db_default=django.db.models.functions.datetime.Now()),
                ),
            ],
            options={"ordering": ["pk"]},
        ),
        protect("search_change"),
        migrations.RunSQL(NOTE_IT, "DROP FUNCTION note_for_search();"),
        migrations.RunSQL(NOTE_OTHERS, "DROP FUNCTION note_others_for_search();"),
        note("core_asset", "item", ["asset_tag", "name", "serial_number", "category_id", "location_id"]),
        note("rentals_product", "product", ["name", "description", "category_id", "is_published"]),
        note("core_employee", "person", ["employee_code", "full_name", "email", "is_active"]),
        note("rentals_rental", "rental", ["reference", "customer_id"]),
        note_others("core_category", ["name"], "item", "core_asset", "category_id"),
        note_others("core_category", ["name"], "product", "rentals_product", "category_id"),
        note_others("core_location", ["name"], "item", "core_asset", "location_id"),
        note_others(
            "rentals_customer",
            ["full_name", "email", "phone"],
            "rental",
            "rentals_rental",
            "customer_id",
        ),
    ]
