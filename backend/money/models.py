"""Payments, and the books.

The books use double entry: every entry moves money from somewhere to somewhere, so its
postings add up to zero. PostgreSQL checks that when a transaction ends, and refuses to change
or delete an entry afterwards. A mistake is corrected with a new entry, never by editing.
"""

import uuid

from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from companies.models import CompanyOwned


class Account(models.TextChoices):
    """Where money is, what we owe, and what we earned."""

    # What we have.
    CASH = "cash", "In the cash box"
    PROVIDER = "provider", "At the payment provider"
    BANK = "bank", "In the bank"
    RECEIVABLE = "receivable", "Owed by customers"
    # What isn't ours.
    ADVANCES = "advances", "Paid ahead by customers"
    DEPOSITS = "deposits", "Deposits"
    REFUNDS = "refunds", "Refunds on their way"
    CGST = "cgst", "CGST to pay"
    SGST = "sgst", "SGST to pay"
    IGST = "igst", "IGST to pay"
    # What we earned, and what it cost.
    RENT = "rent", "Rent"
    FEES = "fees", "Late and cancellation fees"
    DAMAGES = "damages", "Paid for damage"
    PROVIDER_COST = "provider_cost", "Payment provider's charges"
    ROUNDING = "rounding", "Rounding to whole rupees"
    EXPENSES = "expenses", "Spent from the cash box"
    CASH_DIFFERENCE = "cash_difference", "Missing or too much when counting"
    # What the owner put in, without what they took home.
    OWNER = "owner", "The owner's own money"


class Entry(CompanyOwned):
    """One thing that happened to money."""

    class Kind(models.TextChoices):
        PAID = "PAID", "Payment received"
        HANDED_OVER = "HANDED_OVER", "Rental started"
        EXTENDED = "EXTENDED", "Rental extended"
        SETTLED = "SETTLED", "Fees at the end"
        CANCELLED = "CANCELLED", "Rental cancelled"
        REFUND = "REFUND", "Refund started"
        REFUNDED = "REFUNDED", "Refund done"
        PAYOUT = "PAYOUT", "Paid out to the bank"
        CASH_COUNTED = "CASH_COUNTED", "Cash counted"
        CASH_MOVED = "CASH_MOVED", "Cash taken out or put in"

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    rental = models.ForeignKey(
        "rentals.Rental",
        on_delete=models.PROTECT,
        null=True,
        related_name="entries",
        db_constraint=False,
    )
    # What this entry records, such as "payment:81". Recording the same thing twice fails.
    source = models.CharField(max_length=80)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-id"]
        verbose_name_plural = "entries"
        constraints = [
            models.UniqueConstraint(fields=["company", "source"], name="entry_once_per_source")
        ]
        indexes = [models.Index(fields=["company", "-id"], name="entry_newest")]

    def __str__(self) -> str:
        return f"{self.kind} ({self.source})"


class Posting(CompanyOwned):
    entry = models.ForeignKey(
        Entry, on_delete=models.PROTECT, related_name="postings", db_constraint=False
    )
    account = models.CharField(max_length=16, choices=Account.choices)
    # More than zero is a debit, and less is a credit.
    amount = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=~Q(amount=0), name="posting_moves_money"),
        ]
        # The balance of an account is a sum over this index alone.
        indexes = [
            models.Index(fields=["company", "account"], include=["amount"], name="posting_balance")
        ]

    def __str__(self) -> str:
        return f"{self.account} {self.amount:+}"


class Provider(models.TextChoices):
    """Which way money takes."""

    # Behaves like a real one, without real money. Only for demos and your own machine.
    PRACTICE = "practice", "Practice bank"
    RAZORPAY = "razorpay", "Razorpay"
    # Someone at the counter took it, and wrote that down here.
    CASH = "cash", "Cash"
    UPI = "upi", "UPI"
    CARD = "card", "Card machine"
    TRANSFER = "transfer", "Bank transfer"


BY_HAND = (Provider.CASH, Provider.UPI, Provider.CARD, Provider.TRANSFER)
BY_HAND_CHOICES = [(one.value, one.label) for one in BY_HAND]


def arrives_in(provider: str) -> Account:
    """Where the money is after someone paid. What a shop takes by UPI is in its bank at once."""
    if provider == Provider.CASH:
        return Account.CASH
    return Account.BANK if provider in BY_HAND else Account.PROVIDER


class CashChange(CompanyOwned):
    """Someone opened the cash box without a customer: to count what's in it, to bring some of it
    to the bank, or to buy tape. Like the books, these only get more."""

    class Kind(models.TextChoices):
        COUNTED = "COUNTED", "Counted"
        BANK = "BANK", "To the bank, or from it"
        OWNER = "OWNER", "To the owner, or from them"
        SPENT = "SPENT", "Spent"

    kind = models.CharField(max_length=8, choices=Kind.choices)
    amount = models.BigIntegerField(
        help_text="Less than zero came out. For a count, it's what was missing, or too much."
    )
    left = models.PositiveBigIntegerField(help_text="What was in the box after that.")
    note = models.CharField(max_length=200, blank=True)
    by = models.ForeignKey(
        "core.Employee", on_delete=models.PROTECT, related_name="+", db_constraint=False
    )
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind="COUNTED") | ~Q(amount=0), name="only_a_count_changes_nothing"
            )
        ]
        indexes = [models.Index(fields=["company", "-id"], name="cash_change_newest")]

    def __str__(self) -> str:
        return f"{self.kind} {self.amount:+}"


CASH_MOVES = [one for one in CashChange.Kind.choices if one[0] != CashChange.Kind.COUNTED]


class PaymentAccount(CompanyOwned):
    """A company's own account at the payment provider. Customers' money goes straight there."""

    provider = models.CharField(max_length=16, choices=Provider.choices)
    key_id = models.CharField(max_length=64)
    # Sealed with common/sealing.py, and never shown again.
    key_secret = models.TextField(editable=False)
    webhook_secret = models.TextField(editable=False)
    connected_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company"], name="one_payment_account_per_company")
        ]

    def __str__(self) -> str:
        return f"{self.provider} {self.key_id}"


class Payment(CompanyOwned):
    """One attempt to pay for a rental. At the counter, it's money that's already there."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Not paid yet"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed"

    class Purpose(models.TextChoices):
        RENTAL = "RENTAL", "Rent and deposit"
        REST = "REST", "What the deposit didn't cover"

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    rental = models.ForeignKey(
        "rentals.Rental", on_delete=models.PROTECT, related_name="payments", db_constraint=False
    )
    purpose = models.CharField(max_length=8, choices=Purpose.choices, default=Purpose.RENTAL)
    provider = models.CharField(max_length=16, choices=Provider.choices)
    # The provider's own numbers. The first one exists before anyone pays.
    order_number = models.CharField(max_length=64)
    payment_number = models.CharField(max_length=64, blank=True)
    amount = models.PositiveBigIntegerField()
    refunded = models.PositiveBigIntegerField(default=0)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    paid_at = models.DateTimeField(null=True, blank=True)
    # Only for money that was taken by hand.
    taken_by = models.ForeignKey(
        "core.Employee", on_delete=models.PROTECT, null=True, related_name="+", db_constraint=False
    )
    note = models.CharField(
        max_length=80, blank=True, db_default="", help_text="Such as the number of a transfer."
    )
    payout = models.ForeignKey(
        "Payout",
        on_delete=models.PROTECT,
        null=True,
        related_name="payments",
        db_constraint=False,
        help_text="With which payout it reached the bank.",
    )

    class Meta:
        ordering = ["-id"]
        constraints = [
            # These numbers come from the provider, so they're unique across companies.
            models.UniqueConstraint(
                fields=["provider", "order_number"], name="payment_order_number"
            ),
            models.UniqueConstraint(
                fields=["provider", "payment_number"],
                condition=~Q(payment_number=""),
                name="payment_number_once",
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_is_for_something"),
            models.CheckConstraint(
                condition=Q(refunded__lte=F("amount")), name="never_refund_more_than_was_paid"
            ),
        ]
        indexes = [
            models.Index(
                fields=["created_at"], condition=Q(status="PENDING"), name="payment_pending"
            )
        ]

    def __str__(self) -> str:
        return f"{self.provider} {self.order_number}"

    @property
    def is_by_hand(self) -> bool:
        return self.provider in BY_HAND

    @property
    def left(self) -> int:
        """What could still go back."""
        return self.amount - self.refunded


class Refund(CompanyOwned):
    """Money on its way back. This table is also the queue that sends it, like webhooks."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "On its way"
        # No program can take money out of a cash box.
        BY_HAND = "BY_HAND", "Someone has to pay it back"
        DONE = "DONE", "Paid back"
        FAILED = "FAILED", "Needs someone to look at it"

    class Reason(models.TextChoices):
        DEPOSIT = "DEPOSIT", "Deposit"
        CANCELLED = "CANCELLED", "Cancelled"
        NOT_NEEDED = "NOT_NEEDED", "Paid too late, or twice"
        MISTAKE = "MISTAKE", "Written down by mistake"

    # Also the key that makes sending it twice safe at the provider.
    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    payment = models.ForeignKey(
        Payment, on_delete=models.PROTECT, related_name="refunds", db_constraint=False
    )
    amount = models.PositiveBigIntegerField()
    reason = models.CharField(max_length=12, choices=Reason.choices)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    refund_number = models.CharField(max_length=64, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    last_error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    # If someone paid it back by hand: how, and who. It doesn't have to be how they had paid.
    provider = models.CharField(
        max_length=16, choices=Provider.choices, blank=True, db_default="", editable=False
    )
    paid_by = models.ForeignKey(
        "core.Employee", on_delete=models.PROTECT, null=True, related_name="+", db_constraint=False
    )

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="refund_is_something")
        ]
        indexes = [
            models.Index(
                fields=["next_attempt_at"], condition=Q(status="PENDING"), name="refund_due"
            )
        ]

    def __str__(self) -> str:
        return f"Refund of {self.amount} for {self.payment_id}"


class Invoice(CompanyOwned):
    """What GST law asks for: numbers without gaps, which start again every April."""

    rental = models.ForeignKey(
        "rentals.Rental", on_delete=models.PROTECT, related_name="invoices", db_constraint=False
    )
    year = models.CharField(max_length=5, help_text="Such as 26-27.")
    number = models.PositiveIntegerField()
    # Everything on it, as it was on that day. A customer who moves doesn't change old invoices.
    content = models.JSONField()
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "year", "number"], name="invoice_number_per_year"
            )
        ]

    def __str__(self) -> str:
        return f"{self.year}/{self.number:04}"


class InvoiceCounter(CompanyOwned):
    """The last number that was used. Locking this row makes invoices take turns."""

    year = models.CharField(max_length=5)
    last = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company", "year"], name="one_counter_per_year")
        ]

    def __str__(self) -> str:
        return f"{self.year}: {self.last}"


class Payout(CompanyOwned):
    """The provider sends what it collected to the bank, minus its charges."""

    provider = models.CharField(max_length=16, choices=Provider.choices)
    payout_number = models.CharField(max_length=64)
    amount = models.BigIntegerField(help_text="What arrives in the bank.")
    charges = models.PositiveBigIntegerField()
    paid_on = models.DateField()
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-paid_on", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "provider", "payout_number"], name="payout_once"
            )
        ]

    def __str__(self) -> str:
        return self.payout_number


class Mismatch(CompanyOwned):
    """Something in the provider's report that doesn't agree with our own books."""

    class Kind(models.TextChoices):
        UNKNOWN_HERE = "UNKNOWN_HERE", "The provider has it, and we don't"
        UNKNOWN_THERE = "UNKNOWN_THERE", "We have it, and the provider doesn't"
        OTHER_AMOUNT = "OTHER_AMOUNT", "The amounts are different"

    kind = models.CharField(max_length=16, choices=Kind.choices)
    # The payment or refund, by the provider's number.
    number = models.CharField(max_length=64)
    ours = models.BigIntegerField(null=True)
    theirs = models.BigIntegerField(null=True)
    found_at = models.DateTimeField(default=timezone.now, editable=False)
    solved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        verbose_name_plural = "mismatches"
        constraints = [
            models.UniqueConstraint(fields=["company", "kind", "number"], name="mismatch_once")
        ]

    def __str__(self) -> str:
        return f"{self.kind} {self.number}"


class PracticeOrder(CompanyOwned):
    """The practice bank's own books. Our side of the code never looks in here."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        PAID = "PAID", "Paid"
        DECLINED = "DECLINED", "Declined"

    order_number = models.CharField(max_length=64, unique=True)
    payment_number = models.CharField(max_length=64, blank=True)
    amount = models.PositiveBigIntegerField()
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    paid_at = models.DateTimeField(null=True)

    def __str__(self) -> str:
        return self.order_number


class PracticeRefund(CompanyOwned):
    # The key that the request came with. The same key gives the same refund.
    key = models.CharField(max_length=64, unique=True)
    order = models.ForeignKey(
        PracticeOrder, on_delete=models.PROTECT, related_name="refunds", db_constraint=False
    )
    refund_number = models.CharField(max_length=64, unique=True)
    amount = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self) -> str:
        return self.refund_number
