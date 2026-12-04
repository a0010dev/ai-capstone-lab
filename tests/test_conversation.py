"""Session context, clarification replies and domain metric distinctions."""
import copy
import json

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel

from est_prog.capstone_reporting.quality_agent import run_quality_agent
from tests.test_reporting_agent import summary_model

pytestmark = pytest.mark.asyncio


async def test_short_clarification_keeps_original_period_and_does_not_mutate_history():
    first = await run_quality_agent(
        "Compara les plaques afectades de gener i febrer de 2026.",
        model=FunctionModel(lambda messages, info: ModelResponse(parts=[TextPart("De quina secció?")])),
    )
    saved = copy.deepcopy(first["message_history"])
    async def respond(messages, info):
        questions = [p.content for m in messages for p in m.parts if isinstance(p, UserPromptPart)]
        assert questions == ["Compara les plaques afectades de gener i febrer de 2026.", "te"]
        assert any(isinstance(p, TextPart) and p.content == "De quina secció?"
                   for m in messages for p in m.parts)
        return ModelResponse(parts=[TextPart("TE: gener i febrer de 2026.")])
    second = await run_quality_agent("te", model=FunctionModel(respond), message_history=first["message_history"])
    assert first["message_history"] == saved
    second["message_history"][0]["parts"][0]["content"] = "Changed returned copy"
    assert first["message_history"] == saved


async def test_followup_replays_tool_evidence_and_final_answer():
    first = await run_quality_agent("March 2026", model=summary_model())
    json.dumps(first["message_history"])
    def respond(messages, info):
        results = [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        assert results[0]["totals"]["affected_occurrences"] == 14
        assert any(isinstance(p, TextPart) and p.content == first["answer"]
                   for m in messages for p in m.parts)
        assert messages[-1].parts[0].content == "And April?"
        return ModelResponse(parts=[TextPart("Comparison with April.")])
    await run_quality_agent("And April?", model=FunctionModel(respond), message_history=first["message_history"])


async def test_separate_calls_without_history_do_not_share_context():
    def respond(messages, info):
        assert len(messages) == 1
        return ModelResponse(parts=[TextPart("Quina mètrica?")])
    model = FunctionModel(respond)
    await run_quality_agent("TE gener", model=model)
    await run_quality_agent("TV febrer", model=model)


async def test_failed_turn_does_not_change_supplied_history():
    history = [{"role": "user", "content": "TE gener de 2026"},
               {"role": "assistant", "content": "Quina mètrica?"}]
    saved = copy.deepcopy(history)
    def fail(messages, info):
        raise ConnectionError("offline")
    with pytest.raises(ConnectionError):
        await run_quality_agent("Plaques afectades", model=FunctionModel(fail), message_history=history)
    assert history == saved


@pytest.mark.parametrize("history", [{}, "TE", ["invalid item"]])
async def test_invalid_history_fails_before_model_call(history):
    def unexpected(messages, info):
        raise AssertionError("Model must not run")
    with pytest.raises(ValueError, match="message_history"):
        await run_quality_agent("Summary", model=FunctionModel(unexpected), message_history=history)
