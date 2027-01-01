from datetime import datetime

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import (
    ArrayField,
    DateTimeRangeField,
    RangeBoundary,
    RangeOperators,
)
from django.db import models
from django.db.models import Exists, F, Func, OuterRef, Q
from django.utils import timezone

from companies.models import CompanyOwned
from companies.roles import Role

from .labels import new_label_code
from .shapes import Shape

# Keys between these tables are created in migrations with `same_company`, so that they
# include the company. `db_constraint=False` stops Django from adding a second, weaker one.


class Category(CompanyOwned):
    name = models.CharField(max_length=60)
    slug = models.SlugField(max_length=60)
    shape = models.CharField(max_length=16, choices=Shape.choices, default=Shape.CASE)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"
        constraints = [
            models.UniqueConstraint(fields=["company", "slug"], name="category_slug_per_company")
        ]

    def __str__(self) -> str:
        return self.name


class Location(CompanyOwned):
    """A place where equipment is kept, such as an office or a warehouse."""

    name = models.CharField(max_length=120)
    address = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="location_name_per_company")
        ]

    def __str__(self) -> str:
        return self.name


class AssetQuerySet(models.QuerySet["Asset"]):
    def free_between(self, start: datetime, end: datetime) -> AssetQuerySet:
        """What nobody has or has booked in that time. Something that's late doesn't count,
        because nobody knows when it comes back."""
        mine = {"asset": OuterRef("pk")}
        booked = Reservation.objects.active().filter(**mine, starts_at__lt=end, ends_at__gt=start)
        out = CheckOut.objects.filter(
            Q(due_at__gt=start) | Q(due_at__lt=timezone.now()), **mine, returned_at=None
        )
        here = self.exclude(status=Asset.Status.MAINTENANCE)
        return here.filter(~Exists(booked), ~Exists(out))


class Asset(CompanyOwned):
    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        CHECKED_OUT = "CHECKED_OUT", "Checked out"
        MAINTENANCE = "MAINTENANCE", "Maintenance"

    asset_tag = models.CharField(max_length=32)
    label_code = models.CharField(
        max_length=16, unique=True, default=new_label_code, editable=False
    )
    name = models.CharField(max_length=120)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="assets", db_constraint=False
    )
    location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assets",
        db_constraint=False,
    )
    # Customers can rent it as one of these. Staff can still use it on other days.
    product = models.ForeignKey(
        "rentals.Product",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="items",
        db_index=False,
        db_constraint=False,
    )
    serial_number = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.AVAILABLE)
    purchase_date = models.DateField(null=True, blank=True, help_text="If someone still knows.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = AssetQuerySet.as_manager()

    class Meta:
        ordering = ["asset_tag"]
        constraints = [
            models.UniqueConstraint(fields=["company", "asset_tag"], name="asset_tag_per_company")
        ]
        indexes = [
            models.Index(
                fields=["product"], condition=Q(product__isnull=False), name="asset_by_product"
            )
        ]

    def __str__(self) -> str:
        return f"{self.asset_tag} ({self.name})"


class Employee(CompanyOwned):
    """Someone's place in a company. One account can have a place in several."""

    # Empty for people who don't sign in themselves. A manager acts for them.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employees",
    )
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.MEMBER)
    employee_code = models.CharField(max_length=16)
    full_name = models.CharField(max_length=120)
    email = models.EmailField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["employee_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "employee_code"], name="employee_code_per_company"
            ),
            models.UniqueConstraint(fields=["company", "email"], name="employee_email_per_company"),
            models.UniqueConstraint(
                fields=["company", "user"],
                condition=Q(user__isnull=False),
                name="one_place_per_account_and_company",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.employee_code} - {self.full_name}"


def one_holder(name: str) -> models.CheckConstraint:
    """An item is with, or kept for, either an employee or a customer who rents it.

    Both use the same tables, so the rules that PostgreSQL enforces cover both. An item can't
    be with an employee and a customer at the same time, whatever the code does.
    """
    staff = Q(employee__isnull=False, rental__isnull=True)
    customer = Q(employee__isnull=True, rental__isnull=False)
    return models.CheckConstraint(condition=staff | customer, name=name)


class CheckOut(CompanyOwned):
    asset = models.ForeignKey(
        Asset, on_delete=models.PROTECT, related_name="checkouts", db_constraint=False
    )
    # No index of its own: checkout_employee_newest below already starts with this column.
    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        null=True,
        related_name="checkouts",
        db_index=False,
        db_constraint=False,
    )
    rental = models.ForeignKey(
        "rentals.Rental",
        on_delete=models.PROTECT,
        null=True,
        related_name="checkouts",
        db_index=False,
        db_constraint=False,
    )
    checked_out_at = models.DateTimeField(default=timezone.now, editable=False)
    due_at = models.DateTimeField()
    returned_at = models.DateTimeField(null=True, blank=True)
    condition_note = models.TextField(blank=True)
    # What went along with a rented item, such as a charger, and what of it didn't come back.
    parts = ArrayField(models.CharField(max_length=60), default=list, db_default=[], editable=False)
    missing = ArrayField(
        models.CharField(max_length=60), default=list, db_default=[], editable=False
    )

    class Meta:
        ordering = ["-checked_out_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["asset"],
                condition=Q(returned_at__isnull=True),
                name="one_open_checkout_per_asset",
            ),
            models.CheckConstraint(
                condition=Q(due_at__gt=F("checked_out_at")), name="checkout_due_after_start"
            ),
            models.CheckConstraint(
                condition=Q(returned_at__isnull=True) | Q(returned_at__gte=F("checked_out_at")),
                name="checkout_returned_after_start",
            ),
            one_holder("checkout_has_one_holder"),
        ]
        indexes = [
            models.Index(
                fields=["company", "-checked_out_at", "-id"], name="checkout_company_newest"
            ),
            models.Index(
                fields=["employee", "-checked_out_at", "-id"], name="checkout_employee_newest"
            ),
            # Only open check-outs, so these two stay small however long the history gets.
            models.Index(
                fields=["company", "due_at", "id"],
                condition=Q(returned_at__isnull=True),
                name="checkout_open_by_company_due",
            ),
            models.Index(
                fields=["employee"],
                condition=Q(returned_at__isnull=True),
                name="checkout_open_by_employee",
            ),
            models.Index(
                fields=["rental"], condition=Q(rental__isnull=False), name="checkout_by_rental"
            ),
        ]

    def __str__(self) -> str:
        return f"Check-out #{self.pk}"

    @property
    def holder_name(self) -> str:
        if self.employee:
            return self.employee.full_name
        return self.rental.customer.full_name if self.rental else ""


class ReservationQuerySet(models.QuerySet["Reservation"]):
    def active(self) -> ReservationQuerySet:
        return self.filter(status=Reservation.Status.ACTIVE)

    def overlapping(self, start: datetime, end: datetime) -> ReservationQuerySet:
        return self.filter(starts_at__lt=end, ends_at__gt=start).order_by("starts_at")


class TimeRange(Func):
    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class Reservation(CompanyOwned):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        FULFILLED = "FULFILLED", "Collected"
        CANCELLED = "CANCELLED", "Cancelled"
        EXPIRED = "EXPIRED", "Not collected"

    asset = models.ForeignKey(
        Asset, on_delete=models.PROTECT, related_name="reservations", db_constraint=False
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        null=True,
        related_name="reservations",
        db_index=False,
        db_constraint=False,
    )
    rental = models.ForeignKey(
        "rentals.Rental",
        on_delete=models.PROTECT,
        null=True,
        related_name="reservations",
        db_index=False,
        db_constraint=False,
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    # The check-out that this reservation turned into.
    checkout = models.ForeignKey(
        CheckOut,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reservations",
        db_constraint=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = ReservationQuerySet.as_manager()

    class Meta:
        ordering = ["starts_at", "id"]
        constraints = [
            # PostgreSQL itself refuses two active bookings that overlap. The range
            # includes its start but not its end, so one booking can begin the
            # moment another finishes.
            ExclusionConstraint(
                name="no_overlapping_reservations",
                expressions=[
                    ("asset", RangeOperators.EQUAL),
                    (TimeRange("starts_at", "ends_at", RangeBoundary()), RangeOperators.OVERLAPS),
                ],
                condition=Q(status="ACTIVE"),
                # Checked at the end of each statement instead of after each row, so that one
                # statement can swap the items of two bookings.
                deferrable=models.Deferrable.IMMEDIATE,
            ),
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="reservation_ends_after_start"
            ),
            one_holder("reservation_has_one_holder"),
        ]
        indexes = [
            models.Index(fields=["employee", "starts_at"], name="reservation_by_employee"),
            models.Index(fields=["company", "starts_at", "id"], name="reservation_by_company"),
            models.Index(
                fields=["starts_at"], condition=Q(status="ACTIVE"), name="reservation_active"
            ),
            models.Index(
                fields=["rental"], condition=Q(rental__isnull=False), name="reservation_by_rental"
            ),
        ]

    def __str__(self) -> str:
        return f"Reservation #{self.pk}"


class OverdueNotice(CompanyOwned):
    checkout = models.ForeignKey(
        CheckOut, on_delete=models.CASCADE, related_name="notices", db_constraint=False
    )
    notice_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["checkout", "notice_date"], name="uniq_notice_per_checkout_per_day"
            )
        ]

    def __str__(self) -> str:
        return f"Notice for check-out #{self.checkout_id} on {self.notice_date}"
