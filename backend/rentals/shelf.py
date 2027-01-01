"""Putting a whole shelf into the shop. Whoever starts with a shop has sixty things lying there, and
nobody wants to fill in the same form sixty times."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from django.contrib.postgres.aggregates import ArrayAgg
from django.db import transaction
from django.db.models import Min
from django.db.models.functions import Lower, Trim
from django.utils.text import slugify

from core.models import Asset

from . import exceptions
from .models import Product

MOST_AT_ONCE = 200


@dataclass(frozen=True)
class Unpriced:
    name: str
    category: str
    asset_tags: list[str]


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
        .values("category__slug", same=Lower(Trim("name")))
        .annotate(
            names=ArrayAgg("name", order_by="asset_tag"),
            tags=ArrayAgg("asset_tag", order_by="asset_tag"),
            category_name=Min("category__name"),
        )
        .order_by("category_name", "same")
    )
    things = [
        Unpriced(
            name=usual(group["names"]), category=group["category__slug"], asset_tags=group["tags"]
        )
        for group in groups[:MOST_AT_ONCE]
    ]
    return Shelf(things, more=max(groups.count() - MOST_AT_ONCE, 0))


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
    found = Asset.objects.select_for_update(no_key=True).filter(company_id=company_id)
    items = {item.asset_tag: item for item in found.filter(asset_tag__in=tags).order_by("pk")}
    for tag in tags:
        if tag not in items:
            raise exceptions.WrongItems(f"There's no item with the tag {tag}.")
        if items[tag].product_id:
            raise exceptions.WrongItems(f"{tag} is in your shop already.")
    products = []
    slugs = free_slugs(company_id, [one["name"] for one in wanted])
    for one, slug in zip(wanted, slugs, strict=True):
        details = {name: value for name, value in one.items() if name != "asset_tags"}
        categories = {items[tag].category_id for tag in one["asset_tags"]}
        if len(categories) > 1:
            raise exceptions.WrongItems(f"{one['name']} is in two categories.")
        products.append(
            Product(
                company_id=company_id,
                slug=slug,
                category_id=categories.pop(),
                is_published=True,
                **details,
            )
        )
    Product.objects.bulk_create(products)
    for product, one in zip(products, wanted, strict=True):
        Asset.objects.filter(pk__in=[items[tag].pk for tag in one["asset_tags"]]).update(
            product=product
        )
    return products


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
