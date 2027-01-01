import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone

from companies.models import CompanyOwned


class Photo(CompanyOwned):
    """What an item looked like when someone took it or brought it back. Or what the shop shows its
    customers. Or a customer's ID, which is erased some time after they brought everything back.

    The picture itself is in file storage (S3), see common/storage.py.
    """

    class Moment(models.TextChoices):
        TAKEN = "TAKEN", "When it was taken"
        RETURNED = "RETURNED", "When it came back"
        ID = "ID", "A customer's ID"
        SHOP = "SHOP", "What customers see"

    class Status(models.TextChoices):
        WAITING = "WAITING", "Not ready yet"
        READY = "READY", "Ready"
        BROKEN = "BROKEN", "Not a picture"

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    # Empty until the check-out or return that it belongs to arrives.
    checkout = models.ForeignKey(
        "core.CheckOut",
        on_delete=models.CASCADE,
        null=True,
        related_name="photos",
        db_constraint=False,
    )
    customer = models.ForeignKey(
        "rentals.Customer",
        on_delete=models.CASCADE,
        null=True,
        related_name="id_photos",
        db_constraint=False,
    )
    product = models.ForeignKey(
        "rentals.Product",
        on_delete=models.CASCADE,
        null=True,
        related_name="photos",
        db_constraint=False,
    )
    position = models.PositiveSmallIntegerField(
        default=0, db_default=0, help_text="Customers see the first photo of a product in the list."
    )
    moment = models.CharField(max_length=16, choices=Moment.choices, blank=True)
    added_by = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="+",
        db_index=False,
        db_constraint=False,
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING)
    width = models.PositiveIntegerField(null=True)
    height = models.PositiveIntegerField(null=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["position", "id"]
        indexes = [
            models.Index(fields=["created_at"], condition=Q(status="WAITING"), name="photo_waiting")
        ]

    def __str__(self) -> str:
        return f"Photo {self.pk}"

    def key(self, size: str) -> str:
        """The name of one of its files: original, small or large."""
        return f"{self.company_id}/{self.pk}/{size}"
