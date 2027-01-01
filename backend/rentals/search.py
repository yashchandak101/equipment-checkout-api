"""Finds products, for customers and for the people at the counter."""

from django.db.models import Q

from core.models import Asset
from search.models import Kind
from search.services import find

from .models import Product

MOST = 200


def scanned_item(company_id: int, words: str) -> Asset | None:
    """The item with this tag, if it can be rented at all. Scanners type it like a person."""
    items = Asset.objects.select_related("product__category").filter(company_id=company_id)
    return items.filter(asset_tag__iexact=words.strip()).exclude(product=None).first()


def find_products(
    company_id: int, words: str, category: str | None, *, for_staff: bool = False
) -> list[Product]:
    """Customers only find what's in the shop, and staff find everything."""
    products = Product.objects.select_related("category").filter(company_id=company_id)
    if not for_staff:
        products = products.filter(is_published=True)
    if category:
        products = products.filter(category__slug=category)
    if not words.strip():
        return list(products.order_by("category__name", "name", "pk")[:MOST])
    found = find(company_id, words, [Kind.PRODUCT], only_public=not for_staff, limit=MOST)
    if found is not None:
        ids = found.of(Kind.PRODUCT)
        by_id = products.in_bulk(ids)
        return [by_id[product_id] for product_id in ids if product_id in by_id]
    for word in words.split():
        products = products.filter(Q(name__icontains=word) | Q(description__icontains=word))
    return list(products.order_by("category__name", "name", "pk")[:MOST])
