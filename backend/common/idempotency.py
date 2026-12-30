"""Safe retries for requests that change something.

A phone loses its signal after sending a check-out. Did it work? With an
`Idempotency-Key` header the app can simply send the same request again: if the
first one worked, it gets the same answer back instead of a second check-out.

The record is saved in the same transaction as the change itself. So either both
exist or neither does, and there's no "in progress" state to clean up after a
crash. If two copies arrive together, the unique constraint makes the second one
wait for the first.
"""

import hashlib
import json
from collections.abc import Callable
from functools import wraps
from http import HTTPStatus
from typing import Any

from django.db import IntegrityError, transaction
from drf_spectacular.utils import OpenApiParameter
from rest_framework.renderers import JSONRenderer
from rest_framework.request import Request
from rest_framework.response import Response

from companies.access import access_of

from .errors import DomainError
from .models import IdempotencyRecord

HEADER = "Idempotency-Key"

IDEMPOTENCY_KEY = OpenApiParameter(
    HEADER,
    str,
    OpenApiParameter.HEADER,
    description="A unique value, such as a UUID. Repeating a request with the same key is safe"
    " for 24 hours: you get the first answer again and nothing happens twice.",
)


class InvalidKey(DomainError):
    status = HTTPStatus.BAD_REQUEST
    code = "invalid_idempotency_key"
    message = "Idempotency-Key must be 1 to 255 characters."


class KeyReused(DomainError):
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    code = "idempotency_key_reused"
    message = "This Idempotency-Key was already used for a different request."


def idempotent[**P](handler: Callable[P, Response]) -> Callable[P, Response]:
    """Decorates a view method. Only successful answers are kept, so a refused request can
    be tried again with the same key once the problem is gone."""

    @wraps(handler)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> Response:
        request: Any = args[1]
        key = request.headers.get(HEADER)
        if key is None:
            return handler(*args, **kwargs)
        if not 1 <= len(key) <= 255:
            raise InvalidKey()

        fingerprint = fingerprint_of(request)
        whose = {"company_id": access_of(request).company_id, "user": request.user, "key": key}
        with transaction.atomic():
            try:
                with transaction.atomic():
                    record = IdempotencyRecord.objects.create(**whose, fingerprint=fingerprint)
            except IntegrityError:
                return replay(whose, fingerprint)
            response = handler(*args, **kwargs)
            record.response_status = response.status_code
            record.response_body = JSONRenderer().render(response.data).decode()
            record.save(update_fields=["response_status", "response_body"])
            return response

    return wrapper


def replay(whose: dict[str, Any], fingerprint: str) -> Response:
    record = IdempotencyRecord.objects.get(**whose)
    if record.fingerprint != fingerprint:
        raise KeyReused()
    return Response(
        json.loads(record.response_body),
        status=record.response_status,
        headers={"Idempotent-Replayed": "true"},
    )


def fingerprint_of(request: Request) -> str:
    body = json.dumps(request.data, sort_keys=True, default=str)
    return hashlib.sha256(f"{request.method} {request.path}\n{body}".encode()).hexdigest()
