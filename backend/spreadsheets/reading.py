"""Understands the lists that people have already.

Nobody made them for a computer. Above the headings, there's the name of the shop. A heading is
"Rent / Day (₹)", a price is "1,500/-", and "CAMERAS" stands in a row of its own, above the cameras.
So this makes sense of what's there, and says which columns it couldn't use.
"""

import csv
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from io import BytesIO, StringIO
from typing import NamedTuple
from zipfile import ZipFile

import openpyxl

from common.errors import DomainError
from core.shapes import WORDS
from rentals.prices import GST_RATES

MAX_ROWS = 5000
MOST_COLUMNS = 50
# Some sheets have thousands of empty rows at the end, which only have a color.
MOST_ROWS_SEEN = 50_000
# An .xlsx file is a zip archive, and a tiny one can unpack to gigabytes.
MOST_UNPACKED = 100 * 1024 * 1024
# Above the headings. Most lists have none, and some have a letterhead.
MOST_ROWS_ABOVE = 10
WITHOUT_CATEGORY = "Equipment"

# What people call it, without words such as "per" and "in". If two of them are there, the first
# one counts.
HEADINGS = {
    "name": [
        "name",
        "item name",
        "equipment name",
        "product name",
        "item",
        "product",
        "equipment",
        "model",
        "particulars",
        "description",
    ],
    "brand": ["brand", "make", "manufacturer"],
    "category": ["category", "type", "group", "kind"],
    "quantity": ["quantity", "qty", "nos", "pcs", "pieces", "units", "count", "stock"],
    "asset_tag": ["asset tag", "tag", "asset id", "asset code", "item code", "code", "sku", "id"],
    "serial_number": ["serial number", "serial no", "serial"],
    "purchase_date": ["purchase date", "date purchase", "purchased on", "bought on", "purchased"],
    "location": ["location", "place", "kept at", "shelf", "rack"],
    "price_per_day": [
        "price day",
        "rent day",
        "rate day",
        "daily price",
        "daily rent",
        "daily rate",
        "day price",
        "day rent",
        "day rate",
        "1 day",
        "day",
        "rent",
        "rental",
        "rate",
        "price",
    ],
    "price_per_week": [
        "price week",
        "rent week",
        "rate week",
        "weekly price",
        "weekly rent",
        "weekly rate",
        "7 days",
        "week",
    ],
    "deposit": ["deposit", "security deposit", "security"],
    "worth": ["worth", "value", "replacement value", "replacement cost", "new price", "mrp"],
    "gst": ["gst", "gst rate", "tax"],
}
FILLERS = {"a", "an", "the", "per", "in", "of", "for", "rs", "inr"}
NOTHING = {"", "-", "\u2013", "na", "n/a", "nil", "none"}
SUMS = {"total", "grand total", "sub total", "subtotal"}
DATES = [
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d.%m.%y",
    "%d %b %Y",
]
MOST_OF_ONE = 500
# One crore rupees a day. Nobody pays that, but everyone hits a key too often sometimes.
MOST_MONEY = 1_00_00_000


# The number of a row, and what's in its columns.
type Line = tuple[int, dict[str, str]]


class FileNotReadable(DomainError):
    status = 400
    code = "file_not_readable"


class Problem(NamedTuple):
    row: int
    column: str
    message: str


@dataclass
class Row:
    """One line of the list. Amounts are in paise, as everywhere."""

    number: int  # As the spreadsheet counts them.
    name: str
    category: str = WITHOUT_CATEGORY
    quantity: int = 1
    asset_tag: str = ""
    serial_number: str = ""
    location: str = ""
    purchase_date: date | None = None
    price_per_day: int | None = None
    price_per_week: int | None = None
    deposit: int | None = None
    worth: int | None = None
    gst: int | None = None


@dataclass
class Table:
    rows: list[Row] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    # Headings that mean nothing to us, such as "Remarks".
    not_used: list[str] = field(default_factory=list)


def read_table(content: bytes, file_name: str) -> Table:
    cells = excel(content) if file_name.lower().endswith(".xlsx") else text(content)
    top, columns = find_headings(cells)
    lines = [(top + 2 + index, line) for index, line in enumerate(cells[top + 1 :])]
    # Many lists count their rows, and call that "Serial no".
    if "serial_number" in columns and only_counts(
        [line[columns["serial_number"]] for _, line in lines]
    ):
        del columns["serial_number"]
    filled = [
        (number, {name: line[column] for name, column in columns.items()}) for number, line in lines
    ]
    filled = [
        (number, line)
        for number, line in filled
        if any(line.values()) and plain(line["name"]) not in SUMS
    ]
    if len(filled) > MAX_ROWS:
        raise FileNotReadable(f"One file can have at most {MAX_ROWS} rows. Split it up.")
    headings = [(index, heading) for index, heading in enumerate(cells[top]) if heading]
    not_used = [heading for index, heading in headings if index not in columns.values()]
    table = Table(not_used=not_used)
    for number, line in with_categories(filled):
        table.rows.append(read_row(number, line, table.problems))
    return table


# --- Cells ----------------------------------------------------------------------------------


def excel(content: bytes) -> list[list[str]]:
    """The first sheet. Formulas count as what they came out as."""
    try:
        with ZipFile(BytesIO(content)) as packed:
            if sum(part.file_size for part in packed.infolist()) > MOST_UNPACKED:
                raise ValueError("it's too large")
        book = openpyxl.load_workbook(BytesIO(content), read_only=True, data_only=True)
        sheet = book.worksheets[0]
        found = sheet.iter_rows(max_row=MOST_ROWS_SEEN, max_col=MOST_COLUMNS, values_only=True)
        lines = [[words_of(cell) for cell in line] for line in found]
    except Exception as error:  # The parser raises many kinds of errors for a broken file.
        raise FileNotReadable("This doesn't look like an .xlsx or .csv file.") from error
    return even(lines)


def text(content: bytes) -> list[list[str]]:
    for encoding in ("utf-8-sig", "cp1252"):  # Excel on Windows still writes the second one.
        try:
            written = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise FileNotReadable("This doesn't look like an .xlsx or .csv file.")
    try:
        dialect: type[csv.Dialect] | str = csv.Sniffer().sniff(written[:5000], ",;\t")
    except csv.Error:
        dialect = "excel"
    try:
        lines = list(csv.reader(StringIO(written), dialect))
    except csv.Error as error:
        raise FileNotReadable("This doesn't look like an .xlsx or .csv file.") from error
    return even([[words_of(cell) for cell in line] for line in lines])


def even(lines: list[list[str]]) -> list[list[str]]:
    longest = max(map(len, lines), default=0)
    return [line + [""] * (longest - len(line)) for line in lines]


def words_of(cell: object) -> str:
    """What someone sees in it. The tag "007" stays as it is, and a 7.0 is a 7."""
    if cell is None:
        return ""
    if isinstance(cell, float) and cell.is_integer():
        return str(int(cell))
    if isinstance(cell, datetime):
        return cell.date().isoformat()
    return " ".join(str(cell).split())


# --- Headings -------------------------------------------------------------------------------


def find_headings(cells: list[list[str]]) -> tuple[int, dict[str, int]]:
    """The row in which most cells are words that we know. Not always the first one."""
    found = [(row, columns_of(line)) for row, line in enumerate(cells[:MOST_ROWS_ABOVE])]
    usable = [(row, columns) for row, columns in found if "name" in columns]
    if not usable:
        raise FileNotReadable('Which column has the names? Its heading should be "Name".')
    return max(usable, key=lambda one: len(one[1]))


def columns_of(headings: Sequence[str]) -> dict[str, int]:
    known = [plain(heading) for heading in headings]
    found = {}
    for name, aliases in HEADINGS.items():
        for alias in aliases:
            if alias in known:
                found[name] = known.index(alias)
                break
    return found


def plain(heading: str) -> str:
    """ "Rent / Day (₹)" and "rent per day" are the same."""
    words = re.sub(r"[^a-z0-9]+", " ", heading.lower()).split()
    return " ".join(word for word in words if word not in FILLERS)


def only_counts(cells: Sequence[str]) -> bool:
    filled = [cell for cell in cells if cell]
    return bool(filled) and filled == [str(number) for number in range(1, len(filled) + 1)]


def with_categories(lines: list[Line]) -> Iterator[Line]:
    """An empty category means the one above, as in merged cells. In a list without that column,
    a row that's only a word such as "LIGHTS" is the category of everything below it."""
    above = WITHOUT_CATEGORY
    has_column = any("category" in line for _, line in lines)
    for number, line in lines:
        alone = [name for name, cell in line.items() if cell] == ["name"]
        if not has_column and alone and len(line) > 1 and sounds_like_many(line["name"]):
            above = line["name"].title() if line["name"].isupper() else line["name"]
            continue
        above = line.get("category") or above
        yield number, line | {"category": above}


def sounds_like_many(name: str) -> bool:
    """ "LIGHTS" and "Lenses", but not "Ring light"."""
    last = name.lower().split()[-1]
    known = {word for words in WORDS.values() for word in words}
    return name.isupper() or (last.endswith("s") and last.removesuffix("s") in known)


# --- Rows -----------------------------------------------------------------------------------


def read_row(number: int, line: dict[str, str], problems: list[Problem]) -> Row:
    """What can't be understood is reported, and left out of the row."""

    def read[T](column: str, understand: Callable[[str], T], message: str) -> T | None:
        cell = line.get(column, "")
        if cell.lower() in NOTHING:
            return None
        try:
            return understand(cell)
        except ValueError:
            problems.append(Problem(number, column, message))
            return None

    def money(column: str) -> int | None:
        return read(column, amount_in, "Use an amount, such as 1500.")

    quantity = read("quantity", quantity_in, f"Use a whole number, up to {MOST_OF_ONE}.")
    name, brand = line["name"], line.get("brand", "")
    row = Row(
        number=number,
        name=f"{brand} {name}" if name and brand.lower() not in name.lower() else name,
        category=line["category"],
        quantity=quantity or 1,
        asset_tag=line.get("asset_tag", ""),
        serial_number=line.get("serial_number", ""),
        location=line.get("location", ""),
        purchase_date=read("purchase_date", date_in, "Use a date such as 30/04/2025."),
        price_per_day=money("price_per_day") or None,
        price_per_week=money("price_per_week") or None,
        deposit=money("deposit"),
        worth=money("worth") or None,
        gst=read("gst", rate_in, "GST is 0, 5, 18 or 40 percent."),
    )
    limits = {"name": 120, "category": 60, "asset_tag": 32, "serial_number": 64, "location": 120}
    for column, limit in limits.items():
        if len(getattr(row, column)) > limit:
            problems.append(Problem(number, column, f"Use at most {limit} characters."))
    if not row.name:
        problems.append(Problem(number, "name", "This can't be empty."))
    if row.quantity > 1 and (row.asset_tag or row.serial_number):
        column = "asset_tag" if row.asset_tag else "serial_number"
        problems.append(Problem(number, column, "Only one item can have it. Use a row for each."))
    if row.price_per_day is None and (row.price_per_week or row.deposit):
        problems.append(Problem(number, "price_per_day", "What does a day cost?"))
    return row


def amount_in(cell: str) -> int:
    """In paise. "Rs. 1,500/-" is how people here write it."""
    clean = re.sub(r"rs\.?|inr|₹|,|\s", "", cell.lower())
    found = re.fullmatch(r"(\d+(?:\.\d{1,2})?)(?:/?-|/day|perday|/week|perweek)?", clean)
    if not found or float(found[1]) > MOST_MONEY:
        raise ValueError(cell)
    return round(float(found[1]) * 100)


def quantity_in(cell: str) -> int:
    quantity = int(re.sub(r"(?i)\s*(nos|pcs|pieces|units)?\.?$", "", cell))
    if not 1 <= quantity <= MOST_OF_ONE:
        raise ValueError(cell)
    return quantity


def rate_in(cell: str) -> int:
    """Excel saves a cell with 18% in it as 0.18."""
    number = float(cell.rstrip("% "))
    rate = round(number * 100) if 0 < number < 1 else round(number)
    if rate not in GST_RATES:
        raise ValueError(cell)
    return rate


def date_in(cell: str) -> date:
    """The day comes first, as people here write it."""
    for written in DATES:
        try:
            return datetime.strptime(cell, written).date()
        except ValueError:
            continue
    raise ValueError(cell)
