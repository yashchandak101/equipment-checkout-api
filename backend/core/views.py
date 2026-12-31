from datetime import datetime, timedelta
from typing import Any

import django_filters
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, F, OuterRef, ProtectedError, Q, QuerySet, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import slugify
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
from common.views import CompanyScoped, valid
from companies.access import access_of, requires
from companies.roles import Can

from . import services
from .access import employee_code_for, visible_to
from .exceptions import NameTaken, NotFound, StillInUse
from .models import Asset, Category, CheckOut, Employee, Location, Reservation
from .serializers import (
    A_CUSTOMER,
    AssetDetailSerializer,
    AssetSerializer,
    BoardSerializer,
    BusyPeriodSerializer,
    CategorySerializer,
    CheckOutInput,
    CheckOutSerializer,
    DashboardSerializer,
    EmployeeSummarySerializer,
    LocationSerializer,
    OverdueRowSerializer,
    ReservationInput,
    ReservationSerializer,
    ReturnInput,
)
from .shapes import shape_for


class ManagedList(
    CompanyScoped,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet[Any],
):
    """A short list with names, such as places. Everyone in the company sees it, and managers
    keep it up to date."""

    pagination_class = None
    http_method_names = ["get", "post", "patch", "delete"]

    def get_permissions(self) -> list[BasePermission]:
        return [IsAuthenticated() if self.action == "list" else requires(Can.MANAGE_ASSETS)()]

    def save(self, serializer: Any, **values: Any) -> None:
        """PostgreSQL decides whether a name is taken. Two people can add the same one at once,
        and then looking first doesn't help."""
        try:
            with transaction.atomic():
                serializer.save(**values)
        except IntegrityError as error:
            raise NameTaken() from error

    def perform_create(self, serializer: Any) -> None:
        self.save(serializer, company_id=access_of(self.request).company_id)

    def perform_update(self, serializer: Any) -> None:
        self.save(serializer)

    def perform_destroy(self, record: Any) -> None:
        try:
            record.delete()
        except ProtectedError as error:
            raise StillInUse() from error


class CategoryViewSet(ManagedList):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer

    def perform_create(self, serializer: Any) -> None:
        name = serializer.validated_data["name"]
        self.save(
            serializer,
            company_id=access_of(self.request).company_id,
            slug=slugify(name),
            shape=serializer.validated_data.get("shape") or shape_for(name),
        )

    def perform_update(self, serializer: Any) -> None:
        """A new name leaves the slug as it is, because links use it. So PostgreSQL has nothing
        to compare, and we look ourselves."""
        name = serializer.validated_data.get("name", "")
        others = self.get_queryset().exclude(pk=serializer.instance.pk)
        if others.filter(name__iexact=name).exists():
            raise NameTaken()
        serializer.save()


class LocationViewSet(ManagedList):
    queryset = Location.objects.all()
    serializer_class = LocationSerializer


class AssetFilter(django_filters.FilterSet):
    category = django_filters.CharFilter(field_name="category__slug")
    location = django_filters.CharFilter(field_name="location__name")

    class Meta:
        model = Asset
        fields = ["status"]


class AssetViewSet(
    CompanyScoped,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet[Asset],
):
    queryset = Asset.objects.select_related("category", "location")
    filterset_class = AssetFilter
    search_fields = ["name", "asset_tag", "serial_number"]
    pagination_class = CursorPages
    cursor_ordering = ("asset_tag",)

    def get_serializer_class(self) -> type[AssetSerializer]:
        return AssetDetailSerializer if self.action == "retrieve" else AssetSerializer

    def get_permissions(self) -> list[BasePermission]:
        if self.action in ("create", "partial_update", "finish_maintenance"):
            return [requires(Can.MANAGE_ASSETS)()]
        return [IsAuthenticated()]

    @extend_schema(responses={201: AssetSerializer, 409: REFUSAL})
    def create(self, request: Request) -> Response:
        """Adds an asset. Managers only."""
        access = access_of(request)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        asset = services.add_asset(
            access.company_id, actor=access.person, **serializer.validated_data
        )
        return Response(AssetSerializer(asset).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=AssetSerializer, responses={200: AssetSerializer, 409: REFUSAL})
    def partial_update(self, request: Request, pk: str) -> Response:
        """Changes an asset's details. Managers only."""
        serializer = self.get_serializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        asset = services.change_asset(
            self.get_object().pk, actor=access_of(request).person, **serializer.validated_data
        )
        return Response(AssetSerializer(asset).data)

    @extend_schema(
        responses=AssetDetailSerializer,
        parameters=[OpenApiParameter("code", str, OpenApiParameter.PATH)],
    )
    @action(detail=False, url_path="by-label/(?P<code>[A-Za-z0-9]+)", filterset_class=None)
    def by_label(self, request: Request, code: str) -> Response:
        """Finds the item that a label belongs to."""
        asset = get_object_or_404(self.get_queryset(), label_code=code.upper())
        return Response(AssetDetailSerializer(asset, context=self.get_serializer_context()).data)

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
        asset = services.finish_maintenance(self.get_object().pk, actor=access_of(request).person)
        return Response(AssetSerializer(asset).data)


class CheckOutFilter(django_filters.FilterSet):
    open = django_filters.BooleanFilter(field_name="returned_at", lookup_expr="isnull")
    late = django_filters.BooleanFilter(
        method="only_late", help_text="Still out, and past the due date."
    )
    asset_tag = django_filters.CharFilter(field_name="asset__asset_tag")
    employee_code = django_filters.CharFilter(field_name="employee__employee_code")

    class Meta:
        model = CheckOut
        fields: list[str] = []

    def only_late(self, records: QuerySet[CheckOut], name: str, late: bool) -> QuerySet[CheckOut]:
        overdue = Q(returned_at=None, due_at__lt=timezone.now())
        return records.filter(overdue if late else ~overdue)


class CheckOutViewSet(CompanyScoped, viewsets.ReadOnlyModelViewSet[CheckOut]):
    # The lists here load a page first, and then its items and people. With a join, PostgreSQL
    # can misjudge how many rows match, and then it reads all of them to show twenty.
    queryset = CheckOut.objects.prefetch_related("asset", "employee", "rental__customer", "photos")
    serializer_class = CheckOutSerializer
    filterset_class = CheckOutFilter
    pagination_class = CursorPages
    cursor_ordering = ("-checked_out_at", "-id")

    def get_queryset(self) -> QuerySet[CheckOut]:
        records = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):
            return records
        return visible_to(access_of(self.request), records)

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
        access = access_of(request)
        data = valid(CheckOutInput, request)
        checkout = services.check_out(
            access.company_id,
            asset_tag=data["asset_tag"],
            employee_code=employee_code_for(access, data.get("employee_code")),
            due_at=data["due_at"],
            happened_at=data.get("happened_at"),
            photos=data.get("photos", []),
            actor=access.person,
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
            self.get_object().pk, **valid(ReturnInput, request), actor=access_of(request).person
        )
        return Response(CheckOutSerializer(checkout).data)


class ReservationFilter(django_filters.FilterSet):
    asset_tag = django_filters.CharFilter(field_name="asset__asset_tag")
    employee_code = django_filters.CharFilter(field_name="employee__employee_code")

    class Meta:
        model = Reservation
        fields = ["status"]


class ReservationViewSet(CompanyScoped, viewsets.ReadOnlyModelViewSet[Reservation]):
    queryset = Reservation.objects.prefetch_related("asset", "employee", "rental__customer")
    serializer_class = ReservationSerializer
    filterset_class = ReservationFilter
    pagination_class = CursorPages
    cursor_ordering = ("starts_at", "id")

    def get_queryset(self) -> QuerySet[Reservation]:
        records = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):
            return records
        return visible_to(access_of(self.request), records)

    @extend_schema(
        request=ReservationInput,
        responses={201: ReservationSerializer, 409: REFUSAL},
        parameters=[IDEMPOTENCY_KEY],
    )
    @idempotent
    def create(self, request: Request) -> Response:
        """Books an asset for a future period."""
        access = access_of(request)
        data = valid(ReservationInput, request)
        reservation = services.reserve(
            access.company_id,
            asset_tag=data["asset_tag"],
            employee_code=employee_code_for(access, data.get("employee_code")),
            starts_at=data["starts_at"],
            ends_at=data["ends_at"],
            actor=access.person,
        )
        return Response(ReservationSerializer(reservation).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={200: ReservationSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: str) -> Response:
        reservation = services.cancel_reservation(
            self.get_object().pk, actor=access_of(request).person
        )
        return Response(ReservationSerializer(reservation).data)


class DashboardView(APIView):
    @extend_schema(responses=DashboardSerializer)
    def get(self, request: Request) -> Response:
        """The numbers for the first screen. Members get their own, managers the whole company's."""
        access = access_of(request)
        now = timezone.now()
        company = {"company_id": access.company_id}
        statuses = Asset.objects.filter(**company).values_list("status")
        still_out = visible_to(access, CheckOut.objects.filter(**company, returned_at=None))
        bookings = visible_to(access, Reservation.objects.filter(**company).active())
        numbers = {
            "assets": dict.fromkeys(Asset.Status.values, 0)
            | dict(statuses.annotate(total=Count("id")).order_by()),
            **still_out.aggregate(
                checked_out=Count("id"),
                overdue=Count("id", filter=Q(due_at__lt=now)),
                due_today=Count("id", filter=Q(due_at__range=(now, now + timedelta(days=1)))),
            ),
            "bookings_this_week": bookings.filter(
                starts_at__range=(now, now + timedelta(days=7))
            ).count(),
        }
        return Response(DashboardSerializer(numbers).data)


class BoardView(APIView):
    """Every item at once, for drawing the equipment room on one screen."""

    MOST_ITEMS = 2000

    @extend_schema(responses=BoardSerializer)
    def get(self, request: Request) -> Response:
        access = access_of(request)
        still_out = CheckOut.objects.filter(asset=OuterRef("pk"), returned_at=None)
        assets = Asset.objects.filter(company_id=access.company_id)
        items = assets.annotate(
            checkout_id=Subquery(still_out.values("pk")[:1]),
            due_at=Subquery(still_out.values("due_at")[:1]),
            # Everyone sees who has an item, because that's the person to ask for it. Who had
            # it before, and who booked it, is only for managers.
            holder_id=Subquery(still_out.values("employee")[:1]),
            holder=Subquery(still_out.values("employee__full_name")[:1]),
            renter=Subquery(still_out.values("rental__customer__full_name")[:1]),
        ).order_by("category__name", "asset_tag")
        fields = ["id", "asset_tag", "label_code", "name", "category__slug", "status"]
        out = ["checkout_id", "due_at", "holder", "holder_id", "renter"]
        found = list(items.values(*fields, *out)[: self.MOST_ITEMS])
        knows_customers = access.can(Can.MANAGE_RENTALS)
        for item in found:
            item["is_mine"] = item["holder_id"] == access.person.pk
            item["is_rented"] = item["renter"] is not None
            if item["is_rented"]:
                item["holder"] = item["renter"] if knows_customers else A_CUSTOMER
        board = {
            "categories": Category.objects.filter(company_id=access.company_id),
            "items": found,
            "total": len(found) if len(found) < self.MOST_ITEMS else assets.count(),
        }
        return Response(BoardSerializer(board).data)


class EmployeeSummaryView(APIView):
    @extend_schema(
        responses=EmployeeSummarySerializer,
        parameters=[OpenApiParameter("employee_code", str, OpenApiParameter.PATH)],
    )
    def get(self, request: Request, employee_code: str) -> Response:
        """One employee's totals. Members can only see their own."""
        access = access_of(request)
        is_own = access.person.employee_code == employee_code
        if not is_own and not access.can(Can.VIEW_REPORTS):
            # The same answer as for an unknown code, so nobody can test which codes exist.
            raise NotFound("There's no employee with that code.")
        employee = (
            access.person
            if is_own
            else get_object_or_404(
                Employee, company_id=access.company_id, employee_code=employee_code
            )
        )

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


class OverdueReportView(CompanyScoped, generics.ListAPIView[CheckOut]):
    """Open check-outs past their due date, longest overdue first. Managers only."""

    queryset = CheckOut.objects.prefetch_related("asset", "employee", "rental__customer")
    permission_classes = [requires(Can.VIEW_REPORTS)]
    serializer_class = OverdueRowSerializer
    pagination_class = CursorPages
    cursor_ordering = ("due_at", "id")
    filter_backends: list[Any] = []

    def get_queryset(self) -> QuerySet[CheckOut]:
        return super().get_queryset().filter(returned_at=None, due_at__lt=timezone.now())

    def get_serializer_context(self) -> dict[str, Any]:
        return {**super().get_serializer_context(), "now": timezone.now()}
