"""Keeps the search index in step with the database.

The index has a name that never changes, and behind it a real one with a fingerprint of its
definition. When the definition changes, the next run builds a new index next to the old one,
and then moves the name. People keep searching the old one until then.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import batched

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Max
from django.utils import timezone

from core.models import Asset, Employee
from rentals.models import Product, Rental

from . import documents, engine
from .models import Change, Kind

logger = logging.getLogger(__name__)

BATCH = 500
WRITER_LOCK = 7_203_114  # Any number will do, as long as nothing else locks it.
MODELS = {
    Kind.ITEM: Asset,
    Kind.PRODUCT: Product,
    Kind.PERSON: Employee,
    Kind.RENTAL: Rental,
}


def catch_up() -> int:
    """Brings some documents up to date. Several workers can do this at the same time."""
    with transaction.atomic():
        if not _is_free_to_write():
            return 0  # Someone builds the index again. The changes wait for the new one.
        # Nobody else waits for these rows, so it's fine to hold them while the engine works.
        changes = list(Change.objects.select_for_update(skip_locked=True)[:BATCH])
        newest = {(change.kind, change.object_id): change for change in changes}
        engine.write(settings.SEARCH_INDEX, _documents_for(newest), is_alias=True)
        Change.objects.filter(pk__in=[change.pk for change in changes]).delete()
    return len(changes)


type Newest = dict[tuple[str, int], Change]


def _documents_for(newest: Newest) -> Iterator[tuple[str, int, documents.Document | None]]:
    for kind in Kind:
        ids = [object_id for this, object_id in newest if this == kind]
        found = dict(documents.load(kind, ids)) if ids else {}
        for object_id in ids:
            change = newest[kind, object_id]
            key = documents.key_of(change.company_id, kind, object_id)
            yield key, change.pk, found.get(object_id)


def has_right_index() -> bool:
    """Is there an index, and does it have today's definition?"""
    return any(name.startswith(_name("")) for name in engine.indexes_behind(settings.SEARCH_INDEX))


def build_if_needed() -> None:
    """For the first start, and for a deploy that changed the definition."""
    if has_right_index():
        return
    with _only_writer(wait=False) as is_ours:
        # Someone else may be building it, or was a moment faster.
        if is_ours and not has_right_index():
            _build()


def rebuild() -> str:
    """Builds a new index from the database, and switches to it."""
    with _only_writer(wait=True):
        return _build()


def _build() -> str:
    # Whatever changes from here on waits, and has a higher version than what we write now.
    version = _newest_version()
    name = _name(f"{timezone.now():%Y%m%d%H%M%S}")
    engine.create_index(name, documents.INDEX)
    try:
        for kind, model in MODELS.items():
            ids = model._default_manager.order_by("pk").values_list("pk", flat=True)
            for some in batched(ids.iterator(chunk_size=BATCH), BATCH, strict=False):
                engine.write(
                    name,
                    (
                        (documents.key_of(content["company_id"], kind, pk), version, content)
                        for pk, content in documents.load(kind, some)
                    ),
                )
        engine.refresh(name)
    except BaseException:
        engine.delete_index(name)
        raise
    for old in engine.point(settings.SEARCH_INDEX, name):
        engine.delete_index(old)

    logger.info("search index built", extra={"index": name})
    return name


def _name(suffix: str) -> str:
    return f"{settings.SEARCH_INDEX}-{documents.FINGERPRINT}-{suffix}"


def _newest_version() -> int:
    newest = Change.objects.aggregate(newest=Max("pk"))["newest"]
    if newest is None:
        with connection.cursor() as cursor:
            cursor.execute("SELECT last_value FROM search_change_id_seq")
            newest = cursor.fetchone()[0]
    return newest


def _is_free_to_write() -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_xact_lock_shared(%s)", [WRITER_LOCK])
        return bool(cursor.fetchone()[0])


@contextmanager
def _only_writer(*, wait: bool) -> Iterator[bool]:
    """While someone builds an index, nobody writes to the old one. See `catch_up`."""
    with connection.cursor() as cursor:
        if wait:
            cursor.execute("SELECT pg_advisory_lock(%s), true", [WRITER_LOCK])
        else:
            cursor.execute("SELECT NULL, pg_try_advisory_lock(%s)", [WRITER_LOCK])
        _, is_ours = cursor.fetchone()
        try:
            yield is_ours
        finally:
            if is_ours:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [WRITER_LOCK])
