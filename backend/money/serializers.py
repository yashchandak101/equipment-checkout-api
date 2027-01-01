"""Every amount is in paise: 1050 means ₹10.50."""

from typing import Any

from rest_framework import serializers

from .models import (
    CASH_MOVES,
    Account,
    CashChange,
    Entry,
    Mismatch,
    Payout,
    Posting,
    Provider,
    Refund,
)

# Ten crore rupees. Nobody has that in a cash box, but everyone hits a key too often sometimes.
MOST_CASH = 100_000_000_00


class BalanceSerializer(serializers.Serializer):
    account = serializers.ChoiceField(choices=Account.choices)
    name = serializers.CharField()
    amount = serializers.IntegerField(help_text="More than zero is a debit, less is a credit.")


class ToGiveBackSerializer(serializers.ModelSerializer):
    """Money that waits for a person, because no program can take it out of a cash box. Or because
    the bank refused to send it."""

    rental = serializers.CharField(source="payment.rental.reference")
    customer_name = serializers.CharField(source="payment.rental.customer.full_name")

    class Meta:
        model = Refund
        fields = ["id", "rental", "customer_name", "amount", "reason", "status", "created_at"]


class MoneySerializer(serializers.Serializer):
    balances = BalanceSerializer(many=True)
    to_give_back = ToGiveBackSerializer(many=True, help_text="At most fifty, the oldest first.")
    refunds_waiting = serializers.IntegerField()
    refunds_failed = serializers.IntegerField()
    mismatches = serializers.IntegerField(help_text="Where the provider sees it differently.")


class PostingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Posting
        fields = ["account", "amount"]


class EntrySerializer(serializers.ModelSerializer):
    postings = PostingSerializer(many=True)
    rental = serializers.CharField(
        source="rental.reference", default=None, allow_null=True, read_only=True
    )

    class Meta:
        model = Entry
        fields = ["id", "kind", "rental", "created_at", "postings"]


class CashChangeSerializer(serializers.ModelSerializer):
    by = serializers.CharField(source="by.full_name")

    class Meta:
        model = CashChange
        fields = ["id", "kind", "amount", "left", "note", "by", "at"]


class SinceThenSerializer(serializers.Serializer):
    from_customers = serializers.IntegerField()
    back_to_customers = serializers.IntegerField(help_text="Less than zero.")
    taken_or_put_in = serializers.IntegerField(help_text="By your own people.")


class TakenTodaySerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=Provider.choices)
    count = serializers.IntegerField()
    amount = serializers.IntegerField()


class CashBoxSerializer(serializers.Serializer):
    expected = serializers.IntegerField(help_text="What should be in it.")
    last_count = CashChangeSerializer(allow_null=True)
    since_then = SinceThenSerializer(help_text="What changed after that. It adds up.")
    today = TakenTodaySerializer(
        many=True, help_text="What customers paid today, to compare with your UPI app."
    )


class NoteField(serializers.CharField):
    def __init__(self) -> None:
        super().__init__(max_length=200, required=False, allow_blank=True, default="")


class CountInput(serializers.Serializer):
    counted = serializers.IntegerField(min_value=0, max_value=MOST_CASH)
    expected = serializers.IntegerField(
        help_text="What the page said while you counted. It's refused if that isn't true any more."
    )
    note = NoteField()


class CashMoveInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=CASH_MOVES)
    amount = serializers.IntegerField(
        min_value=-MOST_CASH, max_value=MOST_CASH, help_text="Less than zero takes it out."
    )
    note = NoteField()

    def validate(self, data: dict[str, Any]) -> dict[str, Any]:
        if data["amount"] == 0:
            raise serializers.ValidationError({"amount": "Enter an amount."})
        if data["kind"] == CashChange.Kind.SPENT:
            if data["amount"] > 0:
                raise serializers.ValidationError({"amount": "Spent money leaves the box."})
            if not data["note"].strip():
                raise serializers.ValidationError({"note": "Write down what it was for."})
        return data


class PayoutSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payout
        fields = ["id", "provider", "payout_number", "amount", "charges", "paid_on"]


class MismatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Mismatch
        fields = ["id", "kind", "number", "ours", "theirs", "found_at", "solved_at"]


class PaymentAccountSerializer(serializers.Serializer):
    is_connected = serializers.BooleanField()
    key_id = serializers.CharField(allow_blank=True)
    webhook_url = serializers.CharField(help_text="Enter this at the provider.")


class PaymentAccountInput(serializers.Serializer):
    key_id = serializers.RegexField(r"^rzp_(test|live)_\w+$", max_length=64)
    key_secret = serializers.CharField(max_length=200, write_only=True)
    webhook_secret = serializers.CharField(max_length=200, write_only=True)
