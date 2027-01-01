from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from common import storage

from .models import Document, Passage
from .services import KINDS, MOST_BYTES


class DocumentInput(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    content_type = serializers.ChoiceField(choices=sorted(KINDS))
    size = serializers.IntegerField(
        min_value=1, max_value=MOST_BYTES, help_text="In bytes. The upload has to match it."
    )


class DocumentSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField(help_text="The file itself. Works for an hour.")

    class Meta:
        model = Document
        fields = ["id", "title", "kind", "size", "status", "problem", "pages", "created_at", "url"]
        read_only_fields = [name for name in fields if name != "title"]

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_url(self, document: Document) -> str | None:
        if document.status == Document.Status.WAITING:
            return None  # It may not be there yet.
        return storage.address_of(document.key)


class DocumentUploadSerializer(serializers.Serializer):
    document = DocumentSerializer()
    upload_url = serializers.URLField(
        help_text="PUT the file here within 15 minutes, with the same Content-Type. Then say that"
        " it's uploaded."
    )


class QuestionInput(serializers.Serializer):
    q = serializers.CharField(max_length=300, help_text="A question, or a few words.")


class PassageSerializer(serializers.ModelSerializer):
    document_id = serializers.UUIDField()
    title = serializers.CharField(source="document.title")
    url = serializers.SerializerMethodField(help_text="The file itself. Works for an hour.")

    class Meta:
        model = Passage
        fields = ["id", "document_id", "title", "page", "heading", "text", "url"]

    @extend_schema_field(serializers.URLField())
    def get_url(self, passage: Passage) -> str:
        address = storage.address_of(passage.document.key)
        # Browsers open a PDF at this page.
        return f"{address}#page={passage.page}" if passage.page else address


class PassagesSerializer(serializers.Serializer):
    passages = PassageSerializer(many=True, help_text="At most five, the best first.")
    by_meaning = serializers.BooleanField(
        help_text="Whether it also looked for what the question means, and not only for its words."
    )
