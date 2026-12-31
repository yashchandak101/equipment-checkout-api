from typing import Any

from django.conf import settings
from rest_framework import serializers

from core.models import Asset
from core.serializers import OwnRecordField
from core.shapes import Shape

from .models import Alert, Tracker, Zone


class TrackerSerializer(serializers.ModelSerializer):
    asset_tag = OwnRecordField(
        "asset_tag", source="asset", queryset=Asset.objects.all(), help_text="The item it's on."
    )
    asset_name = serializers.CharField(source="asset.name", read_only=True)
    measured_at = serializers.DateTimeField(
        source="whereabouts.measured_at",
        read_only=True,
        default=None,
        allow_null=True,
        help_text="When it last said where it is.",
    )
    battery = serializers.IntegerField(
        source="whereabouts.battery", read_only=True, default=None, allow_null=True
    )

    class Meta:
        model = Tracker
        fields = [
            "id",
            "asset_id",
            "asset_tag",
            "asset_name",
            "is_active",
            "created_at",
            "measured_at",
            "battery",
        ]
        read_only_fields = ["is_active", "created_at"]
        # An item with two trackers gets an answer of its own, see services.py.
        validators: list[Any] = []


class NewTrackerSerializer(TrackerSerializer):
    """With the key. Kitroom can't show it a second time."""

    key = serializers.CharField(read_only=True)
    address = serializers.SerializerMethodField(help_text="Where the tracker sends its positions.")

    class Meta(TrackerSerializer.Meta):
        fields = [*TrackerSerializer.Meta.fields, "key", "address"]

    def get_address(self, tracker: Tracker) -> str:
        return f"{settings.GATEWAY_URL}/v1/positions"


class SwitchTrackerInput(serializers.Serializer):
    is_active = serializers.BooleanField()


class ZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = Zone
        fields = ["id", "name", "kind", "lat", "lon", "radius"]


class PinSerializer(serializers.Serializer):
    """An item on the map."""

    tracker_id = serializers.IntegerField(source="pk")
    asset_id = serializers.IntegerField()
    asset_tag = serializers.CharField(source="asset.asset_tag")
    asset_name = serializers.CharField(source="asset.name")
    shape = serializers.ChoiceField(source="asset.category.shape", choices=Shape.choices)
    holder_name = serializers.CharField(
        allow_null=True, help_text="Who has it. Empty when it should be here."
    )
    lat = serializers.FloatField(source="whereabouts.lat")
    lon = serializers.FloatField(source="whereabouts.lon")
    accuracy = serializers.FloatField(source="whereabouts.accuracy", allow_null=True)
    speed = serializers.FloatField(source="whereabouts.speed", allow_null=True)
    battery = serializers.IntegerField(source="whereabouts.battery", allow_null=True)
    measured_at = serializers.DateTimeField(source="whereabouts.measured_at")
    alerts = serializers.ListField(
        source="alerts_now", child=serializers.ChoiceField(choices=Alert.Kind.choices)
    )


class MapSerializer(serializers.Serializer):
    zones = ZoneSerializer(many=True)
    pins = PinSerializer(many=True)


class TrackInput(serializers.Serializer):
    since = serializers.DateTimeField(required=False)
    until = serializers.DateTimeField(required=False)


class PointSerializer(serializers.Serializer):
    at = serializers.DateTimeField(source="measured_at")
    lat = serializers.FloatField()
    lon = serializers.FloatField()
    speed = serializers.FloatField(allow_null=True)


class TrackSerializer(serializers.Serializer):
    """The way that a tracker took."""

    points = PointSerializer(many=True, help_text="Only the ones that matter for the line.")
    measured = serializers.IntegerField(help_text="How many positions there really are.")
    kilometers = serializers.FloatField()


class AlertSerializer(serializers.ModelSerializer):
    asset_tag = serializers.CharField(source="asset.asset_tag")
    asset_name = serializers.CharField(source="asset.name")
    seen_by = serializers.CharField(source="seen_by.full_name", default=None, allow_null=True)

    class Meta:
        model = Alert
        fields = [
            "id",
            "kind",
            "asset_id",
            "asset_tag",
            "asset_name",
            "lat",
            "lon",
            "started_at",
            "ended_at",
            "seen_at",
            "seen_by",
        ]
        read_only_fields = fields
