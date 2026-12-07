"""Verify committed evaluation and monitoring evidence offline, without rewriting it."""
import hashlib
import json
import math
from pathlib import Path

from evals import judge, labeling
from monitoring import report

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_hash(path, expected):
    require(hashlib.sha256(path.read_bytes()).hexdigest() == expected,
            f"Source hash differs: {path}")


def same(actual, expected):
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(same(actual[k], expected[k]) for k in actual)
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(same(a, b) for a, b in zip(actual, expected))
    if type(actual) in (int, float) and type(expected) in (int, float):
        return math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-12)
    return actual == expected


def check_summary(path, actual, ignored=()):
    """Older summaries lack newer fields; every originally recorded metric must agree."""
    for key, expected in read_json(path).items():
        if key not in ignored:
            require(key in actual and same(actual[key], expected),
                    f"Saved summary differs: {path} [{key}]")


def check_batch_sources(folder):
    manifest = read_json(folder / "manifest.json")
    hashes = manifest["config"]["hashes"]
    excerpt_path = folder / "catalog_excerpt.json"
    excerpt = read_json(excerpt_path) if excerpt_path.exists() else None
    if excerpt:
        require(excerpt.get("schema_version") == 1
                and excerpt.get("path") == "data/defect_catalog.json"
                and excerpt.get("original_sha256") == hashes.get(excerpt["path"]),
                f"Catalog excerpt differs from the original manifest: {folder}")
    for name, original in hashes.items():
        expected = excerpt["published_sha256"] if excerpt and name == excerpt["path"] else original
        check_hash(folder / "source_snapshot" / name, expected)
    return len(hashes)


def check_judge_sources(folder, manifest):
    # Indexed snapshot names are portable; original absolute workspace paths are metadata.
    for index, (original, digest) in enumerate(manifest["source_sha256"].items()):
        check_hash(folder / "source_snapshot" / f"{index:03d}-{Path(original).name}", digest)
    return len(manifest["source_sha256"])


def check_judge(folder, runs):
    manifest = read_json(folder / "manifest.json")
    source_count = check_judge_sources(folder, manifest)
    run, labels = runs[manifest["run_id"]]
    cases = judge.build_cases(run, labels, judge.read_contract(run), manifest["response_ids"],
                              allow_unlabeled=manifest.get("mode") == "automatic")
    require([c["response_id"] for c in cases] == manifest["response_ids"],
            f"Judge response selection differs: {folder}")
    expected_inputs = [dict(response_id=c["response_id"], evidence=c["evidence"])
                       for c in cases if c["status"] == "completed"]
    require(read_json(folder / "inputs.json") == expected_inputs,
            f"Judge inputs differ from the saved agent evidence: {folder}")
    require((folder / "contract.txt").read_text(encoding="utf-8") == judge.read_contract(run),
            f"Judge contract differs: {folder}")
    records, expected_files = [], set()
    for case in cases:
        method = "execution_status" if case["status"] == "error" else "llm"
        repeats = 1 if method == "execution_status" else manifest["repeats"]
        for repeat in range(1, repeats + 1):
            name = f"{case['response_id'].replace(':', '-')}-repeat{repeat}.json"
            expected_files.add(name)
            record = read_json(folder / name)
            for key, value in dict(response_id=case["response_id"], repeat=repeat,
                                   evidence_hash=case["evidence_hash"], method=method,
                                   human_label=case["human_label"],
                                   human_failure_category=case["human_failure_category"]).items():
                require(record.get(key) == value, f"Judge record binding differs: {folder / name} [{key}]")
            if "verdict" in record:
                label = record["verdict"]["label"]
                require(label in {"good", "bad"}, f"Invalid judge label: {folder / name}")
                agrees = label == case["human_label"] if case["human_label"] is not None else None
                require(record.get("agrees") == agrees, f"Judge agreement differs: {folder / name}")
            records.append(record)
    require({p.name for p in folder.glob("*-repeat*.json")} == expected_files,
            f"Unexpected or missing judge checkpoints: {folder}")
    summary = judge.summarize(records)
    check_summary(folder / "summary.json", summary, ignored=("scope", "metric_scope", "cost_note"))
    return source_count, summary


def verify_saved():
    runs, source_count = {}, 0
    for name in ("quality-baseline-01", "quality-improved-01"):
        folder = ROOT / "submissions/evaluation-q1" / name
        source_count += check_batch_sources(folder)
        run = labeling.load_run(folder)
        labels = labeling.read_labels(labeling.default_label_path(run), run)
        runs[run["run_id"]] = run, labels
    baseline, labels = next(iter(runs.values()))
    require(len(labels) == len(baseline["items"]), "Baseline human review is incomplete")

    metrics = {}
    for name in [*(f"quality-judge-{i:02d}" for i in range(1, 6)), "quality-improved-01"]:
        count, summary = check_judge(ROOT / "submissions/evaluation-q3" / name, runs)
        source_count += count
        metrics[name] = dict(verdicts=summary["llm_completed"],
                             human_labeled_verdicts=summary["llm_labeled_completed"],
                             agreements=summary["llm_agreements"],
                             agreement=summary["llm_agreement_rate"])

    folder = ROOT / "submissions/evaluation-q3/quality-judge-05"
    continuation = read_json(folder / "continuation.json")
    continued = folder / continuation["continuation_folder"]
    count, _ = check_judge(continued, runs)
    source_count += count
    ids = continuation["preserved_response_ids"] + continuation["continued_response_ids"]
    require(len(ids) == len(set(ids))
            and set(ids) == set(read_json(folder / "manifest.json")["response_ids"]),
            "Run-05 continuation does not partition the original response selection")
    for identifier in continuation["continued_response_ids"]:
        name = identifier.replace(":", "-") + "-repeat1.json"
        require((folder / name).read_bytes() == (continued / name).read_bytes(),
                f"Run-05 continued record differs: {name}")

    folder = ROOT / "submissions/monitoring-quality-2026-12-02/run-01"
    manifest, records = report.load_inputs(folder)
    source_count += len(manifest["hashes"])
    spans = [report.normalize_local(json.loads(line))
             for line in (folder / "spans.jsonl").read_text(encoding="utf-8").splitlines() if line]
    remote = read_json(folder / "remote_spans.json")["rows"]
    remote = [{**s, "attributes": report.attributes(s["attributes"])} for s in remote]
    for name, selected, origin in (("local", spans, "local_jsonl"), ("remote", remote, "logfire_api")):
        summary = report.build_report(manifest, records, selected, origin=origin)
        require(summary["verified"], f"Saved {name} monitoring reconciliation failed: {summary['issues']}")
        summary["interactions_sha256"] = hashlib.sha256((folder / "interactions.json").read_bytes()).hexdigest()
        check_summary(folder / f"summary_{name}.json", summary, ignored=("generated_at_utc",))
    return dict(agent_runs=len(runs), judge_runs=len(metrics), judge_metrics=metrics,
                alignment_note="Judge-human agreement on labeled valid verdicts; candidate labels are inherited. This is not agent correctness.",
                baseline_human_labels={label: sum(r["label"] == label for r in labels.values())
                                       for label in ("good", "bad")},
                source_hashes=source_count, monitoring_turns=len(records),
                local_spans=len(spans), remote_spans=len(remote))


def main():
    try:
        result = verify_saved()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"Saved evidence verification failed: {exc}") from exc
    print(json.dumps(dict(verified=True, **result), indent=2))


if __name__ == "__main__":
    main()
