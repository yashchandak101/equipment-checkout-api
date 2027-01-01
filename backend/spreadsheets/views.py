from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import PROBLEM_JSON, REFUSAL, problem
from common.views import valid
from companies.access import access_of, requires
from companies.roles import Can
from core.models import Asset

from . import exporting, importing, reading

MAX_BYTES = 5 * 1024 * 1024
MOST_PROBLEMS_SHOWN = 100
TYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


class ImportInput(serializers.Serializer):
    file = serializers.FileField(max_length=200, help_text="An .xlsx or .csv file, up to 5 MB.")

    def validate_file(self, file: object) -> object:
        if getattr(file, "size", 0) > MAX_BYTES:
            raise serializers.ValidationError("This file is larger than 5 MB.")
        return file

    only_check = serializers.BooleanField(
        default=False, help_text="Says what would happen, and saves nothing."
    )


class ImportedSerializer(serializers.Serializer):
    added = serializers.IntegerField(help_text="How many items.")
    products = serializers.IntegerField(help_text="How many things had a price.")
    without_price = serializers.ListField(
        child=serializers.CharField(), help_text="What customers can't rent yet."
    )
    new_tags = serializers.IntegerField(help_text="How many items got a tag from Kitroom.")
    categories = serializers.ListField(child=serializers.CharField())
    not_used = serializers.ListField(
        child=serializers.CharField(), help_text="Headings in the file that mean nothing here."
    )


class AssetImportView(APIView):
    permission_classes = [requires(Can.MANAGE_ASSETS)]
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": ImportInput},
        responses={200: ImportedSerializer, 201: ImportedSerializer, 400: REFUSAL},
    )
    def post(self, request: Request) -> Response:
        """Adds equipment from a file. Only the names have to be in it. What has a price for a
        day gets into the shop too. If any row has a problem, nothing is saved."""
        data = valid(ImportInput, request)
        access = access_of(request)
        table = reading.read_table(data["file"].read(), data["file"].name)
        if any(row.price_per_day for row in table.rows) and not access.can(Can.MANAGE_RENTALS):
            raise PermissionDenied("There are prices in it, and you can't change the shop.")
        imported, problems = importing.import_list(access, table, only_check=data["only_check"])
        if problems:
            detail = f"{len(problems)} cells need fixing. Nothing was added."
            shown = [found._asdict() for found in problems[:MOST_PROBLEMS_SHOWN]]
            body = problem(400, "rows_not_valid", detail, problems=shown)
            return Response(body, status=400, content_type=PROBLEM_JSON)
        return Response(ImportedSerializer(imported).data, 200 if data["only_check"] else 201)


class AssetExportView(APIView):
    permission_classes = [requires(Can.VIEW_REPORTS)]

    @extend_schema(
        parameters=[OpenApiParameter("file_type", str, enum=list(TYPES), default="xlsx")],
        responses={(200, "application/octet-stream"): OpenApiResponse(OpenApiTypes.BINARY)},
    )
    def get(self, request: Request) -> HttpResponse:
        """All equipment as a file, with the same columns that the import reads."""
        file_type = request.query_params.get("file_type", "xlsx")
        file_type = file_type if file_type in TYPES else "xlsx"
        assets = Asset.objects.filter(company_id=access_of(request).company_id)
        content = exporting.export_assets(assets.order_by("asset_tag"), file_type)
        response = HttpResponse(content, content_type=TYPES[file_type])
        response["Content-Disposition"] = f'attachment; filename="equipment.{file_type}"'
        return response
