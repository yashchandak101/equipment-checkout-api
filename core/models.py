from datetime import datetime

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeBoundary, RangeOperators
from django.db import models
from django.db.models import F, Func, Q
from django.utils import timezone


class Asset(models.Model):
    class Category(models.TextChoices):
        CAMERA = "CAMERA", "Camera"
        LAPTOP = "LAPTOP", "Laptop"
        SENSOR = "SENSOR", "Sensor"
        VEHICLE = "VEHICLE", "Vehicle"

    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        CHECKED_OUT = "CHECKED_OUT", "Checked out"
        MAINTENANCE = "MAINTENANCE", "Maintenance"

    asset_tag = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=16, choices=Category.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.AVAILABLE)
    purchase_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["asset_tag"]

    def __str__(self) -> str:
        return f"{self.asset_tag} ({self.name})"


class Employee(models.Model):
    # Empty for people who don't sign in themselves. A manager acts for them.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employee",
    )
    employee_code = models.CharField(max_length=16, unique=True)
    full_name = models.CharField(max_length=120)
    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["employee_code"]

    def __str__(self) -> str:
        return f"{self.employee_code} - {self.full_name}"


class CheckOut(models.Model):
    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, related_name="checkouts")
    # No index of its own: checkout_employee_newest below already starts with this column.
    employee = models.ForeignKey(
        Employee, on_delete=models.PROTECT, related_name="checkouts", db_index=False
    )
    checked_out_at = models.DateTimeField(default=timezone.now, editable=False)
    due_at = models.DateTimeField()
    returned_at = models.DateTimeField(null=True, blank=True)
    condition_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-checked_out_at", "-id"]
        permissions = [
            ("act_for_others", "Can check out, return and book for other employees"),
            ("view_reports", "Can see reports about all employees"),
        ]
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
        ]
        indexes = [
            models.Index(fields=["-checked_out_at", "-id"], name="checkout_newest"),
            models.Index(
                fields=["employee", "-checked_out_at", "-id"], name="checkout_employee_newest"
            ),
            # Only open check-outs, so these two stay small however long the history gets.
            models.Index(
                fields=["due_at", "id"],
                condition=Q(returned_at__isnull=True),
                name="checkout_open_by_due",
            ),
            models.Index(
                fields=["employee"],
                condition=Q(returned_at__isnull=True),
                name="checkout_open_by_employee",
            ),
        ]

    def __str__(self) -> str:
        return f"Check-out #{self.pk}"


class ReservationQuerySet(models.QuerySet["Reservation"]):
    def active(self) -> ReservationQuerySet:
        return self.filter(status=Reservation.Status.ACTIVE)

    def overlapping(self, start: datetime, end: datetime) -> ReservationQuerySet:
        return self.filter(starts_at__lt=end, ends_at__gt=start).order_by("starts_at")


class TimeRange(Func):
    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class Reservation(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        FULFILLED = "FULFILLED", "Collected"
        CANCELLED = "CANCELLED", "Cancelled"
        EXPIRED = "EXPIRED", "Not collected"

    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, related_name="reservations")
    employee = models.ForeignKey(
        Employee, on_delete=models.PROTECT, related_name="reservations", db_index=False
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    # The check-out that this reservation turned into.
    checkout = models.ForeignKey(
        CheckOut, on_delete=models.PROTECT, null=True, blank=True, related_name="reservations"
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
            ),
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="reservation_ends_after_start"
            ),
        ]
        indexes = [
            models.Index(fields=["employee", "starts_at"], name="reservation_by_employee"),
            models.Index(
                fields=["starts_at"], condition=Q(status="ACTIVE"), name="reservation_active"
            ),
        ]

    def __str__(self) -> str:
        return f"Reservation #{self.pk}"


class OverdueNotice(models.Model):
    checkout = models.ForeignKey(CheckOut, on_delete=models.CASCADE, related_name="notices")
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
