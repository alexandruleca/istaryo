"""What the person decided when an agent asked them (ADR 0609).

Each answer they give to a permission prompt or a question is kept here, in
``data/person-decisions.sqlite3``: what was asked, as the dashboard showed
it, what they chose and what they said in their own words.
``permission_prompts`` writes it. ``take`` is the one place every answer given
from Istaryo goes through, whichever client asked; ``wait`` reads one given in
Claude Code's own dialog from the transcript (ADR 0684), and ``answered_in``
says which it was. An answer automode gave is not theirs and is not kept.

A kept decision says what the person chose once. It allows nothing: no
prompt is answered from it. Organize reads them for core memory records
(``decision_records``, ADR 0685).

Stdlib only, as ``permission_prompts`` is: a client's hook imports it. The
text is redacted by the rules before it comes here.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from imprint import private_store

FILE = 'person-decisions.sqlite3'
WAIT = 0.5          # seconds a hook waits for another writer; the agent waits for the hook
PAGE = 50
MAX_PAGE = 200
_JSON = ('questions', 'suggestions', 'answers')
_FIELDS = ('id', 'at', 'asked_at', 'client', 'session', 'cwd', 'tool', 'kind', 'description', 'preview',
           'questions', 'suggestions', 'decision', 'answers', 'message', 'answered_from', 'answered_in')


def _open(data_dir, timeout: float) -> sqlite3.Connection:
    path = Path(data_dir) / FILE
    # Readable by this user only, in binary mode: see private_store.connect.
    os.close(os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_BINARY', 0), 0o600))
    conn = sqlite3.connect(path, timeout=timeout)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute('CREATE TABLE IF NOT EXISTS decisions (id TEXT PRIMARY KEY, at REAL NOT NULL, asked_at REAL, '
                     'client TEXT NOT NULL, session TEXT, cwd TEXT, tool TEXT, kind TEXT NOT NULL, description TEXT, '
                     'preview TEXT, questions TEXT NOT NULL, suggestions TEXT NOT NULL, decision TEXT NOT NULL, '
                     'answers TEXT NOT NULL, message TEXT, answered_from TEXT)')
        # Before ADR 0684 only what was answered from Istaryo was kept.
        private_store.add_column(conn, 'decisions', 'answered_in', "TEXT NOT NULL DEFAULT 'istaryo'")
    except BaseException:
        # A busy or broken store would otherwise stay open until collected, and
        # on Windows its file could not be deleted meanwhile.
        conn.close()
        raise
    return conn


def keep(data_dir, record: dict, answer: dict, at: float, answered_in: str = 'istaryo') -> None:
    """Keep the person's ``answer`` to the prompt ``record``, once, with where
    they gave it (``istaryo`` or ``terminal``). It raises when it cannot;
    ``permission_prompts`` only prints that."""
    row = {
        'id': record['id'], 'at': at, 'asked_at': record.get('created_at'),
        'client': record.get('client') or 'claude-code', 'session': record.get('session'), 'cwd': record.get('cwd'),
        'tool': record.get('tool'), 'kind': record.get('kind') or 'permission',
        'description': record.get('description'), 'preview': record.get('preview'),
        'questions': record.get('questions') or [], 'suggestions': record.get('suggestions') or [],
        'decision': answer['decision'], 'answers': answer.get('answers') or [],
        'message': answer.get('message') or None, 'answered_from': answer.get('remote_device'),
        'answered_in': answered_in,
    }
    values = [json.dumps(row[f], ensure_ascii=False) if f in _JSON else row[f] for f in _FIELDS]
    with closing(_open(data_dir, WAIT)) as conn, conn:
        conn.execute(f'INSERT OR IGNORE INTO decisions ({", ".join(_FIELDS)}) '
                     f'VALUES ({", ".join("?" * len(_FIELDS))})', values)


def listing(data_dir, *, before: float | None = None, before_seq: int | None = None, limit: int = PAGE) -> list[dict]:
    """The kept decisions, newest first. The next page takes the ``at`` and
    the ``seq`` of the last one read as ``before`` and ``before_seq``: several
    decisions can share a time, and ``before`` alone passes over the rest of
    those."""
    if not (Path(data_dir) / FILE).exists():
        return []
    limit = max(1, min(MAX_PAGE, limit))
    with closing(_open(data_dir, 10)) as conn:
        rows = conn.execute('SELECT rowid AS seq, * FROM decisions '
                            'WHERE :at IS NULL OR at < :at OR (at = :at AND rowid < :seq) '
                            'ORDER BY at DESC, rowid DESC LIMIT :limit',
                            {'at': before, 'seq': before_seq, 'limit': limit}).fetchall()
    return [{**dict(row), **{f: json.loads(row[f]) for f in _JSON}} for row in rows]


def version(data_dir) -> tuple:
    """Another value once a decision is kept or deleted; empty without any."""
    if not (Path(data_dir) / FILE).exists():
        return ()
    with closing(_open(data_dir, 10)) as conn:
        count, latest = conn.execute('SELECT COUNT(*), MAX(at) FROM decisions').fetchone()
    return (count, latest) if count else ()


def forget(data_dir, decision_id: str) -> bool:
    """Delete one kept decision; whether it was there."""
    if not (Path(data_dir) / FILE).exists():
        return False
    with closing(_open(data_dir, 10)) as conn, conn:
        conn.execute('PRAGMA secure_delete = ON')
        return conn.execute('DELETE FROM decisions WHERE id = ?', (decision_id,)).rowcount > 0
