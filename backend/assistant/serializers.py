from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from common import storage
from documents.models import Document

from .models import Conversation, Proposal, Turn


class AssistantSerializer(serializers.Serializer):
    model = serializers.CharField(help_text="Which language model answers.")
    is_practice = serializers.BooleanField(
        help_text="It's not a real one. It only knows a few kinds of questions."
    )
    goes_to = serializers.ListField(
        child=serializers.CharField(),
        help_text="Where questions, and what was looked up for them, are sent.",
    )


class QuestionInput(serializers.Serializer):
    question = serializers.CharField(max_length=2000)
    conversation = serializers.UUIDField(
        required=False, allow_null=True, help_text="Leave this out to start a new one."
    )


class StepSerializer(serializers.Serializer):
    says = serializers.CharField(help_text="What it did, in words.")
    ok = serializers.BooleanField()


class SourceSerializer(serializers.Serializer):
    number = serializers.IntegerField(help_text="The answer says [1] and means this one.")
    title = serializers.CharField()
    heading = serializers.CharField()
    page = serializers.IntegerField(allow_null=True)
    url = serializers.SerializerMethodField(help_text="The manual. Works for an hour.")

    @extend_schema_field(serializers.URLField())
    def get_url(self, source: dict[str, Any]) -> str:
        company_id = self.context["company_id"]
        document = Document(pk=source["document_id"], company_id=company_id)
        address = storage.address_of(document.key)
        return f"{address}#page={source['page']}" if source["page"] else address


class ProposalSerializer(serializers.ModelSerializer):
    class Meta:
        model = Proposal
        fields = ["id", "summary", "status", "result"]
        read_only_fields = fields


class TurnSerializer(serializers.ModelSerializer):
    conversation = serializers.UUIDField(source="conversation_id")
    steps = StepSerializer(many=True)
    sources = serializers.SerializerMethodField()
    links = serializers.DictField(
        child=serializers.CharField(), help_text="Tags of items in the answer, and their pages."
    )
    proposals = ProposalSerializer(many=True)

    class Meta:
        model = Turn
        fields = [
            "id",
            "conversation",
            "question",
            "answer",
            "status",
            "steps",
            "sources",
            "links",
            "proposals",
            "created_at",
        ]
        read_only_fields = fields

    @extend_schema_field(SourceSerializer(many=True))
    def get_sources(self, turn: Turn) -> Any:
        context = {"company_id": turn.company_id}
        return SourceSerializer(turn.sources, many=True, context=context).data


class ConversationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Conversation
        fields = ["id", "title", "last_at"]


class WholeConversationSerializer(ConversationSerializer):
    turns = TurnSerializer(many=True)

    class Meta(ConversationSerializer.Meta):
        fields = [*ConversationSerializer.Meta.fields, "turns"]
