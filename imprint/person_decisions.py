"""What the person decided when an agent asked them (ADR 0609).

Each answer they give to a permission prompt or a question is kept here, in
``data/person-decisions.sqlite3``: what was asked, as the dashboard showed
it, what they chose and what they said in their own words.
``permission_prompts`` writes it. ``take`` is the one place every answer given
from Istaryo goes through, whichever client asked; ``wait`` reads one given in
Claude Code's own dialog from the transcript (ADR 0684), and ``answered_in``
says which it was. An answer automode gave is not theirs and is not kept.

``message`` is why they decided so, in their words: a refusal's reason, which
the agent read, or the reason they gave beside another answer or later
(``explain``, ADR 0703), which only this store and what is learned hold.

A kept decision says what the person chose once. It allows nothing: no
prompt is answered from it. Organize reads them for core memory records
(``decision_records``, ADR 0696), and the dashboard's Decisions page shows
them (``decision_diary``).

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
        # When the reason was last given or changed after the answer (ADR 0703).
        private_store.add_column(conn, 'decisions', 'explained_at', 'REAL')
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
        'message': answer.get('message') or answer.get('why') or None, 'answered_from': answer.get('remote_device'),
        'answered_in': answered_in,
    }
    values = [json.dumps(row[f], ensure_ascii=False) if f in _JSON else row[f] for f in _FIELDS]
    with closing(_open(data_dir, WAIT)) as conn, conn:
        conn.execute(f'INSERT OR IGNORE INTO decisions ({", ".join(_FIELDS)}) '
                     f'VALUES ({", ".join("?" * len(_FIELDS))})', values)


def listing(data_dir) -> list[dict]:
    """The kept decisions, newest first, fetched at once (``sqlite_rows``)."""
    from imprint.sqlite_rows import fetch
    if not (Path(data_dir) / FILE).exists():
        return []
    with closing(_open(data_dir, 10)) as conn:
        rows = fetch(conn, 'SELECT * FROM decisions ORDER BY at DESC, rowid DESC')
    return [{**row, **{f: json.loads(row[f]) for f in _JSON}} for row in rows]


def version(data_dir) -> tuple:
    """Another value once a decision is kept, explained or deleted; empty
    without any."""
    if not (Path(data_dir) / FILE).exists():
        return ()
    with closing(_open(data_dir, 10)) as conn:
        found = tuple(conn.execute('SELECT COUNT(*), MAX(at), MAX(explained_at) FROM decisions').fetchone())
    return found if found[0] else ()


def explain(data_dir, decision_id: str, why: str, at: float) -> float | None:
    """Give, change or, with an empty ``why``, take away the reason for one
    kept decision; when, or None when there is none such. Each change is
    stamped after the last, even within one tick of a coarse clock, so that
    ``version`` sees it."""
    if not (Path(data_dir) / FILE).exists():
        return None
    with closing(_open(data_dir, 10)) as conn, conn:
        conn.execute('PRAGMA secure_delete = ON')
        conn.execute('BEGIN IMMEDIATE')
        at = max(at, (conn.execute('SELECT MAX(explained_at) FROM decisions').fetchone()[0] or 0) + 0.001)
        changed = conn.execute('UPDATE decisions SET message = ?, explained_at = ? WHERE id = ?',
                               (why or None, at, decision_id)).rowcount
    return at if changed else None


def forget(data_dir, decision_id: str) -> bool:
    """Delete one kept decision; whether it was there."""
    if not (Path(data_dir) / FILE).exists():
        return False
    with closing(_open(data_dir, 10)) as conn, conn:
        conn.execute('PRAGMA secure_delete = ON')
        return conn.execute('DELETE FROM decisions WHERE id = ?', (decision_id,)).rowcount > 0
