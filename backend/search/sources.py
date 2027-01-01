"""Where results come from, and how PostgreSQL finds them without a search engine."""

from collections.abc import Callable, Iterable
from typing import Any, TypedDict

from django.db.models import Model, Q, QuerySet

from companies.roles import Can
from core.models import Asset, Employee
from rentals.models import Rental

from . import services
from .models import Kind

LIMIT = 12


class Hit(TypedDict):
    kind: Kind
    key: str
    code: str
    title: str
    details: str


def show_item(item: Asset) -> Hit:
    place = item.location.name if item.location else ""
    return {
        "kind": Kind.ITEM,
        "key": str(item.pk),
        "code": item.asset_tag,
        "title": item.name,
        "details": ", ".join(filter(None, [item.category.name, place])),
    }


def show_person(person: Employee) -> Hit:
    return {
        "kind": Kind.PERSON,
        "key": str(person.pk),
        "code": person.employee_code,
        "title": person.full_name,
        "details": person.email,
    }


def show_rental(rental: Rental) -> Hit:
    return {
        "kind": Kind.RENTAL,
        "key": rental.reference,
        "code": rental.reference,
        "title": rental.customer.full_name,
        "details": rental.get_status_display(),
    }


class Source:
    """Where one kind of result comes from, and which columns PostgreSQL searches by itself."""

    def __init__(
        self,
        rows: Callable[[], QuerySet[Any]],
        show: Callable[[Any], Hit],
        columns: list[str],
        needs: Can | None = None,
    ) -> None:
        self.rows, self.show, self.columns, self.needs = rows, show, columns, needs

    def matching(self, words: str) -> Q:
        """Every word has to be in one of the columns."""
        match = Q()
        for word in map(without_plural, words.split()):
            anywhere = Q()
            for column in self.columns:
                anywhere |= Q(**{f"{column}__icontains": word})
            match &= anywhere
        return match


def without_plural(word: str) -> str:
    """So "LED panels" finds "LED panel", and "batteries" finds "battery". The search engine knows
    a lot more about words. This is for when it's away."""
    lower = word.lower()
    if len(word) > 5 and lower.endswith("ies"):
        return word[:-3]
    return word[:-1] if len(word) > 3 and lower.endswith("s") and lower[-2] != "s" else word


SOURCES = {
    Kind.ITEM: Source(
        lambda: Asset.objects.select_related("category", "location"),
        show_item,
        ["asset_tag", "name", "serial_number", "category__name"],
    ),
    Kind.RENTAL: Source(
        lambda: Rental.objects.select_related("customer"),
        show_rental,
        ["reference", "customer__full_name", "customer__email", "customer__phone"],
        needs=Can.MANAGE_RENTALS,
    ),
    Kind.PERSON: Source(
        lambda: Employee.objects.filter(is_active=True),
        show_person,
        ["employee_code", "full_name", "email"],
        needs=Can.MANAGE_PEOPLE,
    ),
}


def in_their_order(company_id: int, words: str, found: services.Found) -> list[Hit]:
    """Loads the rows from PostgreSQL. The index may still know some that are gone."""
    wanted = list(found.hits)
    for kind in {kind for kind, _ in found.too_new}:
        matching = SOURCES[kind].rows().filter(SOURCES[kind].matching(words), company_id=company_id)
        new = found.with_new_ones(kind, matching)[len(found.of(kind)) :]
        wanted = wanted[: LIMIT - len(new)] + [(kind, object_id) for object_id in new[:LIMIT]]
    hits: dict[tuple[Kind, int], Hit] = {}
    for kind in {kind for kind, _ in wanted}:
        ids = [object_id for this, object_id in wanted if this == kind]
        rows: Iterable[Model] = SOURCES[kind].rows().filter(company_id=company_id, pk__in=ids)
        hits |= {(kind, row.pk): SOURCES[kind].show(row) for row in rows}
    return [hits[key] for key in wanted if key in hits]


def search_by_ourselves(company_id: int, words: str, kinds: list[Kind]) -> list[Hit]:
    hits: list[Hit] = []
    for kind in kinds:
        source = SOURCES[kind]
        rows = source.rows().filter(source.matching(words), company_id=company_id)
        hits += [source.show(row) for row in rows[: LIMIT - len(hits)]]
    return hits


def find_rows(company_id: int, words: str, kind: Kind, limit: int = LIMIT) -> list[Any]:
    """The records themselves, for code that needs more than a line to show."""
    rows = SOURCES[kind].rows().filter(company_id=company_id)
    matching = rows.filter(SOURCES[kind].matching(words))
    found = services.find(company_id, words, [kind], limit=limit)
    if found is None:
        return list(matching[:limit])
    ids = found.with_new_ones(kind, matching)
    by_id = rows.in_bulk(ids)
    return [by_id[number] for number in ids if number in by_id][:limit]
