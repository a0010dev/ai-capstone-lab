"""Offline, run-specific triage; never edits human labels or invokes a model.

Run from the repository root after summary.json exists. Existing queue outputs
are replaced, so they can reflect later human adjudication without rerunning LLMs.
"""
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from evals import labeling

ROOT = labeling.ROOT
HERE = Path(__file__).resolve().parent
BASE = ROOT / 'submissions/evaluation-q3/quality-judge-05'
WATCH = {'breaking_07:1', 'breaking_09:1', 'breaking_10:1'}


def main():
    old = labeling.load_run(ROOT / 'submissions/evaluation-q1/quality-baseline-01')
    new = labeling.load_run(ROOT / 'submissions/evaluation-q1/quality-improved-01')
    labels_path = labeling.default_label_path(new)
    labels = labeling.read_labels(labels_path, new)
    old_labels = labeling.read_labels(labeling.default_label_path(old), old)
    old_manifest = json.loads((BASE / 'manifest.json').read_text())
    new_manifest = json.loads((HERE / 'manifest.json').read_text())
    assert old_manifest['run_id'] == old['run_id']
    assert new_manifest['run_id'] == new['run_id']
    assert old_manifest['model'] == new_manifest['model']
    assert (BASE / 'prompt.txt').read_bytes() == (HERE / 'prompt.txt').read_bytes()
    summary = json.loads((HERE / 'summary.json').read_text())
    hashes, rows = {}, []
    for position, (before, after) in enumerate(zip(old['items'], new['items'], strict=True), 1):
        rid = before['response_id']
        assert rid == after['response_id'] and before['query'] == after['query']
        records = []
        for folder, item in [(BASE, before), (HERE, after)]:
            path = folder / (rid.replace(':', '-') + '-repeat1.json')
            raw = path.read_bytes()
            hashes[str(path.relative_to(ROOT))] = hashlib.sha256(raw).hexdigest()
            record = json.loads(raw)
            assert record['response_id'] == rid and record['repeat'] == 1
            assert record['evidence_hash'] == item['evidence_hash']
            records.append(record)
        previous, current = records
        prior_label = previous.get('verdict', {}).get('label', '')
        automatic = current.get('verdict', {}).get('label', '')
        human = labels.get(rid, {}).get('label', '')
        signals = []
        if 'error' in current:
            signals.append('judge_request_error')
        if after['status'] == 'error':
            signals.append('agent_execution_error')
        if before['status'] != after['status']:
            signals.append('execution_status_changed')
        if prior_label and automatic and prior_label != automatic:
            signals.append('automatic_label_changed')
        if human and automatic and human != automatic:
            signals.append('disagrees_with_inherited_human_label')
        if any(q['status'] == 'unverified' for q in current.get('quote_checks', [])):
            signals.append('unverified_judge_quote')
        if rid in WATCH:
            signals.append('metadata_routing_regression_watch')
        covered = bool(signals) and human == automatic and signals == ['automatic_label_changed']
        priority = ('covered_by_inherited_label' if covered else 'review_first') if signals else 'automatic_only'
        rows.append(dict(position=position, response_id=rid,
                         priority=priority,
                         review_signals='; '.join(signals),
                         baseline_human_label=old_labels[rid]['label'],
                         baseline_judge_label=prior_label, new_judge_label=automatic,
                         new_human_label=human, baseline_status=before['status'], new_status=after['status'],
                         failure_category=current.get('verdict', {}).get('failure_category') or '',
                         question=after['query'],
                         baseline_reasoning=previous.get('verdict', {}).get('reasoning', ''),
                         new_reasoning=current.get('verdict', {}).get('reasoning', ''),
                         judge_error=json.dumps(current.get('error'), ensure_ascii=False)))
    assert len(rows) == summary['total'] == 54
    out = HERE / 'review_queue'
    out.mkdir(exist_ok=True)
    with (out / 'comparison.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    counts = Counter(r['priority'] for r in rows)
    payload = dict(created_at=datetime.now(timezone.utc).isoformat(),
                   source_sha256=hashes,
                   labels_sha256=hashlib.sha256(labels_path.read_bytes()).hexdigest(),
                   scope='Automatic triage, not human labels or proof of agent improvement. Inherited labels are not independent fresh reviews.',
                   baseline_model=old_manifest['model'], prompt_unchanged=True,
                   watch_response_ids=sorted(WATCH), priorities=dict(counts),
                   label_transitions=dict(Counter(r['baseline_judge_label']+'->'+r['new_judge_label'] for r in rows)),
                   current_automatic_labels=dict(Counter(r['new_judge_label'] for r in rows)),
                   cases=rows)
    labeling.atomic_write(out / 'comparison.json', json.dumps(payload, ensure_ascii=False, indent=2)+'\n')
    lines = ['# Automatic judge: prioritized human review', '',
             'Same judge model and frozen prompt as run 05. No human labels are changed by this report.', '',
             f"- Priority review: {counts['review_first']} turns.",
             f"- Already covered by an inherited XP label agreeing with the new judge: {counts['covered_by_inherited_label']} turns.",
             f"- Remaining automatic results: {counts['automatic_only']} turns.",
             '- A stable automatic verdict does not prove unchanged response quality.',
             '- Alignment metrics use the available 23 inherited XP labels, not all 54 responses.',
             '- Positions 51, 53 and 54 are explicitly watched because the prior assistant comparison found metadata replacing requested monthly metrics.', '',
             '| Position | Response ID | Baseline judge | New judge | Human label available | Priority | Review signal |',
             '| --- | --- | --- | --- | --- | --- | --- |']
    for row in rows:
        if row['priority'] != 'automatic_only':
            lines.append(f"| {row['position']} | {row['response_id']} | {row['baseline_judge_label']} | {row['new_judge_label']} | {row['new_human_label'] or 'none'} | {row['priority']} | {row['review_signals']} |")
    lines += ['', '## Reasons for priority cases', '']
    for row in rows:
        if row['priority'] != 'automatic_only':
            lines += [f"### {row['position']}. {row['response_id']}", '', row['question'], '',
                      f"Baseline judge ({row['baseline_judge_label']}): {row['baseline_reasoning']}", '',
                      f"Current judge ({row['new_judge_label']}): {row['new_reasoning'] or row['judge_error']}", '']
    lines += ['', '## Limits', '',
              'This queue prioritizes changes and disagreements; it is not exhaustive quality assurance. In particular, a failure can persist with a stable Bad verdict, and two Good verdicts can miss a new error. Read comparison.csv for all 54 turns. Review an additional spot sample of stable results before making wider claims. Automatic verdicts remain separate from labels.csv. To measure a newly adjudicated subset, compare its saved verdicts offline with the new labels; no new LLM calls are inherently needed.']
    labeling.atomic_write(out / 'README.md', '\n'.join(lines)+'\n')
    print(json.dumps({k: v for k, v in payload.items() if k not in {'cases', 'source_sha256'}}, indent=2))


if __name__ == '__main__':
    main()
