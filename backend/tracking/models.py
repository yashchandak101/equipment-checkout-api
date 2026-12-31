import secrets

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from companies.models import CompanyOwned, digest
from core.models import Asset, Employee

from .rules import Worry

LATITUDE = [MinValueValidator(-90), MaxValueValidator(90)]
LONGITUDE = [MinValueValidator(-180), MaxValueValidator(180)]


class Tracker(CompanyOwned):
    """A small device on an item that reports where it is."""

    asset = models.ForeignKey(
        Asset,
        on_delete=models.PROTECT,
        related_name="trackers",
        db_index=False,
        db_constraint=False,
    )
    # Of the whole key. The key itself is only shown once.
    key_hash = models.CharField(max_length=64, editable=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    # False until the gateway has heard about the newest version, see directory.py.
    is_announced = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["asset"], condition=Q(is_active=True), name="one_tracker_per_asset"
            )
        ]
        indexes = [
            models.Index(fields=["id"], condition=Q(is_announced=False), name="tracker_to_announce")
        ]

    def __str__(self) -> str:
        return f"Tracker {self.pk}"

    def new_key(self) -> str:
        """The number in it tells the gateway where to look."""
        return self.use_key(f"ktr_{self.pk}_{secrets.token_urlsafe(24)}")

    def use_key(self, key: str) -> str:
        self.key_hash = digest(key)
        return key


class Whereabouts(CompanyOwned):
    """The last thing that a tracker said. The history is somewhere else, see history/.

    This changes every few seconds, so it isn't part of the tracker. Otherwise every position
    would write a new copy of the tracker, and would have to wait for whoever is changing it.
    """

    tracker = models.OneToOneField(
        Tracker,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="whereabouts",
        db_constraint=False,
    )
    measured_at = models.DateTimeField()
    lat = models.FloatField(validators=LATITUDE)
    lon = models.FloatField(validators=LONGITUDE)
    accuracy = models.FloatField(null=True, help_text="Meters")
    speed = models.FloatField(null=True, help_text="Kilometers per hour")
    battery = models.PositiveSmallIntegerField(null=True, help_text="Percent")
    # How often in a row it broke each rule, see rules.py.
    taken = models.PositiveSmallIntegerField(default=0)
    too_far = models.PositiveSmallIntegerField(default=0)
    low_battery = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name_plural = "whereabouts"

    def __str__(self) -> str:
        return f"{self.lat:.4f}, {self.lon:.4f}"


class Position(CompanyOwned):
    """Where a tracker was at one moment. There are millions, so they have no foreign keys and no
    number. Large installations keep them in Cassandra, see history/."""

    pk = models.CompositePrimaryKey("tracker_id", "measured_at")
    tracker_id = models.BigIntegerField()
    measured_at = models.DateTimeField()
    lat = models.FloatField()
    lon = models.FloatField()
    accuracy = models.FloatField(null=True)
    speed = models.FloatField(null=True)
    battery = models.PositiveSmallIntegerField(null=True)

    def __str__(self) -> str:
        return f"{self.lat:.4f}, {self.lon:.4f}"


class Zone(CompanyOwned):
    """A circle on the map that means something."""

    class Kind(models.TextChoices):
        HOME = "home", "Items belong here"
        LIMIT = "limit", "Items mustn't leave it"

    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    lat = models.FloatField(validators=LATITUDE)
    lon = models.FloatField(validators=LONGITUDE)
    radius = models.PositiveIntegerField(
        validators=[MinValueValidator(50), MaxValueValidator(2_000_000)], help_text="Meters"
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="zone_name_per_company")
        ]

    def __str__(self) -> str:
        return self.name


class Alert(CompanyOwned):
    """Something that somebody should look at. It ends by itself when things are fine again."""

    class Kind(models.TextChoices):
        TAKEN = Worry.TAKEN, "It's away, but nobody has it"
        TOO_FAR = Worry.TOO_FAR, "It left the area where it's allowed"
        BATTERY = Worry.BATTERY, "The tracker's battery is almost empty"
        SILENT = Worry.SILENT, "The tracker went silent"

    tracker = models.ForeignKey(
        Tracker,
        on_delete=models.PROTECT,
        related_name="alerts",
        db_index=False,
        db_constraint=False,
    )
    # Trackers can move to another item. The alert stays with this one.
    asset = models.ForeignKey(
        Asset, on_delete=models.PROTECT, related_name="alerts", db_index=False, db_constraint=False
    )
    kind = models.CharField(max_length=8, choices=Kind.choices)
    lat = models.FloatField()
    lon = models.FloatField()
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True)
    seen_at = models.DateTimeField(null=True)
    seen_by = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        null=True,
        related_name="+",
        db_index=False,
        db_constraint=False,
    )

    class Meta:
        ordering = ["-started_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["tracker", "kind"],
                condition=Q(ended_at__isnull=True),
                name="one_open_alert_per_kind",
            )
        ]
        indexes = [
            models.Index(fields=["company", "-started_at", "-id"], name="alert_company_newest"),
            models.Index(fields=["asset", "-started_at"], name="alert_asset_newest"),
        ]

    def __str__(self) -> str:
        return self.get_kind_display()
