"""What managers want to know: what gets used, what comes back late, and what earns.

PostgreSQL adds up, because that's where the rows are. Pandas does what SQL is bad at: it adds
the months in which nothing happened, and counts days that overlap.
"""

from datetime import date, datetime, time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

import pandas as pd
from django.db.models import (
    Count,
    DateField,
    DurationField,
    Exists,
    ExpressionWrapper,
    F,
    Max,
    OuterRef,
    Q,
    QuerySet,
    Sum,
)
from django.db.models.functions import (
    Coalesce,
    ExtractHour,
    ExtractIsoWeekDay,
    Greatest,
    Least,
    TruncMonth,
)
from django.utils import timezone

from companies.models import Company
from core.models import Asset, CheckOut
from money.models import Account, Posting
from rentals.models import LineContent, Product, RentalLine

MONTHS = 12


class Period(NamedTuple):
    start: datetime
    end: datetime


def last_days(company: Company, days: int) -> Period:
    """Whole days, as they are where the company is. Today counts up to now."""
    now = timezone.now()
    zone = ZoneInfo(company.timezone)
    first_day = now.astimezone(zone).date() - timedelta(days=days - 1)
    return Period(datetime.combine(first_day, time.min, zone), now)


def whole_month(company: Company, first_day: date) -> Period:
    zone = ZoneInfo(company.timezone)
    next_one = (first_day + timedelta(days=31)).replace(day=1)
    return Period(
        datetime.combine(first_day, time.min, zone), datetime.combine(next_one, time.min, zone)
    )


def months(company: Company) -> pd.DataFrame:
    """The last twelve months, or fewer if the company is younger than that."""
    zone = ZoneInfo(company.timezone)
    this_month = timezone.now().astimezone(zone).date().replace(day=1)
    everything = pd.date_range(end=this_month, periods=MONTHS, freq="MS")
    start = datetime.combine(everything[0].date(), time.min, zone)

    def month_of(field: str) -> TruncMonth:
        return TruncMonth(field, output_field=DateField(), tzinfo=zone)

    checkouts = CheckOut.objects.filter(company=company).order_by()
    taken = checkouts.filter(checked_out_at__gte=start).values(month=month_of("checked_out_at"))
    back = checkouts.filter(returned_at__gte=start).values(month=month_of("returned_at"))
    earned = Posting.objects.filter(
        company=company,
        entry__created_at__gte=start,
        account__in=[Account.RENT, Account.FEES, Account.DAMAGES],
    ).values(month=month_of("entry__created_at"))
    # In the books, what we earn is less than zero.
    rent = Coalesce(-Sum("amount", filter=Q(account=Account.RENT)), 0)
    fees = Coalesce(-Sum("amount", filter=~Q(account=Account.RENT)), 0)
    columns = [
        table_of(taken.annotate(taken=Count("id")), "month", "taken"),
        table_of(
            back.annotate(
                returned=Count("id"), late=Count("id", filter=Q(returned_at__gt=F("due_at")))
            ),
            "month",
            "returned",
            "late",
        ),
        table_of(earned.annotate(rent=rent, fees=fees).order_by(), "month", "rent", "fees"),
    ]
    table = pd.concat([part.set_index("month") for part in columns], axis=1)
    table.index = pd.DatetimeIndex(table.index)
    table = table.reindex(everything).fillna(0).astype("int64").rename_axis("month")
    # A company that started in October doesn't need nine empty months in front of it.
    first = table.any(axis=1).idxmax() if table.any(axis=None) else everything[-1]
    return table.loc[first:].reset_index()


def use_of_items(company: Company, period: Period) -> pd.DataFrame:
    """Every item, how often it was taken, and for how much of the time it was out."""
    start, end = period
    is_inside = Q(checked_out_at__lt=end) & (Q(returned_at=None) | Q(returned_at__gt=start))
    until = Coalesce("returned_at", end)
    how_long = ExpressionWrapper(
        Least(until, end) - Greatest("checked_out_at", start), output_field=DurationField()
    )
    checkouts = CheckOut.objects.filter(company=company).order_by().values("asset_id")
    out = checkouts.annotate(
        checkouts=Count("id", filter=is_inside),
        time_out=Sum(how_long, filter=is_inside),
        last_used=Max(until),
    )
    items = Asset.objects.filter(company=company).values(
        "id", "asset_tag", "name", "category__name", "product_id", "purchase_date", "created_at"
    )
    table = table_of(
        items,
        "id",
        "asset_tag",
        "name",
        "category__name",
        "product_id",
        "purchase_date",
        "created_at",
    ).merge(
        table_of(out, "asset_id", "checkouts", "time_out", "last_used"),
        how="left",
        left_on="id",
        right_on="asset_id",
    )
    table = table.rename(columns={"category__name": "category"}).drop(columns="asset_id")
    table["checkouts"] = table["checkouts"].fillna(0).astype("int64")
    table["time_out"] = pd.to_timedelta(table["time_out"]).fillna(pd.Timedelta(0))
    table["last_used"] = pd.to_datetime(table["last_used"], utc=True)
    # It can only have been out since they have it. A few hours more or less don't matter.
    # Without a date, it counts from when someone wrote it down.
    bought = pd.to_datetime(table.pop("purchase_date"), utc=True)
    bought = inside(bought.fillna(pd.to_datetime(table.pop("created_at"), utc=True)), period)
    table["time_here"] = pd.Timestamp(end) - bought
    table["share"] = share_of(table["time_out"], table["time_here"])
    return table


def by_category(items: pd.DataFrame) -> pd.DataFrame:
    """The share is of all the time that all of its items could have been out."""
    table = items.groupby("category", as_index=False).agg(
        items=("id", "count"),
        checkouts=("checkouts", "sum"),
        time_out=("time_out", "sum"),
        time_here=("time_here", "sum"),
    )
    table["share"] = share_of(table["time_out"], table["time_here"])
    return table.sort_values(["share", "category"], ascending=[False, True], ignore_index=True)


def busy_hours(company: Company, period: Period) -> pd.DataFrame:
    """How often things leave and come back, for every hour of a week when that happens."""
    zone = ZoneInfo(company.timezone)
    checkouts = CheckOut.objects.filter(company=company).order_by()

    def count(field: str, name: str) -> pd.DataFrame:
        rows = (
            checkouts.filter(**{f"{field}__range": period})
            .values(
                weekday=ExtractIsoWeekDay(field, tzinfo=zone), hour=ExtractHour(field, tzinfo=zone)
            )
            .annotate(**{name: Count("id")})
        )
        return table_of(rows, "weekday", "hour", name)

    table = count("checked_out_at", "taken").merge(
        count("returned_at", "returned"), how="outer", on=["weekday", "hour"]
    )
    return table.fillna(0).astype("int64").sort_values(["weekday", "hour"], ignore_index=True)


def products(company: Company, period: Period) -> pd.DataFrame:
    """What customers rented, and on how many days there was nothing left to rent.

    On those days, one more item could have earned money.
    """
    counted = Product.objects.filter(company=company).annotate(owned=Count("items")).order_by()
    table = table_of(counted.values("pk", "name", "owned"), "pk", "name", "owned")
    table = table.rename(columns={"pk": "product_id", "name": "product", "owned": "items"})
    table = table.merge(rents_of(company, period), how="left", on="product_id")
    table[["rentals", "rent"]] = table[["rentals", "rent"]].fillna(0).astype("int64")
    # Kits don't have items. What they earned is in the rows of what's in them.
    table = table[(table["items"] > 0) | (table["rentals"] > 0)]
    table["days_all_out"] = (
        table["product_id"].map(days_all_out(company, period)).fillna(0).astype("int64")
    )
    # What earns the most comes first, and then what could have earned something.
    return table.sort_values(
        ["rent", "days_all_out", "product"], ascending=[False, False, True], ignore_index=True
    )


EARNED = F("rent") - F("discount")
IS_KIT = Exists(LineContent.objects.filter(line=OuterRef("pk")))


def lines_in(company: Company, period: Period) -> QuerySet[RentalLine]:
    lines = RentalLine.objects.filter(company=company, rental__handed_over_at__range=period)
    return lines.order_by()


def rents_of(company: Company, period: Period) -> pd.DataFrame:
    """How often someone took each product, and what that earned. The rent of a kit is split
    between the things in it, by what they cost one by one. So it all adds up to the books."""
    lines = lines_in(company, period)
    alone = lines.filter(~IS_KIT).annotate(earned=EARNED).values("id", "product_id", "earned")
    inside = LineContent.objects.filter(line__in=lines).order_by("line_id", "pk")
    inside = inside.annotate(
        earned=F("line__rent") - F("line__discount"), worth=F("daily_price") * F("quantity")
    )
    kits = table_of(
        inside.values("line_id", "product_id", "earned", "worth"),
        "line_id",
        "product_id",
        "earned",
        "worth",
    ).astype("int64")
    worth = kits.groupby("line_id")["worth"]
    # Like `split` in prices.py: what it is up to here, without what it was before.
    up_to_here = kits["earned"] * worth.cumsum() // worth.transform("sum")
    kits["earned"] = up_to_here - up_to_here.groupby(kits["line_id"]).shift(fill_value=0)
    both = pd.concat(
        [
            table_of(alone, "id", "product_id", "earned").rename(columns={"id": "line_id"}),
            kits.drop(columns="worth"),
        ]
    )
    return both.groupby("product_id", as_index=False).agg(
        rentals=("line_id", "count"), rent=("earned", "sum")
    )


def kits(company: Company, period: Period) -> pd.DataFrame:
    rows = lines_in(company, period).filter(IS_KIT).values("product__name")
    rows = rows.annotate(rentals=Count("pk"), rent=Sum(EARNED))
    table = table_of(rows, "product__name", "rentals", "rent")
    table = table.rename(columns={"product__name": "kit"})
    return table.sort_values(["rent", "kit"], ascending=[False, True], ignore_index=True)


def days_all_out(company: Company, period: Period) -> pd.Series:
    """The days on which every item of a product was away, with customers or colleagues."""
    away = CheckOut.objects.filter(
        Q(returned_at=None) | Q(returned_at__gt=period.start),
        company=company,
        checked_out_at__lt=period.end,
    ).exclude(asset__product=None)
    table = table_of(
        away.values("asset_id", "asset__product_id", "checked_out_at", "returned_at"),
        "asset_id",
        "asset__product_id",
        "checked_out_at",
        "returned_at",
    ).rename(columns={"asset__product_id": "product_id"})
    if table.empty:
        return pd.Series(dtype="int64")

    def day_of(column: str) -> pd.Series:
        # If everything is still out, Pandas would guess another type for the empty column.
        moments = pd.to_datetime(table[column], utc=True).astype("datetime64[us, UTC]")
        moments = moments.fillna(pd.Timestamp(period.end))
        local = inside(moments, period).dt.tz_convert(ZoneInfo(company.timezone))
        return local.dt.tz_localize(None).dt.normalize()

    first, last = day_of("checked_out_at"), day_of("returned_at")
    # One row for every day that an item was away.
    days = (last - first).dt.days + 1
    every_day = table.loc[table.index.repeat(days)].assign(day=first.repeat(days))
    every_day["day"] += pd.to_timedelta(every_day.groupby(level=0).cumcount(), unit="D")
    away_on = every_day.groupby(["product_id", "day"])["asset_id"].nunique()
    owned = Asset.objects.filter(company=company).exclude(product=None).order_by()
    counts = dict(owned.values_list("product_id").annotate(Count("id")))
    is_empty = away_on >= away_on.index.get_level_values("product_id").map(counts)
    return is_empty.groupby(level="product_id").sum()


def inside(moments: pd.Series, period: Period) -> pd.Series:
    """What happened before the period counts from its start, and what came after until its end."""
    start, end = pd.Timestamp(period.start), pd.Timestamp(period.end)
    return moments.where(moments > start, start).where(moments < end, end)


def share_of(part: pd.Series, whole: pd.Series) -> pd.Series:
    """Between 0 and 1. Something that was bought this minute counts as never used."""
    return (part / whole.where(whole > pd.Timedelta(0))).fillna(0).clip(0, 1).round(4)


def table_of(rows: object, *columns: str) -> pd.DataFrame:
    """Also has its columns if there are no rows."""
    return pd.DataFrame.from_records(list(rows), columns=list(columns))  # type: ignore[call-overload]
