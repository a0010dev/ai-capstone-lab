"""Collect real-agent responses to CSV scenarios, without a judge or quality score."""
import argparse
import asyncio
from collections import Counter
import csv
from datetime import date, datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import re
from time import perf_counter

from dotenv import load_dotenv

from est_prog.capstone_reporting.quality_agent import run_quality_agent
from est_prog.capstone_reporting.monitoring import configure_monitoring

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCENARIOS = ROOT / 'evals/scenarios.csv'
DEFAULT_REFERENCE = ROOT / 'evals/scenario_reference.csv'
CATEGORIES = {'happy_path', 'varied_phrasing', 'edge_case', 'out_of_scope', 'breaking'}
SCENARIO_COLUMNS = {'question', 'category', 'type'}
REFERENCE_COLUMNS = {'scenario_id', 'category', 'use_case', 'query', 'followups_json',
                     'reference_date', 'expected_behavior', 'reference_case', 'provenance'}


def _read_csv(path, columns):
    with Path(path).open(encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        if set(reader.fieldnames or []) != columns or len(reader.fieldnames) != len(columns):
            raise ValueError(f'Unexpected CSV columns: {path}')
        rows = list(reader)
    if not rows:
        raise ValueError(f'CSV is empty: {path}')
    if any(None in row or any(value is None for value in row.values()) for row in rows):
        raise ValueError(f'Malformed CSV row: {path}')
    return rows


def load_scenarios(path=DEFAULT_SCENARIOS, reference_path=DEFAULT_REFERENCE):
    """Join prompts to review metadata; reject stale or mismatched companions."""
    prompts = _read_csv(path, SCENARIO_COLUMNS)
    rows = _read_csv(reference_path, REFERENCE_COLUMNS)
    if len(prompts) != len(rows):
        raise ValueError('Scenario and reference CSV row counts differ')
    seen = set()
    seen_queries = set()
    for prompt, row in zip(prompts, rows, strict=True):
        identifier = row['scenario_id']
        if not re.fullmatch(r'[a-z0-9_]+', identifier) or identifier in seen:
            raise ValueError(f'Invalid or duplicate scenario ID: {identifier}')
        seen.add(identifier)
        if row['category'] not in CATEGORIES:
            raise ValueError(f'Unknown category: {row["category"]}')
        for field in ('query', 'use_case', 'expected_behavior', 'reference_case', 'provenance'):
            if not row[field].strip():
                raise ValueError(f'{identifier}: empty {field}')
        if date.fromisoformat(row['reference_date']).isoformat() != row['reference_date']:
            raise ValueError(f'{identifier}: reference date must use YYYY-MM-DD')
        followups = json.loads(row['followups_json'])
        if not isinstance(followups, list) or any(not isinstance(q, str) or not q.strip() for q in followups):
            raise ValueError(f'{identifier}: followups must be a list of nonempty strings')
        row['queries'] = [row['query'], *followups]
        question = prompt['question']
        queries = json.loads(question) if question.lstrip().startswith('[') else [question]
        if (not isinstance(queries, list) or not queries
                or any(not isinstance(q, str) or not q.strip() for q in queries)):
            raise ValueError(f'{identifier}: question must be text or a nonempty JSON array of prompts')
        if (queries != row['queries'] or prompt['type'] != row['category']
                or prompt['category'] != row['use_case']):
            raise ValueError(f'{identifier}: scenario and reference CSV do not match')
        if tuple(queries) in seen_queries:
            raise ValueError(f'{identifier}: duplicate conversation')
        seen_queries.add(tuple(queries))
    return rows


def save_json(path, payload):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                         encoding='utf-8')
    temporary.replace(path)


def configuration(scenarios_path, model, concurrency, reference_path=DEFAULT_REFERENCE):
    if concurrency < 1:
        raise ValueError('concurrency must be positive')
    paths = [ROOT / 'uv.lock', ROOT / 'pyproject.toml', ROOT / 'evals/business_contract.txt',
             *(ROOT / 'data' / name for name in ('manufacturing_cases.json', 'defect_catalog.json', 'quality_documents.json')),
             *(ROOT / 'evaluations/quality_reporting' / name for name in ('expected_results.json', 'agent_scenarios.json')),
             Path(__file__), ROOT / 'evals/__init__.py',
             *sorted((ROOT / 'est_prog/capstone_reporting').glob('*.py'))]
    return dict(schema_version=2, model=model, concurrency=concurrency, backend='quality-v1', max_rounds=16,
                scenarios_sha256=hashlib.sha256(Path(scenarios_path).read_bytes()).hexdigest(),
                reference_sha256=hashlib.sha256(Path(reference_path).read_bytes()).hexdigest(),
                hashes={p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
                python=platform.python_version(),
                packages={p: version(p) for p in ('pydantic-ai-slim', 'openai', 'logfire')})


def prepare_output(output, scenarios_path, config, resume=False, reference_path=DEFAULT_REFERENCE):
    output = Path(output)
    inputs = {'scenarios.csv': (Path(scenarios_path), config['scenarios_sha256']),
              'scenario_reference.csv': (Path(reference_path), config['reference_sha256'])}
    for source, digest in inputs.values():
        if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
            raise ValueError('Input CSV changed after configuration was recorded')
    manifest = output / 'manifest.json'
    if resume:
        if not manifest.exists() or json.loads(manifest.read_text(encoding='utf-8'))['config'] != config:
            raise ValueError('Resume requires identical scenarios, code, model and configuration')
        snapshot = output / 'scenarios.csv'
        if not snapshot.exists() or hashlib.sha256(snapshot.read_bytes()).hexdigest() != config['scenarios_sha256']:
            raise ValueError('Saved scenario snapshot differs from the manifest')
        reference = output / 'scenario_reference.csv'
        if not reference.exists() or hashlib.sha256(reference.read_bytes()).hexdigest() != config['reference_sha256']:
            raise ValueError('Saved reference snapshot differs from the manifest')
        for name, digest in config['hashes'].items():
            source = output / 'source_snapshot' / name
            if not source.exists() or hashlib.sha256(source.read_bytes()).hexdigest() != digest:
                raise ValueError(f'Saved source snapshot differs from the manifest: {name}')
    else:
        output.mkdir(parents=True, exist_ok=False)
        for name, (source, _) in inputs.items():
            (output / name).write_bytes(source.read_bytes())
        for name, digest in config['hashes'].items():
            content = (ROOT / name).read_bytes()
            if hashlib.sha256(content).hexdigest() != digest:
                raise ValueError(f'Source changed while preparing snapshot: {name}')
            frozen = output / 'source_snapshot' / name
            frozen.parent.mkdir(parents=True, exist_ok=True)
            frozen.write_bytes(content)
        save_json(manifest, dict(created_at=datetime.now(timezone.utc).isoformat(), config=config,
                                 purpose='Question 1: batch collection, no quality verdicts',
                                 human_review='pending', judge_used=False,
                                 provenance='Assistant-designed scenarios; human review pending.'))


async def run_scenario(scenario, config, output):
    path = output / (scenario['scenario_id'] + '.json')
    artifact = json.loads(path.read_text(encoding='utf-8')) if path.exists() else dict(
        scenario_id=scenario['scenario_id'], category=scenario['category'],
        use_case=scenario['use_case'], reference_date=scenario['reference_date'],
        expected_behavior=scenario['expected_behavior'], reference_case=scenario['reference_case'],
        provenance=scenario['provenance'], turns=[])
    if (artifact.get('scenario_id') != scenario['scenario_id']
            or artifact.get('category') != scenario['category']
            or len(artifact['turns']) > len(scenario['queries'])):
        raise ValueError('Checkpoint does not match scenario')
    history = None
    for index, query in enumerate(scenario['queries']):
        if index < len(artifact['turns']):
            recorded = artifact['turns'][index]
            if recorded['query'] != query or recorded['turn'] != index + 1:
                raise ValueError('Checkpoint query does not match scenario')
            if recorded['status'] == 'error':
                break  # Preserve failed runs; a new attempt belongs in a new directory.
            if recorded['status'] != 'completed':
                raise ValueError('Unknown checkpoint turn status')
            history = recorded['result']['message_history']
            continue
        started = datetime.now(timezone.utc)
        timer = perf_counter()
        recorded = dict(turn=index + 1, query=query, started_at=started.isoformat(), model=config['model'])
        events = Counter()
        calls = {}

        async def collect(event):
            events[event['type']] += 1
            if event['type'] == 'tool_start':
                calls[event['call_id']] = dict(name=event['name'], arguments=event['arguments'], result=None)
            elif event['type'] == 'tool_end':
                calls[event['call_id']] = event['call']

        try:
            # Only user messages and prior agent history enter the model.
            # Category, expected_behavior and reference_case are evaluator metadata.
            result = await run_quality_agent(query, model=config['model'],
                                             today=scenario['reference_date'],
                                             max_rounds=config.get('max_rounds', 16),
                                             message_history=history, on_event=collect)
            recorded.update(status='completed', result=result)
            history = result['message_history']
        except Exception as exc:
            partial = list(calls.values()) or getattr(exc, 'tool_calls', [])
            recorded.update(status='error', error=dict(type=type(exc).__name__, message=str(exc)),
                            tool_calls=partial, message_history=getattr(exc, 'message_history', []))
        recorded.update(elapsed_seconds=perf_counter() - timer,
                        finished_at=datetime.now(timezone.utc).isoformat(),
                        streaming_event_counts=dict(events))
        artifact['turns'].append(recorded)
        save_json(path, artifact)
        print(f'{scenario["scenario_id"]}/{index + 1}: {recorded["status"]}', flush=True)
        if recorded['status'] == 'error':
            break  # Follow-ups cannot use an invented assistant response/history.
    return artifact


def export_results(scenarios, artifacts, output):
    rows = []
    for scenario, artifact in zip(scenarios, artifacts, strict=True):
        for index, query in enumerate(scenario['queries']):
            turn = artifact['turns'][index] if index < len(artifact['turns']) else {}
            result = turn.get('result', {})
            usage = result.get('usage', {})
            rows.append(dict(
                scenario_id=scenario['scenario_id'], category=scenario['category'],
                use_case=scenario['use_case'], turn=index + 1, query=query,
                expected_behavior=scenario['expected_behavior'],
                reference_case=scenario['reference_case'], provenance=scenario['provenance'],
                status=turn.get('status', 'not_run'), answer=result.get('answer', ''),
                tool_calls_json=json.dumps(result.get('tool_calls', turn.get('tool_calls', [])), ensure_ascii=False),
                reference_date=scenario['reference_date'], model=result.get('model', turn.get('model', '')),
                trace_id=result.get('trace_id', ''), artifact_file=scenario['scenario_id'] + '.json',
                elapsed_seconds=turn.get('elapsed_seconds', ''),
                input_tokens=usage.get('input_tokens', ''), output_tokens=usage.get('output_tokens', ''),
                estimated_cost_usd=usage.get('estimated_cost_usd'),
                error_json=json.dumps(turn.get('error'), ensure_ascii=False),
            ))
    temporary = output / 'results.csv.tmp'
    with temporary.open('w', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(output / 'results.csv')
    completed = [r for r in rows if r['status'] == 'completed']
    summary = dict(
        total_scenarios=len(scenarios), total_turns=len(rows),
        scenarios_by_category=dict(Counter(s['category'] for s in scenarios)),
        completed_scenarios=sum(all(r['status'] == 'completed' for r in rows
                                    if r['scenario_id'] == s['scenario_id']) for s in scenarios),
        attempted_turns=sum(r['status'] != 'not_run' for r in rows),
        completed_turns=len(completed), error_turns=sum(r['status'] == 'error' for r in rows),
        not_run_turns=sum(r['status'] == 'not_run' for r in rows),
        input_tokens=sum(r['input_tokens'] for r in completed),
        output_tokens=sum(r['output_tokens'] for r in completed),
        estimated_cost_usd=(sum(r['estimated_cost_usd'] for r in completed)
                            if all(r['estimated_cost_usd'] is not None for r in completed) else None),
        cost_note='Repository estimates for completed turns only; failed attempts may incur additional cost.',
        quality_evaluation='pending; completed means a response was collected, not that it was correct',
        finished_at=datetime.now(timezone.utc).isoformat(),
    )
    save_json(output / 'summary.json', summary)
    return summary


async def collect_batch(scenarios, config, output):
    semaphore = asyncio.Semaphore(config['concurrency'])

    async def bounded(scenario):
        async with semaphore:
            return await run_scenario(scenario, config, output)

    artifacts = await asyncio.gather(*(bounded(s) for s in scenarios))
    return export_results(scenarios, artifacts, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenarios', type=Path, default=DEFAULT_SCENARIOS)
    parser.add_argument('--references', type=Path, default=DEFAULT_REFERENCE)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--model')
    parser.add_argument('--concurrency', type=int, default=2)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--validate-only', action='store_true', help='Validate CSV without any API calls.')
    args = parser.parse_args()
    try:
        scenarios = load_scenarios(args.scenarios, args.references)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.concurrency < 1:
        parser.error('concurrency must be positive')
    if args.validate_only:
        print(json.dumps(dict(scenarios=len(scenarios), turns=sum(len(s['queries']) for s in scenarios),
                              categories=dict(Counter(s['category'] for s in scenarios))), indent=2))
        return
    if args.output is None:
        parser.error('--output is required for collection')
    load_dotenv(ROOT / '.env')
    if not os.getenv('OPENAI_API_KEY'):
        parser.error('OPENAI_API_KEY is required')
    config = configuration(args.scenarios, args.model or os.getenv('OPENAI_MODEL', 'gpt-4o-mini'),
                           args.concurrency, args.references)
    try:
        prepare_output(args.output, args.scenarios, config, args.resume, args.references)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    configure_monitoring(send_to_logfire=False)
    summary = asyncio.run(collect_batch(scenarios, config, args.output))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    raise SystemExit(0 if summary['completed_turns'] == summary['total_turns'] else 1)


if __name__ == '__main__':
    main()
