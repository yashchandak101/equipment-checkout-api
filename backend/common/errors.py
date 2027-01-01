"""Every error response has the same shape, based on RFC 9457 (problem details)."""

import logging
import math
from http import HTTPStatus
from typing import Any

from django.db import OperationalError
from django.http import HttpRequest, JsonResponse
from drf_spectacular.utils import OpenApiResponse
from rest_framework import serializers
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

from .metrics import REFUSED

logger = logging.getLogger(__name__)

PROBLEM_JSON = "application/problem+json"

# PostgreSQL stopped waiting for a lock (55P03), or a statement ran too long (57014).
BUSY_SQLSTATES = {"55P03", "57014"}


class ProblemSerializer(serializers.Serializer):
    title = serializers.CharField()
    status = serializers.IntegerField()
    code = serializers.CharField(help_text="For programs. It doesn't change.")
    detail = serializers.CharField(help_text="For people.")


REFUSAL = OpenApiResponse(ProblemSerializer, "A rule refused this. `code` says which one.")


class DomainError(Exception):
    """A business rule refused the request.

    `code` is for programs and stays the same. `message` is for people.
    """

    status: int = HTTPStatus.CONFLICT
    code = "conflict"
    message = "This conflicts with the current state."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)


def problem(status: int, code: str, detail: str, **extra: Any) -> dict[str, Any]:
    return {
        "title": HTTPStatus(status).phrase,
        "status": status,
        "code": code,
        "detail": detail,
    } | extra


def handle_exception(exc: Exception, context: dict[str, Any]) -> Response | None:
    if isinstance(exc, DomainError):
        REFUSED.labels(exc.code).inc()
        body = problem(exc.status, exc.code, str(exc))
        return Response(body, status=exc.status, content_type=PROBLEM_JSON)

    if (
        isinstance(exc, OperationalError)
        and getattr(exc.__cause__, "sqlstate", "") in BUSY_SQLSTATES
    ):
        logger.warning("database wait timed out", extra={"error": str(exc).strip()})
        body = problem(503, "busy", "The server is busy. Please try again.")
        return Response(body, status=503, headers={"Retry-After": "1"}, content_type=PROBLEM_JSON)

    response = exception_handler(exc, context)
    if response is None:
        return None  # A bug. Django logs it and answers with server_error below.

    if isinstance(exc, ValidationError):
        body = problem(400, "invalid", "Some fields aren't valid.", errors=response.data)
    elif isinstance(exc, Throttled):
        body = problem(429, exc.default_code, please_wait(getattr(exc, "wait", None)))
    else:
        detail = response.data["detail"]
        body = problem(response.status_code, response.data.get("code", detail.code), str(detail))
    response.data = body
    response.content_type = PROBLEM_JSON
    return response


def please_wait(seconds: float | None) -> str:
    if not seconds:
        return "That was a lot at once. Please try again later."
    minutes = math.ceil(seconds / 60)
    how_long = f"{math.ceil(seconds)} seconds" if minutes == 1 else f"{minutes} minutes"
    return f"That was a lot at once. Please try again in {how_long}."


def not_found(request: HttpRequest, exception: Exception) -> JsonResponse:
    body = problem(404, "not_found", "There's nothing at this address.")
    return JsonResponse(body, status=404, content_type=PROBLEM_JSON)


def server_error(request: HttpRequest) -> JsonResponse:
    body = problem(500, "server_error", "Something went wrong on our side.")
    return JsonResponse(body, status=500, content_type=PROBLEM_JSON)
