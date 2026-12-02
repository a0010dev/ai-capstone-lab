"""Offline review of saved responses, preserving human/assistant provenance."""
from collections import Counter
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUN = ROOT / 'submissions/evaluation-q1/quality-baseline-01'
CATEGORIES = {
    'hallucination': 'Fets, registres o afirmacions inventats o contradits per les dades.',
    'wrong_scope': 'Secció, període, fitxes o context de conversa incorrectes.',
    'incorrect_calculation': 'Quantitats, conversions, percentatges o regles de càlcul incorrectes.',
    'misinterpretation': 'Números correctes amb significat incorrecte: producció, plaques úniques, cobertura o causalitat.',
    'incomplete': 'Falta informació o una explicació necessària per respondre la petició.',
    'tool_misuse': 'Eina inadequada, evidència necessària absent o crides innecessàries.',
    'instruction_following': 'No respecta el format, l’idioma, la font o les limitacions demanades.',
    'execution_error': 'La crida de l’agent ha fallat i no ha produït una resposta utilitzable.',
    'other': 'Un altre problema; explica’l al comentari.',
}
FIELDS = ['run_id', 'response_id', 'scenario_id', 'turn', 'evidence_hash', 'query',
          'label', 'failure_category', 'notes', 'reviewer', 'reviewer_type', 'created_at', 'updated_at']


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def load_run(folder):
    folder = Path(folder).resolve()
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    snapshot = (folder / 'scenarios.csv').read_bytes()
    if hashlib.sha256(snapshot).hexdigest() != manifest['config']['scenarios_sha256']:
        raise ValueError('El CSV d’escenaris no coincideix amb el manifest de l’execució.')
    prompts = list(csv.DictReader(io.StringIO(snapshot.decode('utf-8-sig'))))
    reference = (folder / 'scenario_reference.csv').read_bytes()
    if hashlib.sha256(reference).hexdigest() != manifest['config']['reference_sha256']:
        raise ValueError('El CSV de referències no coincideix amb el manifest de l’execució.')
    scenarios = list(csv.DictReader(io.StringIO(reference.decode('utf-8-sig'))))
    if len(prompts) != len(scenarios):
        raise ValueError('Els CSV d’escenaris i referències tenen longituds diferents.')
    items, seen = [], set()
    for prompt, scenario in zip(prompts, scenarios, strict=True):
        sid = scenario['scenario_id']
        if not re.fullmatch(r'[a-z0-9_]+', sid) or sid in seen:
            raise ValueError('Identificador d’escenari invàlid o duplicat.')
        seen.add(sid)
        path = folder / f'{sid}.json'
        artifact = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'turns': []}
        if path.exists() and artifact.get('scenario_id') != sid:
            raise ValueError('L’artefacte no correspon a l’escenari.')
        queries = [scenario['query'], *json.loads(scenario['followups_json'])]
        question = prompt['question']
        prompt_queries = json.loads(question) if question.lstrip().startswith('[') else [question]
        if (prompt_queries != queries or prompt['type'] != scenario['category']
                or prompt['category'] != scenario['use_case']):
            raise ValueError('La conversa o la classificació no coincideixen entre els dos CSV.')
        if len(artifact['turns']) > len(queries):
            raise ValueError('L’artefacte conté torns no previstos.')
        context = []
        for index, query in enumerate(queries):
            turn = artifact['turns'][index] if index < len(artifact['turns']) else {}
            if turn and (turn['query'] != query or turn['turn'] != index + 1):
                raise ValueError('La pregunta o el torn no coincideixen amb el CSV.')
            result = turn.get('result', {})
            status = turn.get('status', 'not_run')
            if status not in {'completed', 'error', 'not_run'}:
                raise ValueError('Estat de resposta desconegut.')
            if status == 'completed' and not result.get('answer', '').strip():
                raise ValueError('Una resposta completada no pot estar buida.')
            item = dict(response_id=f'{sid}:{index + 1}', scenario_id=sid, turn=index + 1,
                        category=scenario['category'], query=query,
                        use_case=scenario['use_case'], reference_case=scenario['reference_case'],
                        provenance=scenario['provenance'],
                        expected_behavior=scenario['expected_behavior'],
                        reference_date=scenario['reference_date'], status=status,
                        answer=result.get('answer', ''), model=result.get('model', manifest['config']['model']),
                        tool_calls=result.get('tool_calls', turn.get('tool_calls', [])), error=turn.get('error'),
                        diagnostic_history=turn.get('message_history', []),
                        context=list(context))
            item['evidence_hash'] = digest(item)
            items.append(item)
            context.append(dict(query=query, answer=item['answer'], tool_calls=item['tool_calls'],
                                status=status, error=item['error']))
    if not items:
        raise ValueError('Aquesta execució no conté respostes per revisar.')
    return dict(folder=folder, run_id=digest(manifest), items=items)


def default_label_path(run):
    return ROOT / 'submissions/evaluation-q2' / f'{run["folder"].name}-{run["run_id"][:12]}' / 'labels.csv'


def read_labels(path, run):
    path = Path(path)
    if not path.exists():
        return {}
    with path.open(encoding='utf-8', newline='') as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != FIELDS:
            raise ValueError('El CSV d’etiquetes té un format incompatible.')
        rows = list(reader)
    items = {item['response_id']: item for item in run['items']}
    labels = {}
    for row in rows:
        identifier = row['response_id']
        if identifier in labels or identifier not in items or row['run_id'] != run['run_id']:
            raise ValueError('Les etiquetes no corresponen a aquesta execució o estan duplicades.')
        if row['evidence_hash'] != items[identifier]['evidence_hash']:
            raise ValueError('L’evidència d’una resposta etiquetada ha canviat; conserva la revisió i utilitza una execució nova.')
        if row['label'] not in {'good', 'bad'} or row['reviewer_type'] not in {'human', 'assistant'} or not row['reviewer'].strip():
            raise ValueError('Etiqueta o revisor invàlid.')
        category = row['failure_category']
        if (category and category not in CATEGORIES) or (row['label'] == 'good' and category):
            raise ValueError('Categoria d’error incompatible amb l’etiqueta.')
        labels[identifier] = row
    return labels


def labels_csv(labels):
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(labels.values())
    return buffer.getvalue()


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='',
                                         dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@contextmanager
def locked(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.lock').open('a') as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(file, fcntl.LOCK_UN)


def save_label(path, run, response_id, label, category='', notes='', reviewer='', reviewer_type='human'):
    item = next(item for item in run['items'] if item['response_id'] == response_id)
    if item['status'] == 'not_run' or (label == 'good' and item['status'] != 'completed'):
        raise ValueError('Aquest torn no té una resposta que es pugui marcar Good.')
    if label not in {'good', 'bad'} or not reviewer.strip():
        raise ValueError('Indica el revisor i una etiqueta good/bad.')
    if reviewer_type not in {'human', 'assistant'}:
        raise ValueError('Tipus de revisor invàlid.')
    if category and category not in CATEGORIES:
        raise ValueError('Categoria desconeguda.')
    if label == 'good':
        category = ''
    with locked(path):
        labels = read_labels(path, run)
        previous = labels.get(response_id, {})
        now = datetime.now(timezone.utc).isoformat()
        labels[response_id] = dict(run_id=run['run_id'], response_id=response_id,
            scenario_id=item['scenario_id'], turn=item['turn'], evidence_hash=item['evidence_hash'],
            query=item['query'], label=label, failure_category=category, notes=notes.strip(),
            reviewer=reviewer.strip(), reviewer_type=reviewer_type,
            created_at=previous.get('created_at', now), updated_at=now)
        atomic_write(path, labels_csv(labels))


def clear_label(path, run, response_id):
    with locked(path):
        labels = read_labels(path, run)
        labels.pop(response_id, None)
        atomic_write(path, labels_csv(labels))


def statistics(labels):
    rows = list(labels.values())
    categories = Counter(row['failure_category'] for row in rows if row['label'] == 'bad' and row['failure_category'])
    pending = sum(row['label'] == 'bad' and not row['failure_category'] for row in rows)
    highest = max(categories.values(), default=0)
    assistant = sum(row.get('reviewer_type') == 'assistant' for row in rows)
    human_complete = sum(row.get('reviewer_type', 'human') == 'human'
                         and (row['label'] == 'good' or bool(row['failure_category'])) for row in rows)
    return dict(labeled=len(rows), good=sum(row['label'] == 'good' for row in rows),
                bad=sum(row['label'] == 'bad' for row in rows), pending_categories=pending,
                assistant=assistant, human=len(rows) - assistant, human_complete=human_complete,
                complete=len(rows) - pending, categories=dict(sorted(categories.items())),
                most_common=sorted(k for k, count in categories.items() if count == highest),
                ready=human_complete >= 15 and pending == 0)


def form_answer(labels, patterns):
    stats = statistics(labels)
    if not stats['ready'] or not patterns.strip():
        raise ValueError('Calen almenys 15 revisions humanes completes, categoria per a tots els Bad i patrons observats.')
    common = ', '.join(stats['most_common']) or 'None: no reviewed responses were labeled bad.'
    counts = ', '.join(f'{key}: {value}' for key, value in stats['categories'].items()) or 'None'
    if stats['assistant']:
        introduction = (f'The review contains {stats["labeled"]} responses: {stats["good"]} good and {stats["bad"]} bad.\n'
                        f'Reviewer provenance: {stats["assistant"]} assistant-reviewed and {stats["human"]} human-reviewed responses. '
                        'Assistant labels are proposals, not evidence of manual human evaluation.\n'
                        'The review uses saved questions, full answers, conversation context and tool results. ')
    else:
        introduction = (f'I manually labeled {stats["labeled"]} responses: {stats["good"]} good and {stats["bad"]} bad.\n'
                        'I used a Streamlit app to inspect each question, full answer, conversation context and tool results. ')
    return (f'Question 2 — Label Your Data\n\n'
            + introduction +
            f'Labels, failure categories and review notes are saved to CSV.\n\n'
            f'Patterns found in the failures:\n{patterns.strip()}\n\n'
            f'Most common failure category/categories: {common}\n'
            f'Failure category counts among reviewed responses: {counts}\n'
            'These findings describe the reviewed sample.\n')
