from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import PROBLEM_JSON, REFUSAL, problem
from common.views import valid
from companies.access import access_of, requires
from companies.roles import Can

from . import spreadsheets
from .models import Asset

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


class ImportedSerializer(serializers.Serializer):
    added = serializers.IntegerField()


class AssetImportView(APIView):
    permission_classes = [requires(Can.MANAGE_ASSETS)]
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": ImportInput},
        responses={201: ImportedSerializer, 400: REFUSAL},
    )
    def post(self, request: Request) -> Response:
        """Adds equipment from a file. If any row has a problem, nothing is saved."""
        file = valid(ImportInput, request)["file"]
        table = spreadsheets.read_table(file.read(), file.name)
        added, problems = spreadsheets.import_assets(access_of(request), table)
        if problems:
            detail = f"{len(problems)} cells need fixing. Nothing was added."
            shown = [found._asdict() for found in problems[:MOST_PROBLEMS_SHOWN]]
            body = problem(400, "rows_not_valid", detail, problems=shown)
            return Response(body, status=400, content_type=PROBLEM_JSON)
        return Response({"added": added}, status=201)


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
        content = spreadsheets.export_assets(assets.order_by("asset_tag"), file_type)
        response = HttpResponse(content, content_type=TYPES[file_type])
        response["Content-Disposition"] = f'attachment; filename="equipment.{file_type}"'
        return response
