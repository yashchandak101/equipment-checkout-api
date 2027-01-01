"""What the search index knows about each kind of thing, and how it finds it."""

import hashlib
import json
from collections.abc import Iterable, Iterator
from typing import Any

from core.models import Asset, Employee
from rentals.models import Product, Rental

from .models import Kind

type Document = dict[str, Any]

# Words that people use for the same thing. They only count while searching, so a longer list
# takes effect without building the index again.
SYNONYMS = [
    "mic, microphone",
    "drone, uav, quadcopter, copter",
    "light, lamp",
    "laptop, notebook",
    "tv, monitor, screen, display",
    "phone, mobile, handset",
    "tripod, stand",
    "headphones, headset, earphones",
    "cable, cord, wire",
    "camera, cam",
]

INDEX: dict[str, Any] = {
    "settings": {
        "index": {
            "number_of_shards": 1,
            # A copy on a second server, as soon as there is one.
            "auto_expand_replicas": "0-1",
            "analysis": {
                "filter": {
                    # "24-70mm" is also found as "24 70", "2470mm" and "70mm".
                    "parts": {
                        "type": "word_delimiter_graph",
                        "preserve_original": True,
                        "catenate_all": True,
                    },
                    "synonyms": {"type": "synonym_graph", "synonyms": SYNONYMS, "lenient": True},
                },
                "char_filter": {
                    "only_letters_and_digits": {
                        "type": "pattern_replace",
                        "pattern": "[^\\p{L}\\p{N}]",
                        "replacement": "",
                    },
                },
                "analyzer": {
                    "words": {
                        "tokenizer": "whitespace",
                        "filter": ["parts", "flatten_graph", "lowercase", "asciifolding"],
                    },
                    "asked": {
                        "tokenizer": "whitespace",
                        "filter": ["lowercase", "asciifolding", "synonyms", "parts"],
                    },
                    # "CAM-002", "cam002" and "cam 002" are the same code.
                    "code": {
                        "tokenizer": "keyword",
                        "char_filter": ["only_letters_and_digits"],
                        "filter": ["lowercase"],
                    },
                },
            },
        },
    },
    "mappings": {
        "dynamic": "strict",
        "properties": {
            "company_id": {"type": "long"},
            "kind": {"type": "keyword"},
            "is_public": {"type": "boolean"},
            "code": {
                "type": "text",
                "analyzer": "code",
                "index_prefixes": {"min_chars": 2, "max_chars": 12},
            },
            "title": {
                "type": "text",
                "analyzer": "words",
                "search_analyzer": "asked",
                "fields": {"start": {"type": "search_as_you_type"}},
            },
            "text": {"type": "text", "analyzer": "words", "search_analyzer": "asked"},
        },
    },
}
# Changes when anything above does. Then the index is built again, see indexing.py.
FINGERPRINT = hashlib.sha256(json.dumps(INDEX, sort_keys=True).encode()).hexdigest()[:10]


def key_of(company_id: int, kind: str, object_id: int) -> str:
    return f"{company_id}:{kind}:{object_id}"


def load(kind: str, ids: Iterable[int]) -> Iterator[tuple[int, Document]]:
    """The documents as they should be right now. Whatever doesn't exist any more is missing."""
    match Kind(kind):
        case Kind.ITEM:
            items = Asset.objects.select_related("category", "location").filter(pk__in=ids)
            for item in items:
                place = item.location.name if item.location else ""
                yield (
                    item.pk,
                    _document(
                        item.company_id,
                        kind,
                        code=item.asset_tag,
                        title=item.name,
                        text=[item.serial_number, item.category.name, place],
                    ),
                )
        case Kind.PRODUCT:
            products = Product.objects.select_related("category").filter(pk__in=ids)
            for product in products.prefetch_related("contents__product"):
                inside = [content.product.name for content in product.contents.all()]
                yield (
                    product.pk,
                    _document(
                        product.company_id,
                        kind,
                        title=product.name,
                        text=[product.description, product.category.name, *inside],
                        is_public=product.is_published,
                    ),
                )
        case Kind.PERSON:
            for person in Employee.objects.filter(pk__in=ids, is_active=True):
                yield (
                    person.pk,
                    _document(
                        person.company_id,
                        kind,
                        code=person.employee_code,
                        title=person.full_name,
                        text=[person.email],
                    ),
                )
        case Kind.RENTAL:
            for rental in Rental.objects.select_related("customer").filter(pk__in=ids):
                yield (
                    rental.pk,
                    _document(
                        rental.company_id,
                        kind,
                        code=rental.reference,
                        title=rental.customer.full_name,
                        text=[rental.customer.email, *_ways_to_write(rental.customer.phone)],
                    ),
                )


def _ways_to_write(phone: str) -> list[str]:
    """People type numbers with and without spaces, and rarely with +91 in front."""
    digits = _squeeze(phone)
    return [phone, digits, digits[-10:]]


def _document(
    company_id: int,
    kind: str,
    *,
    title: str,
    text: list[str],
    code: str = "",
    is_public: bool = False,
) -> Document:
    return {
        "company_id": company_id,
        "kind": kind,
        "code": code,
        "title": title,
        "text": " ".join(filter(None, text)),
        "is_public": is_public,
    }


def query_for(
    company_id: int,
    words: str,
    kinds: Iterable[str],
    *,
    only_public: bool = False,
    is_guess: bool = False,
    limit: int,
) -> dict[str, Any]:
    """Every search goes through here, so none of them can leave the company out.

    A guess allows typing mistakes. It's only for when nothing else was found, because it also
    finds things that nobody meant.
    """
    rules: list[Document] = [
        {"term": {"company_id": company_id}},
        {"terms": {"kind": sorted(kinds)}},
    ]
    if only_public:
        rules.append({"term": {"is_public": True}})
    exact: list[Document] = [
        {"match": {"code": {"query": words, "boost": 20}}},
        {"prefix": {"code": {"value": _squeeze(words), "boost": 8}}},
        {
            "multi_match": {
                "query": words,
                "type": "bool_prefix",
                "fields": ["title.start", "title.start._2gram", "title.start._3gram"],
                "operator": "and",
                "boost": 6,
            }
        },
        {"match": {"title": {"query": words, "operator": "and", "boost": 5}}},
        # All words have to be somewhere, but not in the same field.
        {
            "multi_match": {
                "query": words,
                "type": "cross_fields",
                "fields": ["title^3", "text"],
                "operator": "and",
                "boost": 2,
            }
        },
    ]
    # The first letter is nearly always right, and short words have too many neighbors.
    guesses: list[Document] = [
        {
            "multi_match": {
                "query": words,
                "fields": ["title^2", "text"],
                "fuzziness": "AUTO:4,7",
                "prefix_length": 1,
                "operator": "and",
            }
        },
    ]
    return {
        "size": limit,
        "_source": False,
        "track_total_hits": False,
        "query": {
            "bool": {
                "filter": rules,
                "should": guesses if is_guess else exact,
                "minimum_should_match": 1,
            }
        },
    }


def _squeeze(words: str) -> str:
    return "".join(letter for letter in words.lower() if letter.isalnum())
