"""The ID of the request being handled, available anywhere in the code."""

from contextvars import ContextVar

current_request_id: ContextVar[str | None] = ContextVar("current_request_id", default=None)
