from rest_framework import serializers

from .models import Rack, Spot


class SpotSerializer(serializers.ModelSerializer):
    asset_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Spot
        fields = ["asset_id", "row", "column"]


class RackSerializer(serializers.ModelSerializer):
    spots = SpotSerializer(many=True, read_only=True)

    class Meta:
        model = Rack
        fields = ["id", "name", "rows", "columns", "x", "z", "turned", "spots"]


class HangInput(serializers.Serializer):
    rack = serializers.IntegerField()
    row = serializers.IntegerField(min_value=1, help_text="From the top")
    column = serializers.IntegerField(min_value=1, help_text="From the left")
