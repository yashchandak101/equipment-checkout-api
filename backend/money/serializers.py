"""Every amount is in paise: 1050 means ₹10.50."""

from rest_framework import serializers

from .models import Account, Entry, Mismatch, Payout, Posting


class BalanceSerializer(serializers.Serializer):
    account = serializers.ChoiceField(choices=Account.choices)
    name = serializers.CharField()
    amount = serializers.IntegerField(help_text="More than zero is a debit, less is a credit.")


class MoneySerializer(serializers.Serializer):
    balances = BalanceSerializer(many=True)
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
