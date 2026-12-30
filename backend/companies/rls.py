"""Row-level security: PostgreSQL's own check on which rows a connection may touch.

Migrations call `protect(table)` for every table that belongs to companies. A test
fails when a new one is forgotten.
"""

from django.db import migrations

FUNCTIONS = """
CREATE FUNCTION app_company_id() RETURNS bigint LANGUAGE sql STABLE PARALLEL SAFE
    AS $$ SELECT NULLIF(current_setting('app.company_id', true), '')::bigint $$;
CREATE FUNCTION app_all_companies() RETURNS boolean LANGUAGE sql STABLE PARALLEL SAFE
    AS $$ SELECT COALESCE(current_setting('app.all_companies', true), '') = 'on' $$;
"""
DROP_FUNCTIONS = "DROP FUNCTION app_company_id(); DROP FUNCTION app_all_companies();"


def protect(table: str, column: str = "company_id") -> migrations.RunSQL:
    """Hides other companies' rows, and refuses to write a row for another company.

    FORCE applies the policy to the table's owner too, which is the role the app uses.
    The inner SELECTs make PostgreSQL read each setting once per query, not once per row.
    """
    rule = f"({column} = (SELECT app_company_id())) OR (SELECT app_all_companies())"
    return migrations.RunSQL(
        f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_company ON {table} USING ({rule}) WITH CHECK ({rule});
        """,
        f"""
        DROP POLICY own_company ON {table};
        ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;
        ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;
        """,
    )


def same_company(
    table: str, column: str, target: str, *, on_delete: str = "NO ACTION"
) -> migrations.RunSQL:
    """A foreign key that includes the company.

    A plain foreign key would let a check-out of one company point at another company's
    asset. With this one, PostgreSQL refuses it. The target needs a unique
    (company_id, id), which `unique_with_company` adds.
    """
    name = f"{table}_{column}_same_company"
    return migrations.RunSQL(
        f"""
        ALTER TABLE {table} ADD CONSTRAINT {name}
            FOREIGN KEY (company_id, {column}) REFERENCES {target} (company_id, id)
            ON DELETE {on_delete} DEFERRABLE INITIALLY DEFERRED;
        """,
        f"ALTER TABLE {table} DROP CONSTRAINT {name};",
    )


def unique_with_company(table: str) -> migrations.RunSQL:
    name = f"{table}_company_and_id"
    return migrations.RunSQL(
        f"ALTER TABLE {table} ADD CONSTRAINT {name} UNIQUE (company_id, id);",
        f"ALTER TABLE {table} DROP CONSTRAINT {name};",
    )
