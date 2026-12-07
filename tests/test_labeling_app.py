"""Exercise the actual labeling widgets without creating labels for the real batch."""
from pathlib import Path
import json

import pytest
from streamlit.testing.v1 import AppTest

from evals import labeling
from tests.test_labeling import review_run

APP = str(Path(__file__).resolve().parents[1] / 'label_evals.py')


@pytest.fixture
def review_app(review_run, tmp_path, monkeypatch):
    path = tmp_path / 'labels.csv'
    monkeypatch.setenv('CAPSTONE_LABEL_RUN', str(review_run['folder']))
    monkeypatch.setenv('CAPSTONE_LABELS_CSV', str(path))
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    return AppTest.from_file(APP, default_timeout=15), path, review_run


def test_good_bad_category_notes_persist_after_restart(review_app):
    app, path, run = review_app
    app.run()
    assert not app.exception and not path.exists()
    assert app.button(key='good').disabled
    assert any('Resposta completa gener' in m.value for m in app.markdown)
    assert any('Resultat complet recuperat' in m.value for m in app.markdown)
    app.text_input(key='reviewer').set_value('AB').run()
    app.button(key='bad').click().run()
    assert labeling.read_labels(path, run)['sample:1']['label'] == 'bad'
    category = next(s for s in app.selectbox if s.label == 'Categoria principal de l’error')
    category.set_value('misinterpretation').run()
    notes = next(t for t in app.text_area if t.label == 'Evidència i comentari')
    notes.set_value('Confuses passes with unique boards.').run()
    row = labeling.read_labels(path, run)['sample:1']
    assert row['failure_category'] == 'misinterpretation'
    assert row['notes'] == 'Confuses passes with unique boards.'
    app = AppTest.from_file(APP, default_timeout=15).run()  # Resume at the first pending turn.
    assert any('I al febrer?' in t.value for t in app.text)
    assert any('Resposta anterior' in m.value for m in app.markdown)
    app.text_input(key='reviewer').set_value('AB').run()
    app.button(key='good').click().run()
    assert len(labeling.read_labels(path, run)) == 2
    app.button(key='previous').click().run()
    assert next(t for t in app.text_area if t.label == 'Evidència i comentari').value == row['notes']
    app.button(key='good').click().run()
    assert labeling.read_labels(path, run)['sample:1']['failure_category'] == ''
    app.button(key='clear_label').click().run()
    assert list(labeling.read_labels(path, run)) == ['sample:2']
    assert not app.exception


def test_failed_save_is_visible_and_can_be_retried(review_app, monkeypatch):
    app, path, run = review_app
    original = labeling.save_label
    attempts = 0

    def fail_once(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError('private filesystem details')
        return original(*args, **kwargs)

    monkeypatch.setattr(labeling, 'save_label', fail_once)
    app.run()
    app.text_input(key='reviewer').set_value('AB').run()
    next(t for t in app.text_area if t.label == 'Evidència i comentari').set_value('Evidence kept.').run()
    app.button(key='good').click().run()
    assert app.error and not path.exists()
    assert 'private filesystem details' not in app.error[0].value
    app.button(key='good').click().run()
    assert labeling.read_labels(path, run)['sample:1']['notes'] == 'Evidence kept.'
    assert not app.error and not app.exception


def test_patterns_are_saved_and_report_waits_for_human_review(review_app):
    app, path, run = review_app
    app.run()
    patterns = next(t for t in app.text_area if t.label.startswith('Patrons d’error'))
    patterns.set_value('Several answers confuse recorded passes with unique boards.').run()
    assert path.with_name('patterns.json').exists()
    app = AppTest.from_file(APP, default_timeout=15).run()
    assert next(t for t in app.text_area if t.label.startswith('Patrons d’error')).value.startswith('Several answers')
    assert not path.exists()  # Writing observations never invents labels.
    assert any('cal una revisió humana completa' in m.value for m in app.info)
    assert not app.exception


def test_assistant_proposal_needs_explicit_good_bad_confirmation(review_app):
    app, path, run = review_app
    labeling.save_label(path, run, 'sample:1', 'bad', 'misinterpretation',
                        'Assistant proposal.', 'xp', reviewer_type='assistant')
    app.run()
    assert not app.exception

    assert any('Origen: assistant' in m.value for m in app.markdown)
    app.text_input(key='reviewer').set_value('AB').run()
    next(t for t in app.text_area if t.label == 'Evidència i comentari').set_value('Edited note.').run()
    assert labeling.read_labels(path, run)['sample:1']['reviewer_type'] == 'assistant'
    app.button(key='bad').click().run()
    row = labeling.read_labels(path, run)['sample:1']
    assert row['reviewer_type'] == 'human' and row['reviewer'] == 'AB'
    assert row['notes'] == 'Edited note.'
    assert labeling.statistics(labeling.read_labels(path, run))['human_complete'] == 1
    assert not app.exception


def test_execution_error_is_reviewable_as_bad_without_inventing_an_answer(review_app):
    app, path, run = review_app
    artifact_path = run['folder'] / 'sample.json'
    artifact = json.loads(artifact_path.read_text())
    artifact['turns'][1] = dict(turn=2, query='I al febrer?', status='error',
        error=dict(type='UnexpectedModelBehavior', message='Retries exceeded'),
        tool_calls=[dict(name='get_quality_evidence', arguments='{}', result=None)],
        message_history=[dict(kind='response', parts=[dict(part_kind='text', content='Draft')])])
    artifact_path.write_text(json.dumps(artifact))
    run = labeling.load_run(run['folder'])
    app.run()
    app.text_input(key='reviewer').set_value('AB').run()
    next(s for s in app.selectbox if s.label == 'Resposta').set_value('sample:2').run()
    assert not app.exception
    assert app.button(key='good').disabled
    assert not app.button(key='bad').disabled
    assert any('Estat d’execució: error' in w.value for w in app.warning)
    assert not path.exists()
    app.button(key='bad').click().run()
    next(s for s in app.selectbox if s.label == 'Categoria principal de l’error').set_value('execution_error').run()
    rows = labeling.read_labels(path, run)
    assert rows['sample:2']['failure_category'] == 'execution_error'
    assert rows['sample:2']['reviewer_type'] == 'human'
    assert not app.exception
