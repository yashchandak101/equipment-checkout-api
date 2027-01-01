from datetime import date
from typing import Any

from django.db.models import Q, QuerySet
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.pagination import CursorPages
from common.views import CompanyScoped, valid
from companies.access import access_of, requires
from companies.roles import Can

from . import gst, services
from .gst_workbook import name_of, write_gst_workbook
from .models import Workbook
from .serializers import (
    GstMonthInput,
    GstReportSerializer,
    MonthReportSerializer,
    PeriodInput,
    ProductReportSerializer,
    UseReportSerializer,
    WorkbookSerializer,
)


def days_of(request: Request) -> int:
    period = PeriodInput(data=request.query_params)
    period.is_valid(raise_exception=True)
    return int(period.validated_data["days"])


class MonthReportView(APIView):
    permission_classes = [requires(Can.VIEW_REPORTS)]

    @extend_schema(responses=MonthReportSerializer)
    def get(self, request: Request) -> Response:
        """What was taken, what came back late, and what the shop earned in the last 12 months."""
        access = access_of(request)
        report = services.month_report(access.person.company)
        if not access.can(Can.MANAGE_RENTALS):
            hidden = {"rent": None, "fees": None}
            report = report | {"months": [month | hidden for month in report["months"]]}
        return Response(MonthReportSerializer(report).data)


class UseReportView(APIView):
    permission_classes = [requires(Can.VIEW_REPORTS)]

    @extend_schema(parameters=[PeriodInput], responses=UseReportSerializer)
    def get(self, request: Request) -> Response:
        """What gets used and what doesn't, and at which hours it's busy."""
        report = services.use_report(access_of(request).person.company, days_of(request))
        return Response(UseReportSerializer(report).data)


class ProductReportView(APIView):
    permission_classes = [requires(Can.VIEW_REPORTS), requires(Can.MANAGE_RENTALS)]

    @extend_schema(parameters=[PeriodInput], responses=ProductReportSerializer)
    def get(self, request: Request) -> Response:
        """What each product in the shop earned, and when there was nothing left to rent."""
        report = services.product_report(access_of(request).person.company, days_of(request))
        return Response(ProductReportSerializer(report).data)


class GstReportView(APIView):
    """A month of GST, for the person who files it."""

    permission_classes = [requires(Can.MANAGE_RENTALS)]

    def month(self, request: Request) -> gst.Month:
        wanted = GstMonthInput(data=request.query_params)
        wanted.is_valid(raise_exception=True)
        first_day = date.fromisoformat(f"{wanted.validated_data['month']}-01")
        return gst.month_of(access_of(request).person.company, first_day)

    @extend_schema(parameters=[GstMonthInput], responses=GstReportSerializer)
    def get(self, request: Request) -> Response:
        """What you have to declare for this month, in a few numbers."""
        month = self.month(request)
        return Response(GstReportSerializer(services.gst_report(month)).data)


class GstFileView(GstReportView):
    @extend_schema(
        parameters=[GstMonthInput],
        responses={(200, "application/octet-stream"): OpenApiResponse(OpenApiTypes.BINARY)},
    )
    def get(self, request: Request) -> HttpResponse:  # type: ignore[override]
        """The same as an Excel file, with every invoice and the tables of GSTR-1."""
        month = self.month(request)
        answer = HttpResponse(write_gst_workbook(month), content_type=services.EXCEL)
        answer["Content-Disposition"] = f'attachment; filename="{name_of(month)}"'
        return answer


class WorkbookViewSet(
    CompanyScoped, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[Any]
):
    """Excel files with all the numbers. One comes every month, if the company wants that."""

    queryset = Workbook.objects.all()
    serializer_class = WorkbookSerializer
    permission_classes = [requires(Can.VIEW_REPORTS)]
    pagination_class = CursorPages
    cursor_ordering: tuple[str, ...] = ("-id",)

    def get_queryset(self) -> QuerySet[Any]:
        """The monthly ones, and what this person asked for."""
        workbooks = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):
            return workbooks
        access = access_of(self.request)
        if not access.can(Can.MANAGE_RENTALS):
            workbooks = workbooks.filter(has_income=False)
        return workbooks.filter(Q(month__isnull=False) | Q(asked_by=access.person))

    @extend_schema(request=PeriodInput, responses={202: WorkbookSerializer})
    def create(self, request: Request) -> Response:
        """Asks for a new one. It takes a few seconds: ask for it again until it's ready."""
        workbook = services.ask_for_workbook(
            access_of(request), int(valid(PeriodInput, request)["days"])
        )
        return Response(self.get_serializer(workbook).data, status=status.HTTP_202_ACCEPTED)
