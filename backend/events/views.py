from typing import Any

from django.db.models import F, QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from common.pagination import CursorPages
from common.views import CompanyScoped
from companies.access import access_of, requires
from companies.roles import Can

from . import deliveries
from .models import Event, WebhookDelivery, WebhookEndpoint
from .serializers import (
    EventSerializer,
    NewEndpointSerializer,
    WebhookDeliverySerializer,
    WebhookEndpointSerializer,
)
from .services import wake_dispatcher


class ActivityView(CompanyScoped, generics.ListAPIView[Event]):
    """Everything that happened in the company, newest first. Managers only."""

    queryset = Event.objects.select_related("actor")
    permission_classes = [requires(Can.VIEW_REPORTS)]
    serializer_class = EventSerializer
    pagination_class = CursorPages
    cursor_ordering = ("-id",)
    filterset_fields = ["type"]


class AssetHistoryView(CompanyScoped, generics.ListAPIView[Event]):
    """Everything that ever happened to an asset, newest first. Managers only."""

    queryset = Event.objects.select_related("actor")
    permission_classes = [requires(Can.VIEW_REPORTS)]
    serializer_class = EventSerializer
    pagination_class = CursorPages
    cursor_ordering = ("-id",)
    filter_backends: list[Any] = []

    def get_queryset(self) -> QuerySet[Event]:
        return super().get_queryset().filter(asset_id=self.kwargs.get("asset_id"))


class WebhookViewSet(CompanyScoped, viewsets.ModelViewSet[WebhookEndpoint]):
    """Addresses that receive events. Managers only."""

    queryset = WebhookEndpoint.objects.all()
    permission_classes = [requires(Can.MANAGE_WEBHOOKS)]
    serializer_class = WebhookEndpointSerializer
    cursor_ordering = ("id",)
    http_method_names = ["get", "post", "patch", "delete"]

    @extend_schema(request=WebhookEndpointSerializer, responses={201: NewEndpointSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Adds an address. The answer holds its signing secret, which isn't shown again."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        endpoint = serializer.save(company_id=access_of(request).company_id)
        return Response(NewEndpointSerializer(endpoint).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=NewEndpointSerializer)
    @action(detail=True, methods=["post"], url_path="rotate-secret")
    def rotate_secret(self, request: Request, pk: str) -> Response:
        """Replaces the signing secret. The old one stops working right away."""
        endpoint = self.get_object()
        WebhookEndpoint.objects.filter(pk=endpoint.pk).update(
            secret_version=F("secret_version") + 1
        )
        endpoint.refresh_from_db()
        return Response(NewEndpointSerializer(endpoint).data)


class WebhookDeliveryViewSet(CompanyScoped, viewsets.ReadOnlyModelViewSet[WebhookDelivery]):
    """What was sent, what's waiting and what failed. Managers only."""

    queryset = WebhookDelivery.objects.select_related("event")
    permission_classes = [requires(Can.MANAGE_WEBHOOKS)]
    serializer_class = WebhookDeliverySerializer
    filterset_fields = ["endpoint", "status"]
    pagination_class = CursorPages
    cursor_ordering = ("-id",)

    @extend_schema(request=None, responses=WebhookDeliverySerializer)
    @action(detail=True, methods=["post"])
    def retry(self, request: Request, pk: str) -> Response:
        """Sends an event again, for example after the receiver has been fixed."""
        delivery = deliveries.retry(self.get_object())
        wake_dispatcher()
        return Response(WebhookDeliverySerializer(delivery).data)
