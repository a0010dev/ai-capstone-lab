"""Operational reports reconcile actual local spans, including failures and retries."""
from copy import deepcopy
import hashlib
import json
from unittest.mock import patch

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel
from pydantic_ai.usage import RequestUsage

from est_prog.capstone_reporting.monitoring import configure_monitoring
from est_prog.capstone_reporting.quality_agent import run_quality_agent
from monitoring.collect import collect, load_scenarios, prepare_output
from monitoring.report import build_report, load_inputs, normalize_local, report_run

PERIOD = {"date_from": "2026-03-01", "date_to": "2026-03-31"}


def offline_agent(*, fail=False, retries=False):
    async def run(question, **kwargs):
        count = 0

        def respond(messages, info):
            nonlocal count
            count += 1
            if fail and count == 2:
                raise ConnectionError("private-provider-detail")
            if retries and count == 1:
                parts = [ToolCallPart("analyze_quality", {"period": {**PERIOD, "date_to": "2026-02-30"}})]
            elif count == (2 if retries else 1):
                parts = [ToolCallPart("analyze_quality", {"period": PERIOD})]
            else:
                text = "8" if retries and count == 3 else "8 capstone-quality-demo 2026-04-02"
                parts = [TextPart(text)]
            return ModelResponse(parts=parts, usage=RequestUsage(input_tokens=100, output_tokens=20))

        async def stream(messages, info):
            response = respond(messages, info)
            for part in response.parts:
                if isinstance(part, ToolCallPart):
                    yield {0: DeltaToolCall(name=part.tool_name, json_args=part.args_as_json_str())}
                else:
                    yield part.content

        kwargs["model"] = FunctionModel(respond, stream_function=stream, model_name="gpt-4o-mini")
        return await run_quality_agent(question, **kwargs)
    return run


def collect_offline(tmp_path, monkeypatch, *, fail=False, retries=False):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")
    scenarios = [{"id": "test", "turns": ["Summarize March 2026", "And the rejected boards?"]}]
    if fail:
        scenarios[0]["turns"] = scenarios[0]["turns"][:1]
    output = prepare_output(tmp_path / "run", scenarios, model="gpt-4o-mini", remote_export=False)
    try:
        with patch("est_prog.capstone_reporting.quality_agent.run_quality_agent", side_effect=offline_agent(fail=fail, retries=retries)):
            records = collect(output, scenarios, timeout=30)
        report = report_run(output)
    finally:
        configure_monitoring(send_to_logfire=False)
    return output, records, report


def test_ui_collection_reconciles_followups_and_explicit_retries(tmp_path, monkeypatch):
    output, records, report = collect_offline(tmp_path, monkeypatch, retries=True)
    assert report["verified"], report["issues"]
    assert report["conversations"] == 1 and report["attempted_turns"] == 2
    assert records[0]["trace_id"] != records[1]["trace_id"]
    assert records[1]["context"][0]["content"] == "Summarize March 2026"
    assert report["tool_frequency"] == {"analyze_quality": 4}  # Includes two rejected arguments.
    assert report["statistics"]["tool_retries"]["known_sum"] == 2
    assert report["statistics"]["output_retries"]["known_sum"] == 2
    assert all(t["duration_ms"] > 0 and t["first_text_ms"] > 0 for t in report["turns"])
    assert all(t["requests"] == 4 for t in report["turns"])
    assert not report["dashboard_ui_verified"]
    assert (output / "report_local.md").exists()


def test_ui_failure_keeps_trace_partial_usage_and_unknown_cost(tmp_path, monkeypatch):
    output, records, report = collect_offline(tmp_path, monkeypatch, fail=True)
    assert report["verified"], report["issues"]
    assert report["failed_turns"] == 1 and report["completed_turns"] == 0
    turn = report["turns"][0]
    assert turn["input_tokens"] > 0 and turn["missing_usage"] == 1
    assert turn["estimated_cost_usd"] is None and report["estimated_total_cost_usd"] is None
    assert turn["error_type"] == "ConnectionError"
    assert turn["exception_span_count"] > 0
    assert records[0]["trace_id"] and records[0]["usage"]["missing_usage"] == 1
    assert "private-provider-detail" not in records[0]["answer"]


def test_reports_reject_missing_spans_and_incomplete_collections(tmp_path, monkeypatch):
    output, records, report = collect_offline(tmp_path, monkeypatch)
    manifest, _ = load_inputs(output)
    spans = [normalize_local(json.loads(line)) for line in (output / "spans.jsonl").read_text().splitlines()]
    removed = [s for s in spans if s["span_name"] != "agent_run"]
    assert not build_report(manifest, records, removed, origin="test")["verified"]
    partial = build_report(manifest, records[:1], spans, origin="test")
    assert not partial["verified"] and not partial["collection_complete"]
    corrupted = deepcopy(spans)
    root = next(s for s in corrupted if s["span_name"] == "reporting_session")
    root["attributes"]["input_tokens"] += 1
    bad = build_report(manifest, records, corrupted, origin="test")
    assert not bad["verified"] and any("accounting differs" in i["issue"] for i in bad["issues"])
    (output / "source_snapshot/app.py").write_text("changed")
    with pytest.raises(ValueError, match="Frozen source changed"):
        load_inputs(output)


def test_monitoring_scenarios_are_valid_and_output_never_overwrites(tmp_path):
    scenarios = load_scenarios()
    assert len(scenarios) == 8 and sum(len(s["turns"]) for s in scenarios) == 9
    output = prepare_output(tmp_path / "run", scenarios, model="unknown-price-model", remote_export=False)
    with pytest.raises(FileExistsError):
        prepare_output(output, scenarios, model="gpt-4o-mini", remote_export=False)


def test_published_catalog_excerpt_preserves_original_hash_and_rejects_tampering(tmp_path):
    scenarios = [{"id": "test", "turns": ["Summarize March"]}]
    output = prepare_output(tmp_path / "run", scenarios, model="gpt-4o-mini", remote_export=False)
    (output / "interactions.json").write_text('[{"id": "test:1"}]')
    original = json.loads((output / "manifest.json").read_text())
    source = output / "source_snapshot/data/defect_catalog.json"
    catalog = json.loads(source.read_text())
    catalog["dctrcodi"] = catalog["dctrcodi"][:1]
    source.write_text(json.dumps(catalog))
    with pytest.raises(ValueError, match="Frozen source changed"):
        load_inputs(output)
    excerpt = {
        "schema_version": 1, "path": "data/defect_catalog.json",
        "original_sha256": original["hashes"]["data/defect_catalog.json"],
        "published_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    }
    annotation = output / "catalog_excerpt.json"
    annotation.write_text(json.dumps(excerpt))
    manifest, _ = load_inputs(output)
    assert manifest["hashes"] == original["hashes"]
    assert manifest["catalog_excerpt"] == excerpt
    annotation.write_text(json.dumps({**excerpt, "original_sha256": "incorrect"}))
    with pytest.raises(ValueError, match="original run manifest"):
        load_inputs(output)
    annotation.write_text(json.dumps(excerpt))
    source.write_text(source.read_text() + "\n")
    with pytest.raises(ValueError, match="Frozen source changed"):
        load_inputs(output)


def test_remote_report_reconciles_the_same_traces_and_uses_collection_dates(tmp_path, monkeypatch):
    from datetime import datetime, timedelta

    output, records, _ = collect_offline(tmp_path, monkeypatch)
    spans = [normalize_local(json.loads(line)) for line in (output / "spans.jsonl").read_text().splitlines()]
    monkeypatch.setenv("LOGFIRE_READ_TOKEN", "test-read-token")
    with patch("logfire.query_client.LogfireQueryClient") as query_client:
        query = query_client.return_value.__enter__.return_value.query_json_rows
        query.return_value = {"rows": spans}
        report = report_run(output, remote=True)
    assert report["verified"] and report["origin"] == "logfire_api"
    assert not report["dashboard_ui_verified"]
    sql = query.call_args.args[0]
    assert all(record["trace_id"] in sql for record in records)
    assert query.call_args.kwargs["min_timestamp"] == min(
        datetime.fromisoformat(r["started_at_utc"]) for r in records) - timedelta(minutes=1)
    assert query.call_args.kwargs["max_timestamp"] == max(
        datetime.fromisoformat(r["completed_at_utc"]) for r in records) + timedelta(minutes=1)
    assert (output / "remote_spans.json").exists() and (output / "report_remote.md").exists()
