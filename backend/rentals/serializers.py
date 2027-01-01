"""Every amount is in paise: 1050 means ₹10.50."""

from datetime import date
from typing import TYPE_CHECKING, Any, cast

from django.core.validators import MinValueValidator
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from common import storage
from companies.access import access_of
from companies.serializers import LowercaseEmail
from core.models import Category
from core.serializers import CheckOutSerializer, OwnRecordField
from core.shapes import Shape
from money.models import BY_HAND_CHOICES, Invoice, Payment, Refund
from money.services import provider_for
from photos.models import Photo
from photos.serializers import PhotoIds, ShopPhotoSerializer

from .messages import to_the_shop
from .models import (
    GSTIN,
    USUAL_GST,
    Agreement,
    Contact,
    Customer,
    IdKind,
    Product,
    Rental,
    RentalLine,
    Shop,
)
from .prices import GST_RATES
from .quotes import Offer, Quote, today_at
from .shelf import MOST_AT_ONCE, PRICES, free_slugs
from .states import GST_CODES, State

if TYPE_CHECKING:
    from .services import Extension

MOST_OF_ONE = 50
MOST_IN_A_KIT = 20
# Ten crore rupees. Nobody rents that, but everyone hits a key too often sometimes.
MOST_MONEY = 100_000_000_00


# --- What customers see ---------------------------------------------------------------------


class ShopCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["slug", "name", "shape"]


class ShopFrontSerializer(serializers.ModelSerializer):
    """A shop, as customers see it."""

    name = serializers.CharField(source="company.name")
    slug = serializers.CharField(source="company.slug")
    timezone = serializers.CharField(source="company.timezone")
    longest_rental_days = serializers.IntegerField(source="company.longest_loan_days")
    charges_gst = serializers.SerializerMethodField()
    pays_online = serializers.SerializerMethodField(
        help_text="Otherwise people ask for things, and pay when they pick them up."
    )
    categories = serializers.SerializerMethodField()
    whatsapp = serializers.SerializerMethodField(help_text="Opens a chat with the shop.")

    class Meta:
        model = Shop
        fields = [
            "name",
            "slug",
            "about",
            "address",
            "phone",
            "whatsapp",
            "opens_at",
            "closes_at",
            "closed_weekdays",
            "holidays",
            "timezone",
            "state",
            "charges_gst",
            "pays_online",
            "longest_rental_days",
            "free_cancellation_hours",
            "categories",
        ]

    def get_whatsapp(self, shop: Shop) -> str | None:
        return to_the_shop(shop, f"Hi {shop.company.name}, I'd like to rent something.")

    def get_charges_gst(self, shop: Shop) -> bool:
        return bool(shop.gstin)

    def get_pays_online(self, shop: Shop) -> bool:
        return provider_for(shop.company) is not None

    @extend_schema_field(ShopCategorySerializer(many=True))
    def get_categories(self, shop: Shop) -> Any:
        used = Category.objects.filter(company_id=shop.company_id, products__is_published=True)
        return ShopCategorySerializer(used.distinct().order_by("name"), many=True).data


class InsideSerializer(serializers.Serializer):
    """Something that's in a kit."""

    product = serializers.CharField(source="product.slug")
    in_shop = serializers.BooleanField(
        source="product.is_published", help_text="Customers can also rent it by itself."
    )
    name = serializers.CharField(source="product.name")
    shape = serializers.ChoiceField(source="product.category.shape", choices=Shape.choices)
    parts = serializers.ListField(
        source="product.parts", child=serializers.CharField(), help_text="What comes with it."
    )
    quantity = serializers.IntegerField(help_text="In one kit.")


class KitContentSerializer(InsideSerializer):
    daily_price = serializers.IntegerField(
        source="product.daily_price", help_text="For one of them, by itself."
    )


class OfferSerializer(serializers.Serializer):
    slug = serializers.CharField(source="product.slug")
    name = serializers.CharField(source="product.name")
    description = serializers.CharField(source="product.description")
    category = serializers.CharField(source="product.category.slug")
    shape = serializers.ChoiceField(source="product.category.shape", choices=Shape.choices)
    daily_price = serializers.IntegerField(source="product.daily_price")
    weekly_price = serializers.IntegerField(source="product.weekly_price", allow_null=True)
    deposit = serializers.IntegerField(source="product.deposit", help_text="For each item.")
    parts = serializers.ListField(
        source="product.parts", child=serializers.CharField(), help_text="What comes with it."
    )
    contents = KitContentSerializer(
        source="product.contents.all", many=True, help_text="Only kits have some."
    )
    photos = serializers.SerializerMethodField()
    total = serializers.IntegerField(help_text="How many there are.")
    free = serializers.IntegerField(
        allow_null=True, help_text="How many are free on all of the chosen days."
    )
    rent = serializers.IntegerField(allow_null=True, help_text="For one, on the chosen days.")

    @extend_schema_field(ShopPhotoSerializer(many=True))
    def get_photos(self, offer: Offer) -> Any:
        ready = [one for one in offer.product.photos.all() if one.status == Photo.Status.READY]
        return ShopPhotoSerializer(ready, many=True).data


class CounterOfferSerializer(OfferSerializer):
    scanned = serializers.SerializerMethodField(
        help_text="The tag of the item, if you searched for one."
    )

    def get_scanned(self, offer: Offer) -> str | None:
        return self.context["scanned"]


class FreeDaySerializer(serializers.Serializer):
    day = serializers.DateField()
    free = serializers.IntegerField()


class ProductDetailSerializer(serializers.Serializer):
    offer = OfferSerializer()
    calendar = FreeDaySerializer(many=True, help_text="The next 90 days.")


class DaysInput(serializers.Serializer):
    first_day = serializers.DateField()
    last_day = serializers.DateField()


class ProductSearchInput(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=100)
    category = serializers.SlugField(required=False)
    first_day = serializers.DateField(required=False)
    last_day = serializers.DateField(required=False)

    def validate(self, data: dict[str, Any]) -> dict[str, Any]:
        if ("first_day" in data) != ("last_day" in data):
            raise serializers.ValidationError("Give both days, or none.")
        return data


class WantedInput(serializers.Serializer):
    product = serializers.SlugField(help_text="Its slug.")
    quantity = serializers.IntegerField(min_value=1, max_value=MOST_OF_ONE)


class QuoteInput(DaysInput):
    lines = serializers.ListField(child=WantedInput(), min_length=1, max_length=20)
    state = serializers.ChoiceField(choices=State.choices, help_text="Where the customer lives.")

    def validate_lines(self, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if len({line["product"] for line in lines}) != len(lines):
            raise serializers.ValidationError("Every product can only be here once.")
        return lines


class TaxedSerializer(serializers.Serializer):
    """Everything with the same rate of GST."""

    percent = serializers.IntegerField()
    amount = serializers.IntegerField(help_text="Without the tax.")
    cgst = serializers.IntegerField()
    sgst = serializers.IntegerField()
    igst = serializers.IntegerField()


class WithTaxes(serializers.Serializer):
    """For everything with a bill, see prices.py."""

    rounding = serializers.IntegerField(
        source="bill.rounding", help_text="So that the total is in whole rupees."
    )
    taxes = serializers.SerializerMethodField(
        help_text="The tax again, for each rate. The highest one comes first."
    )

    @extend_schema_field(TaxedSerializer(many=True))
    def get_taxes(self, source: Quote | Extension | Rental) -> Any:
        return source.bill.as_data()


class QuotedLineSerializer(serializers.Serializer):
    product = serializers.CharField(source="product.slug")
    name = serializers.CharField(source="product.name")
    quantity = serializers.IntegerField()
    rent = serializers.IntegerField()
    deposit = serializers.IntegerField()


class QuoteSerializer(WithTaxes):
    days = serializers.IntegerField()
    lines = QuotedLineSerializer(many=True)
    discount = serializers.IntegerField(help_text="Already taken off the rent.")
    rent = serializers.IntegerField()
    cgst = serializers.IntegerField(source="gst.cgst")
    sgst = serializers.IntegerField(source="gst.sgst")
    igst = serializers.IntegerField(source="gst.igst")
    deposit = serializers.IntegerField()
    total = serializers.IntegerField()


class PhoneField(serializers.RegexField):
    """Spaces and dashes are fine. It takes eight digits to be a phone number, though."""

    default_error_messages = {"invalid": "This isn't a phone number."}

    def __init__(self, **options: Any) -> None:
        super().__init__(r"^\+?[ -]*([0-9][ -]*){8,15}$", max_length=20, **options)


class CustomerInput(serializers.Serializer):
    full_name = serializers.CharField(max_length=120)
    email = LowercaseEmail(max_length=150)
    phone = PhoneField()
    address = serializers.CharField(max_length=500)
    gstin = serializers.CharField(
        max_length=15, required=False, allow_blank=True, default="", validators=[GSTIN]
    )


class RentInput(QuoteInput):
    customer = CustomerInput()


def check_state_of(gstin: str, state: str) -> None:
    """Which tax it is depends on the state. For a registered company, its number says which."""
    if gstin and gstin[:2] != GST_CODES[State(state)]:
        raise serializers.ValidationError({"gstin": ["This number is from another state."]})


def in_state(customer: dict[str, Any], state: str) -> dict[str, Any]:
    """Someone new, together with where they live."""
    try:
        check_state_of(customer["gstin"], state)
    except serializers.ValidationError as error:
        raise serializers.ValidationError({"customer": error.detail}) from error
    return customer | {"state": state}


class RentalLinkSerializer(serializers.Serializer):
    token = serializers.CharField(help_text="Opens this rental. Whoever has it is the customer.")


class RentedLineSerializer(serializers.ModelSerializer):
    contents = InsideSerializer(many=True, help_text="Only kits have some.")
    name = serializers.CharField(source="product.name")
    product = serializers.CharField(source="product.slug")
    shape = serializers.ChoiceField(source="product.category.shape", choices=Shape.choices)
    parts = serializers.ListField(
        source="product.parts", child=serializers.CharField(), help_text="What comes with it."
    )

    class Meta:
        model = RentalLine
        fields = [
            "product",
            "name",
            "shape",
            "parts",
            "contents",
            "quantity",
            "daily_price",
            "rent",
            "deposit",
        ]


class RefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = Refund
        fields = ["id", "amount", "reason", "status", "provider", "created_at"]


class InvoiceSerializer(serializers.ModelSerializer):
    number = serializers.CharField(source="__str__")
    content = serializers.JSONField()

    class Meta:
        model = Invoice
        fields = ["id", "number", "content", "created_at"]


class SomeoneSerializer(serializers.Serializer):
    """The name and the address are the ones from that day."""

    name = serializers.CharField()
    phone = serializers.CharField()
    address = serializers.CharField()


class ShopThenSerializer(SomeoneSerializer):
    gstin = serializers.CharField()


class AgreedItemSerializer(serializers.Serializer):
    tag = serializers.CharField()
    name = serializers.CharField()
    serial_number = serializers.CharField(allow_blank=True)
    parts = serializers.ListField(child=serializers.CharField())
    worth = serializers.IntegerField(allow_null=True)


class AgreementTextSerializer(serializers.Serializer):
    """Everything that's in an agreement, word for word."""

    shop = ShopThenSerializer()
    customer = SomeoneSerializer()
    reference = serializers.CharField()
    first_day = serializers.DateField()
    last_day = serializers.DateField()
    back_by = serializers.DateTimeField()
    items = AgreedItemSerializer(many=True)
    rent = serializers.IntegerField()
    tax = serializers.IntegerField()
    rounding = serializers.IntegerField(default=0)
    deposit = serializers.IntegerField()
    total = serializers.IntegerField()
    promise = serializers.CharField()
    terms = serializers.CharField(allow_blank=True)


class AgreementDraftSerializer(serializers.Serializer):
    content: Any = AgreementTextSerializer()
    fingerprint = serializers.CharField(help_text="Send this with the signature.")
    is_signed = serializers.BooleanField(help_text="They've signed for exactly this already.")


class SignedSerializer(serializers.ModelSerializer):
    witness = serializers.CharField(
        source="witness.full_name",
        default=None,
        allow_null=True,
        help_text="Who was there. Empty if they signed on their own page.",
    )

    class Meta:
        model = Agreement
        fields = ["id", "signed_by", "signed_at", "witness"]


class AgreementSerializer(SignedSerializer):
    content: Any = AgreementTextSerializer()
    strokes = serializers.ListField(
        child=serializers.ListField(child=serializers.IntegerField()),
        help_text="Lines of a pen, each as x, y, x, y, in a box of 1000 by 300.",
    )

    class Meta(SignedSerializer.Meta):
        fields = [*SignedSerializer.Meta.fields, "content", "strokes", "fingerprint"]


class StrokeField(serializers.ListField):
    def __init__(self) -> None:
        number = serializers.IntegerField(min_value=0, max_value=1000)
        super().__init__(child=number, min_length=2, max_length=2000)

    def to_internal_value(self, data: Any) -> list[int]:
        numbers = super().to_internal_value(data)
        if len(numbers) % 2:
            raise serializers.ValidationError("Every point needs an x and a y.")
        return numbers


class SignatureInput(serializers.Serializer):
    name = serializers.CharField(max_length=120, help_text="Of the person who signs.")
    strokes = serializers.ListField(
        child=StrokeField(),
        max_length=300,
        help_text="Lines of a pen, each as x, y, x, y, in a box of 1000 by 300. Empty if they"
        " can't draw, and then typing their name counts.",
    )
    fingerprint = serializers.CharField(max_length=64, help_text="Of what they read.")

    def validate_strokes(self, strokes: list[list[int]]) -> list[list[int]]:
        if strokes and sum(len(stroke) for stroke in strokes) < 20:
            raise serializers.ValidationError("That's only a dot. Please sign again.")
        return strokes


AMOUNTS = ["discount", "rent", "cgst", "sgst", "igst", "taxes", "rounding", "deposit", "total"]
FEES = ["late_fee", "damage_fee", "fee_gst", "fee_rounding"]


class CustomerRentalSerializer(WithTaxes, serializers.ModelSerializer):
    """A rental, as the customer sees it."""

    shop = ShopFrontSerializer(source="company_shop")
    customer_name = serializers.CharField(source="customer.full_name")
    email = serializers.CharField(source="customer.email")
    lines = RentedLineSerializer(many=True)
    refunds = RefundSerializer(many=True, source="all_refunds")
    invoices = InvoiceSerializer(many=True)
    to_pay = serializers.IntegerField(help_text="What's open right now.")
    upi_link = serializers.CharField(
        allow_null=True, help_text="Opens a UPI app, if that's the only way to pay from home."
    )
    cancellation_fee = serializers.IntegerField(help_text="If they cancelled now, without tax.")
    can_sign = serializers.BooleanField(help_text="There's an agreement to sign before they come.")
    whatsapp = serializers.SerializerMethodField(help_text="A chat with the shop about this.")
    agreements = SignedSerializer(many=True)

    class Meta:
        model = Rental
        fields = [
            "reference",
            "status",
            "first_day",
            "last_day",
            "days",
            "starts_at",
            "ends_at",
            "held_until",
            "is_request",
            "shop",
            "customer_name",
            "email",
            "lines",
            *AMOUNTS,
            *FEES,
            "to_pay",
            "upi_link",
            "cancellation_fee",
            "can_sign",
            "whatsapp",
            "agreements",
            "refunds",
            "invoices",
        ]

    def get_whatsapp(self, rental: Any) -> str | None:
        return to_the_shop(rental.company_shop, f"Hi, it's about my rental {rental.reference}.")


class PaymentStartSerializer(serializers.Serializer):
    provider = serializers.CharField()
    amount = serializers.IntegerField()
    details = serializers.DictField(help_text="For the provider's own page or script.")


class ProofInput(serializers.Serializer):
    """What the provider gave the browser after paying."""

    order_number = serializers.CharField(max_length=64)
    payment_number = serializers.CharField(max_length=64)
    signature = serializers.CharField(max_length=200)


class PracticeOrderSerializer(serializers.Serializer):
    order_number = serializers.CharField()
    amount = serializers.IntegerField()
    status = serializers.CharField()


class PracticeInput(serializers.Serializer):
    outcome = serializers.ChoiceField(
        choices=[
            ("pay", "Pay"),
            ("pay_silently", "Pay, but lose both messages about it"),
            ("decline", "Decline"),
        ]
    )


class PracticeProofSerializer(serializers.Serializer):
    payment_number = serializers.CharField(allow_blank=True)
    signature = serializers.CharField(allow_blank=True)


# --- What the company sees ------------------------------------------------------------------


class ShopSerializer(serializers.ModelSerializer):
    slug = serializers.CharField(source="company.slug", read_only=True)
    can_be_paid = serializers.SerializerMethodField(help_text="A payment provider is connected.")
    whatsapp = PhoneField(required=False, allow_blank=True)
    closed_weekdays = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=7),
        required=False,
        help_text="1 is Monday, and 7 is Sunday. Customers can't pick up or bring back then.",
    )
    holidays = serializers.ListField(
        child=serializers.DateField(),
        required=False,
        max_length=100,
        help_text="Single days on which the shop is closed too. Those that are over disappear.",
    )

    class Meta:
        model = Shop
        fields = [
            "slug",
            "is_open",
            "about",
            "address",
            "phone",
            "whatsapp",
            "opens_at",
            "closes_at",
            "closed_weekdays",
            "holidays",
            "state",
            "gstin",
            "legal_name",
            "upi_id",
            "orders_email",
            "needs_signature",
            "terms",
            "needs_id",
            "free_cancellation_hours",
            "can_be_paid",
        ]

    def validate_closed_weekdays(self, days: list[int]) -> list[int]:
        if len(set(days)) == 7:
            raise serializers.ValidationError("It has to be open on at least one day.")
        return sorted(set(days))

    def validate_holidays(self, days: list[date]) -> list[date]:
        return sorted({day for day in days if day >= today_at(cast(Shop, self.instance))})

    def get_can_be_paid(self, shop: Shop) -> bool:
        return provider_for(shop.company) is not None

    def validate(self, data: dict[str, Any]) -> dict[str, Any]:
        shop = cast(Shop, self.instance)
        if data.get("closes_at", shop.closes_at) <= data.get("opens_at", shop.opens_at):
            raise serializers.ValidationError({"closes_at": "It has to close after it opens."})
        check_state_of(data.get("gstin", shop.gstin), data.get("state", shop.state))
        return data


class InKitSerializer(serializers.Serializer):
    product = serializers.SlugField(source="product.slug", help_text="Its slug.")
    name = serializers.CharField(source="product.name", read_only=True)
    quantity = serializers.IntegerField(min_value=1, max_value=MOST_OF_ONE)


class ProductSerializer(serializers.ModelSerializer):
    category = OwnRecordField("slug", queryset=Category.objects.all())
    gst_percent = serializers.ChoiceField(
        choices=GST_RATES,
        default=USUAL_GST,
        help_text="Renting something out has the same rate as selling it.",
    )
    items: Any = serializers.SlugRelatedField("asset_tag", many=True, read_only=True)
    contents = InKitSerializer(
        many=True,
        required=False,
        help_text="Makes it a kit: something that you put together from other products when"
        " someone rents it. Without any contents, it's a normal product.",
    )
    photos = ShopPhotoSerializer(many=True, read_only=True)
    photo_ids = PhotoIds(
        write_only=True,
        help_text="All of its photos, in this order. Customers see the first one in the list."
        " Without this field, the photos stay as they are.",
    )

    class Meta:
        model = Product
        fields = [
            "id",
            "slug",
            "name",
            "description",
            "category",
            "daily_price",
            "weekly_price",
            "deposit",
            "gst_percent",
            "parts",
            "worth",
            "is_published",
            "items",
            "contents",
            "photos",
            "photo_ids",
        ]
        read_only_fields = ["slug"]

    def validate_contents(self, contents: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if len({one["product"]["slug"] for one in contents}) != len(contents):
            raise serializers.ValidationError("Every product can only be here once.")
        if len(contents) > MOST_IN_A_KIT:
            raise serializers.ValidationError(f"A kit has {MOST_IN_A_KIT} things at most.")
        return contents

    def create(self, data: dict[str, Any]) -> Product:
        company_id = access_of(self.context["request"]).company_id
        return Product.objects.create(
            company_id=company_id, slug=free_slugs(company_id, [data["name"]])[0], **data
        )


class ProductItemsInput(serializers.Serializer):
    asset_tags = serializers.ListField(child=serializers.CharField(max_length=32), max_length=500)


class ProductPricesSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = PRICES


class UnpricedSerializer(serializers.Serializer):
    name = serializers.CharField()
    category = serializers.SlugField()
    asset_tags = serializers.ListField(child=serializers.CharField())
    prices = ProductPricesSerializer(
        source="product",
        allow_null=True,
        help_text="If your shop has the same thing already. Then these items join it.",
    )


class ShelfSerializer(serializers.Serializer):
    things = UnpricedSerializer(many=True)
    more = serializers.IntegerField(help_text="How many others there are. They come afterwards.")


class PricedSerializer(serializers.ModelSerializer):
    gst_percent = serializers.ChoiceField(choices=GST_RATES, default=USUAL_GST)
    asset_tags = serializers.ListField(
        child=serializers.CharField(max_length=32), min_length=1, max_length=5000
    )

    class Meta:
        model = Product
        fields = [
            "name",
            "daily_price",
            "weekly_price",
            "deposit",
            "gst_percent",
            "worth",
            "asset_tags",
        ]


class PricesInput(serializers.Serializer):
    products = serializers.ListField(
        child=PricedSerializer(), min_length=1, max_length=MOST_AT_ONCE
    )


class CustomerSerializer(serializers.ModelSerializer):
    """Someone who rented before. Their email may be empty, and the phone number never is."""

    email = LowercaseEmail(max_length=150, allow_blank=True)
    phone = PhoneField()

    class Meta:
        model = Customer
        fields = [
            "id",
            "full_name",
            "email",
            "phone",
            "address",
            "state",
            "gstin",
            "note",
            "is_blocked",
        ]

    def validate(self, data: dict[str, Any]) -> dict[str, Any]:
        known = cast(Customer, self.instance)
        if "gstin" in data or "state" in data:
            check_state_of(data.get("gstin", known.gstin), data.get("state", known.state))
        return data


class IdCheckSerializer(serializers.ModelSerializer):
    kind = serializers.ChoiceField(source="id_kind", choices=IdKind.choices)
    ending = serializers.CharField(source="id_ending", help_text="The last four characters.")
    seen_at = serializers.DateTimeField(source="id_seen_at")
    seen_by = serializers.CharField(source="id_seen_by.full_name")
    has_photos = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = ["kind", "ending", "seen_at", "seen_by", "has_photos"]

    def get_has_photos(self, customer: Customer) -> bool:
        return customer.id_photos.exists()


class CustomerWithIdSerializer(CustomerSerializer):
    id_check = serializers.SerializerMethodField(
        help_text="Empty until someone at the shop looked at their ID."
    )

    class Meta(CustomerSerializer.Meta):
        fields = [*CustomerSerializer.Meta.fields, "id_check"]

    @extend_schema_field(IdCheckSerializer(allow_null=True))
    def get_id_check(self, customer: Customer) -> dict[str, Any] | None:
        return IdCheckSerializer(customer).data if customer.id_seen_at else None


class IdCheckInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=IdKind.choices)
    ending = serializers.RegexField(
        r"^[0-9A-Za-z]{4}$",
        help_text="The last four characters. Never send the whole number.",
        error_messages={"invalid": "Only the last four characters, please."},
    )
    photos = PhotoIds()


class IdPhotoSerializer(serializers.Serializer):
    url = serializers.SerializerMethodField(help_text="Works for five minutes.")

    def get_url(self, photo: Photo) -> str:
        return storage.address_of(photo.key("large"), seconds=5 * 60)


class PaymentSerializer(serializers.ModelSerializer):
    refunds = RefundSerializer(many=True)
    is_by_hand = serializers.BooleanField()
    taken_by = serializers.CharField(
        source="taken_by.full_name", default=None, allow_null=True, help_text="Only by hand."
    )

    class Meta:
        model = Payment
        fields = [
            "id",
            "purpose",
            "provider",
            "is_by_hand",
            "order_number",
            "payment_number",
            "note",
            "taken_by",
            "amount",
            "refunded",
            "status",
            "created_at",
            "paid_at",
            "refunds",
        ]


class RentalRowSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.full_name")
    summary = serializers.SerializerMethodField(help_text="Such as '2 x Sony FX3, Tripod'.")
    paid = serializers.IntegerField(help_text="Without what went back.")
    owed = serializers.SerializerMethodField(help_text="What's still open.")
    last_contact = serializers.DateTimeField(
        allow_null=True, help_text="When someone wrote to them or called them about this."
    )

    class Meta:
        model = Rental
        fields = [
            "reference",
            "status",
            "customer_name",
            "first_day",
            "last_day",
            "summary",
            "is_request",
            "total",
            "paid",
            "owed",
            "late_fee",
            "last_contact",
            "created_at",
        ]

    def get_owed(self, rental: Rental) -> int:
        return max(0, rental.owed)

    def get_summary(self, rental: Rental) -> str:
        return ", ".join(
            f"{line.quantity} x {line.product.name}" if line.quantity > 1 else line.product.name
            for line in rental.lines.all()
        )


class ContactSerializer(serializers.ModelSerializer):
    by = serializers.CharField(
        source="by.full_name",
        default=None,
        allow_null=True,
        help_text="Empty if Kitroom wrote an email by itself.",
    )

    class Meta:
        model = Contact
        fields = ["id", "way", "about", "note", "by", "at"]


class ContactInput(serializers.Serializer):
    way = serializers.ChoiceField(choices=[Contact.Way.WHATSAPP, Contact.Way.CALL])
    about = serializers.CharField(max_length=120)
    note = serializers.CharField(
        max_length=500, allow_blank=True, default="", help_text="What they said."
    )


class MessageSerializer(serializers.Serializer):
    about = serializers.CharField(help_text="For a button.")
    text = serializers.CharField()
    whatsapp = serializers.CharField(help_text="Opens WhatsApp with this text.")


class NeedSerializer(serializers.Serializer):
    """So many items of one product have to leave the shelf. What's in a kit is in here, and the
    kit isn't."""

    product = serializers.CharField(source="product.slug")
    name = serializers.CharField(source="product.name")
    shape = serializers.ChoiceField(source="product.category.shape", choices=Shape.choices)
    parts = serializers.ListField(
        source="product.parts", child=serializers.CharField(), help_text="What comes with it."
    )
    quantity = serializers.IntegerField()


class BookedItemSerializer(serializers.Serializer):
    asset_tag = serializers.CharField(source="asset.asset_tag")
    asset_id = serializers.IntegerField()
    product = serializers.CharField(source="asset.product.slug", default=None, allow_null=True)


class RentalDetailSerializer(WithTaxes, RentalRowSerializer):
    customer = CustomerWithIdSerializer()
    lines = RentedLineSerializer(many=True)
    needs = NeedSerializer(many=True)
    booked_items = BookedItemSerializer(many=True, source="active_bookings")
    checkouts = CheckOutSerializer(many=True)
    payments = PaymentSerializer(many=True)
    invoices = InvoiceSerializer(many=True)
    agreements = SignedSerializer(many=True)
    contacts = ContactSerializer(many=True)
    needs_id = serializers.BooleanField(
        help_text="Someone has to look at their ID before they get anything."
    )
    needs_signature = serializers.BooleanField(
        help_text="They haven't signed for the booked items yet, and your shop wants that."
    )
    made_by = serializers.CharField(
        source="made_by.full_name",
        default=None,
        allow_null=True,
        help_text="Who did it at the counter. Empty if the customer did it online.",
    )
    link_token = serializers.CharField(help_text="Opens the customer's page.")

    class Meta(RentalRowSerializer.Meta):
        fields = [
            *RentalRowSerializer.Meta.fields,
            "days",
            "starts_at",
            "ends_at",
            "held_until",
            "handed_over_at",
            "returned_at",
            "ended_at",
            *[name for name in AMOUNTS if name != "total"],
            "damage_fee",
            "fee_gst",
            "fee_rounding",
            "made_by",
            "customer",
            "lines",
            "needs",
            "booked_items",
            "checkouts",
            "payments",
            "invoices",
            "agreements",
            "contacts",
            "needs_id",
            "needs_signature",
            "link_token",
        ]


class TakenInput(serializers.Serializer):
    asset_tags = serializers.ListField(
        child=serializers.CharField(max_length=32), allow_empty=False, max_length=200
    )
    without = serializers.DictField(
        child=serializers.ListField(child=serializers.CharField(max_length=60), max_length=20),
        default=dict,
        help_text='What stays here, by the tag of its item: `{"CAM-008": ["Charger"]}`.'
        " Everything else that belongs to an item goes along.",
    )


class HandOverInput(TakenInput):
    signature = SignatureInput(
        required=False, allow_null=True, default=None, help_text="If they sign at the counter."
    )
    pays_later = serializers.BooleanField(
        default=False, help_text="Otherwise it's refused while something is open."
    )


class PayBackInput(serializers.Serializer):
    pay_back_by = serializers.ChoiceField(
        choices=BY_HAND_CHOICES,
        required=False,
        allow_null=True,
        default=None,
        help_text="If you just paid it back by hand. Otherwise, online payments go back by"
        " themselves, and the others wait for you.",
    )


class CloseInput(PayBackInput):
    damage_fee = serializers.IntegerField(
        default=0, max_value=MOST_MONEY, validators=[MinValueValidator(0)]
    )


# --- At the counter -------------------------------------------------------------------------


class PaymentByHandInput(serializers.Serializer):
    amount = serializers.IntegerField(min_value=1, max_value=MOST_MONEY)
    provider = serializers.ChoiceField(choices=BY_HAND_CHOICES)
    note = serializers.CharField(
        max_length=80,
        required=False,
        allow_blank=True,
        default="",
        help_text="Such as the number of the UPI payment.",
    )


class PaidBackInput(serializers.Serializer):
    provider = serializers.ChoiceField(choices=BY_HAND_CHOICES)


class CounterQuoteInput(QuoteInput):
    state = serializers.ChoiceField(
        choices=State.choices, required=False, help_text="Leave it out for your own."
    )
    discount = serializers.IntegerField(default=0, min_value=0, max_value=MOST_MONEY)
    deposit = serializers.IntegerField(
        default=None,
        allow_null=True,
        min_value=0,
        max_value=MOST_MONEY,
        help_text="Leave it out for the usual one.",
    )


class NewCustomerInput(CustomerInput):
    """The phone number is enough to find them again."""

    email = LowercaseEmail(max_length=150, required=False, allow_blank=True, default="")
    address = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class CounterRentInput(CounterQuoteInput):
    customer_id = serializers.IntegerField(
        required=False, allow_null=True, default=None, help_text="Someone you know already."
    )
    customer = NewCustomerInput(
        required=False, allow_null=True, default=None, help_text="Or someone new."
    )
    payment = PaymentByHandInput(
        required=False, allow_null=True, default=None, help_text="What they pay right away."
    )

    def validate(self, data: dict[str, Any]) -> dict[str, Any]:
        if (data["customer_id"] is None) == (data["customer"] is None):
            raise serializers.ValidationError({"customer": "Say who rents: one customer."})
        return data


class LastDayInput(serializers.Serializer):
    last_day = serializers.DateField()


class ExtensionSerializer(WithTaxes):
    last_day = serializers.DateField()
    rent = serializers.IntegerField(help_text="On top of what they pay already.")
    cgst = serializers.IntegerField(source="gst.cgst")
    sgst = serializers.IntegerField(source="gst.sgst")
    igst = serializers.IntegerField(source="gst.igst")
    total = serializers.IntegerField()


class CustomerRowSerializer(CustomerSerializer):
    rental_count = serializers.IntegerField(help_text="What they really picked up.")
    late_count = serializers.IntegerField(help_text="How often something came back late.")
    last_rented_on = serializers.DateField(allow_null=True)

    class Meta(CustomerSerializer.Meta):
        fields = [
            *CustomerSerializer.Meta.fields,
            "rental_count",
            "late_count",
            "last_rented_on",
            "created_at",
        ]


class KnownCustomerSerializer(CustomerRowSerializer, CustomerWithIdSerializer):
    class Meta(CustomerRowSerializer.Meta):
        fields = [*CustomerRowSerializer.Meta.fields, "id_check"]
