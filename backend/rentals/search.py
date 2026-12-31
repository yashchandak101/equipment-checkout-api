"""Finds products for customers."""

from django.db.models import Q

from search.models import Kind
from search.services import find

from .models import Product

MOST = 200


def find_products(company_id: int, words: str, category: str | None) -> list[Product]:
    products = Product.objects.select_related("category").filter(
        company_id=company_id, is_published=True
    )
    if category:
        products = products.filter(category__slug=category)
    if not words.strip():
        return list(products.order_by("category__name", "name", "pk")[:MOST])
    found = find(company_id, words, [Kind.PRODUCT], only_public=True, limit=MOST)
    if found is not None:
        ids = found.of(Kind.PRODUCT)
        by_id = products.in_bulk(ids)
        return [by_id[product_id] for product_id in ids if product_id in by_id]
    for word in words.split():
        products = products.filter(Q(name__icontains=word) | Q(description__icontains=word))
    return list(products.order_by("category__name", "name", "pk")[:MOST])
