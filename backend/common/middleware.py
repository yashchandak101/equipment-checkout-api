import logging
import re
import time
import uuid
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse
from opentelemetry import trace

from companies.tenancy import current_scope, for_all_companies, starting_from_nobody

from .metrics import HTTP_SECONDS
from .request_context import current_request_id

logger = logging.getLogger("access")

SAFE_ID = re.compile(r"[A-Za-z0-9._-]{8,64}")


class RequestContextMiddleware:
    """Gives every request an ID, then logs it and measures it once it's answered.

    A caller can send its own `X-Request-ID` to follow one action across
    systems. IDs that don't look safe to log are replaced.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        sent_id = request.headers.get("X-Request-ID", "")
        request_id = sent_id if SAFE_ID.fullmatch(sent_id) else uuid.uuid4().hex
        token = current_request_id.set(request_id)
        trace.get_current_span().set_attribute("kitroom.request_id", request_id)
        started = time.perf_counter()
        try:
            # Signing in tells the database which company this request is for. This undoes it.
            with starting_from_nobody():
                response = self.get_response(request)
                response["X-Request-ID"] = request_id
                self.report(request, response, time.perf_counter() - started)
            return response
        finally:
            current_request_id.reset(token)

    def report(self, request: HttpRequest, response: HttpResponse, seconds: float) -> None:
        match = request.resolver_match
        # The route's name, not the address, so there's one series per route and not per ID.
        route = match.view_name if match else "unmatched"
        HTTP_SECONDS.labels(request.method, route, response.status_code).observe(seconds)
        company_id = current_scope.get().company_id
        span = trace.get_current_span()
        span.update_name(f"{request.method} {route}")
        if company_id:
            span.set_attribute("kitroom.company_id", company_id)
        logger.info(
            "request finished",
            extra={
                "method": request.method,
                "route": route,
                "status": response.status_code,
                "duration_ms": round(seconds * 1000, 1),
                "user_id": getattr(getattr(request, "user", None), "pk", None),
                "company_id": company_id,
            },
        )


class AdminScopeMiddleware:
    """The admin site is for the people who run the platform, so it shows every company."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if not request.path.startswith("/admin/") or not request.user.is_staff:
            return self.get_response(request)
        with for_all_companies():
            return self.get_response(request)
