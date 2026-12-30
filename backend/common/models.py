from django.conf import settings
from django.db import models
from django.utils import timezone

from companies.models import CompanyOwned


class IdempotencyRecord(CompanyOwned):
    """The answer to a request that came with an Idempotency-Key.

    If the same request arrives again, the caller gets this answer back and
    nothing happens twice.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=255)
    fingerprint = models.CharField(max_length=64)
    response_status = models.PositiveSmallIntegerField(null=True)
    # The exact JSON text, so a retry gets it back unchanged.
    response_body = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        constraints = [
            # The company is part of this. Someone who works for two companies must never get
            # an answer from the other one.
            models.UniqueConstraint(
                fields=["company", "user", "key"], name="one_answer_per_company_user_and_key"
            )
        ]

    def __str__(self) -> str:
        return self.key
