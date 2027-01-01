"""The Excel file. Its charts are real ones, so people can change them and paste them elsewhere."""

from io import BytesIO
from typing import Any

import pandas as pd
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import ColorScaleRule, DataBarRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties
from openpyxl.worksheet.worksheet import Worksheet

from companies.models import Company
from spreadsheets.exporting import without_formulas

from . import numbers
from .numbers import Period

WALL, PALE_WALL, LATE = "174B46", "7FB0A8", "A93415"
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
PERCENT = "0%"
# As people in India write it: ₹1,25,000 and not ₹125,000.
RUPEES = r'[>=10000000]"₹"##\,##\,##\,##0;[>=100000]"₹"##\,##\,##0;"₹"##,##0'


def write_workbook(company: Company, period: Period, *, with_income: bool) -> bytes:
    file = BytesIO()
    with pd.ExcelWriter(file, engine="openpyxl") as writer:
        months_sheet(writer, numbers.months(company), with_income=with_income)
        items = numbers.use_of_items(company, period)
        categories_sheet(writer, numbers.by_category(items))
        items_sheet(writer, items, company.timezone)
        hours_sheet(writer, numbers.busy_hours(company, period))
        if with_income:
            products_sheet(writer, numbers.products(company, period))
            kits = numbers.kits(company, period)
            if len(kits):
                kits_sheet(writer, kits)
    return file.getvalue()


def months_sheet(writer: Any, months: pd.DataFrame, *, with_income: bool) -> None:
    table = pd.DataFrame(
        {
            "Month": months["month"].dt.strftime("%B %Y"),
            "Taken": months["taken"],
            "Brought back": months["returned"],
            "Late": months["late"],
            "Late, in percent": (months["late"] / months["returned"]).fillna(0),
        }
    )
    if with_income:
        table["Rent"] = months["rent"] / 100
        table["Fees"] = months["fees"] / 100
    sheet = add_sheet(
        writer,
        "Month by month",
        table,
        {"Late, in percent": PERCENT, "Rent": RUPEES, "Fees": RUPEES},
    )
    if len(table) > 1:
        late = LineChart()
        late.y_axis.scaling.min = 0
        put_chart(sheet, late, "Late, in percent", "Brought back late", LATE, "I2")
        if with_income:
            put_chart(sheet, BarChart(), "Rent", "Rent", WALL, "I18")


def categories_sheet(writer: Any, categories: pd.DataFrame) -> None:
    table = categories[["category", "items", "checkouts", "share"]].set_axis(
        ["Category", "Items", "Taken", "In use, of the time"], axis=1
    )
    sheet = add_sheet(writer, "Categories", table, {"In use, of the time": PERCENT})
    if len(table):
        chart = BarChart()
        chart.type = "bar"
        chart.x_axis.scaling.orientation = "maxMin"  # The first one on top, as in the table.
        put_chart(sheet, chart, "In use, of the time", "In use, of the time", WALL, "F2")


def items_sheet(writer: Any, items: pd.DataFrame, zone: str) -> None:
    table = pd.DataFrame(
        {
            "Tag": items["asset_tag"],
            "Name": items["name"],
            "Category": items["category"],
            "Taken": items["checkouts"],
            "In use, of the time": items["share"],
            "Last used": items["last_used"].dt.tz_convert(zone).dt.date,
        }
    ).sort_values(["In use, of the time", "Tag"], ascending=[False, True])
    sheet = add_sheet(writer, "Items", table, {"In use, of the time": PERCENT})
    sheet.auto_filter.ref = sheet.dimensions
    if len(table):
        bars = DataBarRule("num", 0, "num", 1, color=WALL)
        sheet.conditional_formatting.add(f"E2:E{len(table) + 1}", bars)


def hours_sheet(writer: Any, hours: pd.DataFrame) -> None:
    hours = hours.assign(both=hours["taken"] + hours["returned"])
    table = hours.pivot_table(index="hour", columns="weekday", values="both", aggfunc="sum")
    table = table.reindex(index=range(24), columns=range(1, 8)).fillna(0).astype(int)
    table.columns = pd.Index(WEEKDAYS)
    table.insert(0, "Hour", [f"{hour:02}:00" for hour in range(24)])
    sheet = add_sheet(writer, "Busy hours", table, {})
    scale = ColorScaleRule(
        start_type="num", start_value=0, start_color="FFFFFF", end_type="max", end_color=PALE_WALL
    )
    sheet.conditional_formatting.add("B2:H25", scale)


def products_sheet(writer: Any, products: pd.DataFrame) -> None:
    table = products[["product", "items", "rentals", "rent", "days_all_out"]].set_axis(
        ["Product", "Items", "Rentals", "Rent", "Days with none left"], axis=1
    )
    table["Rent"] /= 100
    add_sheet(writer, "Products", table, {"Rent": RUPEES})


def kits_sheet(writer: Any, kits: pd.DataFrame) -> None:
    """The products have this rent too, so nobody should add up both sheets."""
    table = kits.set_axis(["Kit", "Rentals", "Rent, also in Products"], axis=1)
    table["Rent, also in Products"] /= 100
    add_sheet(writer, "Kits", table, {"Rent, also in Products": RUPEES})


def add_sheet(writer: Any, name: str, table: pd.DataFrame, formats: dict[str, str]) -> Worksheet:
    types = table.dtypes
    table = table.map(without_formulas)
    table.to_excel(writer, sheet_name=name, index=False)
    sheet: Worksheet = writer.sheets[name]
    sheet.freeze_panes = "A2"
    # On paper: as wide as one page, and the headings on every page.
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    sheet.print_title_rows = "1:1"
    for number, column in enumerate(table.columns, 1):
        letter = get_column_letter(number)
        longest = max([len(column), *table[column].astype(str).str.len().clip(upper=42)], default=9)
        sheet.column_dimensions[letter].width = longest + 3
        heading = sheet.cell(1, number)
        heading.fill = PatternFill("solid", fgColor=WALL)
        heading.font = Font(name="Calibri", bold=True, color="FFFFFF")
        is_number = pd.api.types.is_numeric_dtype(types[column])
        heading.alignment = Alignment(horizontal="right" if is_number else "left")
        if column in formats:
            for row in range(2, len(table) + 2):
                sheet.cell(row, number).number_format = formats[column]
    return sheet


def put_chart(
    sheet: Worksheet, chart: BarChart | LineChart, column: str, title: str, color: str, place: str
) -> None:
    number = next(cell.column for cell in sheet[1] if cell.value == column)
    last = sheet.max_row
    chart.add_data(Reference(sheet, min_col=number, min_row=1, max_row=last), titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=last))
    chart.title = title
    chart.legend = None  # There's one series, and the title says what it is.
    chart.x_axis.delete = chart.y_axis.delete = False
    chart.width, chart.height = 18, 7.5
    look = chart.series[0].graphicalProperties
    if isinstance(chart, LineChart):
        chart.series[0].smooth = False
        look.line.solidFill = color
    else:
        look.solidFill = color
        chart.gapWidth = 60
    sheet.add_chart(chart, place)
