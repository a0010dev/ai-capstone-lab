"""The public offline audit recalculates records and detects changed metrics."""
import hashlib
import json

import pytest

from evals import verify_saved


def test_committed_evidence_has_valid_bindings_hashes_and_recomputed_metrics():
    result = verify_saved.verify_saved()
    assert result["agent_runs"] == 2
    assert result["judge_runs"] == 6
    assert result["baseline_human_labels"] == {"good": 35, "bad": 19}
    candidate = result["judge_metrics"]["quality-improved-01"]
    assert candidate["verdicts"] == 53
    assert candidate["human_labeled_verdicts"] == 23
    assert candidate["agreements"] == 20
    assert result["monitoring_turns"] == 9
    assert result["local_spans"] == result["remote_spans"] == 81


def test_audit_rejects_a_summary_that_differs_from_its_records(monkeypatch):
    original = verify_saved.judge.summarize

    def changed(records):
        result = original(records)
        result["llm_completed"] -= 1
        return result

    monkeypatch.setattr(verify_saved.judge, "summarize", changed)
    with pytest.raises(ValueError, match=r"Saved summary differs: .*\[llm_completed\]"):
        verify_saved.verify_saved()


def test_published_catalog_excerpt_is_accepted_but_changed_content_is_rejected(tmp_path):
    catalog = tmp_path / "source_snapshot/data/defect_catalog.json"
    catalog.parent.mkdir(parents=True)
    catalog.write_text('{"codes": [5222]}')
    original = "0" * 64
    (tmp_path / "manifest.json").write_text(json.dumps({"config": {
        "hashes": {"data/defect_catalog.json": original}}}))
    (tmp_path / "catalog_excerpt.json").write_text(json.dumps({
        "schema_version": 1, "path": "data/defect_catalog.json", "original_sha256": original,
        "published_sha256": hashlib.sha256(catalog.read_bytes()).hexdigest()}))
    assert verify_saved.check_batch_sources(tmp_path) == 1
    catalog.write_text('{"codes": []}')
    with pytest.raises(ValueError, match="Source hash differs"):
        verify_saved.check_batch_sources(tmp_path)
