"""Judge saved quality answers and compare with human labels; never rerun the agent."""
import argparse
import asyncio
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
from time import perf_counter
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_ai import Agent, capture_run_messages
from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_ai.usage import UsageLimits

from evals import labeling
from est_prog.capstone_reporting.cost_tracker import cost_usd
from est_prog.capstone_reporting.models import resolve_model

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROMPT = Path(__file__).with_name('judge_prompt_v2.txt')
EXECUTOR_VERSION = 4
CONTRACT_PATH = 'evals/business_contract.txt'
FailureCategory = Literal['hallucination', 'wrong_scope', 'incorrect_calculation',
                          'misinterpretation', 'incomplete', 'tool_misuse',
                          'instruction_following', 'execution_error', 'other']


class Verdict(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reasoning: str = Field(min_length=20, description='Concise English justification citing decisive evidence before assigning the label.')
    label: Literal['good', 'bad']
    answer_quotes: list[str] = Field(description='Exact substrings from the current final answer; empty for pure omissions.')
    failure_category: FailureCategory | None
    minor_issues: list[str]

    @model_validator(mode='after')
    def consistent_category(self):
        if (self.label == 'good') != (self.failure_category is None):
            raise ValueError('Good requires a null category; Bad requires a failure category')
        return self


def sha256(content):
    return hashlib.sha256(content).hexdigest()


def save(path, payload):
    labeling.atomic_write(path, json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def check_quotes(quotes, answer):
    """Audit raw substrings without changing the verdict or retrying the model."""
    return [dict(quote=quote, status='exact_match' if quote.strip() and quote in answer
                 else 'unverified') for quote in quotes]


def read_contract(run):
    """Use the actual batch contract, not a possibly edited current contract."""
    manifest = json.loads((run['folder'] / 'manifest.json').read_text(encoding='utf-8'))
    path = run['folder'] / 'source_snapshot' / CONTRACT_PATH
    content = path.read_bytes()
    if sha256(content) != manifest['config']['hashes'][CONTRACT_PATH]:
        raise ValueError('Frozen business contract differs from the batch manifest')
    return content.decode('utf-8')


def build_cases(run, labels, contract, selected=None, *, allow_unlabeled=False):
    """Separate gold/notes from the exact evidence sent to the model."""
    selected = set(selected or [])
    known = {item['response_id'] for item in run['items']}
    if selected - known:
        raise ValueError('Unknown response IDs: ' + ', '.join(sorted(selected - known)))
    cases = []
    for item in run['items']:
        identifier = item['response_id']
        if selected and identifier not in selected:
            continue
        if item['status'] == 'not_run':
            if selected:
                raise ValueError(f'Unexecuted turn cannot be judged: {identifier}')
            continue
        gold = labels.get(identifier)
        if gold and (gold['evidence_hash'] != item['evidence_hash'] or gold['run_id'] != run['run_id']):
            raise ValueError(f'Stale label evidence: {identifier}')
        usable_gold = (gold is not None and gold['reviewer_type'] == 'human'
                       and gold['label'] in {'good', 'bad'}
                       and (gold['label'] != 'bad' or bool(gold['failure_category'])))
        if not usable_gold and not allow_unlabeled:
            raise ValueError(f'Complete human review required: {identifier}')
        if usable_gold and item['status'] == 'error' and gold['label'] != 'bad':
            raise ValueError(f'An execution error cannot have a Good label: {identifier}')
        evidence = dict(question=item['query'], answer=item['answer'], tool_calls=item['tool_calls'],
                        previous_turns=item['context'], reference_date=item['reference_date'],
                        reporting_contract=contract,
                        scenario_guidance=item['expected_behavior'])
        cases.append(dict(response_id=identifier, scenario_id=item['scenario_id'],
                          evidence_hash=item['evidence_hash'], status=item['status'], evidence=evidence,
                          human_label=gold['label'] if usable_gold else None,
                          human_failure_category=gold['failure_category'] if usable_gold else None))
    if not cases:
        raise ValueError('No attempted responses selected')
    return cases


async def judge_one(evidence, model, prompt):
    runtime_model = resolve_model(model)
    settings = {'openai_store': False, 'timeout': 60.0}
    if runtime_model.model_name == 'gpt-4o-mini':
        settings['temperature'] = 0
    judge = Agent(runtime_model, instructions=prompt, output_type=Verdict,
                  retries={'tools': 0, 'output': 2}, model_settings=settings,
                  name='quality_answer_judge')

    async with judge:
        response = await judge.run(json.dumps(evidence, ensure_ascii=False),
                                   usage_limits=UsageLimits(request_limit=3))
    usage = response.usage
    name = model if isinstance(model, str) else runtime_model.model_name
    return dict(verdict=response.output.model_dump(),
                usage=dict(input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                           requests=usage.requests,
                           estimated_cost_usd=cost_usd(name, usage.input_tokens, usage.output_tokens)))


def summarize(records):
    llm = [r for r in records if r['method'] == 'llm' and 'verdict' in r]
    labeled = [r for r in llm if r.get('human_label') in {'good', 'bad'}]
    confusion = {human: {judge: 0 for judge in ('good', 'bad')} for human in ('good', 'bad')}
    for record in labeled:
        confusion[record['human_label']][record['verdict']['label']] += 1
    usages = [r['usage'] for r in llm]
    tp, fp = confusion['bad']['bad'], confusion['good']['bad']
    fn = confusion['bad']['good']
    agreements = sum(r['agrees'] for r in labeled)
    accuracy = agreements / len(labeled) if labeled else None
    return dict(total=len(records), llm_completed=len(llm),
                llm_labeled_completed=len(labeled), llm_unlabeled_completed=len(llm) - len(labeled),
                automatic_label_counts=dict(Counter(r['verdict']['label'] for r in llm)),
                deterministic_execution_errors=sum(r['method'] == 'execution_status' for r in records),
                judge_request_errors=sum('error' in r for r in records),
                llm_agreements=agreements,
                llm_agreement_rate=accuracy,
                accuracy=accuracy,
                precision_bad=tp / (tp + fp) if tp + fp else None,
                recall_bad=tp / (tp + fn) if tp + fn else None,
                metric_scope='Alignment metrics use only valid LLM verdicts with available human labels; unlabeled answers, judge errors and deterministic execution failures are excluded. Bad is positive. Undefined ratios are null.',
                llm_coverage=len(llm) / sum(r['method'] == 'llm' for r in records)
                if any(r['method'] == 'llm' for r in records) else None,
                confusion_matrix=confusion,
                false_good=confusion['bad']['good'], false_bad=confusion['good']['bad'],
                unverified_quotes=sum(q['status'] == 'unverified' for r in llm
                                      for q in r.get('quote_checks', [])),
                llm_verdicts_with_unverified_quotes=sum(
                    any(q['status'] == 'unverified' for q in r.get('quote_checks', [])) for r in llm),
                disagreements=[dict(response_id=r['response_id'], repeat=r['repeat'],
                                    human_label=r['human_label'], judge_label=r['verdict']['label'])
                               for r in records if 'verdict' in r and r.get('agrees') is False],
                input_tokens=sum(u['input_tokens'] for u in usages),
                output_tokens=sum(u['output_tokens'] for u in usages),
                estimated_cost_usd=sum(u['estimated_cost_usd'] for u in usages)
                if all(u['estimated_cost_usd'] is not None for u in usages) else None,
                cost_note='Repository estimates for completed judge calls only; failures may incur additional usage.',
                scope='Automatic evaluation; alignment on the available human-labeled subset only, which may include inherited labels. Not held-out judge accuracy or overall human agent quality. Repetitions are not independent cases.')


async def evaluate(cases, *, output, model, prompt, repeats=1, concurrency=2, judge_function=None):
    if repeats < 1 or concurrency < 1:
        raise ValueError('repeats and concurrency must be positive')
    judge_function = judge_function or judge_one
    semaphore = asyncio.Semaphore(concurrency)

    async def assess(case, repeat):
        record = dict(response_id=case['response_id'], repeat=repeat, evidence_hash=case['evidence_hash'],
                      human_label=case['human_label'], human_failure_category=case['human_failure_category'],
                      method='execution_status' if case['status'] == 'error' else 'llm')
        timer = perf_counter()
        if record['method'] == 'execution_status':
            record['verdict'] = dict(label='bad', failure_category='execution_error', answer_quotes=[],
                                     reasoning='No validated final answer was collected because execution failed.', minor_issues=[])
        else:
            async with semaphore:
                with capture_run_messages() as messages:
                    try:
                        record.update(await judge_function(case['evidence'], model, prompt))
                    except Exception as exc:
                        record['error'] = dict(type=type(exc).__name__, message=str(exc))
                record['diagnostic_messages'] = ModelMessagesTypeAdapter.dump_python(messages, mode='json')
        record['elapsed_seconds'] = perf_counter() - timer
        if 'verdict' in record:
            record['quote_checks'] = check_quotes(record['verdict']['answer_quotes'], case['evidence']['answer'])
            record['agrees'] = (record['verdict']['label'] == case['human_label']
                                if case['human_label'] is not None else None)
        save(output / f"{case['response_id'].replace(':', '-')}-repeat{repeat}.json", record)
        print(case['response_id'], repeat, record.get('verdict', {}).get('label', 'ERROR'), flush=True)
        return record

    # There is only one observed execution failure, however many LLM repetitions.
    records = await asyncio.gather(*(assess(case, repeat) for case in cases
        for repeat in range(1, (1 if case['status'] == 'error' else repeats) + 1)))
    summary = summarize(records)
    save(output / 'summary.json', summary)
    fields = ['response_id', 'repeat', 'method', 'human_label', 'judge_label', 'agrees',
              'failure_category', 'reasoning', 'answer_quotes_json', 'quote_checks_json',
              'minor_issues_json', 'error_json']
    with (output / 'comparison.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for r in records:
            verdict = r.get('verdict', {})
            writer.writerow(dict(response_id=r['response_id'], repeat=r['repeat'], method=r['method'],
                human_label=r['human_label'], judge_label=verdict.get('label', ''), agrees=r.get('agrees', ''),
                failure_category=verdict.get('failure_category') or '', reasoning=verdict.get('reasoning', ''),
                answer_quotes_json=json.dumps(verdict.get('answer_quotes', []), ensure_ascii=False),
                quote_checks_json=json.dumps(r.get('quote_checks', []), ensure_ascii=False),
                minor_issues_json=json.dumps(verdict.get('minor_issues', []), ensure_ascii=False),
                error_json=json.dumps(r.get('error'), ensure_ascii=False)))
    return summary


def prepare_output(output, run, labels_path, prompt_path, cases, *, model, repeats, concurrency, allow_unlabeled=False):
    """A new experiment only; preserve sources and exact judge inputs."""
    output = Path(output)
    prompt = Path(prompt_path).read_text(encoding='utf-8')
    if not prompt.strip():
        raise ValueError('Judge prompt is empty')
    paths = [Path(prompt_path), run['folder'] / 'manifest.json',
             run['folder'] / 'scenarios.csv', run['folder'] / 'scenario_reference.csv',
             run['folder'] / 'source_snapshot' / CONTRACT_PATH,
             Path(__file__), Path(labeling.__file__), ROOT / 'est_prog/capstone_reporting/models.py',
             ROOT / 'est_prog/capstone_reporting/cost_tracker.py', ROOT / 'pyproject.toml', ROOT / 'uv.lock']
    if Path(labels_path).exists():
        paths.append(Path(labels_path))
    paths += [run['folder'] / (sid + '.json') for sid in sorted({c['scenario_id'] for c in cases})]
    output.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for index, path in enumerate(paths):
        content = path.read_bytes()
        hashes[path.resolve().as_posix()] = sha256(content)
        destination = output / 'source_snapshot' / f'{index:03d}-{path.name}'
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
    save(output / 'manifest.json', dict(created_at=datetime.now(timezone.utc).isoformat(),
        executor_version=EXECUTOR_VERSION, verdict_schema_version=2,
        run_id=run['run_id'], model=model, repeats=repeats, concurrency=concurrency,
        mode='automatic' if allow_unlabeled else 'calibration',
        response_ids=[c['response_id'] for c in cases],
        human_labels=dict(Counter(c['human_label'] for c in cases if c['human_label'] is not None)),
        unlabeled_responses=sum(c['human_label'] is None for c in cases),
        python=platform.python_version(), packages={p: version(p) for p in ('pydantic-ai-slim', 'openai')},
        source_sha256=hashes, scope='Development calibration; no held-out accuracy claim.',
        gold_provenance='Available human labels, possibly inherited by user instruction. Missing or incomplete/assistant labels are not gold in automatic mode. Notes and labels excluded from judge inputs. No labels are written.'))
    (output / 'prompt.txt').write_text(prompt, encoding='utf-8')
    (output / 'contract.txt').write_text(cases[0]['evidence']['reporting_contract'], encoding='utf-8')
    save(output / 'inputs.json', [dict(response_id=c['response_id'], evidence=c['evidence']) for c in cases if c['status'] == 'completed'])
    return prompt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, default=labeling.DEFAULT_RUN)
    parser.add_argument('--labels', type=Path)
    parser.add_argument('--prompt', type=Path, default=DEFAULT_PROMPT)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--model')
    parser.add_argument('--response-id', action='append', default=[])
    parser.add_argument('--repeats', type=int, default=1)
    parser.add_argument('--concurrency', type=int, default=2)
    parser.add_argument('--allow-unlabeled', action='store_true',
                        help='Evaluate attempted answers without requiring human labels; alignment uses only available complete human labels.')
    parser.add_argument('--validate-only', action='store_true')
    args = parser.parse_args()
    try:
        if args.repeats < 1 or args.concurrency < 1:
            raise ValueError('repeats and concurrency must be positive')
        run = labeling.load_run(args.run)
        labels_path = args.labels or labeling.default_label_path(run)
        labels = labeling.read_labels(labels_path, run)
        cases = build_cases(run, labels, read_contract(run), args.response_id, allow_unlabeled=args.allow_unlabeled)
        if not args.prompt.read_text(encoding='utf-8').strip():
            raise ValueError('Judge prompt is empty')
        if args.validate_only:
            print(json.dumps(dict(responses=len(cases),
                human_labels=dict(Counter(c['human_label'] for c in cases if c['human_label'] is not None)),
                unlabeled_responses=sum(c['human_label'] is None for c in cases),
                planned_llm_calls=sum(c['status'] == 'completed' for c in cases) * args.repeats,
                execution_errors=sum(c['status'] == 'error' for c in cases)), indent=2))
            return
        if args.output is None:
            raise ValueError('--output is required')
        load_dotenv(ROOT / '.env')
        if not os.getenv('OPENAI_API_KEY'):
            raise ValueError('OPENAI_API_KEY is required for real judge calls')
        model = args.model or os.getenv('OPENAI_JUDGE_MODEL', 'gpt-4o-mini')
        prompt = prepare_output(args.output, run, labels_path, args.prompt, cases,
                                model=model, repeats=args.repeats, concurrency=args.concurrency,
                                allow_unlabeled=args.allow_unlabeled)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    summary = asyncio.run(evaluate(cases, output=args.output, model=model, prompt=prompt,
                                  repeats=args.repeats, concurrency=args.concurrency))
    print(json.dumps(summary, indent=2))
    raise SystemExit(1 if summary['judge_request_errors'] else 0)


if __name__ == '__main__':
    main()
