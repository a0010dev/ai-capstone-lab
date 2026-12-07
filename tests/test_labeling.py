"""Durable labels are bound to the reviewed run and evidence, not a row number."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import csv
import hashlib
import json

import pytest

from evals import labeling


@pytest.fixture
def review_run(tmp_path):
    folder = tmp_path / 'batch'
    folder.mkdir()
    scenario = dict(scenario_id='sample', category='happy_path', query='TE gener 2026?',
                    followups_json=json.dumps(['I al febrer?']), expected_behavior='Gener 48/4; febrer 58/6.',
                    use_case='conversation_context', reference_case='oracle#/periods', provenance='coding_assistant; human_review_pending',
                    reference_date='2026-04-15')
    with (folder / 'scenario_reference.csv').open('w', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(scenario))
        writer.writeheader()
        writer.writerow(scenario)
    with (folder / 'scenarios.csv').open('w', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=['question', 'category', 'type'])
        writer.writeheader()
        writer.writerow(dict(question=json.dumps([scenario['query'], 'I al febrer?']),
                             category='conversation_context', type='happy_path'))
    manifest = dict(config=dict(model='test',
        scenarios_sha256=hashlib.sha256((folder / 'scenarios.csv').read_bytes()).hexdigest(),
        reference_sha256=hashlib.sha256((folder / 'scenario_reference.csv').read_bytes()).hexdigest()))
    (folder / 'manifest.json').write_text(json.dumps(manifest))
    artifact = dict(scenario_id='sample', turns=[
        dict(turn=1, query=scenario['query'], status='completed',
             result=dict(answer='Resposta completa gener: 48 TE, 4 rebuig.', model='test', tool_calls=[
                 dict(name='get_defect_summary', arguments='{"section":"TE"}',
                      result={'totals': {'recorded_te_boards': 48, 'removed_boards': 4}})])),
        dict(turn=2, query='I al febrer?', status='completed',
             result=dict(answer='Resposta completa febrer: 58 TE, 6 rebuig.', model='test', tool_calls=[]))])
    (folder / 'sample.json').write_text(json.dumps(artifact))
    return labeling.load_run(folder)


def test_saved_batch_preserves_followup_context(review_run):
    run = labeling.load_run(review_run['folder'])
    assert len(run['items']) == 2
    assert len({r['response_id'] for r in run['items']}) == 2
    followup = run['items'][1]
    assert followup['context'][0]['query'] == 'TE gener 2026?'
    assert followup['context'][0]['tool_calls']
    assert followup['reference_case'] == 'oracle#/periods'
    assert followup['use_case'] == 'conversation_context'


@pytest.mark.parametrize('name', ['scenarios.csv', 'scenario_reference.csv'])
def test_review_rejects_changed_input_snapshot(review_run, name):
    path = review_run['folder'] / name
    path.write_bytes(path.read_bytes() + b'\n')
    with pytest.raises(ValueError, match='manifest'):
        labeling.load_run(review_run['folder'])


def test_failed_turn_retains_partial_tools_and_diagnostic_history(review_run):
    path = review_run['folder'] / 'sample.json'
    artifact = json.loads(path.read_text())
    tools = [dict(name='get_quality_evidence', arguments='{}', result=None)]
    history = [dict(kind='response', parts=[dict(part_kind='text', content='Unvalidated draft')])]
    artifact['turns'][1] = dict(turn=2, query='I al febrer?', status='error',
                                error=dict(type='UnexpectedModelBehavior', message='Retries exceeded'),
                                tool_calls=tools, message_history=history)
    path.write_text(json.dumps(artifact))
    item = labeling.load_run(review_run['folder'])['items'][1]
    assert item['answer'] == '' and item['status'] == 'error'
    assert item['tool_calls'] == tools and item['diagnostic_history'] == history


def test_labels_survive_reload_edits_and_single_label_removal(review_run, tmp_path):
    path = tmp_path / 'labels.csv'
    labeling.save_label(path, review_run, 'sample:1', 'bad', notes='Frase, amb "cometes"\ni salt de línia.', reviewer='AB')
    assert labeling.statistics(labeling.read_labels(path, review_run))['complete'] == 0
    labeling.save_label(path, review_run, 'sample:1', 'bad', 'incomplete', 'Falta explicar el període.', 'AB')
    rows = labeling.read_labels(path, review_run)
    created = rows['sample:1']['created_at']
    assert rows['sample:1']['failure_category'] == 'incomplete'
    labeling.save_label(path, review_run, 'sample:2', 'good', reviewer='CD')
    labeling.save_label(path, review_run, 'sample:1', 'good', 'incomplete', reviewer='AB')
    rows = labeling.read_labels(path, review_run)
    assert len(rows) == 2 and rows['sample:1']['failure_category'] == ''
    assert rows['sample:1']['created_at'] == created
    labeling.clear_label(path, review_run, 'sample:1')
    assert list(labeling.read_labels(path, review_run)) == ['sample:2']


def test_labels_reject_changed_answer_or_different_run(review_run, tmp_path):
    path = tmp_path / 'labels.csv'
    labeling.save_label(path, review_run, 'sample:1', 'good', reviewer='AB')
    another = dict(review_run, run_id='different')
    with pytest.raises(ValueError, match='execució'):
        labeling.read_labels(path, another)
    artifact_path = review_run['folder'] / 'sample.json'
    artifact = json.loads(artifact_path.read_text())
    artifact['turns'][0]['result']['answer'] = 'A changed answer'
    artifact_path.write_text(json.dumps(artifact))
    with pytest.raises(ValueError, match='evidència'):
        labeling.read_labels(path, labeling.load_run(review_run['folder']))


def test_failed_atomic_write_preserves_existing_csv(review_run, tmp_path, monkeypatch):
    path = tmp_path / 'labels.csv'
    labeling.save_label(path, review_run, 'sample:1', 'good', reviewer='AB')
    original = path.read_bytes()

    def fail(*args):
        raise OSError('disk unavailable')

    monkeypatch.setattr(labeling.os, 'replace', fail)
    with pytest.raises(OSError):
        labeling.save_label(path, review_run, 'sample:1', 'bad', 'incomplete', reviewer='AB')
    assert path.read_bytes() == original


def test_concurrent_reviewers_do_not_lose_other_labels(review_run, tmp_path):
    path = tmp_path / 'labels.csv'
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(labeling.save_label, path, review_run, identifier, 'good', reviewer='AB')
                   for identifier in ['sample:1', 'sample:2']]
        for future in futures:
            future.result()
    assert len(labeling.read_labels(path, review_run)) == 2


def test_review_report_requires_human_review_categories_and_pattern_notes():
    rows = {str(i): dict(label='good', failure_category='', notes='') for i in range(15)}
    with pytest.raises(ValueError):
        labeling.review_report({}, 'Observed patterns')
    with pytest.raises(ValueError):
        labeling.review_report(rows, '')
    rows['0'].update(label='bad', failure_category='')
    with pytest.raises(ValueError):
        labeling.review_report(rows, 'Observed patterns')
    rows['0']['failure_category'] = 'wrong_scope'
    rows['1'].update(label='bad', failure_category='incomplete')
    stats = labeling.statistics(rows)
    assert stats['most_common'] == ['incomplete', 'wrong_scope']
    report = labeling.review_report(rows, 'Some answers omit context or select the wrong period.')
    assert '15 responses: 13 good and 2 bad' in report
    assert 'incomplete, wrong_scope' in report
    assert 'Some answers omit context' in report
    assert 'Human review report' in report
    assert '1 response: 1 good and 0 bad' in labeling.review_report(
        {'sample': dict(label='good', failure_category='')}, 'No failures observed in this sample.')


def test_assistant_labels_keep_provenance_and_export_does_not_claim_human_review(review_run, tmp_path):
    path = tmp_path / 'labels.csv'
    labeling.save_label(path, review_run, 'sample:1', 'bad', 'misinterpretation',
                        'Recorded passes are not unique boards.', 'xp', reviewer_type='assistant')
    row = labeling.read_labels(path, review_run)['sample:1']
    assert row['reviewer'] == 'xp' and row['reviewer_type'] == 'assistant'
    rows = {str(i): dict(row) for i in range(15)}
    stats = labeling.statistics(rows)
    assert stats['human_complete'] == 0 and stats['assistant'] == 15
    assert not stats['ready']
    with pytest.raises(ValueError):
        labeling.review_report(rows, 'Confuses recorded passes and unique boards.')
    rows.update({f'human-{i}': dict(row, reviewer_type='human') for i in range(15)})
    report = labeling.review_report(rows, 'Confuses recorded passes and unique boards.')
    assert '15 assistant-reviewed and 15 human-reviewed' in report
    assert 'I manually labeled' not in report
    with pytest.raises(ValueError):
        labeling.save_label(path, review_run, 'sample:2', 'good', reviewer='xp', reviewer_type='unknown')


@pytest.mark.parametrize('status', ['error', 'not_run'])
def test_unanswered_turn_is_visible_and_cannot_be_good(review_run, tmp_path, status):
    artifact_path = review_run['folder'] / 'sample.json'
    artifact = json.loads(artifact_path.read_text())
    if status == 'not_run':
        artifact['turns'].pop()
    else:
        artifact['turns'][1] = dict(turn=2, query='I al febrer?', status='error', error={'message': 'outage'})
    artifact_path.write_text(json.dumps(artifact))
    run = labeling.load_run(review_run['folder'])
    assert run['items'][1]['status'] == status
    with pytest.raises(ValueError):
        labeling.save_label(tmp_path / 'labels.csv', run, 'sample:2', 'good', reviewer='AB')
