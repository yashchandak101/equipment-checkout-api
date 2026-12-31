"""Traces: one request, followed through every program."""

import json
import logging

import pytest
from django.db import connection
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from common import tracing
from common.logs import JsonFormatter
from common.tracing import span_for_messages, start_tracing, trace_query
from core.models import Employee

from .factories import make_member


@pytest.fixture
def spans(monkeypatch):
    """Everything that would be sent."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(tracing, "tracer", provider.get_tracer("test"))
    return exporter


def test_without_an_address_nothing_is_traced(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    before = trace.get_tracer_provider()
    start_tracing("api")
    assert trace.get_tracer_provider() is before


@pytest.mark.django_db
def test_a_query_shows_its_words_and_never_its_values(spans):
    person = make_member(full_name="Asha Mehta")
    with tracing.tracer.start_as_current_span("request"), connection.execute_wrapper(trace_query):
        assert Employee.objects.get(full_name="Asha Mehta") == person
    query, request = spans.get_finished_spans()
    assert query.name == "SELECT"
    assert query.parent.span_id == request.context.span_id
    assert "core_employee" in query.attributes["db.query.text"]
    assert "Asha" not in json.dumps(dict(query.attributes))


@pytest.mark.django_db
def test_a_query_outside_of_a_trace_costs_nothing(spans):
    with connection.execute_wrapper(trace_query):
        assert not Employee.objects.exists()
    assert spans.get_finished_spans() == ()


HEADERS = [
    {"traceparent": f"00-{number:032x}-{number:016x}-01", "other": "x"} for number in (1, 2, 3)
]


def test_one_message_continues_its_trace(spans):
    with span_for_messages("positions map", HEADERS[:1]):
        pass
    [span] = spans.get_finished_spans()
    assert (span.context.trace_id, span.parent.span_id) == (1, 1)


def test_many_messages_only_get_links(spans):
    with span_for_messages("positions map", [*HEADERS, {}]):
        pass
    [span] = spans.get_finished_spans()
    assert span.parent is None
    assert [link.context.trace_id for link in span.links] == [1, 2, 3]


def test_a_line_in_the_log_leads_to_its_trace(spans):
    record = logging.makeLogRecord({"msg": "request finished"})
    with tracing.tracer.start_as_current_span("request") as span:
        line = json.loads(JsonFormatter().format(record))
    assert line["trace_id"] == format(span.get_span_context().trace_id, "032x")
    assert "trace_id" not in json.loads(JsonFormatter().format(record))
