"""Every amount is in paise: 1050 means ₹10.50. A share is between 0 and 1."""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from common import storage

from .models import Workbook


class PeriodInput(serializers.Serializer):
    days = serializers.ChoiceField(
        choices=[30, 90, 365], default=90, help_text="The last so many days, including today."
    )


class MonthSerializer(serializers.Serializer):
    month = serializers.DateField(help_text="Its first day.")
    taken = serializers.IntegerField()
    returned = serializers.IntegerField()
    late = serializers.IntegerField(help_text="How many of the returned ones were late.")
    rent = serializers.IntegerField(
        allow_null=True, help_text="Empty without the permission to see payments."
    )
    fees = serializers.IntegerField(allow_null=True)


class MonthReportSerializer(serializers.Serializer):
    counted_at = serializers.DateTimeField(help_text="At most ten minutes ago.")
    months = MonthSerializer(many=True)


class CategoryUseSerializer(serializers.Serializer):
    category = serializers.CharField()
    items = serializers.IntegerField()
    checkouts = serializers.IntegerField()
    share = serializers.FloatField(help_text="For how much of the time its items were out.")


class ItemUseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    asset_tag = serializers.CharField()
    name = serializers.CharField()
    category = serializers.CharField()
    checkouts = serializers.IntegerField()
    share = serializers.FloatField(help_text="For how much of the time it was out.")


class UnusedItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    asset_tag = serializers.CharField()
    name = serializers.CharField()
    category = serializers.CharField()
    last_used = serializers.DateTimeField(allow_null=True, help_text="Empty if it never was.")


class BusyHourSerializer(serializers.Serializer):
    weekday = serializers.IntegerField(help_text="1 is Monday, and 7 is Sunday.")
    hour = serializers.IntegerField(help_text="Where the company is.")
    taken = serializers.IntegerField()
    returned = serializers.IntegerField()


class UseReportSerializer(serializers.Serializer):
    counted_at = serializers.DateTimeField(help_text="At most ten minutes ago.")
    since = serializers.DateTimeField()
    categories = CategoryUseSerializer(many=True)
    busiest = ItemUseSerializer(many=True, help_text="At most ten.")
    unused = UnusedItemSerializer(many=True, help_text="At most ten, the longest unused first.")
    unused_count = serializers.IntegerField(help_text="All of them.")
    hours = BusyHourSerializer(many=True, help_text="Without the hours when nothing happened.")


class ProductUseSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    product = serializers.CharField()
    items = serializers.IntegerField()
    rentals = serializers.IntegerField()
    rent = serializers.IntegerField()
    days_all_out = serializers.IntegerField(
        help_text="On so many days, every one of them was out. One more could have been rented."
    )


class KitUseSerializer(serializers.Serializer):
    kit = serializers.CharField()
    rentals = serializers.IntegerField()
    rent = serializers.IntegerField()


class ProductReportSerializer(serializers.Serializer):
    counted_at = serializers.DateTimeField(help_text="At most ten minutes ago.")
    products = ProductUseSerializer(
        many=True, help_text="With the rent of kits, split between the things in them."
    )
    kits = KitUseSerializer(many=True, help_text="The same rent again, for each kit.")


class WorkbookSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField(help_text="Works for an hour. Empty until it's ready.")

    class Meta:
        model = Workbook
        fields = ["id", "name", "days", "month", "status", "created_at", "url"]
        read_only_fields = fields

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_url(self, workbook: Workbook) -> str | None:
        if workbook.status != Workbook.Status.READY:
            return None
        return storage.address_of(workbook.key, save_as=workbook.name)
