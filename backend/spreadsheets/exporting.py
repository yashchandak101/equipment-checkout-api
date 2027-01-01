"""All equipment as a file, with the headings that the import reads too."""

from datetime import date
from io import BytesIO

import pandas as pd
from django.db.models import QuerySet

from core.models import Asset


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
