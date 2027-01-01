from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer

from common.pagination import CursorPages
from common.views import CompanyScoped, valid
from companies.access import access_of, requires
from companies.roles import Can

from . import services
from .models import Document
from .search import find_passages
from .serializers import (
    DocumentInput,
    DocumentSerializer,
    DocumentUploadSerializer,
    PassagesSerializer,
    QuestionInput,
)

EVERYONE = {"list", "retrieve", "search"}


class DocumentViewSet(
    CompanyScoped,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet[Any],
):
    """Manuals and the rules of the house. Everyone reads them, and managers add them."""

    queryset = Document.objects.all()
    serializer_class = DocumentSerializer
    pagination_class = CursorPages
    cursor_ordering = ("title", "id")
    http_method_names = ["get", "post", "patch", "delete"]

    def get_permissions(self) -> list[BasePermission]:
        return [IsAuthenticated() if self.action in EVERYONE else requires(Can.MANAGE_ASSETS)()]

    @extend_schema(request=DocumentInput, responses={201: DocumentUploadSerializer})
    def create(self, request: Request) -> Response:
        """Gives you an address to send the file to. PDF, Word, Markdown and plain text work."""
        document, address = services.add(access_of(request), **valid(DocumentInput, request))
        answer = DocumentUploadSerializer({"document": document, "upload_url": address})
        return Response(answer.data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={202: DocumentSerializer})
    @action(detail=True, methods=["post"])
    def uploaded(self, request: Request, pk: str) -> Response:
        """Says that the file is there. A worker reads it, which takes a few seconds."""
        document = self.get_object()
        services.read_soon(document)
        return Response(self.get_serializer(document).data, status=status.HTTP_202_ACCEPTED)

    def perform_update(self, serializer: BaseSerializer[Any]) -> None:
        document: Document = self.get_object()
        services.rename(document, serializer.validated_data.get("title", document.title))
        serializer.instance = document

    def perform_destroy(self, document: Document) -> None:
        services.forget(document)

    @extend_schema(
        parameters=[QuestionInput],
        responses=PassagesSerializer,
        operation_id="documents_search",
        filters=False,
    )
    @action(detail=False, pagination_class=None)
    def search(self, request: Request) -> Response:
        """Finds the passages that answer a question, also if they use other words."""
        question = QuestionInput(data=request.query_params)
        question.is_valid(raise_exception=True)
        found = find_passages(access_of(request).company_id, question.validated_data["q"])
        return Response(PassagesSerializer(found._asdict()).data)
