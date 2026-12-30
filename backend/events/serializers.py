from urllib.parse import urlsplit

from django.conf import settings
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Event, WebhookDelivery, WebhookEndpoint
from .signing import endpoint_secret


class EventSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.full_name", default=None, read_only=True)

    class Meta:
        model = Event
        fields = ["id", "type", "created_at", "actor", "asset", "request_id", "data"]
        read_only_fields = fields


class WebhookEndpointSerializer(serializers.ModelSerializer):
    class Meta:
        model = WebhookEndpoint
        fields = ["id", "url", "event_types", "is_active", "created_at"]

    def validate_url(self, url: str) -> str:
        schemes = ["https", "http"] if settings.WEBHOOK_ALLOW_INTERNAL else ["https"]
        try:
            parts = urlsplit(url)
            is_complete = bool(parts.hostname) and parts.port != 0
        except ValueError:  # A port that isn't a number, for example.
            is_complete = False
        if not is_complete or parts.scheme not in schemes:
            raise serializers.ValidationError("Use a complete https:// address.")
        if parts.username or parts.password:
            raise serializers.ValidationError("Don't put a username or password in the address.")
        return url


class NewEndpointSerializer(WebhookEndpointSerializer):
    """Adds the signing secret. Only shown when it's created or replaced."""

    secret = serializers.SerializerMethodField()

    class Meta(WebhookEndpointSerializer.Meta):
        fields = [*WebhookEndpointSerializer.Meta.fields, "secret"]

    @extend_schema_field(str)
    def get_secret(self, endpoint: WebhookEndpoint) -> str:
        return endpoint_secret(endpoint)


class WebhookDeliverySerializer(serializers.ModelSerializer):
    event_type = serializers.CharField(source="event.type")

    class Meta:
        model = WebhookDelivery
        fields = [
            "id",
            "endpoint",
            "event",
            "event_type",
            "status",
            "attempts",
            "next_attempt_at",
            "delivered_at",
            "last_error",
        ]
        read_only_fields = fields
