"""Validate acceptance checks and keep expected answers outside agent inputs."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from est_prog.capstone_reporting.quality import QualityBackend
from evaluations.quality_reporting import run

SCENARIOS = json.loads(run.SCENARIOS.read_text())["scenarios"]


def trace_for(scenario):
    backend = QualityBackend()
    calls = []
    def call(name, **kwargs):
        result = getattr(backend, name)(**kwargs)
        calls.append({"name": name, "arguments": json.dumps(kwargs), "result": result})
        return result
    name = scenario["id"]
    if name == "compare_rate_and_rejection":
        call("analyze_quality", period={"date_from": "2026-02-01", "date_to": "2026-02-28"}, comparison_period={"date_from": "2026-01-01", "date_to": "2026-01-31"})
    elif name == "section_evidence":
        call("search_defect_catalog", text="laminat")
        report = call("analyze_quality", period={"date_from": "2026-03-01", "date_to": "2026-03-31"}, filters={"sections": ["LA"]})
        call("get_quality_evidence", query_ref=report["query_ref"], limit=500)
    else:
        fitxa = {"precedents_different_causes": 900009, "unique_rejection_attribution": 900014, "internal_transfer": 900007, "rate_above_100": 900016, "unassigned_period": 900012, "no_evidence": 900010}[name]
        report = call("analyze_quality", filters={"fitxes": [fitxa]})
        call("get_quality_evidence", query_ref=report["query_ref"], selection={"scope": "coverage"} if fitxa == 900012 else {}, limit=500)
        if name == "precedents_different_causes":
            call("find_quality_precedents", fitxa=900009, defect_code=5222)
    return {"answer": "placeholder; trace checker deliberately does not grade this", "tool_calls": calls}


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s["id"])
def test_trace_checks_accept_real_required_facts_and_reject_missing_capabilities(scenario):
    result = trace_for(scenario)
    assert run.check_trace(scenario, result)["passed"]
    for name in scenario["required_capabilities"]:
        incomplete = deepcopy(result)
        incomplete["tool_calls"] = [c for c in incomplete["tool_calls"] if c["name"] != name]
        assert not run.check_trace(scenario, incomplete)["passed"]


def test_trace_checks_reject_wrong_denominator():
    scenario = next(s for s in SCENARIOS if s["id"] == "section_evidence")
    result = trace_for(scenario)
    next(c for c in result["tool_calls"] if c["name"] == "analyze_quality")["result"]["totals"]["recorded_te_boards"] = 24
    assert not run.check_trace(scenario, result)["passed"]


@pytest.mark.asyncio
async def test_batch_sends_only_questions_and_preserves_errors_without_overwriting(tmp_path, monkeypatch):
    # The real expected values remain available to the evaluator, not the agent.
    seen = []
    async def fake_agent(question, **kwargs):
        seen.append((question, kwargs))
        scenario = next(s for s in SCENARIOS if s["question"] == question)
        if scenario["id"] == "no_evidence":
            raise ConnectionError("simulated model unavailable")
        return trace_for(scenario)
    monkeypatch.setattr(run, "run_quality_agent", fake_agent)
    output = tmp_path / "run"
    summary = await run.run_batch(output, model="offline-test", scenario_ids=["rate_above_100", "no_evidence"])
    assert summary["completed"] == 1
    assert summary["trace_passed"] == 1
    assert summary["answer_reviews_completed"] == 0
    assert summary["accepted"] == 0  # No answer review, even with correct facts.
    assert len(seen) == 2
    assert all(set(kwargs) == {"model", "today"} for _, kwargs in seen)
    assert all(question in {s["question"] for s in SCENARIOS} for question, _ in seen)
    failure = json.loads((output / "no_evidence.json").read_text())
    assert failure["status"] == "error"
    with pytest.raises(FileExistsError):
        await run.run_batch(output, model="offline-test")


@pytest.mark.asyncio
async def test_judge_failure_does_not_discard_successful_agent_result(tmp_path, monkeypatch):
    scenario = next(s for s in SCENARIOS if s["id"] == "rate_above_100")
    async def fake_agent(question, **kwargs):
        return trace_for(scenario)
    async def failed_judge(*args):
        raise ConnectionError("judge unavailable")
    monkeypatch.setattr(run, "run_quality_agent", fake_agent)
    monkeypatch.setattr(run, "judge_answer", failed_judge)
    output = tmp_path / "judge-failure"
    summary = await run.run_batch(output, model="offline", judge_model="offline", scenario_ids=[scenario["id"]])
    assert summary["completed"] == 1
    assert summary["trace_passed"] == 1
    assert summary["accepted"] == 0
    record = json.loads((output / (scenario["id"] + ".json")).read_text())
    assert record["result"]["tool_calls"]
    assert record["answer_review"]["status"] == "error"
