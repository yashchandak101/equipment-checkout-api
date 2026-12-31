from django.db import models
from django.db.models.functions import Now


class Kind(models.TextChoices):
    ITEM = "item", "Item"
    PRODUCT = "product", "Product"
    PERSON = "person", "Person"
    RENTAL = "rental", "Rental"


class Change(models.Model):
    """Something that the search index doesn't know about yet.

    Triggers in PostgreSQL write these, in the same transaction as the change itself. So nothing
    can be forgotten: not by a new piece of code, not by an import, and not by someone who
    repairs data by hand. A worker brings the index up to date and deletes them.

    The company is only a number here, because these outlive a company that's erased. That's how
    its documents disappear from the index too.
    """

    company_id = models.BigIntegerField()
    kind = models.CharField(max_length=8, choices=Kind.choices)
    object_id = models.BigIntegerField()
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        ordering = ["pk"]

    def __str__(self) -> str:
        return f"{self.kind} {self.object_id}"
