"""Putting a whole shelf into the shop. Whoever starts with a shop has sixty things lying there, and
nobody wants to fill in the same form sixty times."""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from django.contrib.postgres.aggregates import ArrayAgg
from django.db import transaction
from django.db.models import Exists, Min, OuterRef
from django.db.models.functions import Lower, Trim
from django.utils.text import slugify

from core.models import Asset

from . import exceptions
from .models import KitContent, Product

MOST_AT_ONCE = 200
PRICES = ["daily_price", "weekly_price", "deposit", "worth", "gst_percent"]


@dataclass(frozen=True)
class Unpriced:
    name: str
    category: str
    asset_tags: list[str]
    # The shop can have the same thing already. Then these items belong to it.
    product: Product | None


@dataclass(frozen=True)
class Shelf:
    things: list[Unpriced]
    more: int


def not_in_shop(company_id: int) -> Shelf:
    """Items that customers can't rent yet. To a customer, the ones with the same name are the
    same, so they become one product."""
    groups = (
        Asset.objects.filter(company_id=company_id, product=None)
        .order_by()
        .values("category_id", "category__slug", same=Lower(Trim("name")))
        .annotate(
            names=ArrayAgg("name", order_by="asset_tag"),
            tags=ArrayAgg("asset_tag", order_by="asset_tag"),
            category_name=Min("category__name"),
        )
        .order_by("category_name", "same")
    )
    shown = list(groups[:MOST_AT_ONCE])
    ours = same_in_shop(company_id, [group["same"] for group in shown])
    things = [
        Unpriced(
            name=usual(group["names"]),
            category=group["category__slug"],
            asset_tags=group["tags"],
            product=ours.get((group["category_id"], group["same"])),
        )
        for group in shown
    ]
    return Shelf(things, more=max(groups.count() - MOST_AT_ONCE, 0))


def plain(name: str) -> str:
    """To a customer, "Canon C70" and "canon c70 " are the same."""
    return name.strip().lower()


def same_in_shop(
    company_id: int, names: Iterable[str], *, lock: bool = False
) -> dict[tuple[int, str], Product]:
    """What the shop has with these names already, by category. Kits have no items of their own."""
    is_kit = Exists(KitContent.objects.filter(kit=OuterRef("pk")))
    products = Product.objects.alias(same=Lower(Trim("name"))).filter(
        ~is_kit, company_id=company_id, same__in={plain(name) for name in names}
    )
    if lock:
        products = products.select_for_update(no_key=True)
    return {(one.category_id, plain(one.name)): one for one in products.order_by("pk")}


def usual(names: Sequence[str]) -> str:
    """How most of them write it. Lists that people typed have "Canon C70" and "canon c70 "."""
    [(name, _)] = Counter(name.strip() for name in names).most_common(1)
    return name


@transaction.atomic
def add_products(company_id: int, wanted: Sequence[Mapping[str, Any]]) -> list[Product]:
    """All of them or none. An item that's in the shop already is refused. So if the answer gets
    lost and someone sends it all again, there still aren't two of everything."""
    tags = [tag for one in wanted for tag in one["asset_tags"]]
    if len(set(tags)) < len(tags):
        raise exceptions.WrongItems("An item can only be one product.")
    # Products first, and then items. Everyone locks them in this order.
    ours = same_in_shop(company_id, [one["name"] for one in wanted], lock=True)
    found = Asset.objects.select_for_update(no_key=True).filter(company_id=company_id)
    items = {item.asset_tag: item for item in found.filter(asset_tag__in=tags).order_by("pk")}
    for tag in tags:
        if tag not in items:
            raise exceptions.WrongItems(f"There's no item with the tag {tag}.")
        if items[tag].product_id:
            raise exceptions.WrongItems(f"{tag} is in your shop already.")
    priced = []
    for one in wanted:
        prices = {name: one[name] for name in PRICES if name in one}
        categories = {items[tag].category_id for tag in one["asset_tags"]}
        if len(categories) > 1:
            raise exceptions.WrongItems(f"{one['name']} is in two categories.")
        priced.append(Priced(one["name"], categories.pop(), prices))
    products = save_products(company_id, priced, ours)
    for product, one in zip(products, wanted, strict=True):
        Asset.objects.filter(pk__in=[items[tag].pk for tag in one["asset_tags"]]).update(
            product=product
        )
    return products


@dataclass(frozen=True)
class Priced:
    name: str
    category_id: int
    # Only what someone wrote down. For a new product, the usual values fill the gaps.
    prices: Mapping[str, Any]


def save_products(
    company_id: int, wanted: Sequence[Priced], ours: Mapping[tuple[int, str], Product]
) -> list[Product]:
    """One for each. If the shop has the same thing already, that one gets these prices. Otherwise
    customers would see it twice."""
    by_key = {(one.category_id, plain(one.name)): one for one in wanted}
    new = {key: one for key, one in by_key.items() if key not in ours}
    slugs = free_slugs(company_id, [one.name for one in new.values()])
    made = {
        key: Product(
            company_id=company_id,
            slug=slug,
            name=one.name.strip(),
            category_id=one.category_id,
            is_published=True,
            **one.prices,
        )
        for (key, one), slug in zip(new.items(), slugs, strict=True)
    }
    Product.objects.bulk_create(made.values())
    for key, product in ours.items():
        if key in by_key:
            for name, value in by_key[key].prices.items():
                setattr(product, name, value)
            product.save(update_fields=[*by_key[key].prices, "updated_at"])
    return [{**ours, **made}[one.category_id, plain(one.name)] for one in wanted]


def free_slugs(company_id: int, names: Sequence[str]) -> list[str]:
    """What products are called in an address. It stays the same when the name changes, because
    customers save links."""
    taken = set(Product.objects.filter(company_id=company_id).values_list("slug", flat=True))
    found = []
    for name in names:
        slug = free = slugify(name)[:70] or "item"
        number = 2
        while free in taken:
            free, number = f"{slug}-{number}", number + 1
        taken.add(free)
        found.append(free)
    return found
