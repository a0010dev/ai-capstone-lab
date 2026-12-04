"""Async quality tool boundaries and structured judge output through PydanticAI."""
import asyncio
from functools import wraps
import threading

import pytest
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from est_prog.capstone_reporting import quality_agent, tools
from est_prog.capstone_reporting.quality import QualityBackend
from est_prog.capstone_reporting.quality_agent import run_quality_agent
from tests.judge import assert_criteria, evaluate_criteria

pytestmark = pytest.mark.asyncio
PERIOD = {"date_from": "2026-03-01", "date_to": "2026-03-31"}


@pytest.mark.parametrize("name", [function.__name__ for function in tools.QUALITY_TOOLS])
async def test_fixture_tools_run_off_event_loop_and_preserve_results(monkeypatch, name):
    backend = QualityBackend()
    query_ref = backend.analyze_quality(period=PERIOD)["query_ref"]
    arguments = {
        "analyze_quality": {"period": PERIOD},
        "search_defect_catalog": {"codes": [5222]},
        "get_quality_evidence": {"query_ref": query_ref},
        "find_quality_precedents": {"fitxa": 900009, "defect_code": 5222},
    }[name]
    original = getattr(QualityBackend, name)
    expected = original(backend, **arguments)
    loop_thread = threading.get_ident()
    threads = []

    def read_fixture(self, *args, **kwargs):
        threads.append(threading.get_ident())
        return original(self, *args, **kwargs)

    monkeypatch.setattr(QualityBackend, name, read_fixture)
    assert await getattr(tools, name)(**arguments) == expected
    assert threads and threads[0] != loop_thread


async def test_agent_awaits_future_api_tool_before_next_model_round(monkeypatch):
    events = []

    @wraps(tools.analyze_quality)
    async def api_analysis(**kwargs):
        assert kwargs["period"].model_dump(mode="json") == PERIOD
        await asyncio.sleep(0)
        events.append("tool")
        return await tools.analyze_quality(**kwargs)

    async def respond(messages, info):
        if not events:
            events.append("first-model-round")
            return ModelResponse(parts=[ToolCallPart("analyze_quality", {"period": PERIOD})])
        assert events == ["first-model-round", "tool"]
        result = next(p.content for p in messages[-1].parts if isinstance(p, ToolReturnPart))
        assert result["totals"]["removed_boards"] == 8
        events.append("second-model-round")
        return ModelResponse(parts=[TextPart("8 capstone-quality-demo 2026-04-02")])

    monkeypatch.setattr(quality_agent, "QUALITY_TOOLS", (api_analysis,))
    result = await run_quality_agent("Summary", model=FunctionModel(respond))
    assert result["answer"] == "8 capstone-quality-demo 2026-04-02"
    assert events == ["first-model-round", "tool", "second-model-round"]


async def test_judge_awaits_independent_structured_verdicts_and_rejects_failed_criterion():
    criteria = ["Use the selected section.", "Preserve zero-quantity records."]
    calls = []

    async def respond(messages, info):
        # Each criterion starts a fresh run, without another criterion's verdict.
        assert len(messages) == 1
        criterion = criteria[len(calls) % 2]
        calls.append(criterion)
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {
            "criteria": [{"criterion_description": criterion,
                          "judgement": "Fixed evidence", "passed": criterion == criteria[0]}],
            "feedback": "Fixed evaluation",
        })])

    model = FunctionModel(respond)
    result = {"answer": "Fixed answer", "tool_calls": []}
    feedback = await evaluate_criteria(result, criteria, model=model)
    assert [item.passed for item in feedback.criteria] == [True, False]
    with pytest.raises(AssertionError, match="Preserve zero-quantity records"):
        await assert_criteria(result, criteria, model=model)
    assert calls == criteria + criteria


async def test_judge_rejects_missing_or_duplicate_verdicts():
    def respond(messages, info):
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name,
                                               {"criteria": [], "feedback": "Missing"})])
    with pytest.raises(UnexpectedModelBehavior):
        await evaluate_criteria({"answer": "Fixed answer", "tool_calls": []}, ["Criterion"],
                                model=FunctionModel(respond))
