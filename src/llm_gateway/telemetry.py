"""OpenTelemetry traces with the GenAI attribute names.

Names follow https://github.com/open-telemetry/semantic-conventions-genai (status: development, so
they may still change). Prompts and answers are never put into spans.
"""

from __future__ import annotations

import os
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span, SpanKind, Status, StatusCode

from .config import Endpoint, TierConfig
from .request import ChatRequest


def configure_tracing() -> TracerProvider | None:
    """Export to OTLP when the standard variable is set. Otherwise spans cost next to nothing."""
    if not (
        os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        or os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    ):
        return None
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    provider = TracerProvider(resource=Resource.create({"service.name": "llm-gateway"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    return provider


def start_request_span(tracer: trace.Tracer) -> Span:
    return tracer.start_span("POST /v1/chat/completions", kind=SpanKind.SERVER)


def start_attempt_span(
    tracer: trace.Tracer, parent: Span, tier: TierConfig, endpoint: Endpoint, request: ChatRequest
) -> Span:
    attributes: dict[str, Any] = {
        "gen_ai.operation.name": "chat",
        # The gateway only knows that the endpoint speaks the OpenAI format, not who runs it.
        "gen_ai.provider.name": "openai",
        "gen_ai.request.model": tier.model,
        "gen_ai.request.max_tokens": request.output_limit or tier.max_output_tokens,
        "gen_ai.output.type": "json" if request.wants_json else "text",
        "server.address": endpoint.host,
    }
    if request.stream:
        attributes["gen_ai.request.stream"] = True
    if request.choices > 1:
        attributes["gen_ai.request.choice.count"] = request.choices
    return tracer.start_span(
        f"chat {tier.model}",
        context=trace.set_span_in_context(parent),
        kind=SpanKind.CLIENT,
        attributes=attributes,
    )


def record_answer(
    span: Span, answer_id: Any, model: Any, finish_reasons: list[str], tokens: tuple[int, int]
) -> None:
    if answer_id:
        span.set_attribute("gen_ai.response.id", str(answer_id))
    if model:
        span.set_attribute("gen_ai.response.model", str(model))
    if finish_reasons:
        span.set_attribute("gen_ai.response.finish_reasons", finish_reasons)
    span.set_attribute("gen_ai.usage.input_tokens", tokens[0])
    span.set_attribute("gen_ai.usage.output_tokens", tokens[1])


def record_error(span: Span, kind: str) -> None:
    span.set_attribute("error.type", kind)
    span.set_status(Status(StatusCode.ERROR, kind))
