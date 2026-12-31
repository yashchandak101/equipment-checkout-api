"""Renting equipment to customers.

All amounts are whole paise. Money in floats goes wrong sooner or later.
"""

import uuid
from datetime import date, datetime, time
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from django.core import signing
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from companies.models import Company, CompanyOwned

from .states import State

if TYPE_CHECKING:
    from money.models import Payment

GSTIN = RegexValidator(
    r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$", "This isn't a valid GST number."
)


class Shop(CompanyOwned):
    """How a company rents to customers."""

    is_open = models.BooleanField(default=False, help_text="Customers can see it and rent.")
    about = models.TextField(blank=True, max_length=2000)
    address = models.TextField(blank=True, max_length=500, help_text="Where to pick items up.")
    phone = models.CharField(max_length=20, blank=True)
    opens_at = models.TimeField(default=time(10))
    closes_at = models.TimeField(default=time(19))
    state = models.CharField(max_length=2, choices=State.choices, default=State.MADHYA_PRADESH)
    # Without a number, the company isn't registered and mustn't charge GST.
    gstin = models.CharField(max_length=15, blank=True, validators=[GSTIN])
    legal_name = models.CharField(max_length=120, blank=True, help_text="For invoices.")
    free_cancellation_hours = models.PositiveSmallIntegerField(
        default=24,
        validators=[MaxValueValidator(720)],
        help_text="Cancelling later than this before the pickup costs one day.",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["company"], name="one_shop_per_company"),
            models.CheckConstraint(
                condition=Q(closes_at__gt=F("opens_at")), name="shop_closes_after_it_opens"
            ),
        ]

    def __str__(self) -> str:
        return f"Shop of {self.company}"

    def hours_from(self, first: date, last: date) -> tuple[datetime, datetime]:
        """From when it opens on the first day until it closes on the last one."""
        zone = ZoneInfo(self.company.timezone)
        return (
            datetime.combine(first, self.opens_at, zone),
            datetime.combine(last, self.closes_at, zone),
        )


class Product(CompanyOwned):
    """Something to rent, such as "Sony FX3". Which of the identical items a customer gets is
    decided when they rent it, and can still change until they pick it up."""

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=80)
    description = models.TextField(blank=True, max_length=4000)
    category = models.ForeignKey(
        "core.Category", on_delete=models.PROTECT, related_name="products", db_constraint=False
    )
    daily_price = models.PositiveBigIntegerField(validators=[MinValueValidator(100)])
    weekly_price = models.PositiveBigIntegerField(
        null=True, blank=True, help_text="For seven days. Leave it out for no discount."
    )
    deposit = models.PositiveBigIntegerField(default=0, help_text="For each item. Paid back.")
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(fields=["company", "slug"], name="product_slug_per_company"),
            models.CheckConstraint(condition=Q(daily_price__gt=0), name="product_has_a_price"),
        ]

    def __str__(self) -> str:
        return self.name


class Customer(CompanyOwned):
    """Someone who rents. They don't have an account: a secret link opens each rental."""

    full_name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    address = models.TextField(blank=True, max_length=500)
    state = models.CharField(max_length=2, choices=State.choices)
    gstin = models.CharField(max_length=15, blank=True, validators=[GSTIN])
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["full_name", "id"]
        constraints = [
            models.UniqueConstraint(fields=["company", "email"], name="customer_email_per_company")
        ]

    def __str__(self) -> str:
        return self.full_name


class RentalQuerySet(models.QuerySet["Rental"]):
    def by_link(self, token: str) -> Rental | None:
        """The rental that a customer's secret link opens."""
        try:
            public_id = Rental.signer().unsign(token)
        except signing.BadSignature:
            return None
        return self.filter(public_id=public_id).first()


class Rental(CompanyOwned):
    class Status(models.TextChoices):
        HELD = "HELD", "Waiting for payment"
        CONFIRMED = "CONFIRMED", "Confirmed"
        OUT = "OUT", "With the customer"
        BACK = "BACK", "Everything is back"
        CLOSED = "CLOSED", "Closed"
        CANCELLED = "CANCELLED", "Cancelled"
        EXPIRED = "EXPIRED", "Not paid in time"

    # While one of these is true, the rental keeps its items to itself.
    HOLDS_ITEMS = (Status.HELD, Status.CONFIRMED, Status.OUT)

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    # For people: short enough to read out on the phone.
    reference = models.CharField(max_length=12, editable=False)
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, related_name="rentals", db_constraint=False
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.HELD)
    first_day = models.DateField()
    last_day = models.DateField()
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()

    # What was agreed. Changing a price later doesn't change these.
    rent = models.PositiveBigIntegerField()
    cgst = models.PositiveBigIntegerField(default=0)
    sgst = models.PositiveBigIntegerField(default=0)
    igst = models.PositiveBigIntegerField(default=0)
    deposit = models.PositiveBigIntegerField()

    # What came on top at the end.
    late_fee = models.PositiveBigIntegerField(default=0)
    damage_fee = models.PositiveBigIntegerField(default=0)
    fee_gst = models.PositiveBigIntegerField(default=0)

    # The browser's own key, so that pressing "Pay" twice makes one rental.
    request_key = models.CharField(max_length=64, editable=False)
    held_until = models.DateTimeField()
    reminded_at = models.DateTimeField(null=True, editable=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    handed_over_at = models.DateTimeField(null=True, blank=True)
    returned_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    objects = RentalQuerySet.as_manager()

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "reference"], name="rental_reference_per_company"
            ),
            models.UniqueConstraint(
                fields=["company", "request_key"], name="rental_request_per_company"
            ),
            models.CheckConstraint(
                condition=Q(last_day__gte=F("first_day")), name="rental_ends_after_it_starts"
            ),
            # Within a state it's CGST and SGST, and between states it's IGST. Never both.
            models.CheckConstraint(
                condition=Q(igst=0) | Q(cgst=0, sgst=0), name="rental_has_one_kind_of_gst"
            ),
        ]
        indexes = [
            models.Index(fields=["company", "-id"], name="rental_newest"),
            models.Index(fields=["company", "status", "starts_at"], name="rental_by_status"),
            models.Index(
                fields=["held_until"], condition=Q(status="HELD"), name="rental_unpaid_hold"
            ),
        ]

    def __str__(self) -> str:
        return self.reference

    @property
    def tax(self) -> int:
        return self.cgst + self.sgst + self.igst

    @property
    def total(self) -> int:
        return self.rent + self.tax + self.deposit

    @property
    def fees(self) -> int:
        """What came on top at the end, with the tax on it."""
        return self.late_fee + self.damage_fee + self.fee_gst

    @property
    def owed(self) -> int:
        """What the deposit didn't cover. Less than zero if they paid it twice."""
        if self.status != Rental.Status.CLOSED or self.fees <= self.deposit:
            return 0
        paid = self.payments.filter(purpose="REST", status="PAID").aggregate(
            total=Coalesce(Sum(F("amount") - F("refunded")), 0)
        )["total"]
        return self.fees - self.deposit - paid

    def paid_with(self) -> Payment:
        """The payment for the rental itself. If there were two, the other one went back."""
        return self.payments.get(purpose="RENTAL", status="PAID", refunded=0)

    @property
    def days(self) -> int:
        return (self.last_day - self.first_day).days + 1

    @property
    def link_token(self) -> str:
        """The secret part of the customer's link.

        It's computed, not stored: a stolen backup opens no rentals, and a reminder that
        goes out weeks later can still include the link.
        """
        return self.signer().sign(str(self.public_id))

    @staticmethod
    def signer() -> signing.Signer:
        return signing.Signer(salt="rentals.link", sep=".")


class RentalLine(CompanyOwned):
    rental = models.ForeignKey(
        Rental, on_delete=models.CASCADE, related_name="lines", db_constraint=False
    )
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="lines", db_constraint=False
    )
    quantity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    # For one item, as it was when they rented it. A day too late costs this much too.
    daily_price = models.PositiveBigIntegerField()
    # For all items and days on this line.
    rent = models.PositiveBigIntegerField()
    deposit = models.PositiveBigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["rental", "product"], name="product_once_per_rental"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="line_has_items"),
        ]

    def __str__(self) -> str:
        return f"{self.quantity} x {self.product}"


def shop_of(company: Company) -> Shop:
    return Shop.objects.select_related("company").get_or_create(company=company)[0]
