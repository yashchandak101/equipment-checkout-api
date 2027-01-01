from typing import Any

from django.urls import reverse
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from common import storage

from .models import Photo
from .services import MOST_PER_MOMENT

MOST_BYTES = 15 * 1024 * 1024


class PhotoInput(serializers.Serializer):
    content_type = serializers.ChoiceField(choices=["image/jpeg", "image/png", "image/webp"])
    size = serializers.IntegerField(
        min_value=1, max_value=MOST_BYTES, help_text="In bytes. The upload has to match it."
    )


class PhotoUploadSerializer(serializers.Serializer):
    id = serializers.UUIDField(help_text="Send this with the check-out or return.")
    upload_url = serializers.URLField(
        help_text="PUT the file here within 15 minutes, with the same Content-Type."
    )


class PhotoSerializer(serializers.ModelSerializer):
    small_url = serializers.SerializerMethodField()
    large_url = serializers.SerializerMethodField()

    class Meta:
        model = Photo
        fields = ["id", "moment", "status", "width", "height", "small_url", "large_url"]
        read_only_fields = fields

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_small_url(self, photo: Photo) -> str | None:
        return storage.address_of(photo.key("small")) if photo.status == "READY" else None

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_large_url(self, photo: Photo) -> str | None:
        return storage.address_of(photo.key("large")) if photo.status == "READY" else None


class ShopPhotoSerializer(serializers.ModelSerializer):
    """The addresses always stay the same. Put the address of your server in front of them."""

    small_url = serializers.SerializerMethodField(help_text="320 pixels on its longest side.")
    medium_url = serializers.SerializerMethodField(help_text="800 pixels.")
    large_url = serializers.SerializerMethodField(help_text="1600 pixels.")

    class Meta:
        model = Photo
        fields = ["id", "status", "width", "height", "small_url", "medium_url", "large_url"]
        read_only_fields = fields

    def get_small_url(self, photo: Photo) -> str:
        return reverse("shop-photo", args=[photo.pk, "small"])

    def get_medium_url(self, photo: Photo) -> str:
        return reverse("shop-photo", args=[photo.pk, "medium"])

    def get_large_url(self, photo: Photo) -> str:
        return reverse("shop-photo", args=[photo.pk, "large"])


class PhotoIds(serializers.ListField):
    """For the request that a photo belongs to."""

    def __init__(self, **options: Any) -> None:
        usual: dict[str, Any] = {
            "child": serializers.UUIDField(),
            "max_length": MOST_PER_MOMENT,
            "required": False,
            "help_text": "IDs of photos that you've uploaded.",
        }
        super().__init__(**usual | options)
