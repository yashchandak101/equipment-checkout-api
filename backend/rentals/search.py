"""Finds products for customers."""

from django.db.models import Q

from .models import Product


def find_products(company_id: int, words: str, category: str | None) -> list[Product]:
    products = Product.objects.select_related("category").filter(
        company_id=company_id, is_published=True
    )
    if category:
        products = products.filter(category__slug=category)
    for word in words.split():
        products = products.filter(Q(name__icontains=word) | Q(description__icontains=word))
    return list(products.order_by("category__name", "name", "pk")[:200])
