"""Application sessions around PydanticAI's native model/tool instrumentation."""
from contextlib import contextmanager
from asyncio import CancelledError
from contextvars import ContextVar
from pathlib import Path
from time import perf_counter

import logfire
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import get_current_span

from .cost_tracker import CostAccumulator

_current_session = ContextVar("reporting_monitoring_session", default=None)
_configured = False


class JsonlSpanExporter(SpanExporter):
    """Optional local trace artifact, using OpenTelemetry's standard JSON format."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def export(self, spans):
        with self.path.open("a", encoding="utf-8") as output:
            for span in spans:
                if span.attributes.get("logfire.span_type") != "pending_span":
                    output.write(span.to_json(indent=None) + "\n")
        return SpanExportResult.SUCCESS


def configure_monitoring(*, trace_file=None, send_to_logfire="if-token-present",
                         additional_span_processors=()):
    global _configured
    processors = list(additional_span_processors)
    if trace_file is not None:
        processors.append(SimpleSpanProcessor(JsonlSpanExporter(trace_file)))
    logfire.configure(
        service_name="industrial-reporting-agent", send_to_logfire=send_to_logfire,
        resource_attributes={"agent.contract": "quality-v1"},
        console=False, inspect_arguments=False, additional_span_processors=processors,
    )
    _configured = True


def current_session():
    return _current_session.get()


def trace_id():
    return format(get_current_span().get_span_context().trace_id, "032x")


def annotate_usage(span, costs):
    for key, value in costs.as_dict().items():
        span.set_attribute(key, value)
    span.set_attribute("gen_ai.usage.input_tokens", costs.input_tokens)
    span.set_attribute("gen_ai.usage.output_tokens", costs.output_tokens)


@contextmanager
def monitoring_session(model="gpt-4o-mini", *, conversation_id=None, entrypoint=None):
    """Wrap multiple awaited turns here to share one trace and cost accumulator.

    Without an explicit session, run_quality_agent creates a session for its single query.
    A session uses one model. Usage is added once per returned API response,
    including responses received before a later failure. Failed requests without
    returned usage cannot be costed and are marked as missing usage.
    """
    if not _configured:
        configure_monitoring()
    costs = CostAccumulator(model)
    with logfire.span("reporting_session", model=model, agent_contract="quality-v1",
                      conversation_id=conversation_id, entrypoint=entrypoint) as span:
        token = _current_session.set(costs)
        started = perf_counter()
        status = "completed"
        try:
            yield costs
        except BaseException as exc:
            status = "cancelled" if isinstance(exc, CancelledError) else "failed"
            span.set_attribute("error_type", type(exc).__name__)
            raise
        finally:
            span.set_attribute("status", status)
            span.set_attribute("duration_ms", (perf_counter() - started) * 1000)
            annotate_usage(span, costs)
            _current_session.reset(token)


def retry_counts(messages):
    """Count explicit PydanticAI retry feedback, never infer it from prose."""
    tool_retries = output_retries = 0
    for message in messages:
        for part in message.get("parts", []):
            kind = part.get("part_kind")
            if kind == "tool-return" and part.get("outcome") == "retried":
                tool_retries += 1
            elif kind == "retry-feedback":
                output_retries += 1
            elif kind == "retry-prompt":  # Historical serialized histories.
                if part.get("tool_name"):
                    tool_retries += 1
                else:
                    output_retries += 1
    return {"tool_retries": tool_retries, "output_retries": output_retries}
