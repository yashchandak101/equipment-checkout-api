from datetime import datetime
from typing import Any

import django_filters
from django.db.models import Avg, Count, F, Q, QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import REFUSAL
from common.idempotency import IDEMPOTENCY_KEY, idempotent
from common.pagination import CursorPages
from common.permissions import requires, signed_in

from . import services
from .access import employee_code_for, is_manager, own_employee, visible_to
from .exceptions import NotFound
from .models import Asset, CheckOut, Employee, Reservation
from .serializers import (
    AssetDetailSerializer,
    AssetSerializer,
    BusyPeriodSerializer,
    CheckOutInput,
    CheckOutSerializer,
    EmployeeSummarySerializer,
    OverdueRowSerializer,
    ReservationInput,
    ReservationSerializer,
    ReturnInput,
)


def valid(serializer_class: type[Any], request: Request) -> dict[str, Any]:
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class AssetFilter(django_filters.FilterSet):
    class Meta:
        model = Asset
        fields = ["status", "category"]


class AssetViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Asset.objects.all()
    filterset_class = AssetFilter
    search_fields = ["name", "asset_tag"]
    pagination_class = CursorPages
    cursor_ordering = ("asset_tag",)

    def get_serializer_class(self) -> type[AssetSerializer]:
        return AssetDetailSerializer if self.action == "retrieve" else AssetSerializer

    def get_permissions(self) -> list[BasePermission]:
        needed = {"create": "core.add_asset", "finish_maintenance": "core.change_asset"}
        if self.action in needed:
            return [requires(needed[self.action])()]
        return [IsAuthenticated()]

    @extend_schema(responses=BusyPeriodSerializer(many=True))
    @action(detail=True, pagination_class=None, filterset_class=None, search_fields=[])
    def schedule(self, request: Request, pk: str) -> Response:
        """When the asset is taken, without saying by whom. Useful before booking it."""
        asset = self.get_object()
        busy: list[dict[str, str | datetime]] = [
            {"kind": "checked_out", "starts_at": c.checked_out_at, "ends_at": c.due_at}
            for c in asset.checkouts.filter(returned_at=None)
        ]
        busy += [
            {"kind": "reserved", "starts_at": r.starts_at, "ends_at": r.ends_at}
            for r in asset.reservations.active()
        ]
        return Response(BusyPeriodSerializer(busy, many=True).data)

    @extend_schema(request=None, responses={200: AssetSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"], url_path="finish-maintenance")
    def finish_maintenance(self, request: Request, pk: str) -> Response:
        """Makes an asset available again after maintenance. Managers only."""
        asset = services.finish_maintenance(self.get_object().pk, actor=signed_in(request))
        return Response(AssetSerializer(asset).data)


class CheckOutFilter(django_filters.FilterSet):
    open = django_filters.BooleanFilter(field_name="returned_at", lookup_expr="isnull")
    asset_tag = django_filters.CharFilter(field_name="asset__asset_tag")
    employee_code = django_filters.CharFilter(field_name="employee__employee_code")

    class Meta:
        model = CheckOut
        fields: list[str] = []


class CheckOutViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = CheckOut.objects.select_related("asset", "employee")
    serializer_class = CheckOutSerializer
    filterset_class = CheckOutFilter
    pagination_class = CursorPages
    cursor_ordering = ("-checked_out_at", "-id")

    def get_queryset(self) -> QuerySet[CheckOut]:
        return visible_to(signed_in(self.request), super().get_queryset())

    def initial(self, request: Request, *args: Any, **kwargs: Any) -> None:
        # Creating check-outs gets its own, tighter rate limit.
        self.throttle_scope = "checkout-create" if self.action == "create" else None
        super().initial(request, *args, **kwargs)

    @extend_schema(
        request=CheckOutInput,
        responses={201: CheckOutSerializer, 409: REFUSAL},
        parameters=[IDEMPOTENCY_KEY],
    )
    @idempotent
    def create(self, request: Request) -> Response:
        """Checks out an asset, for yourself or (as a manager) for someone else."""
        data = valid(CheckOutInput, request)
        checkout = services.check_out(
            asset_tag=data["asset_tag"],
            employee_code=employee_code_for(signed_in(request), data.get("employee_code")),
            due_at=data["due_at"],
            actor=signed_in(request),
        )
        return Response(CheckOutSerializer(checkout).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        request=ReturnInput,
        responses={200: CheckOutSerializer, 409: REFUSAL},
        parameters=[IDEMPOTENCY_KEY],
    )
    @action(detail=True, methods=["post"], url_path="return", url_name="return")
    @idempotent
    def return_asset(self, request: Request, pk: str) -> Response:
        """Returns an asset, and sends it to maintenance if it needs repair."""
        checkout = services.return_checkout(
            self.get_object().pk, **valid(ReturnInput, request), actor=signed_in(request)
        )
        return Response(CheckOutSerializer(checkout).data)


class ReservationFilter(django_filters.FilterSet):
    asset_tag = django_filters.CharFilter(field_name="asset__asset_tag")
    employee_code = django_filters.CharFilter(field_name="employee__employee_code")

    class Meta:
        model = Reservation
        fields = ["status"]


class ReservationViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Reservation.objects.select_related("asset", "employee")
    serializer_class = ReservationSerializer
    filterset_class = ReservationFilter
    pagination_class = CursorPages
    cursor_ordering = ("starts_at", "id")

    def get_queryset(self) -> QuerySet[Reservation]:
        return visible_to(signed_in(self.request), super().get_queryset())

    @extend_schema(
        request=ReservationInput,
        responses={201: ReservationSerializer, 409: REFUSAL},
        parameters=[IDEMPOTENCY_KEY],
    )
    @idempotent
    def create(self, request: Request) -> Response:
        """Books an asset for a future period."""
        data = valid(ReservationInput, request)
        reservation = services.reserve(
            asset_tag=data["asset_tag"],
            employee_code=employee_code_for(signed_in(request), data.get("employee_code")),
            starts_at=data["starts_at"],
            ends_at=data["ends_at"],
            actor=signed_in(request),
        )
        return Response(ReservationSerializer(reservation).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={200: ReservationSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: str) -> Response:
        reservation = services.cancel_reservation(self.get_object().pk, actor=signed_in(request))
        return Response(ReservationSerializer(reservation).data)


class EmployeeSummaryView(APIView):
    @extend_schema(
        responses=EmployeeSummarySerializer,
        parameters=[OpenApiParameter("employee_code", str, OpenApiParameter.PATH)],
    )
    def get(self, request: Request, employee_code: str) -> Response:
        """One employee's totals. Members can only see their own."""
        user = signed_in(request)
        own = own_employee(user)
        is_own = own is not None and own.employee_code == employee_code
        if not is_own and not is_manager(user):
            # The same answer as for an unknown code, so nobody can test which codes exist.
            raise NotFound("There's no employee with that code.")
        employee = own if is_own else get_object_or_404(Employee, employee_code=employee_code)

        still_out = Q(returned_at=None)
        totals = CheckOut.objects.filter(employee=employee).aggregate(
            lifetime_checkout_count=Count("id"),
            currently_held_count=Count("id", filter=still_out),
            currently_overdue_count=Count("id", filter=still_out & Q(due_at__lt=timezone.now())),
            mean_hold=Avg(F("returned_at") - F("checked_out_at"), filter=~still_out),
        )
        mean_hold = totals.pop("mean_hold")
        totals["mean_hold_duration_days"] = (
            round(mean_hold.total_seconds() / 86400, 2) if mean_hold else None
        )
        return Response(EmployeeSummarySerializer({"employee_code": employee_code, **totals}).data)


class OverdueReportView(generics.ListAPIView):
    """Open check-outs past their due date, longest overdue first. Managers only."""

    permission_classes = [requires("core.view_reports")]
    serializer_class = OverdueRowSerializer
    pagination_class = CursorPages
    cursor_ordering = ("due_at", "id")
    filter_backends: list[Any] = []

    def get_queryset(self) -> QuerySet[CheckOut]:
        overdue = CheckOut.objects.filter(returned_at=None, due_at__lt=timezone.now())
        return overdue.select_related("asset", "employee")

    def get_serializer_context(self) -> dict[str, Any]:
        return {**super().get_serializer_context(), "now": timezone.now()}
