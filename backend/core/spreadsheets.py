"""Adding equipment from an Excel or CSV file, and getting it back out.

A company's first import is thousands of rows from a sheet that people typed by hand. So
every problem is reported with its row number, and nothing is saved until all rows are fine.
"""

from datetime import date
from io import BytesIO
from typing import Any, NamedTuple

import pandas as pd
from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from django.utils.text import slugify

from common.errors import DomainError
from companies.access import Access
from events.models import Event
from events.services import new_event, record

from .models import Asset, Category, Location
from .shapes import shape_for

MAX_ROWS = 5000
REQUIRED = ["asset_tag", "name", "category", "purchase_date"]
OPTIONAL = ["location", "serial_number"]
COLUMNS = [*REQUIRED, *OPTIONAL]


class FileNotReadable(DomainError):
    status = 400
    code = "file_not_readable"


class Problem(NamedTuple):
    row: int
    column: str
    message: str


def read_table(content: bytes, file_name: str) -> pd.DataFrame:
    """Every cell as text. Guessing types would turn the tag "007" into 7."""
    options: dict[str, Any] = {"dtype": str, "keep_default_na": False, "nrows": MAX_ROWS + 1}
    try:
        if file_name.lower().endswith(".xlsx"):
            table = pd.read_excel(BytesIO(content), engine="openpyxl", **options)
        else:
            table = pd.read_csv(BytesIO(content), encoding="utf-8-sig", **options)
    except Exception as error:  # The parsers raise many kinds of errors for a broken file.
        raise FileNotReadable("This doesn't look like an .xlsx or .csv file.") from error
    table.columns = [str(name).strip().lower().replace(" ", "_") for name in table.columns]
    missing = [name for name in REQUIRED if name not in table.columns]
    if missing:
        raise FileNotReadable(f"These columns are missing: {', '.join(missing)}.")
    if len(table) > MAX_ROWS:
        raise FileNotReadable(f"One file can have at most {MAX_ROWS} rows. Split it up.")
    table = table.reindex(columns=COLUMNS, fill_value="").fillna("").astype(str)
    return table.apply(lambda column: column.str.strip())


def problems_in(table: pd.DataFrame, taken: set[str]) -> list[Problem]:
    """Checks whole columns at once, which stays fast for thousands of rows."""
    found: list[Problem] = []

    def report(wrong: pd.Series, column: str, message: str) -> None:
        # The first row of data is row 2 in a spreadsheet, under the headings.
        found.extend(Problem(int(index) + 2, column, message) for index in table.index[wrong])

    for column in REQUIRED:
        report(table[column] == "", column, "This can't be empty.")
    for column, limit in {"asset_tag": 32, "name": 120, "serial_number": 64}.items():
        report(table[column].str.len() > limit, column, f"Use at most {limit} characters.")
    has_tag = table["asset_tag"] != ""
    report(has_tag & table["asset_tag"].duplicated(), "asset_tag", "This tag is in the file twice.")
    report(table["asset_tag"].isin(taken), "asset_tag", "Another asset already has this tag.")
    dates = pd.to_datetime(table["purchase_date"], errors="coerce", format="ISO8601")
    report((table["purchase_date"] != "") & dates.isna(), "purchase_date", "Use YYYY-MM-DD.")
    return sorted(found)


def import_assets(access: Access, table: pd.DataFrame) -> tuple[int, list[Problem]]:
    """Saves every row, or none of them. New categories and locations are added on the way."""
    company_id = access.company_id
    tags = set(table["asset_tag"])
    taken = set(
        Asset.objects.filter(company_id=company_id, asset_tag__in=tags).values_list(
            "asset_tag", flat=True
        )
    )
    if problems := problems_in(table, taken):
        return 0, problems

    dates = pd.to_datetime(table["purchase_date"], format="ISO8601").dt.date
    rows: list[Any] = table.to_dict("records")
    try:
        with transaction.atomic():
            categories = add_missing_categories(company_id, set(table["category"]))
            locations = add_missing_locations(company_id, set(table["location"]) - {""})
            assets = [
                Asset(
                    company_id=company_id,
                    asset_tag=row["asset_tag"],
                    name=row["name"],
                    category=categories[slugify(row["category"])[:60]],
                    location=locations.get(row["location"]),
                    serial_number=row["serial_number"],
                    purchase_date=purchased,
                )
                for row, purchased in zip(rows, dates, strict=True)
            ]
            Asset.objects.bulk_create(assets)
            data = {"assets": len(assets)}
            record([new_event(Event.Type.ASSETS_IMPORTED, company_id, data, access.person)])
    except IntegrityError:
        # Someone added one of these tags while we were checking. Look again.
        return import_assets(access, table)
    return len(assets), []


def add_missing_categories(company_id: int, names: set[str]) -> dict[str, Category]:
    Category.objects.bulk_create(
        [
            Category(
                company_id=company_id,
                name=name[:60],
                slug=slugify(name)[:60],
                shape=shape_for(name),
            )
            for name in names
        ],
        ignore_conflicts=True,
    )
    return {c.slug: c for c in Category.objects.filter(company_id=company_id)}


def add_missing_locations(company_id: int, names: set[str]) -> dict[str, Location]:
    Location.objects.bulk_create(
        [Location(company_id=company_id, name=name[:120]) for name in names], ignore_conflicts=True
    )
    return {place.name: place for place in Location.objects.filter(company_id=company_id)}


def without_formulas(value: object) -> object:
    """Stops a name such as `=HYPERLINK(...)` from running when someone opens the file."""
    is_formula = isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r"))
    return f"'{value}" if is_formula else value


def export_assets(assets: QuerySet[Asset], file_type: str) -> bytes:
    fields = {
        "asset_tag": "asset_tag",
        "name": "name",
        "category__name": "category",
        "purchase_date": "purchase_date",
        "location__name": "location",
        "serial_number": "serial_number",
        "status": "status",
    }
    table = pd.DataFrame(assets.values_list(*fields), columns=list(fields.values())).fillna("")
    table = table.map(lambda v: v.isoformat() if isinstance(v, date) else without_formulas(v))
    out = BytesIO()
    if file_type == "xlsx":
        with pd.ExcelWriter(out, engine="openpyxl") as writer:
            table.to_excel(writer, sheet_name="Equipment", index=False)
            sheet = writer.sheets["Equipment"]
            sheet.freeze_panes = "A2"
            for number, name in enumerate(table.columns):
                longest = max([len(name), *table[name].astype(str).str.len()], default=10)
                sheet.column_dimensions[chr(65 + number)].width = min(longest + 2, 50)
    else:
        table.to_csv(out, index=False, encoding="utf-8")
    return out.getvalue()
