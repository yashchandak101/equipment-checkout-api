"""Traces: what happened inside one request, across every program that took part in it.

Without OTEL_EXPORTER_OTLP_ENDPOINT, all of this does nothing and costs nothing. The other
settings are the usual ones of OpenTelemetry, such as OTEL_TRACES_SAMPLER.
"""

import os
from collections.abc import Iterable, Mapping
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Link, SpanKind
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

tracer = trace.get_tracer("kitroom")
MOST_LINKS = 32
# Every request has several of these, and they never take long.
BORING = ("SELECT set_config(", "SAVEPOINT", "RELEASE SAVEPOINT")


def start_tracing(service: str) -> None:
    """Call it once in every process that does work, and after forking. The thread that sends
    the traces doesn't survive a fork."""
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return
    # Nobody looks at these, and they'd be most of the traces.
    os.environ.setdefault("OTEL_PYTHON_DJANGO_EXCLUDED_URLS", "health/,metrics")

    from django.db.backends.signals import connection_created
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.celery import CeleryInstrumentor
    from opentelemetry.instrumentation.django import DjangoInstrumentor
    from opentelemetry.instrumentation.redis import RedisInstrumentor
    from opentelemetry.instrumentation.urllib3 import URLLib3Instrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    resource = Resource.create({"service.name": service, "service.namespace": "kitroom"})
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    instrumentors: list[Any] = [
        DjangoInstrumentor(),
        CeleryInstrumentor(),
        RedisInstrumentor(),
        URLLib3Instrumentor(),
    ]
    for instrumentor in instrumentors:
        instrumentor.instrument()
    connection_created.connect(watch_queries, dispatch_uid="tracing")


def watch_queries(connection: Any, **kwargs: Any) -> None:
    if trace_query not in connection.execute_wrappers:
        connection.execute_wrappers.append(trace_query)


def trace_query(execute: Any, sql: str, params: Any, many: bool, context: Any) -> Any:
    """Only the statement, and never its values. Those can be names and phone numbers."""
    if not trace.get_current_span().is_recording() or sql.startswith(BORING):
        return execute(sql, params, many, context)
    words = sql.split(None, 1)
    with tracer.start_as_current_span(
        words[0].upper() if words else "SQL",
        kind=SpanKind.CLIENT,
        attributes={"db.system.name": "postgresql", "db.query.text": sql[:2000]},
    ):
        return execute(sql, params, many, context)


def current_trace_id() -> str | None:
    context = trace.get_current_span().get_span_context()
    return format(context.trace_id, "032x") if context.is_valid else None


def span_for_messages(name: str, headers: Iterable[Mapping[str, str]]) -> Any:
    """For work on many messages from Kafka. One message continues its trace. Many of them only
    get links, because a span can't be a part of many traces."""
    propagator = TraceContextTextMapPropagator()
    contexts = [propagator.extract(one) for one in headers if "traceparent" in one]
    if len(contexts) == 1:
        return tracer.start_as_current_span(name, context=contexts[0], kind=SpanKind.CONSUMER)
    spans = [trace.get_current_span(context).get_span_context() for context in contexts]
    links = [Link(span) for span in spans if span.trace_flags.sampled]
    return tracer.start_as_current_span(name, links=links[:MOST_LINKS], kind=SpanKind.CONSUMER)
