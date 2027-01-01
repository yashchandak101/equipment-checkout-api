"""Renting equipment to customers.

All amounts are whole paise. Money in floats goes wrong sooner or later.
"""

import re
import uuid
from datetime import date, datetime, time
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from django.contrib.postgres.fields import ArrayField
from django.core import signing
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Case, F, OuterRef, Q, Subquery, Sum, When
from django.db.models.functions import Coalesce, Right
from django.utils import timezone

from companies.models import Company, CompanyOwned

from .prices import Bill, Gst, Taxed
from .states import State

if TYPE_CHECKING:
    from money.models import Payment

GSTIN = RegexValidator(
    r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$", "This isn't a valid GST number."
)
UPI_ID = RegexValidator(
    r"^[\w.-]{2,60}@[A-Za-z][A-Za-z0-9]{1,18}$", "A UPI ID looks like name@bank."
)


USUAL_GST = 18


class Shop(CompanyOwned):
    """How a company rents to customers."""

    is_open = models.BooleanField(default=False, help_text="Customers can see it and rent.")
    about = models.TextField(blank=True, max_length=2000)
    address = models.TextField(blank=True, max_length=500, help_text="Where to pick items up.")
    phone = models.CharField(max_length=20, blank=True)
    whatsapp = models.CharField(
        max_length=20,
        blank=True,
        db_default="",
        help_text="Customers can write to you there, from their page and from the shop.",
    )
    opens_at = models.TimeField(default=time(10))
    closes_at = models.TimeField(default=time(19))
    closed_weekdays = ArrayField(
        models.PositiveSmallIntegerField(),
        size=6,
        default=list,
        db_default=[],
        blank=True,
        help_text="1 is Monday, and 7 is Sunday. Customers can't pick up or bring back then.",
    )
    holidays = ArrayField(
        models.DateField(),
        size=100,
        default=list,
        db_default=[],
        blank=True,
        help_text="Single days on which the shop is closed too, such as Diwali.",
    )
    state = models.CharField(max_length=2, choices=State.choices, default=State.MADHYA_PRADESH)
    # Without a number, the company isn't registered and mustn't charge GST.
    gstin = models.CharField(max_length=15, blank=True, validators=[GSTIN])
    legal_name = models.CharField(max_length=120, blank=True, help_text="For invoices.")
    upi_id = models.CharField(
        max_length=80,
        blank=True,
        db_default="",
        validators=[UPI_ID],
        help_text="Customers scan a code with it, which fills in the right amount.",
    )
    orders_email = models.EmailField(
        blank=True, db_default="", help_text="Hears about every new order from the shop."
    )
    needs_signature = models.BooleanField(
        default=False,
        db_default=False,
        help_text="Customers sign an agreement before they get anything.",
    )
    terms = models.TextField(
        blank=True, max_length=10_000, db_default="", help_text="Your own rules, in the agreement."
    )
    needs_id = models.BooleanField(
        default=False,
        db_default=False,
        help_text="Someone looks at a customer's ID before they get anything.",
    )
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

    def is_closed_on(self, day: date) -> bool:
        return day.isoweekday() in self.closed_weekdays or day in self.holidays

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
    parts = ArrayField(
        models.CharField(max_length=60),
        size=20,
        default=list,
        db_default=[],
        blank=True,
        help_text="What belongs to each item and can get lost, such as a battery.",
    )
    worth = models.PositiveBigIntegerField(
        null=True, blank=True, help_text="What a new one costs. It's in the agreement."
    )
    gst_percent = models.PositiveSmallIntegerField(
        default=USUAL_GST,
        db_default=USUAL_GST,
        help_text="Renting something out has the same rate as selling it.",
    )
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


class KitContent(CompanyOwned):
    """What's in a kit. A kit is a product without items of its own: someone puts it together
    from others when a customer comes. So nobody has to keep a camera back just for the kit."""

    kit = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="contents", db_constraint=False
    )
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="kits", db_constraint=False
    )
    quantity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["kit", "product"], name="product_once_per_kit"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="kit_content_has_items"),
            models.CheckConstraint(condition=~Q(kit=F("product")), name="kit_isnt_in_itself"),
        ]

    def __str__(self) -> str:
        return f"{self.quantity} x {self.product} in {self.kit}"


class IdKind(models.TextChoices):
    AADHAAR = "AADHAAR", "Aadhaar card"
    DRIVING = "DRIVING", "Driving licence"
    PAN = "PAN", "PAN card"
    PASSPORT = "PASSPORT", "Passport"
    VOTER = "VOTER", "Voter ID"


class OnlyDigits(models.Func):
    function = "REGEXP_REPLACE"
    template = r"%(function)s(%(expressions)s, '\D', '', 'g')"


def last_digits(phone: str) -> str:
    """The same as in PostgreSQL. +91 98260 12345, 098260-12345 and 9826012345 are one phone."""
    return re.sub(r"\D", "", phone)[-10:]


class Customer(CompanyOwned):
    """Someone who rents. They don't have an account: a secret link opens each rental.

    Anyone can type any email into the shop. So it takes the phone number too to be taken for
    someone, or a stranger could change a good customer's address.
    """

    full_name = models.CharField(max_length=120)
    # People at the counter often don't give one.
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20)
    phone_digits = models.GeneratedField(
        expression=Right(OnlyDigits("phone"), 10),
        output_field=models.CharField(max_length=10),
        db_persist=True,
    )
    address = models.TextField(blank=True, max_length=500)
    state = models.CharField(max_length=2, choices=State.choices)
    gstin = models.CharField(max_length=15, blank=True, validators=[GSTIN])
    note = models.TextField(
        blank=True, max_length=1000, db_default="", help_text="Only colleagues see this."
    )
    is_blocked = models.BooleanField(
        default=False, db_default=False, help_text="They can't rent any more."
    )
    # Someone at the shop looked at it. We don't keep the whole number: nobody here needs it, and
    # thousands of them would make us worth breaking into.
    id_kind = models.CharField(
        max_length=10, choices=IdKind.choices, blank=True, db_default="", editable=False
    )
    id_ending = models.CharField(max_length=4, blank=True, db_default="", editable=False)
    id_seen_at = models.DateTimeField(null=True, editable=False)
    id_seen_by = models.ForeignKey(
        "core.Employee", on_delete=models.PROTECT, null=True, related_name="+", db_constraint=False
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["full_name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "phone_digits", "email"], name="customer_once_per_company"
            )
        ]

    def __str__(self) -> str:
        return self.full_name


class RentalQuerySet(models.QuerySet["Rental"]):
    def with_paid(self) -> RentalQuerySet:
        """So that a list doesn't ask about the payments of every rental in it."""
        paid = payments_of(OuterRef("pk")).order_by().values("rental")
        paid = paid.annotate(total=PAID_IN_TOTAL)
        return self.annotate(paid_so_far=Coalesce(Subquery(paid.values("total")), 0))

    def with_last_contact(self) -> RentalQuerySet:
        newest = Contact.objects.filter(rental=OuterRef("pk")).order_by("-id").values("at")
        return self.annotate(last_contact=Subquery(newest[:1]))

    def with_open_bills(self) -> RentalQuerySet:
        """Who still has to pay something. It's the same sum as `Rental.owed`."""
        status = Rental.Status
        rent = F("rent") + F("cgst") + F("sgst") + F("igst") + F("rounding")
        fees = F("late_fee") + F("damage_fee") + F("fee_gst") + F("fee_rounding")
        charged = Case(When(status=status.CLOSED, then=rent + fees), default=rent + F("deposit"))
        running = self.exclude(status__in=[status.HELD, status.CANCELLED, status.EXPIRED])
        return (
            running.with_paid()
            .annotate(charged_now=charged)
            .filter(charged_now__gt=F("paid_so_far"))
        )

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
    rent = models.PositiveBigIntegerField(help_text="After the discount.")
    discount = models.PositiveBigIntegerField(
        default=0, db_default=0, help_text="Already taken off the rent."
    )
    cgst = models.PositiveBigIntegerField(default=0)
    sgst = models.PositiveBigIntegerField(default=0)
    igst = models.PositiveBigIntegerField(default=0)
    deposit = models.PositiveBigIntegerField()
    # The tax on the rent again, with its rates, see Bill in prices.py.
    taxes = models.JSONField(default=list, db_default=[], editable=False)
    rounding = models.BigIntegerField(
        default=0, db_default=0, help_text="So that the total is in whole rupees."
    )

    # What came on top at the end.
    late_fee = models.PositiveBigIntegerField(default=0)
    damage_fee = models.PositiveBigIntegerField(default=0)
    fee_gst = models.PositiveBigIntegerField(default=0)
    fee_taxes = models.JSONField(default=list, db_default=[], editable=False)
    fee_rounding = models.BigIntegerField(default=0, db_default=0)

    # The browser's own key, so that pressing "Pay" twice makes one rental.
    request_key = models.CharField(max_length=64, editable=False)
    held_until = models.DateTimeField()
    is_request = models.BooleanField(
        default=False, db_default=False, help_text="Nobody can pay online, so the shop says yes."
    )
    reminded_at = models.DateTimeField(null=True, editable=False)
    told_late_at = models.DateTimeField(null=True, editable=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    # Empty if the customer did it online.
    made_by = models.ForeignKey(
        "core.Employee", on_delete=models.PROTECT, null=True, related_name="+", db_constraint=False
    )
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
    def bill(self) -> Bill:
        """The rent and the tax on it. Before rates differed, all of it had the usual one."""
        if self.taxes or not self.rent:
            return Bill.from_data(self.taxes, self.rounding)
        percent = USUAL_GST if self.tax else 0
        return Bill((Taxed(percent, self.rent, Gst(self.cgst, self.sgst, self.igst)),))

    @property
    def total(self) -> int:
        return self.rent + self.tax + self.rounding + self.deposit

    @property
    def fees(self) -> int:
        """What came on top at the end, with the tax on it."""
        return self.late_fee + self.damage_fee + self.fee_gst + self.fee_rounding

    @property
    def charged(self) -> int:
        """What they have to pay, as of now. The deposit is a part of it until the end."""
        if self.status in (Rental.Status.CANCELLED, Rental.Status.EXPIRED):
            return 0
        if self.status == Rental.Status.CLOSED:
            return self.rent + self.tax + self.rounding + self.fees
        return self.total

    @property
    def paid(self) -> int:
        """What we have from them, without what went back or is on its way."""
        if "paid_so_far" in self.__dict__:
            return self.__dict__["paid_so_far"]
        return payments_of(self.pk).aggregate(total=Coalesce(PAID_IN_TOTAL, 0))["total"]

    @property
    def owed(self) -> int:
        """What's still open. Less than zero if they paid too much."""
        return self.charged - self.paid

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
    weekly_price = models.PositiveBigIntegerField(null=True)
    gst_percent = models.PositiveSmallIntegerField(default=USUAL_GST, db_default=USUAL_GST)
    # For all items and days on this line.
    rent = models.PositiveBigIntegerField()
    deposit = models.PositiveBigIntegerField()
    # Its part of the rental's discount, which isn't taken off the rent here.
    discount = models.PositiveBigIntegerField(default=0, db_default=0)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["rental", "product"], name="product_once_per_rental"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="line_has_items"),
        ]

    def __str__(self) -> str:
        return f"{self.quantity} x {self.product}"


class LineContent(CompanyOwned):
    """What was in the kit when they rented it. The shop can change the kit, but not a rental."""

    line = models.ForeignKey(
        RentalLine, on_delete=models.CASCADE, related_name="contents", db_constraint=False
    )
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="+", db_constraint=False
    )
    quantity = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1)], help_text="In one kit."
    )
    daily_price = models.PositiveBigIntegerField(help_text="For one item, if only that is late.")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["line", "product"], name="product_once_per_line"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="line_content_has_items"),
        ]

    def __str__(self) -> str:
        return f"{self.quantity} x {self.product}"


class Contact(CompanyOwned):
    """Someone wrote to a customer or called them. So colleagues don't do it a second time."""

    class Way(models.TextChoices):
        EMAIL = "EMAIL", "Email"
        WHATSAPP = "WHATSAPP", "WhatsApp"
        CALL = "CALL", "Phone call"

    rental = models.ForeignKey(
        Rental, on_delete=models.CASCADE, related_name="contacts", db_constraint=False
    )
    way = models.CharField(max_length=10, choices=Way.choices)
    about = models.CharField(max_length=120, help_text="Such as 'Your rental ends tomorrow'.")
    note = models.CharField(max_length=500, blank=True, help_text="What they said.")
    # Empty if Kitroom wrote an email by itself.
    by = models.ForeignKey(
        "core.Employee", on_delete=models.PROTECT, null=True, related_name="+", db_constraint=False
    )
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-id"]

    def __str__(self) -> str:
        return f"{self.get_way_display()} about {self.rental}"


class Agreement(CompanyOwned):
    """What a customer signed. It never changes, whatever happens to the rental afterwards."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    rental = models.ForeignKey(
        Rental, on_delete=models.CASCADE, related_name="agreements", db_constraint=False
    )
    # Everything that was on the page, see agreements.py.
    content = models.JSONField()
    signed_by = models.CharField(max_length=120)
    signed_at = models.DateTimeField()
    # Lines of a pen, each as x, y, x, y, in a box of 1000 by 300. Empty if they typed their name.
    strokes = models.JSONField(default=list)
    # Who stood next to them. Empty if they signed on their own page, and then it's their address.
    witness = models.ForeignKey(
        "core.Employee", on_delete=models.PROTECT, null=True, related_name="+", db_constraint=False
    )
    ip_address = models.GenericIPAddressField(null=True)
    # Of all of the above. It's also in the customer's email, so neither side can change a word.
    fingerprint = models.CharField(max_length=64)

    class Meta:
        ordering = ["-id"]

    def __str__(self) -> str:
        return f"Agreement {self.fingerprint[:8]}"


PAID_IN_TOTAL = Sum(F("amount") - F("refunded"))


def payments_of(rental: int | OuterRef) -> models.QuerySet[Payment]:
    """Only the money that arrived."""
    from money.models import Payment

    return Payment.objects.filter(rental=rental, status=Payment.Status.PAID).order_by("-id")


def shop_of(company: Company) -> Shop:
    return Shop.objects.select_related("company").get_or_create(company=company)[0]
