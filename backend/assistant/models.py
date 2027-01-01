import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone

from companies.models import CompanyOwned


class Conversation(CompanyOwned):
    """What one person asked, and the answers. Nobody else sees it, not even the owner."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    person = models.ForeignKey(
        "core.Employee", on_delete=models.CASCADE, related_name="+", db_constraint=False
    )
    title = models.CharField(max_length=120, help_text="The start of the first question.")
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    last_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-last_at", "-id"]
        indexes = [
            models.Index(
                fields=["company", "person", "-last_at", "-id"], name="conversation_newest"
            ),
            models.Index(fields=["last_at"], name="conversation_to_forget"),
        ]

    def __str__(self) -> str:
        return self.title


class Turn(CompanyOwned):
    """One question and its answer. A worker writes the answer, and the page watches it grow."""

    class Status(models.TextChoices):
        WAITING = "WAITING", "Nobody has started yet"
        WORKING = "WORKING", "Being answered"
        DONE = "DONE", "Answered"
        STOPPED = "STOPPED", "Stopped by the person who asked"
        FAILED = "FAILED", "There's no answer"

    UNFINISHED = (Status.WAITING, Status.WORKING)

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="turns", db_constraint=False
    )
    question = models.TextField()
    answer = models.TextField(blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.WAITING)
    # What it looked up on the way, in words for people.
    steps = models.JSONField(default=list)
    # Passages of manuals, numbered. The answer says [1] and means the first of these.
    sources = models.JSONField(default=list)
    # Tags of items and where they lead, so that the page can make links. The model can't.
    links = models.JSONField(default=dict)
    model = models.CharField(max_length=80, blank=True)
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    started_at = models.DateTimeField(null=True, editable=False)
    finished_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        ordering = ["id"]
        indexes = [
            models.Index(
                fields=["created_at"],
                condition=Q(status__in=["WAITING", "WORKING"]),
                name="turn_unfinished",
            ),
            models.Index(fields=["company", "created_at"], name="turn_by_month"),
        ]

    def __str__(self) -> str:
        return self.question[:60]


class Proposal(CompanyOwned):
    """A change that the assistant has prepared. Nothing happens until the person says so."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Waiting for an answer"
        DONE = "DONE", "Done"
        REFUSED = "REFUSED", "Not wanted"
        FAILED = "FAILED", "It wasn't possible any more"

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    turn = models.ForeignKey(
        Turn, on_delete=models.CASCADE, related_name="proposals", db_constraint=False
    )
    tool = models.CharField(max_length=40)
    arguments = models.JSONField()
    summary = models.CharField(max_length=300, help_text="What will happen, in words.")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    result = models.CharField(max_length=300, blank=True, help_text="What happened, in words.")
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    decided_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.summary
