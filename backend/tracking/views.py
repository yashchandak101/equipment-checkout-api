"""The map, and everything on it. Only for people who may see where items are."""

from datetime import timedelta
from typing import Any

import django_filters
from django.db.models import Prefetch
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import REFUSAL
from common.pagination import CursorPages
from common.views import CompanyScoped, valid
from companies.access import access_of, requires
from companies.roles import Can
from core.exceptions import InvalidPeriod
from core.models import Asset, CheckOut
from core.serializers import A_CUSTOMER
from core.views import ManagedList

from . import kafka, services
from .exceptions import NoTracking
from .history import KEEP_FOR, history
from .models import Alert, Tracker, Zone
from .serializers import (
    AlertSerializer,
    MapSerializer,
    NewTrackerSerializer,
    SwitchTrackerInput,
    TrackerSerializer,
    TrackInput,
    TrackSerializer,
    ZoneSerializer,
)
from .tracks import track_of

# Enough for the longest trips, and not enough to keep a server busy for minutes.
LONGEST_TRACK = timedelta(days=31)


class MapView(APIView):
    permission_classes = [requires(Can.TRACK_ITEMS)]

    @extend_schema(responses=MapSerializer)
    def get(self, request: Request) -> Response:
        """Where every tracked item is right now."""
        access = access_of(request)
        trackers = (
            Tracker.objects.filter(
                company_id=access.company_id, is_active=True, whereabouts__isnull=False
            )
            .select_related("asset__category", "whereabouts")
            .prefetch_related(
                Prefetch(
                    "asset__checkouts",
                    CheckOut.objects.filter(returned_at=None).select_related(
                        "employee", "rental__customer"
                    ),
                    to_attr="open_checkouts",
                ),
                Prefetch("alerts", Alert.objects.filter(ended_at=None), to_attr="open_alerts"),
            )
            .order_by("asset__asset_tag")
        )
        pins: list[Any] = list(trackers)
        for pin in pins:
            pin.holder_name = holder_of(pin.asset, may_know=access.can(Can.MANAGE_RENTALS))
            pin.alerts_now = sorted(alert.kind for alert in pin.open_alerts)
        zones = Zone.objects.filter(company_id=access.company_id)
        return Response(MapSerializer({"zones": zones, "pins": pins}).data)


def holder_of(asset: Any, *, may_know: bool) -> str | None:
    if asset.status != Asset.Status.CHECKED_OUT or not asset.open_checkouts:
        return None
    checkout = asset.open_checkouts[0]
    return checkout.holder_name if checkout.employee or may_know else A_CUSTOMER


class TrackerFilter(django_filters.FilterSet):
    asset = django_filters.NumberFilter()
    is_active = django_filters.BooleanFilter()

    class Meta:
        model = Tracker
        fields: list[str] = []


class TrackerViewSet(
    CompanyScoped,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[Tracker],
):
    queryset = Tracker.objects.select_related("asset", "whereabouts")
    serializer_class = TrackerSerializer
    permission_classes = [requires(Can.TRACK_ITEMS)]
    filterset_class = TrackerFilter
    search_fields = ["asset__asset_tag", "asset__name"]
    pagination_class = CursorPages
    cursor_ordering = ("-id",)

    def answer_with_key(self, tracker: Any, key: str, code: int) -> Response:
        tracker.key = key
        return Response(NewTrackerSerializer(tracker).data, status=code)

    @extend_schema(responses={201: NewTrackerSerializer, 409: REFUSAL, 503: REFUSAL})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Puts a tracker on an item. The answer has its key, which is never shown again."""
        if not kafka.is_configured():
            raise NoTracking()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tracker, key = services.add_tracker(serializer.validated_data["asset"])
        return self.answer_with_key(tracker, key, status.HTTP_201_CREATED)

    @extend_schema(request=SwitchTrackerInput, responses={200: TrackerSerializer, 409: REFUSAL})
    def partial_update(self, request: Request, pk: str) -> Response:
        """Switches a tracker off or on. Off means that nobody accepts its positions."""
        tracker = self.get_object()
        on = valid(SwitchTrackerInput, request)["is_active"]
        return Response(self.get_serializer(services.switch(tracker.pk, on=on)).data)

    @extend_schema(request=None, responses=NewTrackerSerializer)
    @action(detail=True, methods=["post"], url_path="new-key", pagination_class=None)
    def new_key(self, request: Request, pk: str) -> Response:
        """Makes a new key. The old one stops working within seconds."""
        tracker, key = services.replace_key(self.get_object().pk)
        return self.answer_with_key(tracker, key, status.HTTP_200_OK)

    @extend_schema(parameters=[TrackInput], responses={200: TrackSerializer, 400: REFUSAL})
    @action(detail=True, pagination_class=None, filterset_class=None, search_fields=None)
    def track(self, request: Request, pk: str) -> Response:
        """The way that it took. The last 24 hours, unless you ask for other ones."""
        question = TrackInput(data=request.query_params)
        question.is_valid(raise_exception=True)
        now = timezone.now()
        until = question.validated_data.get("until", now)
        since = question.validated_data.get("since", until - timedelta(days=1))
        if not timedelta(0) < until - since <= LONGEST_TRACK:
            raise InvalidPeriod(f"Ask for {LONGEST_TRACK.days} days at most.")
        fixes = history().between(self.get_object().pk, max(since, now - KEEP_FOR), until)
        return Response(TrackSerializer(track_of(fixes)).data)


class ZoneViewSet(ManagedList):
    queryset = Zone.objects.all()
    serializer_class = ZoneSerializer

    def get_permissions(self) -> list[BasePermission]:
        return [requires(Can.TRACK_ITEMS)()]


class AlertFilter(django_filters.FilterSet):
    is_open = django_filters.BooleanFilter(field_name="ended_at", lookup_expr="isnull")
    asset = django_filters.NumberFilter()

    class Meta:
        model = Alert
        fields: list[str] = []


class AlertViewSet(CompanyScoped, mixins.ListModelMixin, viewsets.GenericViewSet[Alert]):
    queryset = Alert.objects.prefetch_related("asset", "seen_by")
    serializer_class = AlertSerializer
    permission_classes = [requires(Can.TRACK_ITEMS)]
    filterset_class = AlertFilter
    pagination_class = CursorPages
    cursor_ordering = ("-started_at", "-id")

    @extend_schema(request=None, responses=AlertSerializer)
    @action(detail=True, methods=["post"], pagination_class=None)
    def seen(self, request: Request, pk: str) -> Response:
        """Says that someone is looking into it."""
        alert = services.mark_seen(self.get_object(), access_of(request).person)
        return Response(self.get_serializer(alert).data)
