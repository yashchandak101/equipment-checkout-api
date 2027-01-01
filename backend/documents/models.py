import uuid

from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.db import models
from django.db.models import Q
from django.utils import timezone
from pgvector.django import VectorField

from companies.models import CompanyOwned

# Models that make longer ones can be cut: their first numbers matter the most. That's a quarter
# of the space, and passages stay small enough to be read quickly.
NUMBERS = 256


class Document(CompanyOwned):
    """A manual, or the rules of the house. The file is in storage, and its text in passages."""

    class Kind(models.TextChoices):
        PDF = "PDF", "PDF"
        WORD = "WORD", "Word"
        TEXT = "TEXT", "Text"

    class Status(models.TextChoices):
        WAITING = "WAITING", "Not read yet"
        READY = "READY", "Ready"
        BROKEN = "BROKEN", "Nobody can read it"

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    title = models.CharField(max_length=200)
    title_words = models.GeneratedField(
        expression=SearchVector("title", config="english", weight="B"),
        output_field=SearchVectorField(),
        db_persist=True,
    )
    kind = models.CharField(max_length=8, choices=Kind.choices)
    size = models.PositiveIntegerField(help_text="In bytes.")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.WAITING)
    problem = models.CharField(max_length=200, blank=True, help_text="Why it couldn't be read.")
    pages = models.PositiveSmallIntegerField(null=True, help_text="Only for PDF files.")
    added_by = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        null=True,
        related_name="+",
        db_index=False,
        db_constraint=False,
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["title", "id"]
        indexes = [
            models.Index(fields=["company", "title", "id"], name="document_by_title"),
            models.Index(
                fields=["created_at"], condition=Q(status="WAITING"), name="document_waiting"
            ),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def key(self) -> str:
        return f"{self.company_id}/documents/{self.pk}"


class Passage(CompanyOwned):
    """A few paragraphs that belong together: the piece that gets found and quoted.

    There's no special index for `words` or `meaning`. Every search is about one company, and that
    has a few thousand passages at most. Reading all of them takes a few milliseconds and finds the
    best ones for sure, which an index for vectors can't promise.
    """

    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name="passages",
        db_index=False,
        db_constraint=False,
    )
    number = models.PositiveIntegerField(help_text="Its place in the document.")
    page = models.PositiveSmallIntegerField(null=True)
    heading = models.CharField(max_length=200, blank=True)
    text = models.TextField()
    # A word in the title counts four times as much as one in the text, and in the heading twice.
    words = models.GeneratedField(
        expression=SearchVector("heading", config="english", weight="C")
        + SearchVector("text", config="english"),
        output_field=SearchVectorField(),
        db_persist=True,
    )
    # What it's about, as numbers. Texts that mean the same have similar ones.
    meaning = VectorField(dimensions=NUMBERS, null=True)
    # Numbers from two different models can't be compared.
    read_by = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["document", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "document", "number"], name="passage_once_per_place"
            )
        ]

    def __str__(self) -> str:
        return f"Passage {self.number} of {self.document_id}"
