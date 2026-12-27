"""What the person's Stop on a Dispatched run ends, and what came of it (ADR 0220).

Stop on a run ends that run's client and what the client started, never
another session in the same folder. ``children`` names the sessions known to
end with it, for the dialog to list. Every request is kept with its outcome:

- ``stopped``: the run's client was running and is gone;
- ``already_ended``: it had ended before the request reached it;
- ``refused``: Istaryo could not tell that the process is still the run's, or
  the device that asked may not stop it, so nothing was signalled;
- ``failed``: the client still runs, or stopping it raised an error.
"""

from __future__ import annotations

import subprocess
import time
import uuid
from contextlib import closing

from . import processes
from .sqlite_rows import fetch

STOPPED, ALREADY_ENDED, REFUSED, FAILED = OUTCOMES = ('stopped', 'already_ended', 'refused', 'failed')
KEEP_DAYS = 90
IN_USE = 600   # seconds since a sub-agent last wrote, while it may still run: no client records its end
SETTLE = 2.0
BY_PERSON = 'was stopped by the person'
_SAID = {STOPPED: 'the run ended', ALREADY_ENDED: 'the run had already ended', REFUSED: 'nothing was stopped',
         FAILED: 'the run still goes on'}


def children(run: dict) -> list[dict] | None:
    """The sub-agents this run's session started that were in use lately, which
    end with it: ``{'id', 'name', 'client', 'task'}`` each, the name being the
    sub-agent's type. None when that is not known here."""
    from . import session_children
    session = run.get('conversation') or run.get('session')
    started = session_children.children_of(session, fresh=False) if session else None
    if started is None:
        return None
    since = time.time() - IN_USE
    return [{'id': child['id'], 'name': child['label'], 'client': child['client'], 'task': None}
            for child in started if (child['last_at'] or 0) >= since]


def shown(run: dict) -> dict:
    """What a Live card says of its Dispatched run; ``children`` None: not known."""
    return {'run': run['id'], 'role': run.get('role'), 'children': children(run)}


def remote_shown(value) -> dict | None:
    """A paired device's ``shown``, as far as it holds what a card reads. An
    earlier release names no ``children``, so neither does this."""
    if not isinstance(value, dict) or not isinstance(value.get('run'), str):
        return None
    found = {'run': value['run'], 'role': value['role'] if isinstance(value.get('role'), str) else None}
    if isinstance(value.get('children'), list):
        found['children'] = [{key: child[key][:200] if isinstance(child.get(key), str) else None for key in ('id', 'name', 'client', 'task')}
                             for child in value['children'][:50] if isinstance(child, dict) and isinstance(child.get('id'), str)]
    return found


def stop(run_id: str, *, source: str | None = None) -> dict:
    """Stop a Dispatched run for the person, here or from ``source``, and
    record what happened: ``{'run', 'outcome', 'detail'}``. An unknown run
    is a ``LookupError``."""
    from .dispatch import store
    run = store.get(run_id)
    if run is None:
        raise LookupError(f'No Dispatched session {run_id} on this device')
    outcome, detail = _stop(run, store.REMOTE_STOP_PREFIX + source if source else BY_PERSON)
    record(run, outcome, detail, source=source)
    return {'run': store.get(run_id), 'outcome': outcome, 'detail': detail}


def _running(run: dict) -> bool:
    from .dispatch import dispatched
    return dispatched.alive(run) and not processes.ended(run['pid'])


def _stop(run: dict, reason: str) -> tuple[str, str]:
    from .dispatch import dispatched, store
    if run['ended_at'] is not None:
        return ALREADY_ENDED, f"It had already ended: {run['detail'] or run['outcome'] or 'no reason was recorded'}"
    if not run.get('pid'):
        return REFUSED, 'Its client is still starting. Try again in a moment'
    if not _running(run):
        if not run.get('pid_started') and processes.is_alive(run['pid']):
            return REFUSED, 'Istaryo cannot tell whether that process is still this run, so it stopped nothing'
        if not run.get('distro'):  # a group inside a WSL distribution can outlive the process that started it
            return ALREADY_ENDED, 'Its client had already ended'
    try:
        dispatched.request_stop(run['id'], reason=reason)
    except ValueError as error:  # it ended between the check and the request
        return ALREADY_ENDED, str(error)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        if _running(run):
            store.update(run['id'], stop_reason=None)
            return FAILED, f'It could not be stopped: {error}'
        return STOPPED, 'Its client ended'
    deadline = time.monotonic() + SETTLE  # a client killed at last takes a moment to go
    while _running(run) and time.monotonic() < deadline:
        time.sleep(0.1)
    if _running(run):
        store.update(run['id'], stop_reason=None)  # a later end of its own is not the person's stop
        return FAILED, 'Its client still runs after being told to end'
    return STOPPED, 'Its client ended'


def refused(run_id: str, source: str, detail: str) -> None:
    """Record that ``source`` asked for a stop this device does not let it make."""
    from .dispatch import store
    if run := store.get(run_id):
        record(run, REFUSED, detail, source=source)


# ── The record ────────────────────────────────────────────────────────

def _prepare(conn) -> None:
    conn.execute('CREATE TABLE IF NOT EXISTS stop_requests (id TEXT PRIMARY KEY, at REAL NOT NULL, run TEXT NOT NULL,'
                 ' task TEXT, workspace TEXT, source TEXT, outcome TEXT NOT NULL, detail TEXT)')


def record(run: dict, outcome: str, detail: str, *, source: str | None = None) -> None:
    from .dispatch import store
    now = time.time()
    with closing(store._connect()) as conn, conn:
        _prepare(conn)
        conn.execute('INSERT INTO stop_requests (id, at, run, task, workspace, source, outcome, detail)'
                     ' VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                     (uuid.uuid4().hex, now, run['id'], run.get('task'), run.get('workspace'), source, outcome, detail[:500]))
        conn.execute('DELETE FROM stop_requests WHERE at < ?', (now - KEEP_DAYS * 86400,))


def of_session(session: str) -> list[dict]:
    """The stop requests of this conversation's runs, newest first (at most 10)."""
    from .dispatch import store
    if not store._db_path().exists():
        return []
    conversation = session.removeprefix('conversation:') if session.startswith('conversation:') else None
    with closing(store._connect()) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'stop_requests'").fetchone():
            return []
        return fetch(conn, 'SELECT stop_requests.* FROM stop_requests JOIN runs ON runs.id = stop_requests.run'
                           ' WHERE runs.session = ? OR runs.conversation = ? ORDER BY at DESC LIMIT 10',
                     (session, conversation))


def notices(session: str) -> list[dict]:
    """What the conversation panel says of those requests."""
    return [{'id': f"stop:{row['id']}", 'kind': 'notice', 'at': row['at'],
             'text': f"Stop requested{' from ' + row['source'] if row['source'] else ''}: {_SAID.get(row['outcome'], row['outcome'])}"
                     + (f" ({row['detail']})" if row['outcome'] in (REFUSED, FAILED) and row['detail'] else '')}
            for row in of_session(session)]
