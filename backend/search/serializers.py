from rest_framework import serializers

from .models import Kind


class SearchInput(serializers.Serializer):
    q = serializers.CharField(max_length=80, help_text="A name, a tag, an email or a phone number.")


class HitSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=Kind.choices)
    key = serializers.CharField(help_text="An item's or person's ID, or a rental's number.")
    code = serializers.CharField(allow_blank=True)
    title = serializers.CharField()
    details = serializers.CharField(allow_blank=True)


class SearchAnswerSerializer(serializers.Serializer):
    hits = HitSerializer(many=True)
    is_guess = serializers.BooleanField(
        help_text="Nothing matched, so these only look similar to what was typed."
    )
