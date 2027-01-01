"""One search for everything that someone may see in their company."""

from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from companies.access import access_of

from . import services
from .serializers import SearchAnswerSerializer, SearchInput
from .sources import LIMIT, SOURCES, in_their_order, search_by_ourselves


class SearchView(APIView):
    @extend_schema(parameters=[SearchInput], responses=SearchAnswerSerializer)
    def get(self, request: Request) -> Response:
        """Items, and for managers also people and rentals. Forgives typing mistakes."""
        question = SearchInput(data=request.query_params)
        question.is_valid(raise_exception=True)
        words = question.validated_data["q"]
        access = access_of(request)
        kinds = [
            kind
            for kind, source in SOURCES.items()
            if source.needs is None or access.can(source.needs)
        ]
        found = services.find(access.company_id, words, kinds, limit=LIMIT)
        if found is None:
            hits, is_guess = search_by_ourselves(access.company_id, words, kinds), False
        else:
            hits, is_guess = in_their_order(access.company_id, words, found), found.is_guess
        return Response(SearchAnswerSerializer({"hits": hits, "is_guess": is_guess}).data)
