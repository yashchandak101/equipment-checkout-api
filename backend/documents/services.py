import logging
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from common import storage
from common.queue import wake
from companies.access import Access

from . import meaning, reading
from .models import Document, Passage

logger = logging.getLogger(__name__)

EXAMPLES = Path(__file__).parent / "examples"
MOST_BYTES = 25 * 1024 * 1024
KINDS = {
    "application/pdf": Document.Kind.PDF,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": Document.Kind.WORD,
    "text/plain": Document.Kind.TEXT,
    "text/markdown": Document.Kind.TEXT,
}
NEVER_SENT_AFTER = timedelta(days=1)
# So that one job doesn't take longer than a worker may.
MEANINGS_AT_ONCE = 256


def add(access: Access, title: str, content_type: str, size: int) -> tuple[Document, str]:
    """The document, and an address where its file can be sent to."""
    document = Document.objects.create(
        company_id=access.company_id,
        title=title,
        kind=KINDS[content_type],
        size=size,
        added_by=access.person,
    )
    return document, storage.upload_address(document.key, content_type, size)


def read_soon(document: Document) -> None:
    """The file has arrived."""
    transaction.on_commit(lambda: wake("documents.tasks.read_document", str(document.pk)))


def read(document: Document) -> None:
    """Turns the file into passages. Safe to run twice: the second time replaces the first."""
    content = storage.read(document.key)
    if content is not None:  # Or it isn't there yet.
        cut_up(document, content)


def cut_up(document: Document, content: bytes) -> None:
    try:
        drafts, pages = reading.read(content, document.kind)
    except reading.CannotRead as problem:
        document.status, document.problem = Document.Status.BROKEN, str(problem)
        document.save(update_fields=["status", "problem"])
        return
    passages = [
        Passage(
            company_id=document.company_id,
            document=document,
            number=number,
            page=draft.page,
            heading=draft.heading,
            text=draft.text,
        )
        for number, draft in enumerate(drafts, start=1)
    ]
    document.status, document.problem, document.pages = Document.Status.READY, "", pages
    with transaction.atomic():
        # Another worker may be doing the same, or someone may have just deleted it.
        if not Document.objects.select_for_update().filter(pk=document.pk).exists():
            return
        Passage.objects.filter(document=document).delete()
        Passage.objects.bulk_create(passages, batch_size=500)
        document.save(update_fields=["status", "problem", "pages"])
    # People can already find it by its words. What it means takes longer.
    if meaning.is_configured():
        transaction.on_commit(lambda: wake("documents.tasks.find_meanings"))


def find_meanings() -> int:
    """For new passages, and for all of them after the model has changed. Gives back how many."""
    waiting = Passage.objects.exclude(read_by=settings.EMBEDDINGS_MODEL).order_by("pk")
    passages = list(waiting.select_related("document")[:MEANINGS_AT_ONCE])
    if not passages:
        return 0
    for passage, its_numbers in zip(passages, meaning.of_passages(passages), strict=True):
        passage.meaning, passage.read_by = its_numbers, settings.EMBEDDINGS_MODEL
    Passage.objects.bulk_update(passages, ["meaning", "read_by"], batch_size=100)
    return len(passages)


def rename(document: Document, title: str) -> None:
    document.title = title
    document.save(update_fields=["title"])
    # What a passage means depends on the title too. Until that's done, words have to do.
    Passage.objects.filter(document=document).update(read_by="")


def give_up(document: Document) -> None:
    """Or the next worker would try the same, and the one after that."""
    document.status = Document.Status.BROKEN
    document.problem = "It takes too long to read. Split it into several files."
    document.save(update_fields=["status", "problem"])


def forget(document: Document) -> None:
    storage.forget(document.key)
    document.delete()


def forget_never_sent() -> int:
    """Someone chose a file, and then the upload didn't happen."""
    old = Document.objects.filter(
        status=Document.Status.WAITING, created_at__lt=timezone.now() - NEVER_SENT_AFTER
    )
    documents = list(old[:500])
    for document in documents:
        forget(document)
    return len(documents)


def add_examples(company_id: int) -> None:
    """For demos: the rules of the house, and two short manuals. A worker writes and reads them."""
    documents = [
        Document(company_id=company_id, title=title, kind=Document.Kind.TEXT, size=len(content))
        for title, content in examples().items()
    ]
    Document.objects.bulk_create(documents)
    transaction.on_commit(lambda: wake("documents.tasks.write_examples", str(company_id)))


def write_examples(company_id: int) -> None:
    contents = examples()
    for document in Document.objects.filter(
        company_id=company_id, title__in=contents, status=Document.Status.WAITING
    ):
        storage.write(document.key, contents[document.title], "text/markdown; charset=utf-8")
        read(document)


def examples() -> dict[str, bytes]:
    """By their titles."""
    files = sorted(EXAMPLES.glob("*.md"))
    contents = [file.read_bytes() for file in files]
    return {content.decode().split("\n", 1)[0].removeprefix("# "): content for content in contents}
