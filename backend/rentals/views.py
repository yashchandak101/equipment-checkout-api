"""What the company's own people use to rent things out."""

from typing import Any

import django_filters
from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import REFUSAL
from common.pagination import CursorPages
from common.views import CompanyScoped, valid
from companies.access import access_of, requires
from companies.roles import Can

from . import services
from .models import Product, Rental, shop_of
from .serializers import (
    CloseInput,
    HandOverInput,
    ProductItemsInput,
    ProductSerializer,
    RentalDetailSerializer,
    RentalRowSerializer,
    ShopSerializer,
)


class MyShopView(APIView):
    def get_permissions(self) -> list[BasePermission]:
        changes = self.request.method == "PATCH"
        return [requires(Can.MANAGE_COMPANY if changes else Can.MANAGE_RENTALS)()]

    @extend_schema(responses=ShopSerializer)
    def get(self, request: Request) -> Response:
        return Response(ShopSerializer(shop_of(access_of(request).person.company)).data)

    @extend_schema(request=ShopSerializer, responses=ShopSerializer)
    def patch(self, request: Request) -> Response:
        """Opens or closes the shop, and changes what customers and invoices show."""
        shop = shop_of(access_of(request).person.company)
        serializer = ShopSerializer(shop, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class ProductViewSet(
    CompanyScoped,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet[Product],
):
    queryset = Product.objects.select_related("category").prefetch_related("items")
    serializer_class = ProductSerializer
    permission_classes = [requires(Can.MANAGE_RENTALS)]
    pagination_class = None
    http_method_names = ["get", "post", "patch", "put"]

    @extend_schema(exclude=True)
    def update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        if request.method == "PUT":
            return self.http_method_not_allowed(request)
        return super().update(request, *args, **kwargs)

    @extend_schema(request=ProductItemsInput, responses={200: ProductSerializer, 400: REFUSAL})
    @action(detail=True, methods=["put"])
    def items(self, request: Request, pk: str) -> Response:
        """Says which items are this product. They have to be interchangeable."""
        product = self.get_object()
        tags = set(valid(ProductItemsInput, request)["asset_tags"])
        services.set_items(product, tags)
        return Response(self.get_serializer(self.get_queryset().get(pk=product.pk)).data)


class RentalFilter(django_filters.FilterSet):
    status = django_filters.MultipleChoiceFilter(choices=Rental.Status.choices)
    starts_on = django_filters.DateFilter(field_name="first_day")
    ends_on = django_filters.DateFilter(field_name="last_day")

    class Meta:
        model = Rental
        fields: list[str] = []


class RentalViewSet(CompanyScoped, viewsets.ReadOnlyModelViewSet[Rental]):
    queryset = Rental.objects.select_related("customer").prefetch_related("lines__product")
    permission_classes = [requires(Can.MANAGE_RENTALS)]
    filterset_class = RentalFilter
    search_fields = ["reference", "customer__full_name", "customer__email", "customer__phone"]
    pagination_class = CursorPages
    cursor_ordering = ("-id",)
    lookup_field = "reference"

    def get_serializer_class(self) -> type[Any]:
        return RentalRowSerializer if self.action == "list" else RentalDetailSerializer

    def get_queryset(self) -> QuerySet[Rental]:
        rentals = super().get_queryset()
        if self.action == "list":
            return rentals
        return rentals.select_related("company").prefetch_related(
            "lines__product__category",
            "checkouts__asset",
            "checkouts__photos",
            "payments__refunds",
            "invoices",
        )

    def answer(self, reference: str) -> Response:
        rental: Any = self.get_queryset().get(reference=reference)
        rental.active_bookings = rental.reservations.active().select_related("asset__product")
        return Response(RentalDetailSerializer(rental).data)

    @extend_schema(responses=RentalDetailSerializer)
    def retrieve(self, request: Request, reference: str) -> Response:
        return self.answer(self.get_object().reference)

    @extend_schema(request=HandOverInput, responses={200: RentalDetailSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"], url_path="hand-over", pagination_class=None)
    def hand_over(self, request: Request, reference: str) -> Response:
        """The customer picks up exactly these items."""
        rental = self.get_object()
        tags = valid(HandOverInput, request)["asset_tags"]
        services.hand_over(rental.pk, tags, actor=access_of(request).person)
        return self.answer(reference)

    @extend_schema(request=None, responses={200: RentalDetailSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"], pagination_class=None)
    def cancel(self, request: Request, reference: str) -> Response:
        """Pays everything back. Customers who cancel themselves may have to pay a day."""
        services.cancel(self.get_object().pk, actor=access_of(request).person)
        return self.answer(reference)

    @extend_schema(request=CloseInput, responses={200: RentalDetailSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"], pagination_class=None)
    def close(self, request: Request, reference: str) -> Response:
        """Takes the fees out of the deposit, and pays the rest back."""
        services.close(
            self.get_object().pk,
            damage_fee=valid(CloseInput, request)["damage_fee"],
            actor=access_of(request).person,
        )
        return self.answer(reference)
