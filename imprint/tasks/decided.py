"""What the person decided on a Board, and what this device keeps beside it (ADR 0703).

Two things on a Board are the person's decisions: their answers to its
Questions, and their changes to what Mend decided (``settled``). What
Istaryo assumed, or Mend answered, is not theirs. Core memory records are
made from them (``decision_records``), and the Decisions page shows them
(``decision_diary``).

The Board's events belong to every device that has the Board. The person's
reason for a decision, and whether they deleted it, stay on this one: they
are rows of a table that sync does not read, never events. So the Task keeps
an answer whose decision is deleted, no agent working on the Task reads the
reason, and a paired device knows of neither.
"""

from __future__ import annotations

import json
import time

from ..sqlite_rows import fetch
from .settlements import CHANGED
from .store import _reading, _writing
from .validation import _redacted

# How the person changed what Mend had decided (``settled.WAYS``), when it is not an answer to a Question.
CHANGES = ('undo', 'take', 'follow_up')
_THEIRS = f"actor = 'user' AND kind IN ('answered', '{CHANGED}')"


def decided(workspace: str | None = None) -> list[dict]:
    """What the person decided on the workspace's Board and has not deleted
    here, in no order. Each has its ``id`` (the Question's, or that of the
    event of their change), ``at``, the Task it is on (``task``, ``title``,
    ``project``), ``how`` (``answer`` or one of ``CHANGES``), what was
    ``asked``, the reason kept here (``why``) and when it was last changed
    after the decision (``explained_at``).

    An answer also has the Question's ``options``, the places of the one
    ``recommended``, the one they ``chose`` and the one ``mend`` had chosen,
    or None, and ``said``, an answer in their own words. For a change
    ``said`` is what they wanted instead."""
    with _reading(workspace) as conn:
        return [] if conn is None else _decided(conn)


def _decided(conn) -> list[dict]:
    kept = {row['id']: row for row in fetch(conn, 'SELECT id, why, explained_at, deleted FROM decision_notes')}
    tasks = {uid: {'task': ref, 'title': title, 'project': project or '', 'questions': questions or []}
             for uid, ref, title, project, questions in (json.loads(row['held']) for row in fetch(
                 conn, "SELECT json_extract(state, '$.uid', '$.id', '$.title', '$.project', '$.questions') AS held "
                       f'FROM tasks WHERE uid IN (SELECT task FROM events WHERE {_THEIRS})'))}
    found = []

    def add(ref: str, at: float, held: dict, **decision) -> None:
        note = kept.get(ref) or {}
        if not note.get('deleted'):
            found.append({'id': ref, 'at': at, **{key: held[key] for key in ('task', 'title', 'project')}, **decision,
                          'why': note.get('why') or '', 'explained_at': note.get('explained_at')})

    for held in tasks.values():
        for asked in held['questions']:
            answer = asked.get('answer') or {}
            if answer.get('assumed') is not False or answer['by']['kind'] != 'user':
                continue
            chose = answer.get('option')
            add(asked['id'], answer['at'], held, how='answer', asked=asked['text'], options=asked.get('options') or [],
                recommended=asked.get('recommendation'), chose=chose, mend=(asked.get('assumption') or {}).get('option'),
                said='' if chose is not None else answer['text'])
    for row in fetch(conn, 'SELECT changed.id, changed.task, changed.recorded_at, changed.data, made.data AS made '
                           "FROM events changed JOIN events made ON made.id = json_extract(changed.data, '$.of') "
                           "WHERE changed.kind = ? AND changed.actor = 'user'", (CHANGED,)):
        held, data, made = tasks.get(row['task']), json.loads(row['data']), json.loads(row['made'])
        if held is not None and data.get('how') in CHANGES:
            asked = ' '.join(filter(None, (made.get('changed'), made.get('why') and f"({made['why']})")))
            add(row['id'], row['recorded_at'], held, how=data['how'], asked=asked, said=data.get('text') or '')
    return found


def version(workspace: str | None = None) -> tuple:
    """Another value once the person decided something on the Board, or
    explained or deleted a decision here; empty without a decision."""
    with _reading(workspace) as conn:
        if conn is None:
            return ()
        count = conn.execute(f'SELECT COUNT(*) FROM events WHERE {_THEIRS}').fetchone()[0]
        return (count, *conn.execute('SELECT COUNT(*), MAX(changed_at) FROM decision_notes').fetchone()) if count else ()


def explain(workspace: str | None, decision: str, why: str, *, answering: bool = False) -> float | None:
    """Keep the person's reason for a decision of theirs on the Board,
    redacted; an empty one takes it away. When, or None when they decided no
    such thing. ``answering``: they gave it with the decision, not after it."""
    why = _redacted([why])[0] if why else ''
    return _note(workspace, decision, why, answering, deleted=False)


def forget(workspace: str | None, decision: str) -> bool:
    """Delete a decision of the person's from what this device shows and
    learns from, and its reason; whether there was one. The Task keeps it."""
    return _note(workspace, decision, '', True, deleted=True) is not None


def _note(workspace: str | None, decision: str, why: str, answering: bool, deleted: bool) -> float | None:
    with _reading(workspace) as conn:  # an unknown one, or another Board's, takes no write lock
        if conn is None or not any(held['id'] == decision for held in _decided(conn)):
            return None
    with _writing(workspace) as conn:
        conn.execute('PRAGMA secure_delete = ON')
        task = conn.execute('SELECT task FROM events WHERE id = ?', (decision,)).fetchone()['task']
        # Each change is stamped after the last, even within one tick of a coarse clock, so that ``version`` sees it.
        at = max(time.time(), (conn.execute('SELECT MAX(changed_at) FROM decision_notes').fetchone()[0] or 0) + 0.001)
        conn.execute('INSERT OR REPLACE INTO decision_notes (id, task, why, explained_at, changed_at, deleted) '
                     'VALUES (?, ?, ?, ?, ?, ?)', (decision, task, why, None if answering else at, at, int(deleted)))
    return at
