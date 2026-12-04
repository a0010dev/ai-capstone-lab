"""Saved-answer judging: no gold leakage, no reporting calls, honest calibration."""
from copy import deepcopy
import json

import pytest
from pydantic import ValidationError
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from evals import judge, labeling
from tests.test_labeling import review_run


@pytest.fixture
def gold_run(review_run, tmp_path):
    path = tmp_path / 'labels.csv'
    contract = review_run['folder'] / 'source_snapshot' / judge.CONTRACT_PATH
    contract.parent.mkdir(parents=True)
    contract.write_text('Independent quality reporting contract')
    manifest_path = review_run['folder'] / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    manifest['config']['hashes'] = {judge.CONTRACT_PATH: judge.sha256(contract.read_bytes())}
    manifest_path.write_text(json.dumps(manifest))
    # Create labels only after the final fixture manifest is frozen.
    run = labeling.load_run(review_run['folder'])
    labeling.save_label(path, run, 'sample:1', 'good', notes='SECRET_REVIEW_NOTE', reviewer='SECRET_REVIEWER')
    labeling.save_label(path, run, 'sample:2', 'bad', 'incomplete', reviewer='SECRET_REVIEWER')
    return run, path


def cases_for(gold_run):
    run, path = gold_run
    return judge.build_cases(run, labeling.read_labels(path, run), judge.read_contract(run))


def test_gold_and_notes_stay_out_of_evidence_and_context_is_preserved(gold_run):
    cases = cases_for(gold_run)
    encoded = json.dumps([c['evidence'] for c in cases])
    assert 'SECRET_REVIEWER' not in encoded and 'SECRET_REVIEW_NOTE' not in encoded
    assert 'human_label' not in encoded and 'failure_category' not in encoded
    assert cases[1]['evidence']['previous_turns'][0]['answer'] == cases[0]['evidence']['answer']


@pytest.mark.parametrize('change', ['missing', 'assistant', 'uncategorized', 'stale'])
def test_incomplete_or_stale_gold_is_rejected(gold_run, change):
    run, path = gold_run
    labels = labeling.read_labels(path, run)
    if change == 'missing':
        labels.pop('sample:2')
    elif change == 'assistant':
        labels['sample:2']['reviewer_type'] = 'assistant'
    elif change == 'uncategorized':
        labels['sample:2']['failure_category'] = ''
    else:
        labels['sample:2']['evidence_hash'] = 'changed'
    with pytest.raises(ValueError):
        judge.build_cases(run, labels, judge.read_contract(run))


def test_changed_frozen_contract_is_rejected(gold_run):
    run, _ = gold_run
    (run['folder'] / 'source_snapshot' / judge.CONTRACT_PATH).write_text('Changed')
    with pytest.raises(ValueError, match='contract'):
        judge.read_contract(run)


def test_unknown_response_selection_is_rejected(gold_run):
    run, path = gold_run
    with pytest.raises(ValueError, match='Unknown'):
        judge.build_cases(run, labeling.read_labels(path, run), judge.read_contract(run), ['unknown:1'])


@pytest.mark.parametrize('label,category', [('good', 'incomplete'), ('bad', None)])
def test_structured_verdict_requires_consistent_category(label, category):
    with pytest.raises(ValidationError):
        judge.Verdict(label=label, failure_category=category, reasoning='A sufficient explanation here.',
                      answer_quotes=[], minor_issues=[])


@pytest.mark.asyncio
async def test_schema_errors_still_retry_and_judge_has_no_operational_tools(gold_run):
    evidence = cases_for(gold_run)[0]['evidence']
    attempts = 0

    async def respond(messages, info):
        nonlocal attempts
        attempts += 1
        assert not info.function_tools  # The judge cannot rerun the reporting agent.
        verdict = dict(label='good', reasoning='The answer gives the requested January figures.',
                       answer_quotes=[evidence['answer']],
                       failure_category='incomplete' if attempts == 1 else None, minor_issues=[])
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, verdict)])

    result = await judge.judge_one(evidence, FunctionModel(respond), judge.DEFAULT_PROMPT.read_text())
    assert attempts == 2
    assert result['verdict']['answer_quotes'] == [evidence['answer']]
    assert result['usage']['estimated_cost_usd'] is None  # Unknown models are not free.


@pytest.mark.parametrize('quotes,statuses', [
    (['Errors: 16'], ['unverified']),
    (['INVENTED_FACT', '  '], ['unverified', 'unverified']),
    (['**Errors:** 16'], ['exact_match']),
    ([], []),
])
@pytest.mark.asyncio
async def test_quote_audit_keeps_verdict_without_model_retries(gold_run, tmp_path, quotes, statuses):
    cases = cases_for(gold_run)[:1]
    cases[0]['evidence']['answer'] = '- **Errors:** 16'
    attempts = 0

    async def respond(messages, info):
        nonlocal attempts
        attempts += 1
        assert not info.function_tools
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, dict(
            reasoning='The reported error count agrees with the supplied evidence.',
            label='good', answer_quotes=quotes, failure_category=None, minor_issues=[]))])

    summary = await judge.evaluate(cases, output=tmp_path, model=FunctionModel(respond),
                                   prompt=judge.DEFAULT_PROMPT.read_text())
    record = json.loads((tmp_path / 'sample-1-repeat1.json').read_text())
    assert attempts == 1
    assert record['verdict']['label'] == 'good' and record['agrees']
    assert record['verdict']['answer_quotes'] == quotes
    assert record['quote_checks'] == [dict(quote=q, status=s) for q, s in zip(quotes, statuses)]
    assert summary['judge_request_errors'] == 0 and summary['accuracy'] == 1
    assert summary['unverified_quotes'] == statuses.count('unverified')
    assert summary['llm_verdicts_with_unverified_quotes'] == int('unverified' in statuses)
    assert record['diagnostic_messages']
    import csv
    with (tmp_path / 'comparison.csv').open() as stream:
        row = next(csv.DictReader(stream))
    assert json.loads(row['quote_checks_json']) == record['quote_checks']


@pytest.mark.asyncio
async def test_saved_evaluation_keeps_disagreements_errors_and_separate_execution_failures(gold_run, tmp_path):
    cases = cases_for(gold_run)
    failure = deepcopy(cases[1])
    failure.update(response_id='failed:1', scenario_id='failed', status='error', human_label='bad')
    failure['evidence']['answer'] = ''
    cases.append(failure)
    calls = []

    async def fake(evidence, model, prompt):
        calls.append(evidence)
        assert 'human_label' not in evidence
        if len(calls) == 2:
            raise RuntimeError('simulated judge outage')
        return dict(verdict=dict(label='bad', reasoning='The requested information is missing.',
                                 failure_category='incomplete', answer_quotes=[], minor_issues=[]),
                    usage=dict(input_tokens=3, output_tokens=2, requests=1, estimated_cost_usd=0.001))

    summary = await judge.evaluate(cases, output=tmp_path, model='test', prompt='test',
                                   concurrency=1, judge_function=fake)
    assert len(calls) == 2
    assert summary['llm_completed'] == summary['judge_request_errors'] == 1
    assert summary['deterministic_execution_errors'] == 1
    assert summary['false_bad'] == 1 and summary['false_good'] == 0
    assert summary['llm_agreement_rate'] == 0
    assert summary['accuracy'] == 0
    assert summary['precision_bad'] == 0
    assert summary['recall_bad'] is None
    assert summary['llm_coverage'] == 0.5
    assert summary['disagreements'][0]['response_id'] == 'sample:1'
    assert (tmp_path / 'sample-2-repeat1.json').exists()
    assert (tmp_path / 'comparison.csv').exists()


def test_schema_places_reasoning_before_label_and_rejects_legacy_field():
    assert list(judge.Verdict.model_json_schema()['properties'])[:2] == ['reasoning', 'label']
    with pytest.raises(ValidationError):
        judge.Verdict(label='good', explanation='Legacy field must not silently pass.',
                      answer_quotes=[], failure_category=None, minor_issues=[])


@pytest.mark.asyncio
async def test_failed_output_validation_saves_provisional_outputs_and_retry_feedback(gold_run, tmp_path):
    async def respond(messages, info):
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, dict(
            reasoning='This inconsistent category exercises schema error diagnostics.',
            label='good', answer_quotes=[],
            failure_category='incomplete', minor_issues=[]))])

    summary = await judge.evaluate(cases_for(gold_run)[:1], output=tmp_path,
                                   model=FunctionModel(respond), prompt=judge.DEFAULT_PROMPT.read_text())
    record = json.loads((tmp_path / 'sample-1-repeat1.json').read_text())
    assert summary['judge_request_errors'] == 1
    assert summary['accuracy'] is None and summary['llm_coverage'] == 0
    assert 'verdict' not in record and 'agrees' not in record
    assert record['error']['type'] == 'UnexpectedModelBehavior'
    parts = [part for message in record['diagnostic_messages'] for part in message['parts']]
    assert sum(part['part_kind'] == 'tool-call' for part in parts) == 3
    assert any(part.get('outcome') == 'retried' and 'Good requires a null category' in str(part['content'])
               for part in parts)
    assert 'SECRET_REVIEW_NOTE' not in json.dumps(record['diagnostic_messages'])


def test_metrics_use_bad_as_positive_and_exclude_failed_requests():
    records = [dict(method='llm', human_label=h, verdict={'label': j}, agrees=h == j,
                    response_id=str(i), repeat=1,
                    usage=dict(input_tokens=0, output_tokens=0, estimated_cost_usd=0))
               for i, (h, j) in enumerate([('bad', 'bad'), ('bad', 'good'),
                                           ('good', 'bad'), ('good', 'good'), ('good', 'good')])]
    records.append(dict(method='llm', error={'type': 'outage'}))
    summary = judge.summarize(records)
    assert summary['accuracy'] == 3 / 5
    assert summary['precision_bad'] == summary['recall_bad'] == 0.5
    assert summary['llm_coverage'] == 5 / 6


def test_snapshot_refuses_overwrite_and_saves_only_label_free_model_inputs(gold_run, tmp_path):
    run, labels = gold_run
    cases = cases_for(gold_run)
    output = tmp_path / 'judge-run'
    original = labels.read_bytes()
    args = dict(model='test', repeats=1, concurrency=2)
    judge.prepare_output(output, run, labels, judge.DEFAULT_PROMPT, cases, **args)
    manifest = json.loads((output / 'manifest.json').read_text())
    assert manifest['executor_version'] == 4
    assert manifest['verdict_schema_version'] == 2
    inputs = (output / 'inputs.json').read_text()
    assert 'SECRET_REVIEW_NOTE' not in inputs and 'human_label' not in inputs
    assert labels.read_bytes() == original
    with pytest.raises(FileExistsError):
        judge.prepare_output(output, run, labels, judge.DEFAULT_PROMPT, cases, **args)


def test_cli_validation_without_credentials(gold_run, monkeypatch, capsys):
    run, path = gold_run
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.setattr('sys.argv', ['judge', '--run', str(run['folder']), '--labels', str(path), '--validate-only'])
    judge.main()
    summary = json.loads(capsys.readouterr().out)
    assert summary['responses'] == summary['planned_llm_calls'] == 2
    assert summary['human_labels'] == {'good': 1, 'bad': 1}


def test_automatic_cases_accept_partial_labels_without_leaking_gold(gold_run):
    run, path = gold_run
    labels = labeling.read_labels(path, run)
    labels.pop('sample:2')
    cases = judge.build_cases(run, labels, judge.read_contract(run), allow_unlabeled=True)
    assert [c['human_label'] for c in cases] == ['good', None]
    assert cases[1]['human_failure_category'] is None
    assert 'SECRET_REVIEW_NOTE' not in json.dumps([c['evidence'] for c in cases])
    labels['sample:1']['evidence_hash'] = 'stale'
    with pytest.raises(ValueError, match='Stale'):
        judge.build_cases(run, labels, judge.read_contract(run), allow_unlabeled=True)


@pytest.mark.parametrize('change', ['assistant', 'uncategorized'])
def test_automatic_mode_does_not_treat_incomplete_or_assistant_labels_as_gold(gold_run, change):
    run, path = gold_run
    labels = labeling.read_labels(path, run)
    labels['sample:2']['reviewer_type' if change == 'assistant' else 'failure_category'] = (
        'assistant' if change == 'assistant' else '')
    cases = judge.build_cases(run, labels, judge.read_contract(run), allow_unlabeled=True)
    assert cases[1]['human_label'] is None


@pytest.mark.asyncio
async def test_automatic_evaluation_judges_unlabeled_answers_and_metrics_only_labeled_subset(gold_run, tmp_path):
    cases = cases_for(gold_run)
    cases[1].update(human_label=None, human_failure_category=None)
    failure = deepcopy(cases[1])
    failure.update(response_id='failure:1', status='error')
    calls = []

    async def fake(evidence, model, prompt):
        calls.append(evidence)
        return dict(verdict=dict(label='bad', failure_category='incomplete',
                                 reasoning='Some requested information is absent.', answer_quotes=[], minor_issues=[]),
                    usage=dict(input_tokens=3, output_tokens=2, requests=1, estimated_cost_usd=0.001))

    summary = await judge.evaluate([*cases, failure], output=tmp_path, model='test', prompt='test',
                                   judge_function=fake)
    assert len(calls) == 2
    assert summary['llm_completed'] == 2
    assert summary['llm_labeled_completed'] == summary['llm_unlabeled_completed'] == 1
    assert summary['accuracy'] == 0 and summary['false_bad'] == 1
    assert summary['recall_bad'] is None
    assert summary['automatic_label_counts'] == {'bad': 2}
    assert [d['response_id'] for d in summary['disagreements']] == ['sample:1']
    unlabeled = json.loads((tmp_path / 'sample-2-repeat1.json').read_text())
    assert unlabeled['agrees'] is None and unlabeled['human_label'] is None
    deterministic = json.loads((tmp_path / 'failure-1-repeat1.json').read_text())
    assert deterministic['verdict']['label'] == 'bad' and deterministic['agrees'] is None
    # With no gold labels, do not report any agreement/accuracy or false counts.
    summary = judge.summarize([unlabeled, deterministic])
    assert summary['accuracy'] is summary['precision_bad'] is summary['recall_bad'] is None
    assert summary['llm_agreements'] == summary['false_good'] == summary['false_bad'] == 0
    assert summary['disagreements'] == []


def test_automatic_snapshot_and_cli_work_without_a_labels_file(gold_run, tmp_path, monkeypatch, capsys):
    run, _ = gold_run
    missing = tmp_path / 'missing-labels.csv'
    cases = judge.build_cases(run, {}, judge.read_contract(run), allow_unlabeled=True)
    output = tmp_path / 'automatic'
    judge.prepare_output(output, run, missing, judge.DEFAULT_PROMPT, cases,
                         model='test', repeats=1, concurrency=2, allow_unlabeled=True)
    manifest = json.loads((output / 'manifest.json').read_text())
    assert manifest['mode'] == 'automatic' and manifest['human_labels'] == {}
    assert manifest['unlabeled_responses'] == 2
    assert not missing.exists()
    assert all(c['human_label'] is None for c in cases)
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.setattr('sys.argv', ['judge', '--run', str(run['folder']), '--labels', str(missing),
                                   '--allow-unlabeled', '--validate-only'])
    judge.main()
    summary = json.loads(capsys.readouterr().out)
    assert summary['responses'] == summary['unlabeled_responses'] == summary['planned_llm_calls'] == 2
    assert summary['human_labels'] == {}
