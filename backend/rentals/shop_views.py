"""What customers use. Nobody signs in here, so everything is rate limited.

The address says which shop it's about, and a rental's secret link says which rental.
"""

from typing import Any, cast
from urllib.parse import quote as quote_text
from urllib.parse import urlencode
from uuid import UUID

from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common import storage
from common.errors import REFUSAL
from common.idempotency import IDEMPOTENCY_KEY, InvalidKey
from common.queue import wake
from common.throttling import ScopedThrottle
from common.views import valid
from common.visitors import address_of_visitor
from companies.models import Company
from companies.tenancy import enter_company, enter_company_of
from money.models import PracticeOrder, Refund
from money.providers import practice
from money.services import checkout_details, provider_for
from photos.models import Photo
from photos.pictures import SHOP_SIZES

from . import agreements, exceptions, fees, payments, services
from .agreements import Signature
from .calendar import free_per_day, totals_of
from .models import Product, Rental, Shop, shop_of
from .quotes import Offer, check_days, offers_for, quote, today_at
from .search import find_products, products_with_contents
from .serializers import (
    AgreementDraftSerializer,
    AgreementSerializer,
    CustomerRentalSerializer,
    OfferSerializer,
    PaymentStartSerializer,
    PracticeInput,
    PracticeOrderSerializer,
    PracticeProofSerializer,
    ProductDetailSerializer,
    ProductSearchInput,
    ProofInput,
    QuoteInput,
    QuoteSerializer,
    RentalLinkSerializer,
    RentInput,
    ShopFrontSerializer,
    SignatureInput,
    in_state,
)

CALENDAR_DAYS = 90


class CustomerView(APIView):
    """Looking around has a generous limit of its own. The usual one for people who aren't signed
    in is there to stop guessing, and one page of the shop already needs a few requests."""

    permission_classes = [AllowAny]
    authentication_classes: list[Any] = []
    throttle_classes = [ScopedThrottle]
    throttle_scope = "shop"


class ShopView(CustomerView):
    """For everything below /shops/{slug}/. From here on, PostgreSQL only shows this company."""

    shop: Shop

    def initial(self, request: Request, *args: Any, **kwargs: Any) -> None:
        super().initial(request, *args, **kwargs)
        company = Company.objects.filter(slug=kwargs["shop"]).first()
        if company is None:
            raise exceptions.ShopIsClosed()
        enter_company(company.pk)
        self.shop = shop_of(company)
        if not self.shop.is_open:
            raise exceptions.ShopIsClosed()

    def wanted_products(self, lines: list[dict[str, Any]]) -> list[tuple[Product, int]]:
        products = {
            product.slug: product
            for product in Product.objects.filter(
                company_id=self.shop.company_id,
                is_published=True,
                slug__in=[line["product"] for line in lines],
            )
        }
        if len(products) != len(lines):
            raise exceptions.WrongItems("Some of these items can't be rented any more.")
        return [(products[line["product"]], line["quantity"]) for line in lines]


class ShopFrontView(ShopView):
    @extend_schema(responses={200: ShopFrontSerializer, 404: REFUSAL})
    def get(self, request: Request, shop: str) -> Response:
        return Response(ShopFrontSerializer(self.shop).data)


class ShopProductsView(ShopView):
    @extend_schema(parameters=[ProductSearchInput], responses=OfferSerializer(many=True))
    def get(self, request: Request, shop: str) -> Response:
        """What there is to rent. With both days, also how many are free and what it costs."""
        search = ProductSearchInput(data=request.query_params)
        search.is_valid(raise_exception=True)
        data = search.validated_data
        products = find_products(self.shop.company_id, data.get("q", ""), data.get("category"))
        if "first_day" in data:
            check_days(self.shop, data["first_day"], data["last_day"])
        offers = offers_for(self.shop, products, data.get("first_day"), data.get("last_day"))
        return Response(OfferSerializer(offers, many=True).data)


class ShopProductView(ShopView):
    @extend_schema(responses={200: ProductDetailSerializer, 404: REFUSAL})
    def get(self, request: Request, shop: str, product: str) -> Response:
        """One product, and how many are free on each of the next 90 days."""
        found = get_object_or_404(
            products_with_contents(),
            company_id=self.shop.company_id,
            slug=product,
            is_published=True,
        )
        free = free_per_day(self.shop, [found], today_at(self.shop), CALENDAR_DAYS)
        calendar = [{"day": day, "free": count} for day, count in free[found.pk].items()]
        total = totals_of([found])[found.pk]
        answer = {"offer": Offer(found, total=total), "calendar": calendar}
        return Response(ProductDetailSerializer(answer).data)


class ShopPhotoView(CustomerView):
    """A photo of a product. The address stays the same, so browsers can keep the picture, and
    a link that someone shares can show it. Nobody can guess the number of a photo of something
    that isn't in the shop yet."""

    throttle_scope = "shop-photo"

    @extend_schema(responses={302: None, 404: REFUSAL})
    def get(self, request: Request, photo: UUID, size: str) -> HttpResponseRedirect:
        """Leads to the file, which has a new address every time."""
        ready = Photo.objects.filter(pk=photo, status=Photo.Status.READY).exclude(product=None)
        found = enter_company_of(ready.first) if size in SHOP_SIZES else None
        if found is None:
            raise Http404
        answer = HttpResponseRedirect(storage.address_of(found.key(size)))
        answer["Cache-Control"] = f"public, max-age={storage.SHOWN_FOR // 2}"
        return answer


class QuoteView(ShopView):
    @extend_schema(request=QuoteInput, responses={200: QuoteSerializer, 400: REFUSAL})
    def post(self, request: Request, shop: str) -> Response:
        """What it would cost. This doesn't keep anything."""
        data = valid(QuoteInput, request)
        check_days(self.shop, data["first_day"], data["last_day"])
        price = quote(
            self.shop,
            self.wanted_products(data["lines"]),
            data["first_day"],
            data["last_day"],
            data["state"],
        )
        return Response(QuoteSerializer(price).data)


class RentView(ShopView):
    throttle_scope = "rent"

    @extend_schema(
        request=RentInput,
        responses={201: RentalLinkSerializer, 409: REFUSAL},
        parameters=[IDEMPOTENCY_KEY],
    )
    def post(self, request: Request, shop: str) -> Response:
        """Keeps the items for 15 minutes, for the customer to pay."""
        key = request.headers.get("Idempotency-Key", "")
        if not 8 <= len(key) <= 64:
            raise InvalidKey()
        data = valid(RentInput, request)
        rental = services.hold(
            self.shop,
            wanted={line["product"]: line["quantity"] for line in data["lines"]},
            first_day=data["first_day"],
            last_day=data["last_day"],
            customer=in_state(data["customer"], data["state"]),
            request_key=key,
        )
        answer = RentalLinkSerializer({"token": rental.link_token})
        return Response(answer.data, status=status.HTTP_201_CREATED)


class RentalLinkView(CustomerView):
    """For everything below /rental-links/{token}/."""

    rental: Rental

    def initial(self, request: Request, *args: Any, **kwargs: Any) -> None:
        super().initial(request, *args, **kwargs)
        found = enter_company_of(lambda: Rental.objects.by_link(kwargs["token"]))
        if found is None:
            raise Http404
        self.rental = found

    def answer(self) -> Response:
        rentals = Rental.objects.select_related("customer", "company").prefetch_related(
            "lines__product__category",
            "lines__contents__product__category",
            "invoices",
            "agreements__witness",
        )
        rental: Any = rentals.get(pk=self.rental.pk)
        rental.company_shop = shop_of(rental.company)
        rental.all_refunds = Refund.objects.filter(payment__rental=rental).order_by("pk")
        fee = fees.kept_when_cancelled(rental, rental.company_shop, rental.paid)
        rental.cancellation_fee = fee.amount
        rental.to_pay = max(0, rental.owed)
        rental.upi_link = upi_link(rental, rental.company_shop)
        rental.can_sign = agreements.to_sign_at_home(rental) is not None
        return Response(CustomerRentalSerializer(rental).data)


def upi_link(rental: Rental, shop: Shop) -> str | None:
    """Every UPI app in India understands this, with the amount filled in. Nobody tells us when
    they paid, so it's only for shops without a payment provider: someone there has to look."""
    amount = rental.owed
    can_pay = rental.status != Rental.Status.HELD and amount > 0
    if not can_pay or not shop.upi_id or provider_for(rental.company):
        return None
    return "upi://pay?" + urlencode(
        {
            "pa": shop.upi_id,
            "pn": shop.legal_name or rental.company.name,
            "am": f"{amount // 100}.{amount % 100:02}",
            "cu": "INR",
            "tn": f"Rental {rental.reference}",
        },
        quote_via=quote_text,
    )


class CustomerRentalView(RentalLinkView):
    @extend_schema(responses={200: CustomerRentalSerializer, 404: REFUSAL})
    def get(self, request: Request, token: str) -> Response:
        return self.answer()


class PayView(RentalLinkView):
    @extend_schema(request=None, responses={200: PaymentStartSerializer, 409: REFUSAL})
    def post(self, request: Request, token: str) -> Response:
        """Starts the payment, or continues the one that was started."""
        payment = services.next_payment(self.rental)
        answer = {
            "provider": payment.provider,
            "amount": payment.amount,
            "details": checkout_details(payment),
        }
        return Response(PaymentStartSerializer(answer).data)


class PaidView(RentalLinkView):
    @extend_schema(request=ProofInput, responses={200: CustomerRentalSerializer, 400: REFUSAL})
    def post(self, request: Request, token: str) -> Response:
        """The customer's browser says that they paid, and proves it."""
        proof = valid(ProofInput, request)
        payment = get_object_or_404(self.rental.payments, order_number=proof["order_number"])
        payments.accept_proof(payment, proof)
        return self.answer()


class CancelView(RentalLinkView):
    @extend_schema(request=None, responses={200: CustomerRentalSerializer, 409: REFUSAL})
    def post(self, request: Request, token: str) -> Response:
        services.cancel(self.rental.pk)
        return self.answer()


class AgreementView(RentalLinkView):
    @extend_schema(responses={200: AgreementDraftSerializer, 404: REFUSAL})
    def get(self, request: Request, token: str) -> Response:
        """What they can sign before they come. It's a 404 if there's nothing to sign."""
        content = agreements.to_sign_at_home(self.rental)
        if content is None:
            raise Http404
        answer = {
            "content": content,
            "fingerprint": agreements.fingerprint_of(content),
            "is_signed": False,
        }
        return Response(AgreementDraftSerializer(answer).data)

    @extend_schema(request=SignatureInput, responses={200: CustomerRentalSerializer, 409: REFUSAL})
    def post(self, request: Request, token: str) -> Response:
        signature = cast(Signature, valid(SignatureInput, request))
        agreements.sign_at_home(self.rental.pk, signature, address_of_visitor(request))
        return self.answer()


class SignedView(RentalLinkView):
    @extend_schema(responses={200: AgreementSerializer, 404: REFUSAL})
    def get(self, request: Request, token: str, agreement: UUID) -> Response:
        """What they signed, exactly as it was on that day."""
        signed = self.rental.agreements.select_related("witness")
        return Response(AgreementSerializer(get_object_or_404(signed, pk=agreement)).data)


class PaymentWebhookView(CustomerView):
    """The provider tells us what happened. The signature proves that it's really them."""

    throttle_scope = None  # type: ignore[assignment]

    @extend_schema(exclude=True)
    def post(self, request: Request, shop: str, provider: str) -> Response:
        # The signature covers the bytes as they came, so nothing may parse them first.
        body = request._request.body
        company = get_object_or_404(Company, slug=shop)
        enter_company(company.pk)
        payments.accept_webhook(company.pk, provider, body, request.headers)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PracticeBankView(CustomerView):
    """The practice bank's own page. A real provider has this on its own server."""

    order: PracticeOrder

    def initial(self, request: Request, *args: Any, **kwargs: Any) -> None:
        super().initial(request, *args, **kwargs)
        number = kwargs["order_number"]
        found = enter_company_of(lambda: PracticeOrder.objects.filter(order_number=number).first())
        if found is None:
            raise Http404
        self.order = found

    @extend_schema(responses={200: PracticeOrderSerializer, 404: REFUSAL})
    def get(self, request: Request, order_number: str) -> Response:
        return Response(PracticeOrderSerializer(self.order).data)

    @extend_schema(request=PracticeInput, responses={200: PracticeProofSerializer})
    def post(self, request: Request, order_number: str) -> Response:
        """Pays, or doesn't. Then the bank also sends a webhook, unless it "forgets"."""
        outcome = valid(PracticeInput, request)["outcome"]
        nothing = {"payment_number": "", "signature": ""}
        if outcome == "decline":
            return Response(PracticeProofSerializer(nothing).data)
        proof = practice.pay(self.order)
        if outcome == "pay_silently":
            return Response(PracticeProofSerializer(nothing).data)
        wake("rentals.tasks.practice_webhook", self.order.order_number)
        return Response(PracticeProofSerializer(proof).data)
