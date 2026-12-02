"""Persistent feedback, without real model calls or production feedback files."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from est_prog.capstone_reporting import feedback


@pytest.fixture
def feedback_path(tmp_path, monkeypatch):
    path = tmp_path / 'feedback' / 'votes.sqlite3'
    monkeypatch.setenv('CAPSTONE_FEEDBACK_DB', str(path))
    return path


def save(response_id='response-1', **changes):
    values = dict(response_id=response_id, conversation_id='conversation-1', rating=0,
                  comment='Falta informació de la fitxa.\nCal revisar el període.',
                  payload={'query': 'I al febrer?', 'answer': 'Resposta', 'trace_id': 'trace-1'})
    feedback.save_feedback(**(values | changes))


def test_votes_survive_connections_and_updates_do_not_duplicate(feedback_path):
    assert feedback.read_feedback() == []
    assert not feedback_path.exists()
    save()
    first = feedback.read_feedback()[0]
    assert first['rating'] == 0
    assert first['comment'] == 'Falta informació de la fitxa.\nCal revisar el període.'
    assert first['payload']['query'] == 'I al febrer?'
    assert first['created_at'].endswith('+00:00')
    save(comment="  La suma no coincideix amb el detall.  ")
    records = feedback.read_feedback()
    assert len(records) == 1
    assert records[0]['created_at'] == first['created_at']
    assert records[0]['comment'] == 'La suma no coincideix amb el detall.'
    save(rating=1, comment='old negative comment')
    assert feedback.read_feedback()[0]['comment'] == ''
    assert feedback.read_feedback()[0]['rating'] == 1


def test_separate_responses_and_vote_withdrawal(feedback_path):
    feedback.delete_feedback('missing')
    assert not feedback_path.exists()
    save('one')
    save('two', conversation_id='conversation-2')
    feedback.delete_feedback('one')
    assert [r['response_id'] for r in feedback.read_feedback()] == ['two']


def test_concurrent_sessions_do_not_lose_votes(feedback_path):
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda i: save(str(i), conversation_id=f'session-{i}'), range(12)))
    assert len(feedback.read_feedback()) == 12


@pytest.mark.parametrize('changes', [dict(rating=2), dict(rating=True),
                                    dict(comment='x' * (feedback.MAX_COMMENT_LENGTH + 1))])
def test_invalid_feedback_does_not_create_storage(feedback_path, changes):
    with pytest.raises(ValueError):
        save(**changes)
    assert not feedback_path.exists()
