"""What a shop tells the tax office every month.

These are the tables of GSTR-1, with the names and columns of the government's own offline tool. The
numbers come from the invoices. Those never change, so a month is still the same in ten years.

It's for an accountant, who looks at it before anything is sent. Kitroom sends nothing by itself.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from functools import cached_property
from typing import NamedTuple
from zoneinfo import ZoneInfo

from django.db.models import QuerySet, Sum

from companies.models import Company
from money.models import Account, Invoice, Posting
from rentals.models import USUAL_GST, Rental
from rentals.prices import Bill, Gst, Taxed, split
from rentals.states import State, place_of_supply

from .numbers import Period, whole_month

# Renting things out, without someone to operate them.
SAC = "9973"
SAC_NAME = "Leasing or rental services without operator"
# Since August 2024. To someone in another state without a GST number, an invoice for more than
# this is in a table of its own.
LARGE = 1_00_000_00
STATES = {state.label: state for state in State}


class Sale(NamedTuple):
    """Everything with one rate of GST on one invoice."""

    number: str
    day: date
    reference: str
    customer: str
    gstin: str
    state: State
    # Is the customer in another state than the shop?
    is_far: bool
    # Of the whole invoice, and not only of this rate.
    total: int
    rounding: int
    taxed: Taxed


class Advance(NamedTuple):
    """A rental that was paid, at least in part, before anyone had picked it up."""

    reference: str
    customer: str
    state: State
    status: str
    # Without the deposit, which isn't a price for anything.
    at_start: Bill
    at_end: Bill


@dataclass(frozen=True)
class Month:
    company: Company
    first_day: date
    # Of every invoice, also of one that's for nothing because of a discount.
    numbers: list[str]
    sales: list[Sale]
    advances: list[Advance]

    def sold(self, *, to_companies: bool | None = None) -> Bill:
        """All invoices together, or only the ones to companies, or only the others."""
        return total_of(
            sale.taxed
            for sale in self.sales
            if to_companies is None or bool(sale.gstin) == to_companies
        )

    @cached_property
    def came_in_ahead(self) -> list[tuple[State, Taxed]]:
        """GST on money that's paid ahead is due in the month when it comes in."""
        return [
            (one.state, part)
            for one in self.advances
            for part in minus(one.at_end, one.at_start).parts
        ]

    @cached_property
    def used_up(self) -> list[tuple[State, Taxed]]:
        """It was due in an earlier month. Now there's an invoice, or the money went back."""
        return [
            (one.state, part)
            for one in self.advances
            for part in minus(one.at_start, one.at_end).parts
        ]

    @property
    def to_declare(self) -> Bill:
        """For GSTR-3B: what was sold, and what was paid ahead, without what's declared already."""
        ahead = [part for _, part in self.came_in_ahead]
        before = [negative(part) for _, part in self.used_up]
        return total_of([*self.sold().parts, *ahead, *before])


def month_of(company: Company, first_day: date) -> Month:
    period = whole_month(company, first_day)
    invoices = list(invoices_in(company, period))
    return Month(
        company=company,
        first_day=first_day,
        numbers=[str(invoice) for invoice in invoices],
        sales=list(sales_on(invoices, ZoneInfo(company.timezone))),
        advances=list(advances_in(company, period)),
    )


# --- Invoices -------------------------------------------------------------------------------


def invoices_in(company: Company, period: Period) -> QuerySet[Invoice]:
    """A shop that had no GST number on that day didn't charge any, so it has nothing to tell."""
    invoices = Invoice.objects.filter(
        company=company, created_at__gte=period.start, created_at__lt=period.end
    )
    return invoices.exclude(content__seller__gstin="").order_by("year", "number")


def sales_on(invoices: Iterable[Invoice], zone: ZoneInfo) -> Iterator[Sale]:
    for invoice in invoices:
        content = invoice.content
        buyer = content["buyer"]
        for taxed in bill_on(invoice).parts:
            yield Sale(
                number=str(invoice),
                day=invoice.created_at.astimezone(zone).date(),
                reference=content["reference"],
                customer=buyer["name"],
                gstin=buyer["gstin"],
                state=STATES[buyer["state"]],
                is_far=buyer["state"] != content["seller"]["state"],
                total=content["total"],
                rounding=content.get("rounding", 0),
                taxed=taxed,
            )


def bill_on(invoice: Invoice) -> Bill:
    content = invoice.content
    if "taxes" in content:
        return Bill.from_data(content["taxes"], content.get("rounding", 0))
    # From before products had their own rates.
    gst = Gst(content["cgst"], content["sgst"], content["igst"])
    return Bill((Taxed(USUAL_GST if gst.total else 0, content["amount"], gst),))


# --- Money that came before the invoice -----------------------------------------------------


def advances_in(company: Company, period: Period) -> Iterator[Advance]:
    before = paid_ahead(company, period.start)
    after = paid_ahead(company, period.end)
    rentals = Rental.objects.select_related("customer").prefetch_related("invoices")
    for rental in rentals.filter(pk__in={*before, *after}).order_by("pk"):
        agreed = agreed_on(rental)
        if agreed.gst.total == 0:
            continue
        yield Advance(
            reference=rental.reference,
            customer=rental.customer.full_name,
            state=State(rental.customer.state),
            status=rental.get_status_display(),
            at_start=part_of(agreed, before.get(rental.pk, 0)),
            at_end=part_of(agreed, after.get(rental.pk, 0)),
        )


def paid_ahead(company: Company, moment: datetime) -> dict[int, int]:
    """What customers had paid by then for rentals that hadn't started, with the deposits. The books
    know it for every moment."""
    postings = Posting.objects.filter(
        company=company,
        account=Account.ADVANCES,
        entry__created_at__lt=moment,
        entry__rental__isnull=False,
    )
    rows = postings.order_by().values_list("entry__rental").annotate(amount=-Sum("amount"))
    return dict(rows.filter(amount__gt=0))


def agreed_on(rental: Rental) -> Bill:
    """The rent before they picked it up. If they kept it for longer later, that isn't in here."""
    if rental.handed_over_at:
        first = min(rental.invoices.all(), key=lambda invoice: invoice.pk, default=None)
        if first:
            return bill_on(first)
    return rental.bill


def part_of(agreed: Bill, paid: int) -> Bill:
    """What a payment is for. The rent comes first, and only the rest of it is for the deposit."""
    gross = min(paid, agreed.total)
    shares = split(gross, [part.amount + part.gst.total for part in agreed.parts])
    parts = []
    for part, share in zip(agreed.parts, shares, strict=True):
        amount = (share * 100 + (100 + part.percent) // 2) // (100 + part.percent)
        tax = share - amount
        is_near = part.gst.igst == 0
        half = tax // 2
        gst = Gst(cgst=half, sgst=tax - half) if is_near else Gst(igst=tax)
        parts.append(Taxed(part.percent, amount, gst))
    return Bill(tuple(part for part in parts if part.amount))


# --- Adding up ------------------------------------------------------------------------------


def total_of(taxed: Iterable[Taxed]) -> Bill:
    """One part for each rate."""
    found: dict[int, list[Taxed]] = defaultdict(list)
    for part in taxed:
        found[part.percent].append(part)
    return Bill(
        tuple(
            Taxed(percent, sum(part.amount for part in parts), Bill(tuple(parts)).gst)
            for percent, parts in sorted(found.items(), reverse=True)
        )
    )


def negative(part: Taxed) -> Taxed:
    gst = part.gst
    return Taxed(part.percent, -part.amount, Gst(-gst.cgst, -gst.sgst, -gst.igst))


def minus(more: Bill, less: Bill) -> Bill:
    """What's left of each rate, if anything is. Both are about the same rental."""
    gone = Bill(tuple(negative(part) for part in less.parts))
    left = total_of([*more.parts, *gone.parts])
    return Bill(tuple(part for part in left.parts if part.amount > 0))


# --- The tables of GSTR-1 -------------------------------------------------------------------

type Row = list[object]


class Table(NamedTuple):
    columns: list[str]
    rows: list[Row]


def tables_of(month: Month) -> Mapping[str, Table]:
    """Under the names that the sheets have in the offline tool."""
    taxed = [sale for sale in month.sales if sale.taxed.percent]
    to_companies = [sale for sale in taxed if sale.gstin]
    to_others = [sale for sale in taxed if not sale.gstin]
    large = [sale for sale in to_others if sale.is_far and sale.total > LARGE]
    small = [sale for sale in to_others if sale not in large]
    return {
        "b2b,sez,de": companies_table(to_companies),
        "b2cl": large_table(large),
        "b2cs": small_table(small),
        "at": advances_table(month.came_in_ahead, "Gross Advance Received"),
        "atadj": advances_table(month.used_up, "Gross Advance Adjusted"),
        "exemp": untaxed_table([sale for sale in month.sales if not sale.taxed.percent]),
        "hsn(b2b)": codes_table(to_companies),
        "hsn(b2c)": codes_table(to_others),
        "docs": documents_table(month),
    }


def rupees(paise: int) -> float:
    return paise / 100


def day_text(day: date) -> str:
    return f"{day:%d-%b-%Y}"


def companies_table(sales: list[Sale]) -> Table:
    columns = [
        "GSTIN/UIN of Recipient",
        "Receiver Name",
        "Invoice Number",
        "Invoice date",
        "Invoice Value",
        "Place Of Supply",
        "Reverse Charge",
        "Applicable % of Tax Rate",
        "Invoice Type",
        "E-Commerce GSTIN",
        "Rate",
        "Taxable Value",
        "Cess Amount",
    ]
    rows: list[Row] = [
        [
            sale.gstin,
            sale.customer,
            sale.number,
            day_text(sale.day),
            rupees(sale.total),
            place_of_supply(sale.state),
            "N",
            "",
            "Regular B2B",
            "",
            sale.taxed.percent,
            rupees(sale.taxed.amount),
            0,
        ]
        for sale in sales
    ]
    return Table(columns, rows)


def large_table(sales: list[Sale]) -> Table:
    columns = [
        "Invoice Number",
        "Invoice date",
        "Invoice Value",
        "Place Of Supply",
        "Applicable % of Tax Rate",
        "Rate",
        "Taxable Value",
        "Cess Amount",
        "E-Commerce GSTIN",
    ]
    rows: list[Row] = [
        [
            sale.number,
            day_text(sale.day),
            rupees(sale.total),
            place_of_supply(sale.state),
            "",
            sale.taxed.percent,
            rupees(sale.taxed.amount),
            0,
            "",
        ]
        for sale in sales
    ]
    return Table(columns, rows)


def small_table(sales: list[Sale]) -> Table:
    """One row for each state and rate. Nobody asks who these customers were."""
    columns = [
        "Type",
        "Place Of Supply",
        "Applicable % of Tax Rate",
        "Rate",
        "Taxable Value",
        "Cess Amount",
        "E-Commerce GSTIN",
    ]
    sums = by_place((sale.state, sale.taxed) for sale in sales)
    rows: list[Row] = [
        ["OE", place_of_supply(state), "", percent, rupees(amount), 0, ""]
        for (state, percent), amount in sums
    ]
    return Table(columns, rows)


def advances_table(advances: list[tuple[State, Taxed]], column: str) -> Table:
    columns = ["Place Of Supply", "Applicable % of Tax Rate", "Rate", column, "Cess Amount"]
    rows: list[Row] = [
        [place_of_supply(state), "", percent, rupees(amount), 0]
        for (state, percent), amount in by_place(advances)
    ]
    return Table(columns, rows)


def by_place(sold: Iterable[tuple[State, Taxed]]) -> list[tuple[tuple[State, int], int]]:
    sums: dict[tuple[State, int], int] = defaultdict(int)
    for state, taxed in sold:
        sums[state, taxed.percent] += taxed.amount
    return sorted(sums.items(), key=lambda one: (place_of_supply(one[0][0]), one[0][1]))


def untaxed_table(sales: list[Sale]) -> Table:
    columns = [
        "Description",
        "Nil Rated Supplies",
        "Exempted(other than nil rated/non GST supply)",
        "Non-GST Supplies",
    ]
    kinds = [
        ("Inter-State supplies to registered persons", True, True),
        ("Intra-State supplies to registered persons", False, True),
        ("Inter-State supplies to unregistered persons", True, False),
        ("Intra-State supplies to unregistered persons", False, False),
    ]
    rows: list[Row] = []
    for name, is_far, is_company in kinds:
        mine = [one for one in sales if (one.is_far, bool(one.gstin)) == (is_far, is_company)]
        rows.append([name, rupees(sum(sale.taxed.amount for sale in mine)), 0, 0])
    return Table(columns, rows)


def codes_table(sales: list[Sale]) -> Table:
    """Everything that a rental shop does has the same code, so there's one row for each rate."""
    columns = [
        "HSN",
        "Description",
        "UQC",
        "Total Quantity",
        "Total Value",
        "Rate",
        "Taxable Value",
        "Integrated Tax Amount",
        "Central Tax Amount",
        "State/UT Tax Amount",
        "Cess Amount",
    ]
    rows: list[Row] = [
        [
            SAC,
            SAC_NAME,
            "NA",
            0,
            rupees(part.amount + part.gst.total),
            part.percent,
            rupees(part.amount),
            rupees(part.gst.igst),
            rupees(part.gst.cgst),
            rupees(part.gst.sgst),
            0,
        ]
        for part in total_of(sale.taxed for sale in sales).parts
    ]
    return Table(columns, rows)


def documents_table(month: Month) -> Table:
    """There are no gaps between the numbers, and no invoice is ever cancelled."""
    columns = ["Nature of Document", "Sr. No. From", "Sr. No. To", "Total Number", "Cancelled"]
    numbers = month.numbers
    rows: list[Row] = (
        [["Invoices for outward supply", numbers[0], numbers[-1], len(numbers), 0]]
        if numbers
        else []
    )
    return Table(columns, rows)


# --- To look things up ----------------------------------------------------------------------


def all_invoices(month: Month) -> Table:
    columns = [
        "Date",
        "Number",
        "Rental",
        "Customer",
        "GSTIN",
        "State",
        "Rate",
        "Taxable",
        "CGST",
        "SGST",
        "IGST",
        "Rounding",
        "Invoice total",
    ]
    rows: list[Row] = []
    last = ""
    for sale in month.sales:
        # An invoice with two rates has two rows. Its total is only in the first one.
        is_first = sale.number != last
        last = sale.number
        gst = sale.taxed.gst
        rows.append(
            [
                day_text(sale.day),
                sale.number,
                sale.reference,
                sale.customer,
                sale.gstin,
                sale.state.label,
                sale.taxed.percent,
                rupees(sale.taxed.amount),
                rupees(gst.cgst),
                rupees(gst.sgst),
                rupees(gst.igst),
                rupees(sale.rounding) if is_first else None,
                rupees(sale.total) if is_first else None,
            ]
        )
    return Table(columns, rows)


def all_advances(month: Month) -> Table:
    columns = [
        "Rental",
        "Customer",
        "State",
        "Now",
        "Ahead at the start, with GST",
        "Ahead at the end, with GST",
    ]
    rows: list[Row] = [
        [
            one.reference,
            one.customer,
            one.state.label,
            one.status,
            rupees(one.at_start.total),
            rupees(one.at_end.total),
        ]
        for one in month.advances
    ]
    return Table(columns, rows)
