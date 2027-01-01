from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from companies.access import access_of
from companies.roles import Can
from photos.serializers import PhotoIds, PhotoSerializer

from .models import Asset, Category, CheckOut, Location, Reservation


class OwnRecordField(serializers.SlugRelatedField):
    """Refers to another record of the same company. Other companies' records don't exist here."""

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return (
            super().get_queryset().filter(company_id=access_of(self.context["request"]).company_id)
        )


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "slug", "shape"]
        read_only_fields = ["slug"]
        # Without one, the API picks a shape that suits the name.
        extra_kwargs = {"shape": {"required": False}}


class LocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Location
        fields = ["id", "name", "address"]


# Colleagues are no secret. A customer's name is only for those who deal with customers.
A_CUSTOMER = "A customer"


class CurrentHolderSerializer(serializers.Serializer):
    checkout_id = serializers.IntegerField(source="id")
    employee_code = serializers.CharField(
        source="employee.employee_code", default=None, allow_null=True
    )
    full_name = serializers.SerializerMethodField()
    is_customer = serializers.SerializerMethodField(help_text="It's rented out.")
    due_at = serializers.DateTimeField()

    def get_full_name(self, checkout: CheckOut) -> str:
        may_know = checkout.employee or self.context["access"].can(Can.MANAGE_RENTALS)
        return checkout.holder_name if may_know else A_CUSTOMER

    def get_is_customer(self, checkout: CheckOut) -> bool:
        return checkout.rental_id is not None


class HolderFields(serializers.Serializer):
    """Who has something, or who booked it: an employee, or a customer who rents it."""

    employee_code = serializers.CharField(
        source="employee.employee_code", default=None, allow_null=True
    )
    employee_name = serializers.CharField(
        source="employee.full_name", default=None, allow_null=True
    )
    rental = serializers.CharField(
        source="rental.reference",
        default=None,
        allow_null=True,
        help_text="Set when a customer rents it. Then the employee is empty.",
    )
    customer_name = serializers.CharField(
        source="rental.customer.full_name", default=None, allow_null=True
    )


class AssetSerializer(serializers.ModelSerializer):
    category = OwnRecordField("slug", queryset=Category.objects.all())
    location = OwnRecordField(
        "name", queryset=Location.objects.all(), required=False, allow_null=True
    )

    class Meta:
        model = Asset
        fields = [
            "id",
            "asset_tag",
            "label_code",
            "name",
            "category",
            "location",
            "serial_number",
            "status",
            "purchase_date",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["status", "label_code"]
        extra_kwargs = {
            "asset_tag": {
                "required": False,
                "allow_blank": True,
                "help_text": "A new item without one gets the next number of its category.",
            }
        }

    def validate_asset_tag(self, tag: str) -> str:
        if self.partial and not tag:
            raise serializers.ValidationError("Every item needs a tag.")
        return tag


class AssetDetailSerializer(AssetSerializer):
    current_holder = serializers.SerializerMethodField()

    class Meta(AssetSerializer.Meta):
        fields = [*AssetSerializer.Meta.fields, "current_holder"]

    @extend_schema_field(CurrentHolderSerializer(allow_null=True))
    def get_current_holder(self, asset: Asset) -> dict[str, object] | None:
        if asset.status != Asset.Status.CHECKED_OUT:
            return None
        checkouts = asset.checkouts.select_related("employee", "rental__customer")
        checkout = checkouts.filter(returned_at=None).first()
        context = {"access": access_of(self.context["request"])}
        return CurrentHolderSerializer(checkout, context=context).data if checkout else None


class BusyPeriodSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["checked_out", "reserved"])
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()


HAPPENED_AT = serializers.DateTimeField(
    required=False,
    help_text="For apps that were offline: when it really happened, up to 3 days ago.",
)


class CheckOutInput(serializers.Serializer):
    asset_tag = serializers.CharField()
    employee_code = serializers.CharField(
        required=False, help_text="Leave this out to check out for yourself."
    )
    due_at = serializers.DateTimeField()
    happened_at = HAPPENED_AT
    photos = PhotoIds()


class ReturnInput(serializers.Serializer):
    condition_note = serializers.CharField(required=False, allow_blank=True, default="")
    needs_maintenance = serializers.BooleanField(required=False, default=False)
    missing = serializers.ListField(
        child=serializers.CharField(max_length=60),
        max_length=20,
        required=False,
        default=list,
        help_text="Which of the check-out's `parts` didn't come back.",
    )
    happened_at = HAPPENED_AT
    photos = PhotoIds()


class CheckOutSerializer(HolderFields, serializers.ModelSerializer):
    asset_tag = serializers.CharField(source="asset.asset_tag")
    asset_name = serializers.CharField(source="asset.name")
    photos = PhotoSerializer(many=True, read_only=True)

    class Meta:
        model = CheckOut
        fields = [
            "id",
            "asset_id",
            "asset_tag",
            "asset_name",
            "employee_code",
            "employee_name",
            "rental",
            "customer_name",
            "checked_out_at",
            "due_at",
            "returned_at",
            "condition_note",
            "parts",
            "missing",
            "photos",
        ]
        read_only_fields = fields


class ReservationInput(serializers.Serializer):
    asset_tag = serializers.CharField()
    employee_code = serializers.CharField(
        required=False, help_text="Leave this out to book for yourself."
    )
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()


class ReservationSerializer(HolderFields, serializers.ModelSerializer):
    asset_tag = serializers.CharField(source="asset.asset_tag")
    asset_name = serializers.CharField(source="asset.name")

    class Meta:
        model = Reservation
        fields = [
            "id",
            "asset_id",
            "asset_tag",
            "asset_name",
            "employee_code",
            "employee_name",
            "rental",
            "customer_name",
            "starts_at",
            "ends_at",
            "status",
            "checkout",
            "created_at",
        ]
        read_only_fields = fields


class StatusCountsSerializer(serializers.Serializer):
    AVAILABLE = serializers.IntegerField()
    CHECKED_OUT = serializers.IntegerField()
    MAINTENANCE = serializers.IntegerField()


class DashboardSerializer(serializers.Serializer):
    assets = StatusCountsSerializer()
    checked_out = serializers.IntegerField()
    overdue = serializers.IntegerField()
    due_today = serializers.IntegerField(help_text="Due within the next 24 hours.")
    bookings_this_week = serializers.IntegerField()


class BoardItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    asset_tag = serializers.CharField()
    label_code = serializers.CharField()
    name = serializers.CharField()
    category = serializers.CharField(source="category__slug")
    status = serializers.ChoiceField(choices=Asset.Status.choices)
    due_at = serializers.DateTimeField(allow_null=True)
    checkout_id = serializers.IntegerField(allow_null=True, help_text="For returning it.")
    is_mine = serializers.BooleanField(help_text="You have it.")
    is_rented = serializers.BooleanField(help_text="A customer has it.")
    holder = serializers.CharField(allow_null=True, help_text="Who has it.")


class BoardSerializer(serializers.Serializer):
    categories = CategorySerializer(many=True)
    items = BoardItemSerializer(many=True)
    total = serializers.IntegerField(help_text="Larger than the list if some are left out.")


class EmployeeSummarySerializer(serializers.Serializer):
    employee_code = serializers.CharField()
    lifetime_checkout_count = serializers.IntegerField()
    currently_held_count = serializers.IntegerField()
    currently_overdue_count = serializers.IntegerField()
    mean_hold_duration_days = serializers.FloatField(allow_null=True)


class OverdueRowSerializer(HolderFields):
    checkout_id = serializers.IntegerField(source="id")
    asset_id = serializers.IntegerField()
    asset_tag = serializers.CharField(source="asset.asset_tag")
    asset_name = serializers.CharField(source="asset.name")
    due_at = serializers.DateTimeField()
    days_overdue = serializers.SerializerMethodField()

    def get_days_overdue(self, checkout: CheckOut) -> int:
        return (self.context["now"] - checkout.due_at).days
