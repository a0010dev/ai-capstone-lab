"""Offline PydanticAI integration with real quality tools and scripted models."""
from copy import deepcopy
import json

import pytest
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from est_prog.capstone_reporting.quality_agent import create_quality_agent, run_quality_agent
from est_prog.capstone_reporting.tools import QUALITY_TOOLS

SOURCE = "Dades sintètiques · capstone-quality-demo · snapshot 2026-04-02. "
MARCH = {"date_from": "2026-03-01", "date_to": "2026-03-31"}
FEBRUARY = {"date_from": "2026-02-01", "date_to": "2026-02-28"}
pytestmark = pytest.mark.asyncio


def returned(messages, name):
    return [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart) and p.tool_name == name and p.outcome == "success"]


async def test_comparison_evidence_precedents_workflow_and_native_trace():
    steps = 0
    def respond(messages, info):
        nonlocal steps
        steps += 1
        assert {t.name for t in info.function_tools} == {f.__name__ for f in QUALITY_TOOLS}
        if steps == 1:
            return ModelResponse(parts=[ToolCallPart("analyze_quality", {"period": MARCH, "comparison_period": FEBRUARY, "metrics": ["removed_boards"], "breakdowns": ["code", "fitxa"]})])
        report = returned(messages, "analyze_quality")[-1]
        assert report["totals"]["removed_boards"] == 8
        assert report["comparison"]["baseline"]["removed_boards"] == 6
        if steps == 2:
            return ModelResponse(parts=[ToolCallPart("get_quality_evidence", {"query_ref": report["query_ref"], "selection": {"fitxes": [900009], "code": 5222}})])
        if steps == 3:
            rows = returned(messages, "get_quality_evidence")[-1]["items"]
            assert any(r.get("record_id") == "DEMO-09-TE1-D5222" for r in rows)
            return ModelResponse(parts=[ToolCallPart("find_quality_precedents", {"fitxa": 900009, "defect_code": 5222})])
        assert returned(messages, "find_quality_precedents")[-1]["items"][0]["fitxa"] == 900005
        return ModelResponse(parts=[TextPart(SOURCE + "El rebuig passa de 6 a 8. DEMO-09-TE1-D5222 sosté una retirada. OBS-900009-5222 no estableix la causa; 900005 és un antecedent, no una causa confirmada del cas actual.")])
    result = await run_quality_agent("Investiga febrer/març i els antecedents", model=FunctionModel(respond), today="2026-04-15")
    assert [c["name"] for c in result["tool_calls"]] == ["analyze_quality", "get_quality_evidence", "find_quality_precedents"]
    assert result["reference_date"] == "2026-04-15"
    assert result["usage"]["requests"] == 4
    json.dumps(result)


async def test_catalog_resolution_is_available_with_strict_nested_schemas():
    steps = 0
    def respond(messages, info):
        nonlocal steps
        steps += 1
        analyze = next(t for t in info.function_tools if t.name == "analyze_quality")
        assert analyze.parameters_json_schema["additionalProperties"] is False
        if steps == 1:
            return ModelResponse(parts=[ToolCallPart("search_defect_catalog", {"text": "laminat"})])
        assert returned(messages, "search_defect_catalog")[-1]["total"] > 0
        return ModelResponse(parts=[TextPart("El catàleg de desenvolupament identifica LA com laminat.")])
    result = await run_quality_agent("Quina secció correspon a laminat?", model=FunctionModel(respond))
    assert len(result["tool_calls"]) == 1


@pytest.mark.parametrize("name,args", [
    ("run_sql", {}),
    ("analyze_quality", {"metrics": ["production"]}),
    ("analyze_quality", {"filters": {"sql": "select *"}}),
    ("analyze_quality", {"period": {"date_from": "2026-03-31", "date_to": "2026-03-01"}}),
    ("get_quality_evidence", {"query_ref": "invalid"}),
    ("find_quality_precedents", {"fitxa": 999999}),
    ("analyze_quality", {"filters": {"fitxes": [True]}}),
])
async def test_invalid_calls_return_retry_feedback_and_recover(name, args):
    steps = 0
    def respond(messages, info):
        nonlocal steps
        steps += 1
        if steps == 1:
            return ModelResponse(parts=[ToolCallPart(name, args)])
        if steps == 2:
            retry = next(p for p in messages[-1].parts if isinstance(p, ToolReturnPart))
            assert retry.outcome == "retried"
            return ModelResponse(parts=[ToolCallPart("analyze_quality", {"filters": {"fitxes": [900016]}})])
        return ModelResponse(parts=[TextPart(SOURCE + "16 afectacions, 12 passades TE, 133,33%, sense rebuig.")])
    result = await run_quality_agent("Resumeix aquesta OF", model=FunctionModel(respond))
    assert result["tool_calls"][0]["result"]["error"]
    assert result["tool_calls"][-1]["result"]["totals"]["affected_occurrences"] == 16


async def test_output_metadata_correction_does_not_repeat_tools():
    steps = 0
    def respond(messages, info):
        nonlocal steps
        steps += 1
        if steps == 1:
            return ModelResponse(parts=[ToolCallPart("analyze_quality", {"filters": {"fitxes": [900016]}})])
        return ModelResponse(parts=[TextPart("16 afectacions" if steps == 2 else SOURCE + "16 afectacions")])
    result = await run_quality_agent("OF 900016", model=FunctionModel(respond))
    assert steps == 3
    assert len(result["tool_calls"]) == 1


async def test_followup_replays_query_ref_and_does_not_mutate_history():
    first_steps = 0
    def first(messages, info):
        nonlocal first_steps
        first_steps += 1
        if first_steps == 1:
            return ModelResponse(parts=[ToolCallPart("analyze_quality", {"filters": {"fitxes": [900016]}})])
        return ModelResponse(parts=[TextPart(SOURCE + "16 afectacions.")])
    initial = await run_quality_agent("Resumeix OF 900016", model=FunctionModel(first))
    saved = deepcopy(initial["message_history"])
    def followup(messages, info):
        report = returned(messages, "analyze_quality")[-1]
        if not returned(messages, "get_quality_evidence"):
            return ModelResponse(parts=[ToolCallPart("get_quality_evidence", {"query_ref": report["query_ref"]})])
        return ModelResponse(parts=[TextPart(SOURCE + "OBS-900016-REPAIRS explica les reparacions.")])
    result = await run_quality_agent("I per què supera el 100%?", model=FunctionModel(followup), message_history=initial["message_history"])
    assert initial["message_history"] == saved
    assert [c["name"] for c in result["tool_calls"]] == ["get_quality_evidence"]
    assert len(result["message_history"]) > len(saved)


async def test_clarification_and_out_of_scope_do_not_need_operational_tools():
    def clarify(messages, info):
        return ModelResponse(parts=[TextPart("De quin període vols el resum?")])
    result = await run_quality_agent("Resumeix la defectuositat", model=FunctionModel(clarify))
    assert result["tool_calls"] == []


async def test_streaming_events_with_real_quality_tool():
    events = []
    async def stream(messages, info):
        if not returned(messages, "analyze_quality"):
            yield {0: DeltaToolCall(name="analyze_quality", json_args='{"filters":{"fitxes":[900016]}}', tool_call_id="quality")}
        else:
            yield SOURCE
            yield "16 afectacions i zero retirades."
    async def collect(event):
        events.append(event)
    result = await run_quality_agent("OF 900016", model=FunctionModel(stream_function=stream), on_event=collect)
    assert events[-1] == {"type": "completed", "result": result}
    assert [e["type"] for e in events].count("tool_start") == 1
    assert [e["type"] for e in events].count("tool_end") == 1
    assert "".join(e["delta"] for e in events if e["type"] == "text_delta" and e["round"] == 2) == result["answer"]


async def test_request_budget_stops_investigation():
    def repeat(messages, info):
        return ModelResponse(parts=[ToolCallPart("analyze_quality", {"period": MARCH})])
    with pytest.raises(UsageLimitExceeded):
        await run_quality_agent("Investiga", model=FunctionModel(repeat), max_rounds=1)


@pytest.mark.parametrize("outcome", ["success", "failure", "cancellation"])
async def test_new_agent_closes_provider_on_every_exit(outcome):
    import asyncio
    class ManagedModel(FunctionModel):
        closed = False
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            self.closed = True
    async def respond(messages, info):
        if outcome == "failure":
            raise ConnectionError("offline")
        if outcome == "cancellation":
            raise asyncio.CancelledError()
        return ModelResponse(parts=[TextPart("De quin període?")])
    model = ManagedModel(respond)
    if outcome == "success":
        await run_quality_agent("Resum", model=model)
    else:
        with pytest.raises(ConnectionError if outcome == "failure" else asyncio.CancelledError):
            await run_quality_agent("Resum", model=model)
    assert model.closed


@pytest.mark.parametrize("query,kwargs", [("", {}), ("x", {"max_rounds": 0}), ("x", {"message_history": [{}]})])
async def test_invalid_input_does_not_call_model(query, kwargs):
    def unexpected(messages, info):
        raise AssertionError("No request expected")
    with pytest.raises(ValueError):
        await run_quality_agent(query, model=FunctionModel(unexpected), **kwargs)


async def test_investigation_requires_data_then_evidence_and_a_retrieved_citation():
    steps = 0
    def respond(messages, info):
        nonlocal steps
        steps += 1
        assert "2026-02-01..2026-02-28" in info.instructions
        if steps == 1:
            return ModelResponse(parts=[TextPart("Les plaques retirades són diferents.")])
        if steps == 2:
            return ModelResponse(parts=[ToolCallPart("analyze_quality", {"filters": {"fitxes": [900014]}})])
        if steps == 3:
            return ModelResponse(parts=[TextPart(SOURCE + "Són quatre plaques retirades.")])
        if steps == 4:
            return ModelResponse(parts=[ToolCallPart("get_quality_evidence", {"query_ref": returned(messages, "analyze_quality")[-1]["query_ref"]})])
        return ModelResponse(parts=[TextPart(SOURCE + "Són quatre plaques retirades, amb dues contribucions de dos: DEMO-14-TE1-D4131 i DEMO-14-TE1-D5242.")])
    result = await run_quality_agent("Les retirades de la fitxa 900014 podrien ser les mateixes plaques?", model=FunctionModel(respond), today="2026-04-15")
    assert steps == 5
    assert len(result["tool_calls"]) == 2


async def test_final_error_cannot_be_presented_as_no_matching_data():
    from pydantic_ai.exceptions import UnexpectedModelBehavior
    steps = 0
    def respond(messages, info):
        nonlocal steps
        steps += 1
        if steps == 1:
            return ModelResponse(parts=[ToolCallPart("get_quality_evidence", {"query_ref": "invalid"})])
        return ModelResponse(parts=[TextPart("No matching records.")])
    with pytest.raises(UnexpectedModelBehavior) as exc:
        await run_quality_agent("Consulta", model=FunctionModel(respond))
    assert exc.value.tool_calls[0]["result"]["error"] == "invalid_arguments"


async def test_unretrieved_percentage_and_fabricated_id_trigger_correction():
    steps = 0
    def respond(messages, info):
        nonlocal steps
        steps += 1
        if steps == 1:
            return ModelResponse(parts=[ToolCallPart("analyze_quality", {"filters": {"fitxes": [900016]}})])
        if steps == 2:
            return ModelResponse(parts=[TextPart(SOURCE + "97.31%, segons OBS-INVENTED.")])
        return ModelResponse(parts=[TextPart(SOURCE + "133,33% de defectuositat.")])
    result = await run_quality_agent("OF 900016", model=FunctionModel(respond))
    assert steps == 3
    assert "133,33%" in result["answer"]


async def test_refined_query_does_not_require_evidence_for_superseded_draft():
    steps = 0
    def respond(messages, info):
        nonlocal steps
        steps += 1
        if steps == 1:
            return ModelResponse(parts=[ToolCallPart("analyze_quality", {"period": MARCH})])
        if steps == 2:
            return ModelResponse(parts=[ToolCallPart("analyze_quality", {"period": MARCH, "filters": {"sections": ["LA"]}})])
        if steps == 3:
            return ModelResponse(parts=[ToolCallPart("get_quality_evidence", {"query_ref": returned(messages, "analyze_quality")[-1]["query_ref"]})])
        return ModelResponse(parts=[TextPart(SOURCE + "Sis afectacions de laminat segons DEMO-09-TE1-D5152 i DEMO-10-TE1-D5152.")])
    result = await run_quality_agent("Explica el detall de laminat al març de 2026", model=FunctionModel(respond))
    assert steps == 4
    assert len(result["tool_calls"]) == 3


async def test_evidence_from_an_earlier_breakdown_remains_valid():
    steps = 0
    def respond(messages, info):
        nonlocal steps
        steps += 1
        if steps in (1, 2):
            return ModelResponse(parts=[ToolCallPart("analyze_quality", {"period": MARCH, "filters": {"sections": ["LA"]}, "breakdowns": ["fitxa" if steps == 1 else "code"]})])
        if steps == 3:
            return ModelResponse(parts=[ToolCallPart("get_quality_evidence", {"query_ref": returned(messages, "analyze_quality")[0]["query_ref"]})])
        return ModelResponse(parts=[TextPart(SOURCE + "Sis afectacions de laminat: DEMO-09-TE1-D5152 i DEMO-10-TE1-D5152.")])
    result = await run_quality_agent("Explica el detall de laminat al març", model=FunctionModel(respond))
    assert steps == 4
    assert len(result["tool_calls"]) == 3
