"""Collection preserves failures and conversation context without leaking rubrics."""
import asyncio
from collections import Counter
from copy import deepcopy
import csv
import json
from unittest.mock import AsyncMock

import pytest

from evals import scenario_batch as batch


def write_csv(path, rows):
    with path.open('w', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_submission_has_50_distinct_scenarios_in_all_five_categories():
    scenarios = batch.load_scenarios(batch.DEFAULT_SCENARIOS)
    assert len(scenarios) == len({s['scenario_id'] for s in scenarios}) == 50
    assert len({tuple(s['queries']) for s in scenarios}) == 50
    assert Counter(s['category'] for s in scenarios) == {'happy_path': 16, 'varied_phrasing': 8, 'edge_case': 10, 'out_of_scope': 6, 'breaking': 10}
    assert sum(len(s['queries']) for s in scenarios) == 54


@pytest.mark.parametrize('field,value', [
    ('scenario_id', '../outside'), ('category', 'unknown'),
    ('followups_json', '"not a list"'), ('query', ''), ('reference_date', '2026-02-30'),
])
def test_invalid_csv_is_rejected_before_collection(tmp_path, field, value):
    row = batch.load_scenarios(batch.DEFAULT_SCENARIOS)[0]
    row.pop('queries')
    row[field] = value
    path = tmp_path / 'invalid.csv'
    with path.open('w', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    with pytest.raises(ValueError):
        batch.load_scenarios(batch.DEFAULT_SCENARIOS, path)


def test_output_refuses_overwrite_and_resume_checks_config_and_snapshot(tmp_path):
    output = tmp_path / 'run'
    config = batch.configuration(batch.DEFAULT_SCENARIOS, 'test', 2)
    batch.prepare_output(output, batch.DEFAULT_SCENARIOS, config)
    with pytest.raises(FileExistsError):
        batch.prepare_output(output, batch.DEFAULT_SCENARIOS, config)
    batch.prepare_output(output, batch.DEFAULT_SCENARIOS, config, resume=True)
    with pytest.raises(ValueError, match='identical'):
        batch.prepare_output(output, batch.DEFAULT_SCENARIOS, dict(config, model='changed'), resume=True)
    (output / 'scenarios.csv').write_text('modified')
    with pytest.raises(ValueError, match='snapshot'):
        batch.prepare_output(output, batch.DEFAULT_SCENARIOS, config, resume=True)


def result(query, history):
    return dict(answer='Answer: ' + query, model='test', tool_calls=[],
                message_history=[*(history or []), dict(role='user', content=query)],
                usage=dict(input_tokens=3, output_tokens=2, estimated_cost_usd=0.0))


@pytest.mark.asyncio
async def test_batch_isolates_histories_keeps_errors_and_does_not_replay(tmp_path, monkeypatch):
    scenarios = deepcopy(batch.load_scenarios(batch.DEFAULT_SCENARIOS)[:3])
    scenarios[0]['queries'] = ['first', 'followup']
    scenarios[1]['queries'] = ['fails', 'must not run']
    scenarios[2]['queries'] = ['separate']
    calls = []

    async def agent(query, *, model, today, max_rounds, message_history, on_event):
        assert model == 'test' and max_rounds == 16 and today == '2026-04-15'
        assert query in {'first', 'followup', 'fails', 'separate'}  # No rubric or metadata.
        calls.append(query)
        if query == 'followup':
            assert message_history == [dict(role='user', content='first')]
        else:
            assert message_history is None
        if query == 'fails':
            raise RuntimeError('simulated outage')
        await on_event(dict(type='text_delta', delta='Answer'))
        return result(query, message_history)

    monkeypatch.setattr(batch, 'run_quality_agent', agent)
    config = dict(model='test', concurrency=2)
    first = await batch.collect_batch(scenarios, config, tmp_path)
    await batch.collect_batch(scenarios, config, tmp_path)
    assert len(calls) == 4
    assert first['completed_scenarios'] == 2
    assert first['completed_turns'] == 3
    assert first['error_turns'] == first['not_run_turns'] == 1
    assert 'passed' not in first and first['quality_evaluation'].startswith('pending')
    with (tmp_path / 'results.csv').open(newline='') as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 5
    assert rows[2]['status'] == 'error' and 'simulated outage' in rows[2]['error_json']
    assert rows[3]['status'] == 'not_run' and rows[3]['answer'] == ''


@pytest.mark.asyncio
async def test_interrupted_followup_resumes_from_saved_first_answer(tmp_path, monkeypatch):
    scenario = deepcopy(batch.load_scenarios(batch.DEFAULT_SCENARIOS)[0])
    scenario['queries'] = ['first', 'second']
    interrupted = False
    calls = []

    async def agent(query, *, message_history, **kwargs):
        nonlocal interrupted
        calls.append(query)
        if query == 'second' and not interrupted:
            interrupted = True
            raise asyncio.CancelledError()
        if query == 'second':
            assert message_history == [dict(role='user', content='first')]
        return result(query, message_history)

    monkeypatch.setattr(batch, 'run_quality_agent', agent)
    config = dict(model='test')
    with pytest.raises(asyncio.CancelledError):
        await batch.run_scenario(scenario, config, tmp_path)
    checkpoint = json.loads((tmp_path / (scenario['scenario_id'] + '.json')).read_text())
    assert len(checkpoint['turns']) == 1
    finished = await batch.run_scenario(scenario, config, tmp_path)
    assert calls == ['first', 'second', 'second']
    assert len(finished['turns']) == 2


@pytest.mark.parametrize('question', ['[]', '["first", 42]', '["first", ""]', '[invalid'])
def test_invalid_conversation_cells_are_rejected(tmp_path, question):
    with batch.DEFAULT_SCENARIOS.open(newline='') as file:
        rows = list(csv.DictReader(file))
    rows[0]['question'] = question
    path = tmp_path / 'scenarios.csv'
    write_csv(path, rows)
    with pytest.raises(ValueError):
        batch.load_scenarios(path)


def test_stale_companion_is_rejected_before_any_collection(tmp_path):
    with batch.DEFAULT_REFERENCE.open(newline='') as file:
        rows = list(csv.DictReader(file))
    rows[0]['query'] = 'A changed prompt with the same ID'
    path = tmp_path / 'reference.csv'
    write_csv(path, rows)
    with pytest.raises(ValueError, match='do not match'):
        batch.load_scenarios(batch.DEFAULT_SCENARIOS, path)


@pytest.mark.parametrize('snapshot', ['scenario_reference.csv', 'source_snapshot/data/manufacturing_cases.json'])
def test_resume_rejects_modified_frozen_reference_or_data(tmp_path, snapshot):
    config = batch.configuration(batch.DEFAULT_SCENARIOS, 'test', 2)
    output = tmp_path / 'run'
    batch.prepare_output(output, batch.DEFAULT_SCENARIOS, config)
    (output / snapshot).write_text('modified')
    with pytest.raises(ValueError, match='snapshot'):
        batch.prepare_output(output, batch.DEFAULT_SCENARIOS, config, resume=True)


def test_reference_change_invalidates_resume_configuration(tmp_path):
    reference = tmp_path / 'reference.csv'
    reference.write_bytes(batch.DEFAULT_REFERENCE.read_bytes())
    config = batch.configuration(batch.DEFAULT_SCENARIOS, 'test', 2, reference)
    output = tmp_path / 'run'
    batch.prepare_output(output, batch.DEFAULT_SCENARIOS, config, reference_path=reference)
    reference.write_text(reference.read_text().replace('human_review_pending', 'reviewed'))
    changed = batch.configuration(batch.DEFAULT_SCENARIOS, 'test', 2, reference)
    with pytest.raises(ValueError, match='identical'):
        batch.prepare_output(output, batch.DEFAULT_SCENARIOS, changed, resume=True, reference_path=reference)


@pytest.mark.asyncio
async def test_error_export_keeps_streamed_tools_and_review_reference(tmp_path, monkeypatch):
    scenario = deepcopy(batch.load_scenarios()[0])
    scenario['queries'] = ['fails', 'must not run']
    completed_call = dict(name='analyze_quality', arguments='{}', result={'dataset_id': 'test'})
    partial_history = [{'kind': 'request', 'parts': []}]

    async def agent(query, *, on_event, **kwargs):
        await on_event(dict(type='tool_start', call_id='first', name='analyze_quality', arguments='{}'))
        await on_event(dict(type='tool_end', call_id='first', call=completed_call))
        await on_event(dict(type='tool_start', call_id='unfinished', name='get_quality_evidence', arguments='{}'))
        error = RuntimeError('interrupted request')
        error.message_history = partial_history
        raise error

    mock = AsyncMock(side_effect=agent)
    monkeypatch.setattr(batch, 'run_quality_agent', mock)
    summary = await batch.collect_batch([scenario], dict(model='test', concurrency=1), tmp_path)
    with (tmp_path / 'results.csv').open(newline='') as file:
        rows = list(csv.DictReader(file))
    assert rows[0]['expected_behavior'] == scenario['expected_behavior']
    assert rows[0]['reference_case'] == scenario['reference_case']
    assert rows[0]['provenance'] == scenario['provenance']
    assert rows[0]['model'] == 'test'
    tools = json.loads(rows[0]['tool_calls_json'])
    assert tools[0] == completed_call
    assert tools[1]['name'] == 'get_quality_evidence' and tools[1]['result'] is None
    artifact = json.loads((tmp_path / rows[0]['artifact_file']).read_text())
    assert artifact['turns'][0]['message_history'] == partial_history
    assert summary['error_turns'] == summary['not_run_turns'] == 1
    mock.assert_awaited_once()


def test_cli_validation_needs_no_credentials_or_model_calls(monkeypatch, capsys):
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    mock = AsyncMock()
    monkeypatch.setattr(batch, 'run_quality_agent', mock)
    monkeypatch.setattr('sys.argv', ['scenario_batch', '--validate-only'])
    batch.main()
    report = json.loads(capsys.readouterr().out)
    assert report['scenarios'] == 50 and report['turns'] == 54
    mock.assert_not_called()
