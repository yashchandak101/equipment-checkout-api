from typing import Any

from django.db.models import Q, QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.pagination import CursorPages
from common.views import CompanyScoped, valid
from companies.access import access_of, requires
from companies.roles import Can

from . import services
from .models import Workbook
from .serializers import (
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
