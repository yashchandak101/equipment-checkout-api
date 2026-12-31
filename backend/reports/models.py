import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone

from companies.models import CompanyOwned


class Workbook(CompanyOwned):
    """The numbers as an Excel file. A worker writes it, so nobody waits for a page to load."""

    class Status(models.TextChoices):
        WAITING = "WAITING", "Not ready yet"
        READY = "READY", "Ready"
        FAILED = "FAILED", "It didn't work"

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    # Nobody asked for the ones that come every month.
    asked_by = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        null=True,
        related_name="+",
        db_index=False,
        db_constraint=False,
    )
    # Either the last so many days, or a whole month.
    days = models.PositiveSmallIntegerField(null=True)
    month = models.DateField(null=True, help_text="Its first day.")
    has_income = models.BooleanField(help_text="Then only some people may see it.")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.WAITING)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    emailed_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(days=None, month__isnull=False) | Q(month=None, days__isnull=False),
                name="workbook_has_one_period",
            ),
            models.UniqueConstraint(
                fields=["company", "month"],
                condition=Q(month__isnull=False),
                name="one_workbook_per_month",
            ),
        ]
        indexes = [
            models.Index(fields=["company", "-id"], name="workbook_newest"),
            models.Index(
                fields=["created_at"], condition=Q(status="WAITING"), name="workbook_waiting"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def name(self) -> str:
        """What the file is called when someone saves it."""
        if self.month:
            return f"Kitroom {self.month:%B %Y}.xlsx"
        return f"Kitroom {self.created_at:%Y-%m-%d}, {self.days} days.xlsx"

    @property
    def key(self) -> str:
        return f"{self.company_id}/reports/{self.pk}.xlsx"
