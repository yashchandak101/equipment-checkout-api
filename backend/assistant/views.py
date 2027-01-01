"""The assistant, for people who are signed in. Programs use the same tools over MCP."""

from typing import Any

from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import REFUSAL
from common.pagination import CursorPages
from common.views import CompanyScoped, valid
from companies.access import IsSession, access_of

from . import services
from .models import Conversation, Proposal, Turn
from .providers import configured
from .serializers import (
    AssistantSerializer,
    ConversationSerializer,
    ProposalSerializer,
    QuestionInput,
    TurnSerializer,
    WholeConversationSerializer,
)


class Personal(CompanyScoped):
    """Everyone only sees what they have asked themselves."""

    permission_classes = [IsSession]
    person_field = "person"

    def get_queryset(self) -> QuerySet[Any]:
        records = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):
            return records
        return records.filter(**{self.person_field: access_of(self.request).person})


class ConversationViewSet(
    Personal,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet[Conversation],
):
    """What you have asked the assistant. It forgets that after 30 days."""

    queryset = Conversation.objects.all()
    pagination_class = CursorPages
    cursor_ordering = ("-last_at", "-id")

    def get_queryset(self) -> QuerySet[Conversation]:
        records = super().get_queryset()
        if self.action == "retrieve":
            return records.prefetch_related("turns__proposals")
        return records

    def get_serializer_class(self) -> type[ConversationSerializer]:
        return WholeConversationSerializer if self.action == "retrieve" else ConversationSerializer


class AssistantView(APIView):
    @extend_schema(operation_id="assistant_about", responses=AssistantSerializer)
    def get(self, request: Request) -> Response:
        """Who answers, and where questions are sent for that."""
        providers = configured()
        about = {
            "model": providers[0].model,
            "is_practice": providers[0].host is None,
            "goes_to": [provider.host for provider in providers if provider.host],
        }
        return Response(AssistantSerializer(about).data)


class AskView(APIView):
    permission_classes = [IsSession]
    throttle_scope = "ask"

    @extend_schema(
        operation_id="assistant_ask",
        request=QuestionInput,
        responses={202: TurnSerializer, 403: REFUSAL, 409: REFUSAL, 429: REFUSAL},
    )
    def post(self, request: Request) -> Response:
        """Asks a question. A worker answers it, so look at the turn again until it's done."""
        access = access_of(request)
        wanted = valid(QuestionInput, request)
        mine = Conversation.objects.filter(company_id=access.company_id, person=access.person)
        number = wanted.get("conversation")
        conversation = get_object_or_404(mine, pk=number) if number else None
        turn = services.ask(access, wanted["question"], conversation)
        return Response(TurnSerializer(turn).data, status=status.HTTP_202_ACCEPTED)


class TurnViewSet(Personal, mixins.RetrieveModelMixin, viewsets.GenericViewSet[Turn]):
    """One question and its answer, as far as it's written."""

    queryset = Turn.objects.prefetch_related("proposals")
    serializer_class = TurnSerializer
    person_field = "conversation__person"

    @extend_schema(request=None, responses=TurnSerializer)
    @action(detail=True, methods=["post"])
    def stop(self, request: Request, pk: str) -> Response:
        """Stops writing the answer."""
        turn = self.get_object()
        services.stop(turn)
        return Response(self.get_serializer(turn).data)


class ProposalViewSet(Personal, viewsets.GenericViewSet[Proposal]):
    """Changes that the assistant has prepared. You decide."""

    queryset = Proposal.objects.all()
    serializer_class = ProposalSerializer
    person_field = "turn__conversation__person"

    @extend_schema(request=None, responses={200: ProposalSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"])
    def accept(self, request: Request, pk: str) -> Response:
        """Does it. If it isn't possible any more, `status` is FAILED and `result` says why."""
        return self.decide(request, wanted=True)

    @extend_schema(request=None, responses={200: ProposalSerializer, 409: REFUSAL})
    @action(detail=True, methods=["post"])
    def refuse(self, request: Request, pk: str) -> Response:
        return self.decide(request, wanted=False)

    def decide(self, request: Request, *, wanted: bool) -> Response:
        proposal = services.decide(access_of(request), self.get_object().pk, wanted=wanted)
        return Response(ProposalSerializer(proposal).data)
