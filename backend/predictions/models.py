from django.db import models
from django.utils import timezone

from companies.models import CompanyOwned


class LateModel(CompanyOwned):
    """What we learned about who comes back late. The newest one is used.

    Every company has its own, made from its own check-outs. So nothing about its people leaves
    its walls, not even as a number in a model.
    """

    learned_at = models.DateTimeField(default=timezone.now, editable=False)
    # See chances.Weights. Empty if the simple rule did just as well.
    weights = models.JSONField(null=True)
    # How many of the punctual ones were still out after each twentieth of their time.
    still_out = models.JSONField()
    # How it did on the newest check-outs, which it hadn't seen.
    report = models.JSONField()

    class Meta:
        ordering = ["-learned_at"]
        indexes = [models.Index(fields=["company", "-learned_at"], name="late_model_newest")]

    def __str__(self) -> str:
        return f"Learned on {self.learned_at:%Y-%m-%d}"
