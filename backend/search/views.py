"""One search for everything that someone may see in their company."""

from collections.abc import Callable, Iterable
from typing import Any, TypedDict

from django.db.models import Model, Q, QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from companies.access import access_of
from companies.roles import Can
from core.models import Asset, Employee
from rentals.models import Rental

from . import services
from .models import Kind
from .serializers import SearchAnswerSerializer, SearchInput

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
        for word in words.split():
            anywhere = Q()
            for column in self.columns:
                anywhere |= Q(**{f"{column}__icontains": word})
            match &= anywhere
        return match


SOURCES = {
    Kind.ITEM: Source(
        lambda: Asset.objects.select_related("category", "location"),
        show_item,
        ["asset_tag", "name", "serial_number"],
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


class SearchView(APIView):
    @extend_schema(parameters=[SearchInput], responses=SearchAnswerSerializer)
    def get(self, request: Request) -> Response:
        """Items, and for managers also people and rentals. Forgives typing mistakes."""
        question = SearchInput(data=request.query_params)
        question.is_valid(raise_exception=True)
        words = question.validated_data["q"]
        access = access_of(request)
        kinds = [
            kind
            for kind, source in SOURCES.items()
            if source.needs is None or access.can(source.needs)
        ]
        found = services.find(access.company_id, words, kinds, limit=LIMIT)
        if found is None:
            hits, is_guess = search_by_ourselves(access.company_id, words, kinds), False
        else:
            hits, is_guess = in_their_order(access.company_id, found.hits), found.is_guess
        return Response(SearchAnswerSerializer({"hits": hits, "is_guess": is_guess}).data)


def in_their_order(company_id: int, wanted: list[tuple[Kind, int]]) -> list[Hit]:
    """Loads the rows from PostgreSQL. The index may still know some that are gone."""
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
