"""Adds what's in a list to the equipment, and what has a price there to the shop.

A company's first list is hundreds of rows that people typed by hand. So every problem is reported
with its row number, and nothing is saved until all rows are fine.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.utils.text import slugify

from companies.access import Access
from core.models import Asset, Category, Location
from core.shapes import shape_for
from core.tags import new_tags
from events.models import Event
from events.services import new_event, record
from rentals.models import Product
from rentals.shelf import Priced, plain, same_in_shop, save_products

from .reading import FileNotReadable, Problem, Row, Table

MOST_ITEMS = 5000
TRIES = 3


@dataclass(frozen=True)
class Imported:
    added: int
    products: int
    without_price: list[str]
    new_tags: int
    categories: list[str]
    not_used: list[str]


def import_list(
    access: Access, table: Table, *, only_check: bool = False
) -> tuple[Imported | None, list[Problem]]:
    """Saves every row, or none of them. New categories and places are added on the way.

    A check does all of that too, and then forgets it. So it can't promise something else.
    """
    if sum(row.quantity for row in table.rows) > MOST_ITEMS:
        raise FileNotReadable(f"One file can have at most {MOST_ITEMS} items. Split it up.")
    for attempt in range(TRIES):
        problems = problems_in(access.company_id, table)
        if problems:
            return None, problems
        try:
            with transaction.atomic():
                imported = save(access, table)
                transaction.set_rollback(only_check)
            return imported, []
        except IntegrityError:
            # Someone took one of these tags while we were checking. Look again.
            if attempt == TRIES - 1:
                raise
    raise AssertionError("unreachable")


# --- What's wrong ---------------------------------------------------------------------------


def problems_in(company_id: int, table: Table) -> list[Problem]:
    found = [
        *table.problems,
        *tags_twice(table.rows),
        *tags_taken(company_id, table.rows),
        *two_prices(table.rows),
        *other_prices(company_id, table.rows),
    ]
    return sorted(found)


def tags_twice(rows: Sequence[Row]) -> Iterable[Problem]:
    seen = set()
    for row in rows:
        if row.asset_tag and row.asset_tag in seen:
            yield Problem(row.number, "asset_tag", "This tag is in the file twice.")
        seen.add(row.asset_tag)


def tags_taken(company_id: int, rows: Sequence[Row]) -> Iterable[Problem]:
    tags = {row.asset_tag for row in rows if row.asset_tag}
    ours = Asset.objects.filter(company_id=company_id, asset_tag__in=tags)
    taken = set(ours.values_list("asset_tag", flat=True))
    for row in rows:
        if row.asset_tag in taken:
            yield Problem(row.number, "asset_tag", "Another item already has this tag.")


PRICES = {
    "price_per_day": "daily_price",
    "price_per_week": "weekly_price",
    "deposit": "deposit",
    "worth": "worth",
    "gst": "gst_percent",
}


def same_things(rows: Sequence[Row]) -> dict[tuple[str, str], list[Row]]:
    """Rows with the same name are one thing to a customer."""
    found = defaultdict(list)
    for row in rows:
        found[plain(row.category), plain(row.name)].append(row)
    return found


def two_prices(rows: Sequence[Row]) -> Iterable[Problem]:
    for same in same_things(rows).values():
        for column in PRICES:
            first = next((row for row in same if getattr(row, column) is not None), None)
            for row in same:
                amount = getattr(row, column)
                if first and amount is not None and amount != getattr(first, column):
                    message = f"It's different in row {first.number}, for the same thing."
                    yield Problem(row.number, column, message)


def other_prices(company_id: int, rows: Sequence[Row]) -> Iterable[Problem]:
    """A list changes no price that customers see already. That has to be on purpose."""
    priced = [row for row in rows if row.price_per_day]
    categories = dict(Category.objects.filter(company_id=company_id).values_list("name", "pk"))
    numbers = {plain(name): pk for name, pk in categories.items()}
    ours = same_in_shop(company_id, [row.name for row in priced])
    for row in priced:
        product = ours.get((numbers.get(plain(row.category), 0), plain(row.name)))
        for theirs, name in PRICES.items():
            value = getattr(row, theirs)
            if product and value is not None and value != getattr(product, name):
                message = "Your shop says something else. Change it there, or leave this empty."
                yield Problem(row.number, theirs, message)


# --- Saving it ------------------------------------------------------------------------------


def save(access: Access, table: Table) -> Imported:
    company_id, rows = access.company_id, table.rows
    categories = categories_for(company_id, [row.category for row in rows])
    places = places_for(company_id, {row.location for row in rows} - {""})
    products = products_for(company_id, rows, categories)
    next_tag = new_tags(company_id, [row.asset_tag for row in rows])
    items = [
        Asset(
            company_id=company_id,
            asset_tag=row.asset_tag or next_tag(categories[plain(row.category)].name),
            name=row.name,
            category=categories[plain(row.category)],
            product=products.get((plain(row.category), plain(row.name))),
            location=places.get(row.location),
            serial_number=row.serial_number,
            purchase_date=row.purchase_date,
        )
        for row in rows
        for _ in range(row.quantity)
    ]
    Asset.objects.bulk_create(items)
    data = {"assets": len(items)}
    record([new_event(Event.Type.ASSETS_IMPORTED, company_id, data, access.person)])
    return Imported(
        added=len(items),
        products=len(products),
        without_price=list(
            dict.fromkeys(item.name.strip() for item in items if item.product is None)
        ),
        new_tags=sum(row.quantity for row in rows if not row.asset_tag),
        categories=list(dict.fromkeys(item.category.name for item in items)),
        not_used=table.not_used,
    )


def categories_for(company_id: int, names: Iterable[str]) -> dict[str, Category]:
    ours = {plain(one.name): one for one in Category.objects.filter(company_id=company_id)}
    slugs = {one.slug for one in ours.values()}
    for name in dict.fromkeys(names):
        if plain(name) in ours:
            continue
        # A name in Hindi has no letters that an address could use.
        slug = free = slugify(name)[:50] or "category"
        number = 2
        while free in slugs:
            free, number = f"{slug}-{number}", number + 1
        slugs.add(free)
        ours[plain(name)] = Category.objects.create(
            company_id=company_id, name=name, slug=free, shape=shape_for(name)
        )
    return ours


def places_for(company_id: int, names: Iterable[str]) -> dict[str, Location]:
    Location.objects.bulk_create(
        [Location(company_id=company_id, name=name) for name in names], ignore_conflicts=True
    )
    return {place.name: place for place in Location.objects.filter(company_id=company_id)}


def products_for(
    company_id: int, rows: Sequence[Row], categories: dict[str, Category]
) -> dict[tuple[str, str], Product]:
    """What has a price in the list is something that customers can rent."""
    wanted = {}
    for key, same in same_things(rows).items():
        # They're all the same, or empty. That's been checked.
        prices = {
            name: value
            for theirs, name in PRICES.items()
            for row in same
            if (value := getattr(row, theirs)) is not None
        }
        if "daily_price" in prices:
            wanted[key] = Priced(same[0].name, categories[key[0]].pk, prices)
    ours = same_in_shop(company_id, [one.name for one in wanted.values()], lock=True)
    return dict(zip(wanted, save_products(company_id, [*wanted.values()], ours), strict=True))
