"""Where everything hangs when nobody has it. The web app shows it in 3D."""

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from companies.models import CompanyOwned
from core.models import Asset

MOST_ROWS, MOST_COLUMNS = 6, 16
# In meters from the middle of the room. Nobody has a larger one, and a typing mistake shouldn't
# put a rack behind the horizon.
IN_THE_ROOM = [MinValueValidator(-50), MaxValueValidator(50)]


class Rack(CompanyOwned):
    """A board with hooks. It stands somewhere in the room."""

    name = models.CharField(max_length=40)
    rows = models.PositiveSmallIntegerField(
        default=3, validators=[MinValueValidator(1), MaxValueValidator(MOST_ROWS)]
    )
    columns = models.PositiveSmallIntegerField(
        default=6, validators=[MinValueValidator(1), MaxValueValidator(MOST_COLUMNS)]
    )
    x = models.FloatField(default=0, validators=IN_THE_ROOM, help_text="Meters to the right")
    z = models.FloatField(default=0, validators=IN_THE_ROOM, help_text="Meters to the front")
    turned = models.PositiveSmallIntegerField(
        default=0, validators=[MaxValueValidator(359)], help_text="Degrees"
    )

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="rack_name_per_company")
        ]

    def __str__(self) -> str:
        return self.name


class Spot(CompanyOwned):
    """The hook that an item belongs on. Rows count from the top, and columns from the left."""

    asset = models.OneToOneField(
        Asset,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="spot",
        db_constraint=False,
    )
    rack = models.ForeignKey(
        Rack, on_delete=models.CASCADE, related_name="spots", db_index=False, db_constraint=False
    )
    row = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    column = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        constraints = [
            # Only checked at the end, so two items can swap their places.
            models.UniqueConstraint(
                fields=["rack", "row", "column"],
                name="one_item_per_hook",
                deferrable=models.Deferrable.DEFERRED,
            )
        ]

    def __str__(self) -> str:
        return f"row {self.row}, hook {self.column}"
