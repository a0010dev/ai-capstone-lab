"""Reconcile local/remote traces and report current-agent operational metrics."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics

from dotenv import load_dotenv

from .collect import ROOT, save_json

TOOLS = {"search_defect_catalog", "analyze_quality", "get_quality_evidence", "find_quality_precedents"}


def attributes(value):
    value = json.loads(value) if isinstance(value, str) else value
    result = {}
    for key, item in (value or {}).items():
        if isinstance(item, str):
            try:
                item = json.loads(item)
            except (ValueError, TypeError):
                pass
        result[key] = item
    return result


def normalize_local(row):
    return {"trace_id": row["context"]["trace_id"].removeprefix("0x").lower(),
            "span_id": row["context"]["span_id"].removeprefix("0x").lower(),
            "parent_span_id": (row.get("parent_id") or "").removeprefix("0x").lower(),
            "span_name": row["name"], "start_timestamp": row["start_time"],
            "end_timestamp": row["end_time"], "attributes": attributes(row.get("attributes")),
            "is_exception": any(e.get("name") == "exception" for e in row.get("events", []))}


def load_inputs(output):
    output = Path(output)
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("agent_contract") != "quality-v1":
        raise ValueError("This report requires a quality-v1 monitoring collection")
    excerpt_path = output / "catalog_excerpt.json"
    excerpt = json.loads(excerpt_path.read_text(encoding="utf-8")) if excerpt_path.exists() else None
    if excerpt and (excerpt.get("schema_version") != 1
                    or excerpt.get("path") != "data/defect_catalog.json"
                    or excerpt.get("original_sha256") != manifest["hashes"].get("data/defect_catalog.json")):
        raise ValueError("Catalog excerpt does not match the original run manifest")
    for name, digest in manifest["hashes"].items():
        path = output / "source_snapshot" / name
        expected = excerpt.get("published_sha256") if excerpt and name == excerpt["path"] else digest
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("Frozen source changed: " + name)
    if hashlib.sha256((output / "scenarios.json").read_bytes()).hexdigest() != manifest["scenario_sha256"]:
        raise ValueError("Frozen scenarios changed")
    records = json.loads((output / "interactions.json").read_text(encoding="utf-8"))
    if not records:
        raise ValueError("No collected turns")
    if excerpt:
        manifest = {**manifest, "catalog_excerpt": excerpt}
    return manifest, records


def remote_spans(records):
    """Read only the collection's traces over its actual time range."""
    from logfire.query_client import LogfireQueryClient
    ids = sorted({r["trace_id"] for r in records if r.get("trace_id")})
    if not ids or any(re.fullmatch(r"[0-9a-f]{32}", value) is None for value in ids):
        raise ValueError("Missing or invalid trace IDs")
    earliest = min(datetime.fromisoformat(r["started_at_utc"]) for r in records)
    latest = max(datetime.fromisoformat(r["completed_at_utc"]) for r in records)
    quoted = ", ".join("'" + value + "'" for value in ids)
    with LogfireQueryClient(read_token=os.environ["LOGFIRE_READ_TOKEN"]) as client:
        result = client.query_json_rows(
            "SELECT trace_id, span_name, span_id, parent_span_id, start_timestamp, "
            "end_timestamp, is_exception, attributes FROM records "
            f"WHERE trace_id IN ({quoted}) AND kind = 'span' ORDER BY start_timestamp",
            min_timestamp=earliest - timedelta(minutes=1),
            max_timestamp=latest + timedelta(minutes=1), limit=10000,
        )
    if len(result["rows"]) >= 10000:
        raise ValueError("Remote query limit reached; verification would be incomplete")
    return result


def statistic(values):
    known = sorted(v for v in values if v is not None)
    return {"known_count": len(known), "unknown_count": len(values) - len(known),
            "known_sum": sum(known) if known else None,
            "mean": statistics.mean(known) if known else None,
            "median": statistics.median(known) if known else None,
            "p95": known[max(0, math.ceil(.95 * len(known)) - 1)] if known else None}


def same(a, b):
    if isinstance(a, (float, int)) and isinstance(b, (float, int)):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    return a == b


def build_report(manifest, records, spans, *, origin):
    issues, turns = [], []
    seen = set()
    for record in records:
        identifier, trace_id = record["id"], record.get("trace_id")
        errors = []
        if not trace_id or re.fullmatch(r"[0-9a-f]{32}", trace_id) is None or trace_id == "0" * 32:
            errors.append("missing/invalid trace id")
        if trace_id in seen:
            errors.append("trace reused by another turn")
        seen.add(trace_id)
        selected = [s for s in spans if s["trace_id"] == trace_id]
        roots = [s for s in selected if s["span_name"] == "reporting_session"]
        runs = [s for s in selected if s["span_name"] == "agent_run"]
        if len(roots) != 1:
            errors.append(f"expected one session span, got {len(roots)}")
        if len(runs) != 1:
            errors.append(f"expected one agent_run span, got {len(runs)}")
        root = roots[0] if len(roots) == 1 else {}
        run = runs[0] if len(runs) == 1 else {}
        usage, execution = attributes(root.get("attributes")), attributes(run.get("attributes"))
        if root:
            if usage.get("agent_contract") != "quality-v1":
                errors.append("session does not identify quality-v1")
            if usage.get("conversation_id") != record["conversation_id"]:
                errors.append("conversation id differs")
            if usage.get("status") != record["status"]:
                errors.append("session status differs from UI outcome")
            if run.get("parent_span_id") != root.get("span_id"):
                errors.append("agent run is not a child of the session")
        expected = record.get("usage")
        if expected is None:
            errors.append("saved usage unavailable")
        elif root:
            for key, value in expected.items():
                if not same(usage.get(key), value):
                    errors.append("session accounting differs: " + key)
        models = [s for s in selected if attributes(s["attributes"]).get("gen_ai.operation.name") == "chat"]
        tools = [s for s in selected if attributes(s["attributes"]).get("gen_ai.operation.name") == "execute_tool"]
        if root:
            for key in ("input_tokens", "output_tokens"):
                total = sum(attributes(s["attributes"]).get("gen_ai.usage." + key, 0) or 0 for s in models)
                if total != usage.get(key):
                    errors.append("model/session token counts differ: " + key)
            if len(models) != usage.get("requests"):
                errors.append("model/session request counts differ")
        executed = Counter(attributes(s["attributes"]).get("gen_ai.tool.name") for s in tools)
        successful = Counter(c["name"] for c in record["tool_calls"]
                             if isinstance(c.get("result"), dict) and "error" not in c["result"])
        for name, count in successful.items():
            if executed[name] < count:
                errors.append("missing successful-tool spans: " + name)
        if set(executed) - TOOLS:
            errors.append("unexpected instrumented tool name")
        issues.extend({"id": identifier, "issue": error} for error in errors)
        turns.append({
            "id": identifier, "trace_id": trace_id, "conversation_id": record["conversation_id"],
            "status": record["status"], "trace_verified": not errors,
            "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
            "requests": usage.get("requests"), "missing_usage": usage.get("missing_usage"),
            "estimated_cost_usd": usage.get("estimated_cost_usd"),
            "duration_ms": usage.get("duration_ms"), "first_text_ms": execution.get("first_text_ms"),
            "tool_retries": execution.get("tool_retries"), "output_retries": execution.get("output_retries"),
            "tool_attempts": len(record["tool_calls"]), "tool_spans": len(tools),
            "instrumented_tools": dict(executed), "span_count": len(selected),
            "exception_span_count": sum(bool(s.get("is_exception")) for s in selected),
            "error_type": record.get("error_type") or usage.get("error_type"),
        })
    complete = len(records) == manifest["expected_turns"]
    if not complete:
        issues.append({"issue": "collection incomplete", "expected": manifest["expected_turns"], "actual": len(records)})
    costs = [t["estimated_cost_usd"] for t in turns]
    return {
        "schema_version": 1, "agent_contract": "quality-v1", "model": manifest["model"],
        "origin": origin, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "collection_method": manifest["collection_method"], "collection_complete": complete,
        "catalog_excerpt": manifest.get("catalog_excerpt"),
        "verified": not issues, "dashboard_ui_verified": False,
        "attempted_turns": len(records), "completed_turns": sum(r["status"] == "completed" for r in records),
        "failed_turns": sum(r["status"] != "completed" for r in records),
        "conversations": len({r["conversation_id"] for r in records}),
        "dataset_ids_seen": sorted({c["result"]["dataset_id"] for r in records for c in r["tool_calls"]
                                    if isinstance(c.get("result"), dict) and c["result"].get("dataset_id")}),
        "estimated_total_cost_usd": sum(costs) if all(c is not None for c in costs) else None,
        "statistics": {key: statistic([t[key] for t in turns]) for key in (
            "input_tokens", "output_tokens", "requests", "estimated_cost_usd", "duration_ms",
            "first_text_ms", "tool_retries", "output_retries")},
        "tool_frequency": dict(sum((Counter(t["instrumented_tools"]) for t in turns), Counter())),
        "quality_evaluation": "Not graded; completed means a response was collected, not correct.",
        "cost_note": "Repository estimates, not invoices. Missing usage or unpriced models give unknown totals.",
        "latency_note": "Session duration is end-to-end per turn; first_text_ms is first streamed text, possibly provisional. P95 uses nearest rank; this small smoke set is not a performance benchmark.",
        "issues": issues, "turns": turns,
    }


def markdown(summary):
    stats = summary["statistics"]
    cost = summary["estimated_total_cost_usd"]
    rows = ["# Current quality-agent monitoring report", "",
            f"Generated: {summary['generated_at_utc']}", "",
            f"Source: **{summary['origin']}**. Trace reconciliation: **{summary['verified']}**.",
            "Dashboard UI inspection: **not performed by this verifier**.", "",
            f"{summary['attempted_turns']} turns across {summary['conversations']} conversations; "
            f"{summary['completed_turns']} completed, {summary['failed_turns']} failed.",
            f"Estimated total cost: {('$' + format(cost, '.8f')) if cost is not None else 'unknown'} USD.", "",
            "| Metric | Known sum | Mean | Median | P95 | Unknown |",
            "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for key, value in stats.items():
        rows.append(f"| {key} | {value['known_sum']} | {value['mean']} | {value['median']} | {value['p95']} | {value['unknown_count']} |")
    rows += ["", "Instrumented tool attempts: " + json.dumps(summary["tool_frequency"]), "",
             "| Turn | Status | Trace ID | Verified |", "| --- | --- | --- | --- |"]
    rows += [f"| {t['id']} | {t['status']} | `{t['trace_id']}` | {t['trace_verified']} |" for t in summary["turns"]]
    rows += ["", summary["quality_evaluation"], "", summary["cost_note"], "", summary["latency_note"], ""]
    if summary.get("catalog_excerpt"):
        rows += ["The published source catalogue is an excerpt. Its hash is verified against "
                 "`catalog_excerpt.json`; the original run hash remains in `manifest.json`. "
                 "Recorded tool results and traces are unchanged.", ""]
    if summary["issues"]:
        rows += ["Reconciliation issues:", "", "```json", json.dumps(summary["issues"], indent=2), "```", ""]
    return "\n".join(rows)


def report_run(output, *, remote=False):
    output = Path(output)
    manifest, records = load_inputs(output)
    if remote:
        raw = remote_spans(records)
        save_json(output / "remote_spans.json", raw)
        spans = [{**s, "attributes": attributes(s["attributes"])} for s in raw["rows"]]
        origin = "logfire_api"
    else:
        spans = [normalize_local(json.loads(line)) for line in (output / "spans.jsonl").read_text(encoding="utf-8").splitlines() if line]
        origin = "local_jsonl"
    summary = build_report(manifest, records, spans, origin=origin)
    summary["interactions_sha256"] = hashlib.sha256((output / "interactions.json").read_bytes()).hexdigest()
    name = "remote" if remote else "local"
    save_json(output / f"summary_{name}.json", summary)
    (output / f"report_{name}.md").write_text(markdown(summary), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in (
        "origin", "verified", "attempted_turns", "completed_turns", "failed_turns",
        "estimated_total_cost_usd", "tool_frequency", "issues")}, indent=2))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--remote", action="store_true")
    args = parser.parse_args()
    if args.remote:
        load_dotenv(ROOT / ".env")
        if not os.getenv("LOGFIRE_READ_TOKEN"):
            parser.error("LOGFIRE_READ_TOKEN is required")
    summary = report_run(args.run, remote=args.remote)
    if not summary["verified"]:
        parser.exit(1, "Trace reconciliation incomplete; inspect the saved report and retry after ingestion if needed.\n")


if __name__ == "__main__":
    main()
