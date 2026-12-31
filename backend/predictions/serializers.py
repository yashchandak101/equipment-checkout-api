"""A chance is between 0 and 1."""

from rest_framework import serializers


class MarksSerializer(serializers.Serializer):
    auc = serializers.FloatField(
        help_text="How often a late one got a higher chance than a punctual one. Guessing gets 0.5."
    )
    log_loss = serializers.FloatField(help_text="Less is better.")
    warned = serializers.IntegerField(help_text="How many it would have warned about.")
    right = serializers.IntegerField(help_text="How many of these really came back late.")
    said = serializers.FloatField(help_text="The average chance that it gave.")
    was = serializers.FloatField(help_text="The share that really came back late.")


class LateTestSerializer(serializers.Serializer):
    """How it did on the newest check-outs, which it hadn't seen."""

    learned_from = serializers.IntegerField()
    tested_on = serializers.IntegerField()
    late = serializers.IntegerField(help_text="How many of the tested ones came back late.")
    uses = serializers.ChoiceField(
        choices=["model", "rule"],
        help_text="The rule is: as often as this person was late before. It stays if the model"
        " isn't better.",
    )
    model = MarksSerializer()
    rule = MarksSerializer()
    trees = MarksSerializer(help_text="A model that nobody can explain, to compare with.")


class ReasonSerializer(serializers.Serializer):
    clue = serializers.ChoiceField(
        choices=[
            "holder_late",
            "item_late",
            "category_late",
            "days",
            "is_due_on_weekend",
            "holding",
            "still_out",
        ]
    )
    late = serializers.IntegerField(
        default=None, allow_null=True, help_text="So many were late, ..."
    )
    of = serializers.IntegerField(
        default=None,
        allow_null=True,
        help_text="... of so many. Or how many days, or how many other items.",
    )


class NextBookingSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    holder = serializers.CharField()
    is_customer = serializers.BooleanField()


class LateWarningSerializer(serializers.Serializer):
    id = serializers.IntegerField(help_text="The number of the check-out.")
    asset_id = serializers.IntegerField()
    asset_tag = serializers.CharField()
    asset_name = serializers.CharField()
    holder = serializers.CharField()
    email = serializers.CharField(help_text="Empty without the permission to manage people.")
    is_customer = serializers.BooleanField()
    due_at = serializers.DateTimeField()
    chance = serializers.FloatField()
    reasons = ReasonSerializer(many=True, help_text="At most three, the strongest first.")
    next_booking = NextBookingSerializer(
        allow_null=True, help_text="Someone who needs it at most two days after it's due."
    )


class LateWarningsSerializer(serializers.Serializer):
    counted_at = serializers.DateTimeField(help_text="At most ten minutes ago.")
    usual = serializers.FloatField(
        allow_null=True, help_text="The share of all check-outs that came back late."
    )
    test = LateTestSerializer(
        allow_null=True, help_text="Empty as long as there's too little to learn from."
    )
    checkouts = LateWarningSerializer(many=True, help_text="At most 20, the likeliest first.")
