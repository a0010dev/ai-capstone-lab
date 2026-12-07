"""Drive the current Streamlit app with real models and save monitoring evidence."""
import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
from time import perf_counter

import logfire
from dotenv import load_dotenv
from streamlit.testing.v1 import AppTest

from est_prog.capstone_reporting.monitoring import configure_monitoring

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCENARIOS = Path(__file__).with_name("scenarios.json")


def save_json(path, payload):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2,
                                    allow_nan=False, default=str) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_scenarios(path=DEFAULT_SCENARIOS):
    scenarios = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("Scenarios must be a nonempty list")
    ids = set()
    for item in scenarios:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip():
            raise ValueError("Each scenario needs an id")
        if item["id"] in ids:
            raise ValueError("Duplicate scenario id: " + item["id"])
        ids.add(item["id"])
        if (not isinstance(item.get("turns"), list) or not item["turns"]
                or any(not isinstance(q, str) or not q.strip() for q in item["turns"])):
            raise ValueError("Each scenario needs nonempty text turns")
    return scenarios


def prepare_output(output, scenarios, *, model, remote_export):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    paths = [ROOT / "app.py", ROOT / "pyproject.toml", ROOT / "uv.lock",
             *sorted((ROOT / "est_prog/capstone_reporting").glob("*.py")),
             *sorted((ROOT / "monitoring").glob("*.py")),
             *(ROOT / "data" / n for n in (
                 "manufacturing_cases.json", "defect_catalog.json", "quality_documents.json"))]
    hashes = {}
    for path in paths:
        relative = path.relative_to(ROOT)
        data = path.read_bytes()
        frozen = output / "source_snapshot" / relative
        frozen.parent.mkdir(parents=True, exist_ok=True)
        frozen.write_bytes(data)
        hashes[relative.as_posix()] = hashlib.sha256(data).hexdigest()
    save_json(output / "scenarios.json", scenarios)
    save_json(output / "manifest.json", {
        "schema_version": 1, "agent_contract": "quality-v1", "model": model,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "collection_method": "Streamlit AppTest driving real app.py and model; no mocks",
        "trace_definition": "One trace per user turn; conversation_id joins follow-ups",
        "remote_export_requested": remote_export, "dashboard_ui_verified": False,
        "scenario_provenance": "Coding-assistant-authored monitoring smoke scenarios; not human gold",
        "scenario_sha256": hashlib.sha256((output / "scenarios.json").read_bytes()).hexdigest(),
        "expected_turns": sum(len(s["turns"]) for s in scenarios), "hashes": hashes,
        "python": platform.python_version(),
        "packages": {p: version(p) for p in ("pydantic-ai-slim", "logfire", "streamlit")},
    })
    return output


def collect(output, scenarios, *, timeout=240):
    """Checkpoint every UI turn. Output must already be prepared and empty of records."""
    output = Path(output)
    if (output / "interactions.json").exists():
        raise ValueError("Use a new output directory; existing interactions are never overwritten")
    records = []
    configure_monitoring(trace_file=output / "spans.jsonl",
                         send_to_logfire=json.loads((output / "manifest.json").read_text(encoding="utf-8"))["remote_export_requested"])
    try:
        for scenario in scenarios:
            app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=timeout).run()
            if app.exception or app.chat_input[0].disabled:
                raise RuntimeError("Streamlit did not initialize for " + scenario["id"])
            for number, question in enumerate(scenario["turns"], 1):
                response_id = f"{scenario['id']}:{number}"
                print("Collecting " + response_id, flush=True)
                started = datetime.now(timezone.utc).isoformat()
                clock = perf_counter()
                before = [{"role": m["role"], "content": m["content"]}
                          for m in app.session_state["messages"]]
                app.chat_input[0].set_value(question).run(timeout=timeout)
                messages = app.session_state["messages"]
                last = messages[-1] if messages and messages[-1]["role"] == "assistant" else {}
                result = last.get("result")
                observed = result or last.get("monitoring", {})
                record = {
                    "id": response_id, "scenario_id": scenario["id"], "turn": number,
                    "topic": scenario.get("topic"), "query": question, "context": before,
                    "conversation_id": app.session_state["conversation_id"],
                    "started_at_utc": started,
                    "completed_at_utc": datetime.now(timezone.utc).isoformat(),
                    "ui_turn_duration_ms": (perf_counter() - clock) * 1000,
                    "status": "completed" if result and not app.exception else "failed",
                    "answer": last.get("content"), "trace_id": observed.get("trace_id"),
                    "usage": observed.get("usage"), "error_type": observed.get("error_type"),
                    "tool_calls": observed.get("tool_calls", last.get("tool_calls", [])),
                    "result": result, "ui_exception_count": len(app.exception),
                    "ui_error_count": len(app.error),
                }
                records.append(record)
                save_json(output / "interactions.json", records)
                logfire.force_flush()
                print(json.dumps({k: record[k] for k in ("id", "status", "trace_id", "usage")}), flush=True)
                if app.exception:
                    raise RuntimeError("Streamlit exception; available evidence saved for " + response_id)
                if not result:
                    # A failed clarification cannot safely continue a scripted conversation.
                    break
    finally:
        logfire.force_flush()
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--scenarios", type=Path, default=DEFAULT_SCENARIOS)
    parser.add_argument("--scenario", action="append", help="Select a scenario id; repeatable")
    parser.add_argument("--model")
    parser.add_argument("--local-only", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--timeout", type=int, default=240)
    args = parser.parse_args()
    scenarios = load_scenarios(args.scenarios)
    if args.scenario:
        unknown = set(args.scenario) - {s["id"] for s in scenarios}
        if unknown:
            parser.error("Unknown scenarios: " + ", ".join(sorted(unknown)))
        scenarios = [s for s in scenarios if s["id"] in args.scenario]
    if args.validate_only:
        print(json.dumps({"scenarios": len(scenarios), "turns": sum(len(s["turns"]) for s in scenarios)}))
        return
    if not args.output:
        parser.error("--output is required for collection")
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    load_dotenv(ROOT / ".env")
    if not os.getenv("OPENAI_API_KEY"):
        parser.error("OPENAI_API_KEY is required")
    if not args.local_only and not os.getenv("LOGFIRE_TOKEN"):
        parser.error("LOGFIRE_TOKEN is required, or use --local-only")
    model = args.model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    os.environ["OPENAI_MODEL"] = model
    output = prepare_output(args.output, scenarios, model=model, remote_export=not args.local_only)
    collect(output, scenarios, timeout=args.timeout)
    from .report import report_run
    summary = report_run(output)
    if not summary["verified"]:
        parser.exit(1, "Local trace reconciliation failed; inspect the saved report.\n")


if __name__ == "__main__":
    main()
