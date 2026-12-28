"""Files that several sessions plan to change in one checkout (ADR 0666).

An agent session announces what it is about to change with ``task_edit``'s
``editing`` action. A session that announces the same file, or a folder around
or below it, later in the same checkout is told who holds it and for which
Task, and Live shows it on both. It is a warning only: nothing here refuses an
edit or waits for another session.

The announcements are this device's own, beside its agent sessions, and never
sync. The scope is the checkout a file really lies in, the top of its working
tree, so two worktrees of one repository never meet.
"""

from __future__ import annotations

import os
import re
import sqlite3
import sys
import time
from pathlib import PurePosixPath

from . import offline
from .processes import is_alive
from .sqlite_rows import fetch

LASTS = 3600.0    # an announcement ends by itself this long after it was last made
MOST = 40         # files and folders of one session
SCHEMA = """
CREATE TABLE IF NOT EXISTS checkout_edits (
    session    TEXT NOT NULL,
    checkout   TEXT NOT NULL,
    path       TEXT NOT NULL,
    server     TEXT,
    workspace  TEXT NOT NULL,
    name       TEXT,
    client     TEXT,
    task       TEXT,
    at         REAL NOT NULL,
    expires_at REAL NOT NULL,
    PRIMARY KEY (session, checkout, path)
)
"""
# Files that every other change touches, so a warning about them would say nothing: numbered
# records and migrations, the index of the decision records, lock files, generated output.
_NUMBERED = re.compile(r'\d{3,}[-_]')
_RECORDS = frozenset({'adr', 'adrs', 'decisions'})
_LOCKS = frozenset({'package-lock.json', 'npm-shrinkwrap.json', 'pnpm-lock.yaml', 'bun.lockb', 'go.sum', 'go.work.sum',
                    'packages.lock.json'})
_GENERATED = frozenset({'.git', 'node_modules', '__pycache__', '.next', '.venv', 'dist'})
# Letter case tells no two files apart on Windows and macOS.
_FOLDS = sys.platform in ('win32', 'darwin')


def install(conn: sqlite3.Connection) -> None:
    conn.execute(SCHEMA)


def shared_by_routine(path: str) -> bool:
    """Whether several sessions change this file as a matter of course."""
    parts = PurePosixPath(path.lower()).parts
    if not parts:
        return False
    name = parts[-1]
    return (bool(_GENERATED.intersection(parts)) or name in _LOCKS or name.endswith('.lock') or bool(_NUMBERED.match(name))
            or name in _RECORDS or (name in ('readme.md', 'index.md') and len(parts) > 1 and parts[-2] in _RECORDS))


def located(file: str, folder: str | None) -> tuple[str, str] | None:
    """The checkout a file or folder really lies in and its path there, with
    ``/``; '' is the whole checkout. ``folder`` is where a relative path starts.
    None outside a Git checkout. The file need not exist yet."""
    from .wsl_paths import native_path
    given = os.path.expanduser(native_path(file.strip()))
    if not os.path.isabs(given):
        if not folder:
            raise ValueError(f'Give the absolute path of {file!r}: this session has no folder of its own')
        given = os.path.join(native_path(folder), given)
    try:
        offline.check_path(given)
    except offline.Offline:
        return None  # looking for a checkout there would connect to another computer
    real = os.path.realpath(given)
    at = real
    while True:
        if os.path.lexists(os.path.join(at, '.git')):  # a folder, or a worktree's file
            relative = os.path.relpath(real, at).replace(os.sep, '/')
            return _same(at), '' if relative == '.' else relative
        above = os.path.dirname(at)
        if above == at:
            return None
        at = above


def _same(value: str) -> str:
    return value.casefold() if _FOLDS else value


def overlap(one: str, other: str) -> str | None:
    """The narrower of two paths of one checkout when they are the same or one
    lies in the other, else None."""
    a, b = _same(one), _same(other)
    if a == b or b == '' or a.startswith(b + '/'):
        return one
    return other if a == '' or b.startswith(a + '/') else None


def announce(files: list[str], *, actor: dict, folder: str | None, workspace: str, task: str | None = None) -> dict:
    """Take ``files`` as all that this session plans to change now: what it
    announced before and does not name again is released, and what it names again
    keeps its place and gets a new hour. Answers ``{'files', 'left_out',
    'outside', 'overlaps', 'until'}``; ``overlaps`` are the other sessions'
    announcements that meet them, ``first`` where the other came first."""
    from . import agent_activity
    if len(files) > MOST:
        raise ValueError(f'At most {MOST} files and folders. Announce a folder instead of the files in it')
    kept, left_out, outside = {}, [], []
    for file in files:
        if not isinstance(file, str) or not file.strip():
            raise ValueError('Name files and folders by their paths')
        found = located(file, folder)
        if found is None:
            outside.append(file)
        elif shared_by_routine(found[1]):
            left_out.append(found[1])
        else:
            kept[found] = None
    now, session = time.time(), actor['session']
    with agent_activity.connection() as conn:
        with conn:
            before = {(row['checkout'], row['path']): row['at'] for row in
                      fetch(conn, 'SELECT checkout, path, at FROM checkout_edits WHERE session = ? AND expires_at > ?', (session, now))}
            conn.execute('DELETE FROM checkout_edits WHERE session = ? OR expires_at <= ?', (session, now))
            conn.executemany('INSERT INTO checkout_edits (session, checkout, path, server, workspace, name, client, task, at, expires_at)'
                             ' VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                             [(session, checkout, path, agent_activity.current()['session'], workspace, actor.get('name'), actor.get('client'),
                               task, before.get((checkout, path), now), now + LASTS) for checkout, path in kept])
        met = _overlaps(_open(conn, now, alive=True))
    return {'files': sorted(path or '.' for _, path in kept), 'left_out': left_out, 'outside': outside, 'until': now + LASTS,
            'overlaps': met.get(session, [])}


def release(session: str, *, task: str | None = None) -> None:
    """End this session's announcements, or only those it made for ``task``."""
    from . import agent_activity
    try:
        with agent_activity.connection() as conn, conn:
            conn.execute('DELETE FROM checkout_edits WHERE session = ?' + (' AND task = ?' if task else ''),
                         (session, task) if task else (session,))
    except (sqlite3.Error, OSError):
        pass  # it ends by itself within the hour


def _open(conn: sqlite3.Connection, now: float, *, alive: bool = False) -> list[dict]:
    """The announcements that count: within their hour, by a session that has
    not ended. ``alive`` also asks whether a session's process still runs, which
    Live has just done for its own list."""
    rows = fetch(conn, 'SELECT e.*, s.pid FROM checkout_edits e LEFT JOIN agent_sessions s ON s.id = e.server'
                       ' WHERE e.expires_at > ? AND s.ended_at IS NULL ORDER BY e.at, e.session, e.path', (now,))
    if not alive:
        return rows
    running = {pid: is_alive(pid) for pid in {row['pid'] for row in rows if row['pid']}}
    return [row for row in rows if not row['pid'] or running[row['pid']]]


def _overlaps(rows: list[dict]) -> dict[str, list[dict]]:
    """Per session, the others whose announcements meet its own, each with the
    paths they share and whether the other came first. A session in another
    workspace is not named."""
    checkouts: dict[str, list[dict]] = {}
    for row in rows:
        checkouts.setdefault(row['checkout'], []).append(row)
    met: dict[str, dict[str, dict]] = {}
    for together in checkouts.values():
        for i, first in enumerate(together):
            for second in together[i + 1:]:
                if first['session'] == second['session'] or (path := overlap(first['path'], second['path'])) is None:
                    continue
                for mine, other in ((first, second), (second, first)):
                    known = other['workspace'] == mine['workspace']
                    entry = met.setdefault(mine['session'], {}).setdefault(other['session'], {
                        'name': other['name'] if known else None, 'client': other['client'], 'task': other['task'] if known else None,
                        'first': False, 'files': []})
                    entry['first'] = entry['first'] or other is first
                    if (path or '.') not in entry['files']:
                        entry['files'].append(path or '.')
    return {session: list(others.values()) for session, others in met.items()}


def shown(now: float) -> dict[str, dict]:
    """What Live shows, per session: ``{'files', 'until', 'overlaps'}``."""
    from . import agent_activity
    try:
        with agent_activity.connection() as conn:
            rows = _open(conn, now)
    except (sqlite3.Error, OSError):
        return {}
    met, found = _overlaps(rows), {}
    for row in rows:
        entry = found.setdefault(row['session'], {'files': [], 'until': row['expires_at'], 'overlaps': met.get(row['session'], [])})
        entry['files'].append(row['path'] or '.')
    return found


def remote_shown(value) -> dict | None:
    """A linked device's ``shown`` for one session, as far as a card can read it."""
    def words(items) -> list[str]:
        return [item[:300] for item in items if isinstance(item, str)][:MOST] if isinstance(items, list) else []
    if not isinstance(value, dict) or not words(value.get('files')):
        return None
    overlaps = [{**{key: one[key][:80] if isinstance(one.get(key), str) else None for key in ('name', 'client', 'task')},
                 'first': one.get('first') is True, 'files': words(one.get('files'))}
                for one in (value['overlaps'] if isinstance(value.get('overlaps'), list) else [])[:20] if isinstance(one, dict)]
    return {'files': words(value['files']), 'until': value['until'] if isinstance(value.get('until'), (int, float)) else None,
            'overlaps': [one for one in overlaps if one['files']]}


# ── The words an agent reads ──────────────────────────────────────────

def _listed(paths: list[str], most: int = 5) -> str:
    named = ', '.join('the whole checkout' if path == '.' else path for path in paths[:most])
    return named + (f' and {len(paths) - most} more' if len(paths) > most else '')


def said(result: dict) -> str:
    """The reply to an announcement: the warnings first, then what was taken."""
    lines = []
    for one in result['overlaps']:
        who = one['name'] or 'A session in another workspace'
        client = f" ({one['client']})" if one['client'] else ''
        on = f" for {one['task']}" if one['task'] else ''
        lines.append(f"Warning: {who}{client} already plans to change {_listed(one['files'])} in this checkout{on}. "
                     'Nothing blocks you: agree with it who goes first, work on something else, or use a worktree of your own.'
                     if one['first'] else f"{who}{client} announced {_listed(one['files'])}{on} after you and was told.")
    if result['files']:
        lines.append(f"Announced for an hour: {_listed(result['files'], 10)}. Announce again to renew or change the list; files=[] releases it.")
    elif not (result['left_out'] or result['outside']):
        lines.append('Released what this session had announced.')
    if result['left_out']:
        lines.append(f"Left out, since every session changes such files: {_listed(result['left_out'])}.")
    if result['outside']:
        lines.append(f"Not in a Git checkout, so not announced: {_listed(result['outside'])}.")
    return '\n'.join(lines)
