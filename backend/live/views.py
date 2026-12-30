from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from companies.access import access_of

from . import tickets


class LiveTicketView(APIView):
    @extend_schema(
        request=None,
        responses=inline_serializer(
            "LiveTicket",
            {"ticket": serializers.CharField(), "valid_seconds": serializers.IntegerField()},
        ),
    )
    def post(self, request: Request) -> Response:
        """A ticket to open `/ws/live/?ticket=...`, which sends every change as it happens."""
        ticket = tickets.issue(access_of(request).company_id)
        return Response({"ticket": ticket, "valid_seconds": tickets.VALID_SECONDS})
