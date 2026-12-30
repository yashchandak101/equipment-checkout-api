import uuid

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Event(models.Model):
    """Something that happened to an asset.

    Rows are only ever added. A database trigger refuses updates and deletes, so
    the history can be trusted even if application code has a bug.
    """

    class Type(models.TextChoices):
        CHECKED_OUT = "checkout.created", "Checked out"
        RETURNED = "checkout.returned", "Returned"
        OVERDUE = "checkout.overdue", "Overdue"
        RESERVED = "reservation.created", "Booked"
        RESERVATION_CANCELLED = "reservation.cancelled", "Booking cancelled"
        RESERVATION_EXPIRED = "reservation.expired", "Booking not collected"
        MAINTENANCE_FINISHED = "asset.maintenance_finished", "Maintenance finished"

    # Version 7 UUIDs start with the time, so they sort in the order they were made.
    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    type = models.CharField(max_length=40, choices=Type.choices)
    asset = models.ForeignKey(
        "core.Asset", on_delete=models.PROTECT, related_name="events", db_index=False
    )
    # Empty when a scheduled job did it.
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    request_id = models.CharField(max_length=64, blank=True)
    data = models.JSONField(encoder=DjangoJSONEncoder)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["asset", "-id"], name="event_asset_newest")]

    def __str__(self) -> str:
        return f"{self.type} {self.id}"


class WebhookEndpoint(models.Model):
    """An address that wants to hear about events."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    url = models.CharField(max_length=500)
    event_types = ArrayField(
        models.CharField(max_length=40, choices=Event.Type.choices),
        default=list,
        blank=True,
        help_text="Leave this empty to receive every type.",
    )
    is_active = models.BooleanField(default=True)
    secret_version = models.PositiveIntegerField(default=1, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.url


class WebhookDelivery(models.Model):
    """One event on its way to one endpoint. The pending rows are the send queue."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting to be sent"
        DELIVERED = "DELIVERED", "Delivered"
        DEAD = "DEAD", "Gave up"

    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="deliveries")
    endpoint = models.ForeignKey(
        WebhookEndpoint, on_delete=models.CASCADE, related_name="deliveries", db_index=False
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    # Goes up each time a worker takes this row, so a slow worker can tell it lost it.
    claim = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "endpoint"], name="one_delivery_per_event_and_endpoint"
            )
        ]
        indexes = [
            models.Index(
                fields=["next_attempt_at"], condition=Q(status="PENDING"), name="delivery_due"
            ),
            models.Index(fields=["id"], condition=Q(status="DEAD"), name="delivery_dead"),
            models.Index(fields=["endpoint", "-id"], name="delivery_endpoint_newest"),
        ]

    def __str__(self) -> str:
        return f"Delivery #{self.pk}"
