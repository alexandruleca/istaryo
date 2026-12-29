"""The work in other projects that a Task comes from (ADR 0687).

A follow-up filed while working in one project may be worked in another's
repository, which may be public, and its text holds the first project's names.
The Board tells its session so. It knows from its own records: the Task the
session that filed it had claimed last, and the Tasks its text names. Whether
a repository is public is not asked, since a private one can be published later.
"""

from __future__ import annotations

import json
import re
import sqlite3

from .sessions import known_as
from .store import ID_ALPHABET, ID_LENGTH, _reading, _state, _uid
from .text import one_line
from .work import project_source

_NAMED = re.compile(rf'\bT-[{ID_ALPHABET}]{{{ID_LENGTH}}}\b', re.IGNORECASE)
_SHOWN = 3


def _worked_by_its_creator(conn: sqlite3.Connection, uid: str) -> str | None:
    """The Task (by uid) that the session which filed ``uid`` had claimed last."""
    made = conn.execute("SELECT session, data, hlc, id FROM events WHERE task = ? AND kind = 'created' "
                        'ORDER BY hlc, id LIMIT 1', (uid,)).fetchone()
    if made is None:
        return None
    # A Dispatched session's server may file it before the client took the claim over (ADR 0375).
    run = json.loads(made['data']).get('generation_session')
    session = run if isinstance(run, str) and run else made['session']
    if not session:
        return None  # the person filed it
    names = json.dumps(list(known_as(session)))  # also what its agent claimed before /clear (ADR 0697)
    claimed = conn.execute("SELECT task FROM events WHERE kind = 'claimed' AND session IN (SELECT value FROM json_each(?)) "
                           'AND (hlc, id) < (?, ?) ORDER BY hlc DESC, id DESC LIMIT 1',
                           (names, made['hlc'], made['id'])).fetchone()
    return claimed['task'] if claimed else None


def _one_repository(project: str, other: str, workspace: str | None) -> bool:
    """Whether both names stand for one repository, as a renamed project's
    old and new ones do: by where the Board says each is cloned from, and
    without that for both by the folder this device maps them to."""
    from .. import workspace_policy
    from ..dispatch.setup import repository
    sources = [project_source(name, workspace) for name in (project, other)]
    if all(sources):
        return repository(sources[0]['remote']) == repository(sources[1]['remote'])
    folders = [workspace_policy.project_root(name, workspace) for name in (project, other)]
    return None not in folders and folders[0] == folders[1]


def elsewhere(task: str, workspace: str | None = None) -> list[dict]:
    """The Tasks of other projects that ``task`` comes from, each with its
    ``id`` and ``project``. Another name of the same repository is none."""
    with _reading(workspace) as conn:
        uid = _uid(conn, task)
        state = _state(conn, uid)
        found = [_worked_by_its_creator(conn, uid)]
        text = '\n'.join([state['title'], state['description'], *state['appended'], *state['acceptance']])
        for ref in dict.fromkeys(ref.lower() for ref in _NAMED.findall(text)):
            try:
                found.append(_uid(conn, ref))
            except LookupError:
                pass  # deleted, or on another workspace's Board
        others = []
        for other in dict.fromkeys(uid for uid in found if uid):
            row = conn.execute("SELECT id, json_extract(state, '$.project') AS project FROM tasks WHERE uid = ?",
                               (other,)).fetchone()
            if row and row['project'] != state['project']:
                others.append({'id': row['id'], 'project': row['project']})
    return [other for other in others if not _one_repository(state['project'], other['project'], workspace)]


def public_title(state: dict, workspace: str | None = None) -> str:
    """The Task's title where Istaryo itself publishes it, as in the name of a
    branch it makes; empty when the Task comes from another project's work,
    whose names the title may hold."""
    return '' if elsewhere(state['id'], workspace) else state['title']


def notice(task: str, workspace: str | None = None) -> list[str]:
    """What the session that works ``task`` is told: one line, or none when it comes from its own project."""
    try:
        others = elsewhere(task, workspace)
    except LookupError:
        return []
    if not others:
        return []
    named = ', '.join(f"{other['id']} ({one_line(other['project'])})" for other in others[:_SHOWN])
    more = f' and {len(others) - _SHOWN} more' if len(others) > _SHOWN else ''
    return [f'Comes from work in another project: {named}{more}. Keep its names out of what this repository publishes '
            '(commits, branch, pull request, docs, ADRs, tests): write a neutral example there, and leave the real case on the Board.']
