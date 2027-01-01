"""The Excel file for the accountant."""

from io import BytesIO
from zoneinfo import ZoneInfo

import pandas as pd
from django.utils import timezone
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.worksheet import Worksheet

from rentals.models import Shop, shop_of
from rentals.prices import Bill

from .gst import Month, Table, all_advances, all_invoices, tables_of, total_of
from .workbook import WALL, add_sheet

MONEY = "#,##0.00"
NOTES = [
    "Please look at this before you file anything. Kitroom sends nothing to the tax office.",
    "The next sheets are the tables of GSTR-1, with the names and columns of the offline tool from"
    " the GST portal. An empty one has nothing to declare.",
    "at and atadj: GST on a service is due when the money comes in. When someone pays in one month"
    " and picks up in the next, the first month has it in at, and the second one in atadj."
    " A deposit isn't a price, so it's never in there.",
    "9973 is the code for renting things out. Its four digits are enough for up to ₹5 crore a year."
    " Above that, it takes six.",
    "What customers paid for damage isn't here, because Kitroom takes it as compensation, without"
    " GST. Please check that this is right for the shop.",
]


def write_gst_workbook(month: Month) -> bytes:
    file = BytesIO()
    with pd.ExcelWriter(file, engine="openpyxl") as writer:
        overview = writer.book.create_sheet("Overview")
        overview_sheet(overview, month, shop_of(month.company))
        for name, table in tables_of(month).items():
            put_table(writer, name, table)
        put_table(writer, "All invoices", all_invoices(month))
        put_table(writer, "Paid ahead", all_advances(month))
    return file.getvalue()


def name_of(month: Month) -> str:
    return f"GST {month.first_day:%B %Y}.xlsx"


def put_table(writer: pd.ExcelWriter, name: str, table: Table) -> None:
    frame = pd.DataFrame(table.rows, columns=table.columns)
    amounts = [
        column
        for column in table.columns
        if frame[column].dtype == "float64" and column not in ("Rate", "Cess Amount")
    ]
    add_sheet(writer, name, frame, dict.fromkeys(amounts, MONEY))


def overview_sheet(sheet: Worksheet, month: Month, shop: Shop) -> None:
    """What goes into GSTR-3B, and how to read the rest."""
    ahead = total_of(part for _, part in month.came_in_ahead)
    before = total_of(part for _, part in month.used_up)
    made = timezone.localtime(timezone=ZoneInfo(shop.company.timezone))
    sheet.append([f"GST for {month.first_day:%B %Y}"])
    sheet.append([shop.legal_name or shop.company.name, shop.gstin and f"GSTIN {shop.gstin}"])
    sheet.append([f"Made on {made:%-d %B %Y at %H:%M}"])
    sheet.append([])
    sheet.append(["For GSTR-3B, table 3.1(a)", "Without tax", "IGST", "CGST", "SGST"])
    heading = sheet.max_row
    sheet.append(amounts_of(f"{len(month.numbers)} invoices", month.sold()))
    sheet.append(amounts_of("Paid ahead, for rentals that start later", ahead))
    sheet.append(amounts_of("Paid ahead before, so it's declared already", before, sign=-1))
    sheet.append(amounts_of("Together", month.to_declare))
    last = sheet.max_row
    sheet.append([])
    for note in NOTES:
        sheet.append([note])
        row = sheet.max_row
        sheet.merge_cells(start_row=row, end_row=row, start_column=1, end_column=5)
        sheet.cell(row, 1).alignment = Alignment(wrap_text=True, vertical="top")
        sheet.row_dimensions[row].height = 16 * (1 + len(note) // 95)
    sheet.cell(1, 1).font = Font(name="Calibri", bold=True, size=16, color=WALL)
    for row in (heading, last):
        for cell in sheet[row]:
            cell.font = Font(name="Calibri", bold=True)
    for cell in sheet[heading][1:]:
        cell.alignment = Alignment(horizontal="right")
    for cells in sheet.iter_rows(min_row=heading + 1, max_row=last, min_col=2, max_col=5):
        for cell in cells:
            cell.number_format = MONEY
    sheet.column_dimensions["A"].width = 46
    for letter in "BCDE":
        sheet.column_dimensions[letter].width = 16
    sheet.page_setup.orientation = "landscape"


def amounts_of(name: str, bill: Bill, sign: int = 1) -> list[object]:
    gst = bill.gst
    amounts = (bill.amount, gst.igst, gst.cgst, gst.sgst)
    return [name, *(sign * amount / 100 for amount in amounts)]
