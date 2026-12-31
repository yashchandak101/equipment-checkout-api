from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import REFUSAL
from companies.access import access_of, requires
from companies.roles import Can

from . import services
from .serializers import LateWarningsSerializer


class LateWarningsView(APIView):
    permission_classes = [requires(Can.VIEW_REPORTS)]

    @extend_schema(responses={200: LateWarningsSerializer, 409: REFUSAL})
    def get(self, request: Request) -> Response:
        """What's due in the next seven days and will probably come back late, and why."""
        access = access_of(request)
        answer = services.late_warnings(access.person.company)
        for warning in answer["checkouts"]:
            needs = Can.MANAGE_RENTALS if warning["is_customer"] else Can.MANAGE_PEOPLE
            if not access.can(needs):
                warning["email"] = ""
        return Response(LateWarningsSerializer(answer).data)
