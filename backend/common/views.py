from typing import Any

from django.db.models import QuerySet
from rest_framework.generics import GenericAPIView
from rest_framework.request import Request

from companies.access import access_of


def valid(serializer_class: type[Any], request: Request) -> dict[str, Any]:
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class CompanyScoped(GenericAPIView[Any]):
    """The first wall between companies: a view only starts from its own company's records."""

    def get_queryset(self) -> QuerySet[Any]:
        records = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):
            return records.none()  # The API docs are being written, so nobody is signed in.
        return records.filter(company_id=access_of(self.request).company_id)
