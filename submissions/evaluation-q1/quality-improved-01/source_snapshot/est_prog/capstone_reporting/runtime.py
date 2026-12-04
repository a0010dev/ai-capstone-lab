"""Execution adapter for the quality agent: history, streaming, costs and traces."""
import json
from asyncio import CancelledError
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from time import perf_counter

import logfire
from pydantic_ai import Agent
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import (
    FunctionToolCallEvent, FunctionToolResultEvent, ModelMessagesTypeAdapter,
    ModelRequest, ModelResponse, TextPart, UserPromptPart,
)
from pydantic_ai.usage import UsageLimits

from .cost_tracker import CostAccumulator
from .monitoring import annotate_usage, current_session, monitoring_session, retry_counts, trace_id
from .models import resolve_model


@dataclass
class ReportingDeps:
    reference_date: date


def _history(items):
    """Accept native serialized history plus the UI's plain failed-turn messages."""
    if items is None:
        return []
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise ValueError("message_history must be a list of dictionaries")
    messages = []
    for item in deepcopy(items):
        if item.get('kind') in ('request', 'response'):
            messages.extend(ModelMessagesTypeAdapter.validate_python([item]))
        elif item.get('role') == 'user' and isinstance(item.get('content'), str):
            messages.append(ModelRequest(parts=[UserPromptPart(item['content'])]))
        elif item.get('role') == 'assistant' and isinstance(item.get('content'), str):
            messages.append(ModelResponse(parts=[TextPart(item['content'])]))
        else:
            raise ValueError("message_history must contain serialized PydanticAI messages or plain user/assistant text")
    return messages


async def _run_with_agent(query, *, agent_factory, model, today,
                          max_rounds, on_event, message_history):
    """Shared execution, streaming and provider lifecycle for reporting agents."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a non-empty string")
    if not isinstance(max_rounds, int) or isinstance(max_rounds, bool) or max_rounds < 1:
        raise ValueError("max_rounds must be a positive integer")
    reference_date = date.today() if today is None else date.fromisoformat(today)
    history = _history(message_history)
    runtime_model = resolve_model(model)
    model_name = runtime_model.model_name
    costs = CostAccumulator(model_name)
    trace = []
    round_number = 0
    request_pending = False
    active_run = None
    started = perf_counter()
    first_text_ms = None
    status = "failed"

    def observation(messages):
        return {"duration_ms": (perf_counter() - started) * 1000,
                "first_text_ms": first_text_ms, "tool_calls": len(trace),
                **retry_counts(messages[len(history):])}

    async def emit(event):
        nonlocal first_text_ms
        if event["type"] == "text_delta" and event.get("delta") and first_text_ms is None:
            first_text_ms = (perf_counter() - started) * 1000
        if on_event is not None:
            await on_event(event)

    with ExitStack() as scopes:
        if current_session() is None:
            scopes.enter_context(monitoring_session(model_name))
        elif current_session().model != model_name:
            raise ValueError("All turns in a monitoring session must use the same model")
        with logfire.span("agent_run", model=model_name, query=query,
                          agent_contract="quality-v1", reference_date=reference_date.isoformat()) as span:
            try:
                async with agent_factory(runtime_model) as agent:
                    async with agent.iter(
                        query, deps=ReportingDeps(reference_date),
                        message_history=history, model_settings={"openai_store": False, "timeout": 60.0},
                        usage_limits=UsageLimits(request_limit=max_rounds),
                    ) as run:
                        active_run = run
                        async for node in run:
                            if Agent.is_model_request_node(node):
                                round_number += 1
                                request_pending = True
                                await emit({"type": "round_start", "round": round_number})
                                if on_event is not None:
                                    async with node.stream(run.ctx) as stream:
                                        async for text in stream.stream_text(delta=True, debounce_by=None):
                                            await emit({"type": "text_delta", "delta": text,
                                                        "round": round_number})
                            elif Agent.is_call_tools_node(node):
                                costs.add(node.model_response.usage)
                                current_session().add(node.model_response.usage)
                                request_pending = False
                                async with node.stream(run.ctx) as events:
                                    for_calls = {}
                                    async for event in events:
                                        if isinstance(event, FunctionToolCallEvent):
                                            part = event.part
                                            for_calls[part.tool_call_id] = part.args_as_json_str()
                                            await emit({"type": "tool_start", "call_id": part.tool_call_id,
                                                        "name": part.tool_name,
                                                        "arguments": part.args_as_json_str()})
                                        elif isinstance(event, FunctionToolResultEvent):
                                            part = event.part
                                            recorded = {"name": part.tool_name,
                                                        "arguments": for_calls.get(part.tool_call_id, '{}'),
                                                        "result": (part.content if part.outcome == 'success'
                                                                   else {"error": "invalid_arguments",
                                                                         "message": str(part.content)})}
                                            trace.append(recorded)
                                            await emit({"type": "tool_end", "call_id": part.tool_call_id,
                                                        "call": recorded})
                        answer = run.result.output
                        result = {"answer": answer, "tool_calls": trace, "model": model_name,
                                  "reference_date": reference_date.isoformat(),
                                  "message_history": json.loads(run.result.all_messages_json()),
                                  "usage": costs.as_dict(), "trace_id": trace_id(),
                                  "session_usage": current_session().as_dict()}
                        result["monitoring"] = observation(result["message_history"])
                        span.set_attribute("answer", answer)
                        await emit({"type": "completed", "result": result})
                        status = "completed"
                        return result
            except BaseException as exc:
                status = "cancelled" if isinstance(exc, CancelledError) else "failed"
                span.set_attribute("error_type", type(exc).__name__)
                if isinstance(exc, UsageLimitExceeded):
                    # The next request is rejected before contacting the provider.
                    request_pending = False
                # Preserve completed tool/retry evidence for evaluation failures.
                # Keep the original exception type for callers and UI handling.
                exc.tool_calls = deepcopy(trace)
                if active_run is not None:
                    try:
                        exc.message_history = json.loads(active_run.all_messages_json())
                    except Exception:
                        # Optional diagnostic serialization must not mask failure.
                        pass
                raise
            finally:
                if request_pending:
                    costs.add(None)
                    current_session().add(None)
                annotate_usage(span, costs)
                messages = []
                if active_run is not None:
                    try:
                        messages = json.loads(active_run.all_messages_json())
                    except Exception:
                        pass  # Telemetry must not replace the original failure.
                for key, value in observation(messages).items():
                    span.set_attribute(key, value)
                span.set_attribute("status", status)
