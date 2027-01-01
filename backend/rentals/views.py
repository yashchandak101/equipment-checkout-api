"""What the company's own people use to rent things out."""

from typing import Any
from uuid import uuid4

import django_filters
from django.db import transaction
from django.db.models import Prefetch, Q, QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView

from common.errors import REFUSAL
from common.idempotency import IDEMPOTENCY_KEY, idempotent
from common.pagination import CursorPages
from common.views import CompanyScoped, valid
from companies.access import access_of, requires
from companies.roles import Can
from money.models import Refund
from photos.services import show

from . import agreements, identity, messages, services, shelf
from .calendar import totals_of
from .models import Agreement, Customer, Product, Rental, shop_of
from .picking import needs_of
from .quotes import check_days, offers_for, quote
from .search import find_products, scanned_item
from .serializers import (
    AgreementDraftSerializer,
    CloseInput,
    ContactInput,
    CounterOfferSerializer,
    CounterQuoteInput,
    CounterRentInput,
    ExtensionSerializer,
    HandOverInput,
    LastDayInput,
    MessageSerializer,
    PaidBackInput,
    PayBackInput,
    PaymentByHandInput,
    PricesInput,
    ProductItemsInput,
    ProductSearchInput,
    ProductSerializer,
    QuoteSerializer,
    RentalDetailSerializer,
    RentalRowSerializer,
    ShelfSerializer,
    ShopSerializer,
    TakenInput,
    in_state,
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
    queryset = Product.objects.select_related("category").prefetch_related(
        "items", "contents__product", "photos"
    )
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

    @extend_schema(responses=ShelfSerializer)
    @action(detail=False, url_path="not-in-shop")
    def not_in_shop(self, request: Request) -> Response:
        """Items that customers can't rent yet, because they aren't a product."""
        return Response(ShelfSerializer(shelf.not_in_shop(access_of(request).company_id)).data)

    @extend_schema(request=PricesInput, responses={201: ProductSerializer(many=True), 400: REFUSAL})
    @action(detail=False, methods=["post"])
    def many(self, request: Request) -> Response:
        """Puts many things into the shop at once: all of them, or none if one is wrong."""
        wanted = valid(PricesInput, request)["products"]
        added = shelf.add_products(access_of(request).company_id, wanted)
        products = self.get_queryset().filter(pk__in=[product.pk for product in added])
        return Response(self.get_serializer(products, many=True).data, status.HTTP_201_CREATED)

    def perform_create(self, serializer: BaseSerializer[Product]) -> None:
        self.save(serializer)

    def perform_update(self, serializer: BaseSerializer[Product]) -> None:
        self.save(serializer)

    @transaction.atomic
    def save(self, serializer: BaseSerializer[Product]) -> None:
        contents = serializer.validated_data.pop("contents", None)
        photo_ids = serializer.validated_data.pop("photo_ids", None)
        product = serializer.save()
        if photo_ids is not None:
            show(product, photo_ids, access_of(self.request).person)
        if contents is not None:
            wanted = {one["product"]["slug"]: one["quantity"] for one in contents}
            services.set_contents(product, wanted)


class RentalFilter(django_filters.FilterSet):
    status = django_filters.MultipleChoiceFilter(choices=Rental.Status.choices)
    starts_on = django_filters.DateFilter(field_name="first_day")
    ends_on = django_filters.DateFilter(field_name="last_day")
    customer = django_filters.NumberFilter(field_name="customer")
    owes = django_filters.BooleanFilter(
        method="with_open_bills", help_text="Only the ones that aren't paid completely."
    )
    late = django_filters.BooleanFilter(
        method="only_late", help_text="Only the ones that should have been back by now."
    )

    class Meta:
        model = Rental
        fields: list[str] = []

    def with_open_bills(self, rentals: Any, name: str, value: bool) -> Any:
        return rentals.with_open_bills() if value else rentals

    def only_late(self, rentals: Any, name: str, value: bool) -> Any:
        is_late = Q(status=Rental.Status.OUT, ends_at__lt=timezone.now())
        return rentals.filter(is_late) if value else rentals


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
        rentals: Any = super().get_queryset()
        if self.action == "list":
            return rentals.with_paid().with_last_contact()
        rentals = rentals.with_last_contact()
        return rentals.select_related(
            "company", "made_by", "customer__id_seen_by"
        ).prefetch_related(
            "lines__product__category",
            "lines__contents__product__category",
            "checkouts__asset",
            "checkouts__photos",
            "payments__refunds",
            "payments__taken_by",
            "invoices",
            Prefetch("agreements", Agreement.objects.defer("content", "strokes")),
            "agreements__witness",
            "contacts__by",
        )

    def answer(self, reference: str) -> Response:
        rental: Any = self.get_queryset().get(reference=reference)
        rental.active_bookings = rental.reservations.active().select_related("asset__product")
        rental.needs = needs_of(rental.lines.all())
        rental.needs_id = identity.is_needed(rental)
        rental.needs_signature = agreements.to_sign_at_home(rental) is not None
        return Response(RentalDetailSerializer(rental).data)

    @extend_schema(responses=RentalDetailSerializer)
    def retrieve(self, request: Request, reference: str) -> Response:
        return self.answer(self.get_object().reference)

    @extend_schema(
        request=CounterRentInput,
        responses={201: RentalDetailSerializer, 409: REFUSAL},
        parameters=[IDEMPOTENCY_KEY],
    )
    @idempotent
    def create(self, request: Request) -> Response:
        """Rents to someone at the counter, or on the phone. They can pay now, later, or only a
        part."""
        access = access_of(request)
        shop = shop_of(access.person.company)
        data = valid(CounterRentInput, request)
        customer = data["customer"]
        if data["customer_id"]:
            known = Customer.objects.filter(company_id=access.company_id)
            customer = get_object_or_404(known, pk=data["customer_id"])
        else:
            customer = in_state(customer, data.get("state", shop.state))
        with transaction.atomic():
            rental = services.rent_at_counter(
                shop,
                wanted={line["product"]: line["quantity"] for line in data["lines"]},
                first_day=data["first_day"],
                last_day=data["last_day"],
                customer=customer,
                discount=data["discount"],
                deposit=data["deposit"],
                actor=access.person,
                request_key=f"counter-{uuid4()}",
            )
            if data["payment"]:
                services.take_payment(rental.pk, **data["payment"], actor=access.person)
        answer = self.answer(rental.reference)
        answer.status_code = status.HTTP_201_CREATED
        return answer

    @extend_schema(
        filters=False,
        parameters=[ProductSearchInput],
        responses=CounterOfferSerializer(many=True),
    )
    @action(detail=False, pagination_class=None)
    def offers(self, request: Request) -> Response:
        """Everything that you can rent out, also what isn't in the shop. With both days, it says
        how many are free, and what it costs. You can also search for the tag of an item."""
        search = ProductSearchInput(data=request.query_params)
        search.is_valid(raise_exception=True)
        data = search.validated_data
        shop = shop_of(access_of(request).person.company)
        item = scanned_item(shop.company_id, data.get("q", ""))
        if item and item.product:
            products = [item.product]
        else:
            products = find_products(
                shop.company_id, data.get("q", ""), data.get("category"), for_staff=True
            )
        # Something without a single item would only be in the way.
        totals = totals_of(products)
        products = [product for product in products if totals[product.pk]]
        if "first_day" in data:
            check_days(shop, data["first_day"], data["last_day"], at_counter=True)
        offers = offers_for(shop, products, data.get("first_day"), data.get("last_day"))
        context = {"scanned": item.asset_tag if item else None}
        return Response(CounterOfferSerializer(offers, many=True, context=context).data)

    @extend_schema(request=CounterQuoteInput, responses={200: QuoteSerializer, 400: REFUSAL})
    @action(detail=False, methods=["post"], pagination_class=None)
    def quote(self, request: Request) -> Response:
        """What it would cost, with the discount and the deposit that you agreed on."""
        shop = shop_of(access_of(request).person.company)
        data = valid(CounterQuoteInput, request)
        wanted = {line["product"]: line["quantity"] for line in data["lines"]}
        products = Product.objects.filter(company_id=shop.company_id, slug__in=wanted)
        check_days(shop, data["first_day"], data["last_day"], at_counter=True)
        price = quote(
            shop,
            services.all_of(wanted, list(products)),
            data["first_day"],
            data["last_day"],
            data.get("state", shop.state),
            discount=data["discount"],
            deposit=data["deposit"],
        )
        return Response(QuoteSerializer(price).data)

    @extend_schema(
        request=PaymentByHandInput,
        responses={200: RentalDetailSerializer, 409: REFUSAL},
        parameters=[IDEMPOTENCY_KEY],
    )
    @action(detail=True, methods=["post"], pagination_class=None)
    @idempotent
    def payments(self, request: Request, reference: str) -> Response:
        """Someone paid in cash, by UPI or with a card at your counter."""
        services.take_payment(
            self.get_object().pk,
            **valid(PaymentByHandInput, request),
            actor=access_of(request).person,
        )
        return self.answer(reference)

    @extend_schema(request=None, responses={200: RentalDetailSerializer, 409: REFUSAL})
    @action(
        detail=True,
        methods=["post"],
        url_path="payments/(?P<payment>[0-9a-f-]{36})/undo",
        pagination_class=None,
    )
    def undo_payment(self, request: Request, reference: str, payment: str) -> Response:
        """Someone wrote it down by mistake. The books show both."""
        found = get_object_or_404(self.get_object().payments, pk=payment)
        services.undo_payment(found.pk, actor=access_of(request).person)
        return self.answer(reference)

    @extend_schema(request=PaidBackInput, responses={200: RentalDetailSerializer, 409: REFUSAL})
    @action(
        detail=True,
        methods=["post"],
        url_path="refunds/(?P<refund>[0-9a-f-]{36})/done",
        pagination_class=None,
    )
    def refund_done(self, request: Request, reference: str, refund: str) -> Response:
        """You gave the customer their money back by hand."""
        refunds = Refund.objects.select_related("payment")
        found = get_object_or_404(refunds, payment__rental=self.get_object(), pk=refund)
        services.paid_back_by_hand(
            found, **valid(PaidBackInput, request), actor=access_of(request).person
        )
        return self.answer(reference)

    @extend_schema(filters=False, responses=MessageSerializer(many=True))
    @action(detail=True, pagination_class=None)
    def messages(self, request: Request, reference: str) -> Response:
        """What you could write to them now. The one that fits best comes first."""
        found = messages.messages_for(self.get_object())
        return Response(MessageSerializer(found, many=True).data)

    @extend_schema(request=ContactInput, responses=RentalDetailSerializer)
    @action(detail=True, methods=["post"], pagination_class=None)
    def contacts(self, request: Request, reference: str) -> Response:
        """Tells your colleagues that you wrote to them, or what they said on the phone."""
        by = access_of(request).person
        messages.write_down(self.get_object(), by, **valid(ContactInput, request))
        return self.answer(reference)

    @extend_schema(request=None, responses={200: RentalDetailSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"], pagination_class=None)
    def accept(self, request: Request, reference: str) -> Response:
        """Says yes to a request from your shop."""
        services.accept(self.get_object().pk, actor=access_of(request).person)
        return self.answer(reference)

    @extend_schema(request=HandOverInput, responses={200: RentalDetailSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"], url_path="hand-over", pagination_class=None)
    def hand_over(self, request: Request, reference: str) -> Response:
        """The customer picks up exactly these items."""
        rental = self.get_object()
        data = valid(HandOverInput, request)
        services.hand_over(
            rental.pk,
            data["asset_tags"],
            without=data["without"],
            signature=data["signature"],
            pays_later=data["pays_later"],
            actor=access_of(request).person,
        )
        return self.answer(reference)

    @extend_schema(request=TakenInput, responses={200: AgreementDraftSerializer, 400: REFUSAL})
    @action(detail=True, methods=["post"], pagination_class=None)
    def agreement(self, request: Request, reference: str) -> Response:
        """What they have to sign for exactly these items, word for word. Nothing is saved yet."""
        rental = self.get_object()
        data = valid(TakenInput, request)
        content, is_signed = agreements.draft(rental, data["asset_tags"], data["without"])
        answer = {
            "content": content,
            "fingerprint": agreements.fingerprint_of(content),
            "is_signed": is_signed,
        }
        return Response(AgreementDraftSerializer(answer).data)

    @extend_schema(
        filters=False,
        parameters=[LastDayInput],
        responses={200: ExtensionSerializer, 400: REFUSAL},
    )
    @action(detail=True, pagination_class=None)
    def extension(self, request: Request, reference: str) -> Response:
        """What it would cost to keep everything until this day."""
        rental = self.get_object()
        wanted = LastDayInput(data=request.query_params)
        wanted.is_valid(raise_exception=True)
        more = services.extension(rental, wanted.validated_data["last_day"])
        return Response(ExtensionSerializer(more).data)

    @extend_schema(request=LastDayInput, responses={200: RentalDetailSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"], pagination_class=None)
    def extend(self, request: Request, reference: str) -> Response:
        """They keep everything for longer. Bookings of other customers move, if they can."""
        rental = self.get_object()
        last_day = valid(LastDayInput, request)["last_day"]
        services.extend(rental.pk, last_day, actor=access_of(request).person)
        return self.answer(reference)

    @extend_schema(request=PayBackInput, responses={200: RentalDetailSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"], pagination_class=None)
    def cancel(self, request: Request, reference: str) -> Response:
        """Pays everything back. Customers who cancel themselves may have to pay a day."""
        services.cancel(
            self.get_object().pk, **valid(PayBackInput, request), actor=access_of(request).person
        )
        return self.answer(reference)

    @extend_schema(request=CloseInput, responses={200: RentalDetailSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"], pagination_class=None)
    def close(self, request: Request, reference: str) -> Response:
        """Takes the fees out of the deposit, and pays the rest back."""
        services.close(
            self.get_object().pk, **valid(CloseInput, request), actor=access_of(request).person
        )
        return self.answer(reference)
