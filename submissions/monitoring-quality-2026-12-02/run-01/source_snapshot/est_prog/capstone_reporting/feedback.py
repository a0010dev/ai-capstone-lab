"""Local user feedback storage, independent of agent prompts and model calls."""
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_PATH = Path(__file__).resolve().parents[2] / 'data/user_feedback.sqlite3'
MAX_COMMENT_LENGTH = 2000


def database_path():
    return Path(os.environ.get('CAPSTONE_FEEDBACK_DB', str(DEFAULT_PATH)))


def save_feedback(*, response_id, conversation_id, rating, comment, payload):
    """Keep one current vote per response; editing preserves its creation time."""
    if type(rating) is not int or rating not in (0, 1):
        raise ValueError('rating must be 0 (negative) or 1 (positive)')
    comment = comment.strip() if rating == 0 else ''
    if len(comment) > MAX_COMMENT_LENGTH:
        raise ValueError('Feedback comment is too long')
    serialized = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    now = datetime.now(timezone.utc).isoformat()
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as connection, connection:
        connection.execute('''CREATE TABLE IF NOT EXISTS feedback (
            response_id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL,
            rating INTEGER NOT NULL CHECK (rating IN (0, 1)),
            comment TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            payload TEXT NOT NULL
        )''')
        connection.execute('''INSERT INTO feedback VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(response_id) DO UPDATE SET
                rating=excluded.rating, comment=excluded.comment,
                updated_at=excluded.updated_at, payload=excluded.payload''',
            (response_id, conversation_id, rating, comment, now, now, serialized))


def delete_feedback(response_id):
    """Withdraw a vote when the user clears the feedback widget."""
    path = database_path()
    if not path.exists():
        return
    with closing(sqlite3.connect(path, timeout=10)) as connection, connection:
        connection.execute('DELETE FROM feedback WHERE response_id = ?', (response_id,))


def read_feedback():
    """Return persisted votes for review/export; does not create a database."""
    path = database_path()
    if not path.exists():
        return []
    with closing(sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro', uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute('SELECT * FROM feedback ORDER BY created_at, response_id').fetchall()
    return [dict(row, payload=json.loads(row['payload'])) for row in rows]


if __name__ == '__main__':
    for record in read_feedback():
        print(json.dumps(record, ensure_ascii=False))
