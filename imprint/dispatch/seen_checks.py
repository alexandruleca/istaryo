"""What this device last saw GitHub say about each revision of a pull request (ADR 0660).

The Dispatcher already asks GitHub for a repository's open pull requests
(``prs.open_pulls``, ``prs.find``) and for a base branch's CI (``base_ci``).
What those answers say about each head is kept here, so that a page can show
which checks ran on which revision without asking again. Nothing here asks
GitHub, and an answer that a page read came by is kept by the next reader
that is not a page: reading a page writes nothing.

One row stands for one head on one base. A new head, or the same head on
another base, starts its own row and takes nothing over from the old one.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import threading
import time
from contextlib import closing
from datetime import datetime

from .. import page_reading
from ..sqlite_rows import fetch
from . import git, store

KEPT = 90 * 24 * 3600  # how long a revision's checks are kept after they were last seen
MAX_CHECKS = 200  # of one revision
_FAILED = {'FAILURE', 'ERROR', 'TIMED_OUT', 'STARTUP_FAILURE', 'ACTION_REQUIRED'}
_RUNNING = {'QUEUED', 'IN_PROGRESS', 'WAITING', 'PENDING', 'REQUESTED'}
_OS = (('windows', re.compile(r'(?<![a-z])win(?:dows|32|64)?(?![a-z])')),
       ('macos', re.compile(r'(?<![a-z])(?:mac ?os|mac|osx|darwin|apple)(?![a-z])')),
       ('linux', re.compile(r'(?<![a-z])(?:linux|ubuntu|debian|fedora|alpine)(?![a-z])')))
_ARCH = (('arm64', re.compile(r'(?<![a-z0-9])(?:arm64|aarch64|arm|apple silicon)(?![a-z0-9])')),
         ('x64', re.compile(r'(?<![a-z0-9])(?:x64|x86[_-]64|amd64|intel)(?![a-z0-9])')))
_EMULATED = re.compile(r'(?<![a-z])(?:emulat(?:ed|ion|or)|qemu)(?![a-z])')
_lock = threading.Lock()
# repository -> what page reads were told and nothing kept yet: (when, pull requests, every open one)
_waiting: dict[str, list[tuple[float, list[dict], bool]]] = {}
MAX_WAITING = 50  # answers of one repository

TABLES = (
    'CREATE TABLE IF NOT EXISTS pr_seen (repo TEXT NOT NULL, number INTEGER NOT NULL, head TEXT NOT NULL,'
    ' base TEXT NOT NULL, branch TEXT NOT NULL, url TEXT NOT NULL, state TEXT NOT NULL, draft INTEGER NOT NULL,'
    ' decision TEXT NOT NULL, approved_at REAL, merge_commit TEXT, checks TEXT NOT NULL, first_at REAL NOT NULL,'
    ' seen_at REAL NOT NULL, PRIMARY KEY (repo, number, head, base))',
    'CREATE INDEX IF NOT EXISTS idx_pr_seen_branch ON pr_seen(branch)',
    'CREATE TABLE IF NOT EXISTS ci_seen (repo TEXT NOT NULL, commit_id TEXT NOT NULL, workflow TEXT NOT NULL,'
    ' event TEXT NOT NULL, branch TEXT NOT NULL, status TEXT NOT NULL, conclusion TEXT NOT NULL, url TEXT NOT NULL,'
    ' seen_at REAL NOT NULL, PRIMARY KEY (repo, commit_id, workflow, event, branch))',
)


def _text(value, limit: int = 300) -> str:
    return value[:limit] if isinstance(value, str) else ''


def _when(value) -> float | None:
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp() if value else None
    except (AttributeError, ValueError):
        return None


def outcome(status, conclusion) -> str:
    """One check in this module's words: ``passed``, ``failed``, ``running``,
    ``queued``, ``skipped``, ``neutral``, ``missing`` (required but never
    reported) or ``unknown``, which is also what a cancelled or a stale check
    is, and any word GitHub adds later."""
    ended, now = _text(conclusion).upper(), _text(status).upper()
    if ended == 'SUCCESS':
        return 'passed'
    if ended in _FAILED:
        return 'failed'
    if ended == 'SKIPPED':
        return 'skipped'
    if ended == 'NEUTRAL':
        return 'neutral'
    if ended == 'EXPECTED':
        return 'missing'
    if ended in _RUNNING or (not ended and now in _RUNNING):
        return 'running' if 'IN_PROGRESS' in (ended, now) else 'queued'
    return 'unknown'


def platform_named(name: str) -> dict:
    """The platform a check's own name says it ran on, each part None when
    the name does not say: GitHub's list names no runner. ``emulated`` is
    True only when the name says so, and is never guessed as native."""
    words = name.lower()
    return {'os': next((label for label, found in _OS if found.search(words)), None),
            'arch': next((label for label, found in _ARCH if found.search(words)), None),
            'emulated': True if _EMULATED.search(words) else None}


def check_facts(check: dict) -> dict:
    """One entry of a pull request's checks, a check run or a commit status.
    ``trigger`` is None: GitHub's list does not say what started a check."""
    name = _text(check.get('name') or check.get('context')) or 'check'
    workflow = _text(check.get('workflowName'))
    status, conclusion = check.get('status'), check.get('conclusion') or check.get('state')
    return {'name': name, 'workflow': workflow, 'status': _text(status).lower(),
            'conclusion': _text(conclusion).lower(), 'outcome': outcome(status, conclusion),
            **platform_named(f'{workflow} {name}'), 'trigger': None,
            'url': _text(check.get('detailsUrl') or check.get('targetUrl'), 1000),
            'started_at': _when(check.get('startedAt')), 'ended_at': _when(check.get('completedAt'))}


def _row(repo: str, pr: dict, at: float) -> tuple | None:
    number, head, base = pr.get('number'), _text(pr.get('headRefOid')).lower(), _text(pr.get('baseRefName'))
    # A fork can name its branch like a Task's: its checks say nothing about the Task.
    if not isinstance(number, int) or not head or not base or pr.get('isCrossRepository'):
        return None
    checks = [check_facts(check) for check in (pr.get('statusCheckRollup') or [])[:MAX_CHECKS]
              if isinstance(check, dict)]
    merge = pr.get('mergeCommit')
    decision = _text(pr.get('reviewDecision')).upper()
    return (repo.lower(), number, head, base, _text(pr.get('headRefName')), _text(pr.get('url'), 1000),
            _text(pr.get('state')).upper() or 'OPEN', int(bool(pr.get('isDraft'))), decision,
            at if decision == 'APPROVED' else None,
            _text(merge.get('oid')).lower() or None if isinstance(merge, dict) else None,
            json.dumps(checks, ensure_ascii=False), at, at)


def _reading_a_page() -> bool:
    return page_reading.current() is not None or git._local_deadline.get() is not None  # noqa: SLF001


def _failed(error: Exception) -> None:
    """The record is for showing: a store that cannot be written never stops a landing."""
    print(f'[imprint] dispatcher could not keep what GitHub said about checks: {error}', file=sys.stderr, flush=True)


def _keep(repo: str, pulls: list[dict], at: float, every_open: bool) -> None:
    rows = [row for row in (_row(repo, pr, at) for pr in pulls if isinstance(pr, dict)) if row]
    if not rows and not every_open:
        return
    try:
        with closing(store._connect()) as conn, conn:  # noqa: SLF001
            conn.executemany(
                'INSERT INTO pr_seen VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)'
                ' ON CONFLICT (repo, number, head, base) DO UPDATE SET branch = excluded.branch, url = excluded.url,'
                ' state = excluded.state, draft = excluded.draft, decision = excluded.decision,'
                ' approved_at = COALESCE(pr_seen.approved_at, excluded.approved_at),'
                ' merge_commit = COALESCE(excluded.merge_commit, pr_seen.merge_commit), checks = excluded.checks,'
                ' seen_at = excluded.seen_at WHERE excluded.seen_at >= pr_seen.seen_at', rows)
            if every_open:  # merged or closed since: which of the two the next lookup of its branch says
                conn.execute("UPDATE pr_seen SET state = 'ENDED' WHERE repo = ? AND state = 'OPEN' AND seen_at < ?"
                             ' AND number NOT IN (SELECT value FROM json_each(?))',
                             (repo.lower(), at, json.dumps([row[1] for row in rows])))
            conn.execute('DELETE FROM pr_seen WHERE seen_at < ?', (at - KEPT,))
    except sqlite3.Error as error:
        _failed(error)


def remember(repo: str, pulls: list[dict], *, every_open: bool = False) -> None:
    """Keep what GitHub just said about these pull requests of ``repo``;
    ``every_open`` when they are all that are open there."""
    at = time.time()
    if _reading_a_page():
        with _lock:
            _waiting[repo] = [*_waiting.get(repo, []), (at, list(pulls), every_open)][-MAX_WAITING:]
        return
    settle(repo)
    _keep(repo, pulls, at, every_open)


def settle(repo: str) -> None:
    """Keep the answers page reads got, now that no page is being read."""
    if repo not in _waiting or _reading_a_page():
        return
    with _lock:
        held = _waiting.pop(repo, [])
    for at, pulls, every_open in held:
        _keep(repo, pulls, at, every_open)


def remember_run(repo: str, run: dict, *, workflow: str) -> None:
    """Keep one workflow run GitHub just named, by the commit it ran on."""
    commit = _text(run.get('head_sha')).lower()
    if not commit or _reading_a_page():
        return
    at = time.time()
    try:
        with closing(store._connect()) as conn, conn:  # noqa: SLF001
            conn.execute('INSERT OR REPLACE INTO ci_seen VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                         (repo.lower(), commit, workflow, _text(run.get('event')), _text(run.get('head_branch')),
                          _text(run.get('status')).lower(), _text(run.get('conclusion')).lower(),
                          _text(run.get('html_url'), 1000), at))
            conn.execute('DELETE FROM ci_seen WHERE seen_at < ?', (at - KEPT,))
    except sqlite3.Error as error:
        _failed(error)


def pulls_of(branches: list[str], prefixes: list[str]) -> list[dict]:
    """Every revision kept of the pull requests from these branches, or from
    a branch that starts with one of ``prefixes``, oldest first."""
    if not store._db_path().exists():  # noqa: SLF001 — reading a page makes no store
        return []
    where = ['branch IN (SELECT value FROM json_each(?))']
    params: list[str] = [json.dumps(branches)]
    for prefix in prefixes:
        where.append('(branch >= ? AND branch < ?)')
        params += [prefix, prefix[:-1] + chr(ord(prefix[-1]) + 1)]
    with closing(store._connect()) as conn:  # noqa: SLF001
        rows = fetch(conn, f"SELECT * FROM pr_seen WHERE {' OR '.join(where)} ORDER BY first_at, seen_at", params)
    return [{**row, 'checks': json.loads(row['checks']), 'draft': bool(row['draft'])} for row in rows]


def runs_on(commits: list[str]) -> list[dict]:
    """The workflow runs kept for these full commits, newest answer first, as checks."""
    if not commits or not store._db_path().exists():  # noqa: SLF001
        return []
    with closing(store._connect()) as conn:  # noqa: SLF001
        rows = fetch(conn, 'SELECT * FROM ci_seen WHERE commit_id IN (SELECT value FROM json_each(?))'
                           ' ORDER BY seen_at DESC', (json.dumps([commit.lower() for commit in commits]),))
    return [{'repo': row['repo'], 'commit': row['commit_id'], 'name': row['workflow'], 'branch': row['branch'],
             'trigger': row['event'],
             'status': row['status'], 'conclusion': row['conclusion'],
             'outcome': outcome(row['status'], row['conclusion']), 'url': row['url'], 'seen_at': row['seen_at']}
            for row in rows]


def reset() -> None:
    """Forget the answers waiting to be kept (tests)."""
    with _lock:
        _waiting.clear()
