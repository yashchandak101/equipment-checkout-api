"""Every amount is in paise: 1050 means ₹10.50."""

from typing import Any, cast

from django.core.validators import MinValueValidator
from django.utils.text import slugify
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from companies.access import access_of
from companies.serializers import LowercaseEmail
from core.models import Category
from core.serializers import CheckOutSerializer, OwnRecordField
from core.shapes import Shape
from money.models import BY_HAND_CHOICES, Invoice, Payment, Refund
from money.services import provider_for

from .models import GSTIN, Customer, Product, Rental, RentalLine, Shop
from .quotes import Offer
from .states import GST_CODES, State

MOST_OF_ONE = 50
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

    class Meta:
        model = Shop
        fields = [
            "name",
            "slug",
            "about",
            "address",
            "phone",
            "opens_at",
            "closes_at",
            "timezone",
            "state",
            "charges_gst",
            "pays_online",
            "longest_rental_days",
            "free_cancellation_hours",
            "categories",
        ]

    def get_charges_gst(self, shop: Shop) -> bool:
        return bool(shop.gstin)

    def get_pays_online(self, shop: Shop) -> bool:
        return provider_for(shop.company) is not None

    @extend_schema_field(ShopCategorySerializer(many=True))
    def get_categories(self, shop: Shop) -> Any:
        used = Category.objects.filter(company_id=shop.company_id, products__is_published=True)
        return ShopCategorySerializer(used.distinct().order_by("name"), many=True).data


class OfferSerializer(serializers.Serializer):
    slug = serializers.CharField(source="product.slug")
    name = serializers.CharField(source="product.name")
    description = serializers.CharField(source="product.description")
    category = serializers.CharField(source="product.category.slug")
    shape = serializers.ChoiceField(source="product.category.shape", choices=Shape.choices)
    daily_price = serializers.IntegerField(source="product.daily_price")
    weekly_price = serializers.IntegerField(source="product.weekly_price", allow_null=True)
    deposit = serializers.IntegerField(source="product.deposit", help_text="For each item.")
    total = serializers.IntegerField(help_text="How many there are.")
    free = serializers.IntegerField(
        allow_null=True, help_text="How many are free on all of the chosen days."
    )
    rent = serializers.IntegerField(allow_null=True, help_text="For one, on the chosen days.")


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


class QuotedLineSerializer(serializers.Serializer):
    product = serializers.CharField(source="product.slug")
    name = serializers.CharField(source="product.name")
    quantity = serializers.IntegerField()
    rent = serializers.IntegerField()
    deposit = serializers.IntegerField()


class QuoteSerializer(serializers.Serializer):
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


class RentalLinkSerializer(serializers.Serializer):
    token = serializers.CharField(help_text="Opens this rental. Whoever has it is the customer.")


class RentedLineSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="product.name")
    product = serializers.CharField(source="product.slug")
    shape = serializers.ChoiceField(source="product.category.shape", choices=Shape.choices)

    class Meta:
        model = RentalLine
        fields = ["product", "name", "shape", "quantity", "daily_price", "rent", "deposit"]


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


AMOUNTS = ["discount", "rent", "cgst", "sgst", "igst", "deposit", "total"]
FEES = ["late_fee", "damage_fee", "fee_gst"]


class CustomerRentalSerializer(serializers.ModelSerializer):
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
            "refunds",
            "invoices",
        ]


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

    class Meta:
        model = Shop
        fields = [
            "slug",
            "is_open",
            "about",
            "address",
            "phone",
            "opens_at",
            "closes_at",
            "state",
            "gstin",
            "legal_name",
            "upi_id",
            "orders_email",
            "free_cancellation_hours",
            "can_be_paid",
        ]

    def get_can_be_paid(self, shop: Shop) -> bool:
        return provider_for(shop.company) is not None

    def validate(self, data: dict[str, Any]) -> dict[str, Any]:
        shop = cast(Shop, self.instance)
        if data.get("closes_at", shop.closes_at) <= data.get("opens_at", shop.opens_at):
            raise serializers.ValidationError({"closes_at": "It has to close after it opens."})
        gstin = data.get("gstin", shop.gstin)
        if gstin and gstin[:2] != GST_CODES[data.get("state", shop.state)]:
            raise serializers.ValidationError({"gstin": "This number is from another state."})
        return data


class ProductSerializer(serializers.ModelSerializer):
    category = OwnRecordField("slug", queryset=Category.objects.all())
    items: Any = serializers.SlugRelatedField("asset_tag", many=True, read_only=True)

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
            "is_published",
            "items",
        ]
        read_only_fields = ["slug"]

    def create(self, data: dict[str, Any]) -> Product:
        company_id = access_of(self.context["request"]).company_id
        return Product.objects.create(
            company_id=company_id, slug=free_slug(company_id, data["name"]), **data
        )


def free_slug(company_id: int, name: str) -> str:
    """Stays the same when the name changes, because customers save links."""
    slug = slugify(name)[:70] or "item"
    taken = set(
        Product.objects.filter(company_id=company_id, slug__startswith=slug).values_list(
            "slug", flat=True
        )
    )
    number = 2
    found = slug
    while found in taken:
        found, number = f"{slug}-{number}", number + 1
    return found


class ProductItemsInput(serializers.Serializer):
    asset_tags = serializers.ListField(child=serializers.CharField(max_length=32), max_length=500)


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
            "created_at",
        ]

    def get_owed(self, rental: Rental) -> int:
        return max(0, rental.owed)

    def get_summary(self, rental: Rental) -> str:
        return ", ".join(
            f"{line.quantity} x {line.product.name}" if line.quantity > 1 else line.product.name
            for line in rental.lines.all()
        )


class BookedItemSerializer(serializers.Serializer):
    asset_tag = serializers.CharField(source="asset.asset_tag")
    asset_id = serializers.IntegerField()
    product = serializers.CharField(source="asset.product.slug", default=None, allow_null=True)


class RentalDetailSerializer(RentalRowSerializer):
    customer = CustomerSerializer()
    lines = RentedLineSerializer(many=True)
    booked_items = BookedItemSerializer(many=True, source="active_bookings")
    checkouts = CheckOutSerializer(many=True)
    payments = PaymentSerializer(many=True)
    invoices = InvoiceSerializer(many=True)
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
            "made_by",
            "customer",
            "lines",
            "booked_items",
            "checkouts",
            "payments",
            "invoices",
            "link_token",
        ]


class HandOverInput(serializers.Serializer):
    asset_tags = serializers.ListField(
        child=serializers.CharField(max_length=32), allow_empty=False, max_length=200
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


class ExtensionSerializer(serializers.Serializer):
    last_day = serializers.DateField()
    rent = serializers.IntegerField(help_text="On top of what they pay already.")
    cgst = serializers.IntegerField(source="gst.cgst")
    sgst = serializers.IntegerField(source="gst.sgst")
    igst = serializers.IntegerField(source="gst.igst")
    total = serializers.IntegerField()


class KnownCustomerSerializer(CustomerSerializer):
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
