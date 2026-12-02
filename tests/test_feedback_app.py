"""Thumb votes and optional explanations through Streamlit's actual widgets."""
import copy
import json
import sqlite3
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

from est_prog.capstone_reporting import feedback
from est_prog.capstone_reporting.quality import QualityBackend
from tests.test_app import APP


@pytest.fixture(autouse=True)
def local_feedback(tmp_path, monkeypatch):
    monkeypatch.setenv('CAPSTONE_FEEDBACK_DB', str(tmp_path / 'votes.sqlite3'))
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')


def response(backend):
    selection = dict(date_from='2026-01-01', date_to='2026-01-31')
    tool_result = QualityBackend().analyze_quality(period=selection)
    return dict(answer='Dades sintètiques: ' + tool_result['dataset_id'],
                model='test-model', reference_date='2026-11-23', trace_id='a' * 32,
                tool_calls=[dict(name='analyze_quality', arguments=json.dumps({'period': selection}), result=tool_result)])


def submit_comment(app, comment):
    app.text_area[0].set_value(comment)
    next(button for button in app.button if button.label == 'Desa el comentari').click().run()


def test_vote_comment_edit_withdraw_and_rerun_without_model_calls():
    backend = 'quality-v1'
    with patch('est_prog.capstone_reporting.quality_agent.run_quality_agent', return_value=response(backend)) as run:
        app = AppTest.from_file(APP).run()
        app.chat_input[0].set_value('Resum de TE de gener de 2026').run()
        history = copy.deepcopy(app.session_state['agent_history'])
        assert len(app.feedback) == 1
        assert feedback.read_feedback() == []
        app.feedback[0].set_value(1).run()
        records = feedback.read_feedback()
        assert len(records) == 1
        assert records[0]['rating'] == 1
        assert records[0]['payload']['backend'] == backend
        assert records[0]['payload']['trace_id'] == 'a' * 32
        assert records[0]['payload']['query'] == 'Resum de TE de gener de 2026'
        assert records[0]['payload']['tool_calls'] == response(backend)['tool_calls']
        assert not app.text_area
        app.run()
        assert feedback.read_feedback() == records
        app.feedback[0].set_value(0).run()
        assert len(app.text_area) == 1
        assert feedback.read_feedback()[0]['rating'] == 0  # Comment remains optional.
        submit_comment(app, 'Falta explicar els parcials del mes següent.')
        assert feedback.read_feedback()[0]['comment'] == 'Falta explicar els parcials del mes següent.'
        assert any('comentari desats' in c.value for c in app.caption)
        app.run()
        assert app.text_area[0].value == 'Falta explicar els parcials del mes següent.'
        submit_comment(app, 'La data necessita una explicació més clara.')
        assert len(feedback.read_feedback()) == 1
        assert feedback.read_feedback()[0]['comment'] == 'La data necessita una explicació més clara.'
        app.feedback[0].set_value(1).run()
        assert not app.text_area
        assert feedback.read_feedback()[0]['comment'] == ''
        app.feedback[0].set_value(None).run()
        assert feedback.read_feedback() == []
        assert not app.exception
        assert app.session_state['agent_history'] == history
        run.assert_awaited_once()


def test_answer_feedback_context_and_storage_survive_clear():
    with patch('est_prog.capstone_reporting.quality_agent.run_quality_agent', return_value=response('quality-v1')) as run:
        app = AppTest.from_file(APP).run()
        app.chat_input[0].set_value('Resum TE gener').run()
        app.chat_input[0].set_value('I al febrer?').run()
        app.feedback[1].set_value(0).run()
        submit_comment(app, 'No s’ha canviat el període.')
        app.feedback[0].set_value(1).run()
        rows = feedback.read_feedback()
        assert len(rows) == 2
        followup = next(r for r in rows if r['rating'] == 0)
        assert followup['payload']['query'] == 'I al febrer?'
        assert [m['content'] for m in followup['payload']['context'] if m['role'] == 'user'] == [
            'Resum TE gener', 'I al febrer?']
        assert len({r['conversation_id'] for r in rows}) == 1
        app.button(key='clear_conversation').click().run()
        assert not app.feedback
        assert feedback.read_feedback() == rows
        app.chat_input[0].set_value('Nova consulta').run()
        app.feedback[0].set_value(1).run()
        new_rows = feedback.read_feedback()
        assert len(new_rows) == 3
        assert len({r['conversation_id'] for r in new_rows}) == 2
        app.button(key='clear_conversation').click().run()
        assert not app.feedback
        assert feedback.read_feedback() == new_rows
        assert run.await_count == 3
        assert not app.exception


@pytest.mark.parametrize('fail_on_comment', [False, True])
def test_storage_error_is_visible_and_retry_preserves_vote_and_comment(monkeypatch, fail_on_comment):
    original = feedback.save_feedback
    failed = False

    def sometimes_fail(**kwargs):
        nonlocal failed
        if not failed and bool(kwargs['comment']) == fail_on_comment:
            failed = True
            raise sqlite3.OperationalError('private-storage-details')
        return original(**kwargs)

    monkeypatch.setattr(feedback, 'save_feedback', sometimes_fail)
    with patch('est_prog.capstone_reporting.quality_agent.run_quality_agent', return_value=response('quality-v1')) as run:
        app = AppTest.from_file(APP).run()
        app.chat_input[0].set_value('TE gener').run()
        app.feedback[0].set_value(0).run()
        if fail_on_comment:
            submit_comment(app, 'Falta el detall.')
        assert app.error
        assert 'private-storage-details' not in app.error[0].value
        assert not app.exception
        next(button for button in app.button if button.label == 'Torna a desar').click().run()
        assert not app.error
        assert not app.exception
        rows = feedback.read_feedback()
        assert len(rows) == 1
        assert rows[0]['rating'] == 0
        assert rows[0]['comment'] == ('Falta el detall.' if fail_on_comment else '')
        run.assert_awaited_once()


def test_failed_response_has_no_feedback_widget():
    with patch('est_prog.capstone_reporting.quality_agent.run_quality_agent', side_effect=RuntimeError('offline')):
        app = AppTest.from_file(APP).run()
        app.chat_input[0].set_value('TE gener').run()
        assert not app.feedback
        assert feedback.read_feedback() == []
        assert not app.exception
