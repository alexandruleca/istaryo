"""Which Task and role each token use belongs to (ADR 0661).

A use is given to a Task only when a Dispatched run covers it, or when the
session held exactly one Task as it happened. Everything else stays
unassigned, with the reason. A sub-agent's use follows the session that
started it, and one whose parent is unknown follows none.

The roles: ``work``, and ``rework`` once the Task came back from Review;
``review``; ``landing``; ``refine`` and ``mend``. The review of a whole
Feature belongs to the Feature.
"""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing

from . import config, usage_collect, usage_store
from .sqlite_rows import fetch

ROLES = ('refine', 'work', 'rework', 'review', 'landing', 'mend')
REASONS = ('no_task', 'several_tasks', 'shared_session', 'unknown_parent')
MARGIN = 60.0       # a client writes its last record a little after its run ended
RECENT = 900.0      # a conversation used this lately is looked at again
REWRITTEN = 3600.0  # and what it used this lately may still change its Task
DEPTH = 8           # sub-agents of sub-agents
_FROM = 'dispatched:'
_RUN_ROLES = {'work': 'work', 'takeover': 'work', 'review': 'review', 'shepherd': 'review', 'refine': 'refine', 'mend': 'mend',
              'landing': 'landing', 'land': 'landing', 'deploy': 'landing'}
_ACTIVE = ('backlog', 'ready', 'in_progress')


def history(events: list[dict]) -> dict:
    """What a Task's events say of the work on it: ``holds``, each claim with
    ``session``, ``client``, ``device``, ``from``, ``to`` (None while held),
    the Dispatched ``run`` it began in and its ``roles`` as ``(since, role)``;
    and ``returned``, when it first came back from Review."""
    from .tasks.state import _fold
    holds: list[dict] = []
    seen = {'status': None, 'returned': None, 'at': 0.0, 'hold': None}

    def role(hold: dict, status: str) -> str:
        if hold['landing']:
            return 'landing'
        if hold['reviewing'] and status != 'in_progress':
            return 'review'
        return 'rework' if seen['returned'] is not None else 'work'

    def look(state: dict, event: dict) -> None:
        at = seen['at'] = max(seen['at'], event['recorded_at'])   # another device's clock may lag
        before, status, hold, holder = seen['status'], state['status'], seen['hold'], state['holder']
        if before == 'review' and status in _ACTIVE and seen['returned'] is None:
            seen['returned'] = at
        if hold and (holder is None or holder['claim'] != hold['claim']):
            hold['to'] = at
        if holder and (hold is None or holder['claim'] != hold['claim']):
            run = holder['session'][len(_FROM):] if (holder['session'] or '').startswith(_FROM) else None
            if hold and event['data'].get('replaces') == hold['claim'] and holder.get('token_hash') == hold['token']:
                run = run or hold['run']   # the run's own session took over the claim made for it
            hold = {'claim': holder['claim'], 'session': holder['session'], 'client': holder['client'], 'device': holder['device'],
                    'token': holder.get('token_hash'), 'landing': bool(holder.get('landing')), 'reviewing': before == 'review',
                    'run': run, 'from': at, 'to': None, 'roles': []}
            holds.append(hold)
        hold = hold if holder else None
        if hold and (not hold['roles'] or hold['roles'][-1][1] != role(hold, status)):
            hold['roles'].append((at, role(hold, status)))
        seen['status'], seen['hold'] = status, hold

    _fold(events, on_event=look)
    return {'holds': holds, 'returned': seen['returned']}


def _role_at(hold: dict, at: float) -> str:
    found = hold['roles'][0][1]
    for since, role in hold['roles']:
        if since <= at:
            found = role
    return found


def run_role(run: dict, returned: float | None) -> str:
    """The role of a Dispatched run on a Task that first came back from Review at ``returned``."""
    role = _RUN_ROLES.get(run['role'], run['role'])
    return 'rework' if role == 'work' and returned is not None and returned <= run['started_at'] + MARGIN else role


def _names(ids) -> str:
    return json.dumps(sorted(ids))


class _Conversations:
    """The conversations asked about and those that started them."""

    def __init__(self, conn: sqlite3.Connection, wanted: set[tuple[str, str]]):
        self.rows: dict[tuple[str, str], dict] = {}
        self.sessions: dict[tuple[str, str], list[str]] = {}
        self.runs: dict[tuple[str, str], set[str]] = {}
        self.shared: set[str] = set()
        missing = set(wanted)
        for _ in range(DEPTH):
            for row in fetch(conn, 'SELECT client, id, relation, parent, workspace FROM conversations'
                                   ' WHERE id IN (SELECT value FROM json_each(?))', (_names({name for _, name in missing}),)):
                self.rows[(row['client'], row['id'])] = row
            for key in missing:
                self.rows.setdefault(key, {'client': key[0], 'id': key[1], 'relation': None, 'parent': None, 'workspace': None})
            missing = {(row['client'], row['parent']) for row in self.rows.values() if row['parent']} - self.rows.keys()
            if not missing:
                break
        for row in fetch(conn, 'SELECT session, client, conversation, run, (SELECT COUNT(*) FROM served o WHERE o.session = s.session) AS many'
                               ' FROM served s WHERE conversation IN (SELECT value FROM json_each(?))',
                         (_names({name for _, name in self.rows}),)):
            key = (row['client'], row['conversation'])
            self.sessions.setdefault(key, []).append(row['session'])
            if row['run']:
                self.runs.setdefault(key, set()).add(row['run'])
            if row['many'] > 1:
                self.shared.add(row['session'])


class _Work:
    """What the Boards and the Dispatcher say of these conversations."""

    def __init__(self, conversations: _Conversations):
        from .tasks.sessions import conversation, process
        self.conversations = conversations
        self.names = {key: [conversation(key[1]), *(process(session) for session in conversations.sessions.get(key, ()))]
                      for key in conversations.rows}
        self.holds: dict[str, list[dict]] = {}
        self.returned: dict[str, float | None] = {}
        sessions = {name for names in self.names.values() for name in names}
        self._boards(sessions)
        self.runs = self._runs({run for runs in conversations.runs.values() for run in runs}
                               | {hold['run'] for holds in self.holds.values() for hold in holds if hold['run']},
                               {key[1] for key in conversations.rows})
        self.runs_of: dict[tuple[str, str], list[dict]] = {}
        for key, names in self.names.items():
            of = {*conversations.runs.get(key, ()), *(hold['run'] for name in names for hold in self.holds.get(name, ()) if hold['run'])}
            self.runs_of[key] = [run for run in self.runs if run['id'] in of or run['conversation'] == key[1]]

    def _take(self, conn, workspace: str, uids: set[str]) -> None:
        from .tasks.store import _events_of
        for uid, events in _events_of(conn, uids - self.returned.keys()).items():
            try:
                found = history(events)
            except LookupError:
                continue   # its creation did not arrive yet
            self.returned[uid] = found['returned']
            for hold in found['holds']:
                self.holds.setdefault(hold['session'], []).append({**hold, 'task': uid, 'workspace': workspace})

    def _boards(self, sessions: set[str]) -> None:
        from .tasks.store import _reading
        for workspace in config.get_known_workspaces():
            with _reading(workspace) as conn:
                if conn is not None:
                    self._take(conn, workspace, {row['task'] for row in fetch(
                        conn, "SELECT DISTINCT task FROM events WHERE kind = 'claimed' AND session IN (SELECT value FROM json_each(?))",
                        (_names(sessions),))})

    def _runs(self, ids: set[str], conversations: set[str]) -> list[dict]:
        from .dispatch import store
        from .tasks.store import _reading, _uid
        if not store._db_path().exists():
            return []
        with closing(store._connect()) as conn:
            found = fetch(conn, 'SELECT id, workspace, task, task_uid, role, conversation, started_at, ended_at, refs FROM runs'
                                ' WHERE id IN (SELECT value FROM json_each(?1)) OR conversation IN (SELECT value FROM json_each(?2))'
                                ' ORDER BY started_at', (_names(ids), _names(conversations)))
        for workspace in {run['workspace'] for run in found}:
            with _reading(workspace) as conn:
                runs = [run for run in found if run['workspace'] == workspace]
                for run in runs:
                    feature = combined_feature(run)
                    try:
                        run['uid'] = _uid(conn, feature) if feature else run['task_uid'] or (_uid(conn, run['task']) if run['task'] else None)
                    except (LookupError, ValueError):
                        run['uid'] = None   # a Task that was deleted
                if conn is not None:
                    self._take(conn, workspace, {run['uid'] for run in runs if run['uid']})
        return found

    def _run(self, run: dict) -> tuple:
        return (run['workspace'], run['uid'], run_role(run, self.returned.get(run['uid'])), run['id'], None if run['uid'] else 'no_task')

    def _none(self, key: tuple[str, str], why: str) -> tuple:
        """No Task: the use stays with the workspace of the session, or of the one that started it."""
        rows = self.conversations.rows
        for _ in range(DEPTH):
            row = rows.get(key) or {}
            if row.get('workspace') or not row.get('parent'):
                break
            key = (key[0], row['parent'])
        return ((rows.get(key) or {}).get('workspace'), None, None, None, why)

    def at(self, key: tuple[str, str], at: float, depth: int = 0) -> tuple:
        """``(workspace, task, role, run, why)`` of what a conversation used then."""
        row = self.conversations.rows.get(key)
        if row is None or depth > DEPTH:
            return self._none(key, 'unknown_parent')
        for margin in (0.0, MARGIN):
            covering = [run for run in self.runs_of[key]
                        if run['started_at'] - margin <= at <= (run['ended_at'] or float('inf')) + margin]
            given = {(uid, role): (workspace, uid, role, run, why) for workspace, uid, role, run, why in map(self._run, covering)}
            if len(given) == 1:
                return next(iter(given.values()))
            if given:
                return self._none(key, 'several_tasks')
        held: dict[str, dict] = {}
        shared = False
        for name in self.names[key]:
            for hold in self.holds.get(name, ()):
                if hold['from'] <= at < (hold['to'] if hold['to'] is not None else float('inf')):
                    if name.partition(':')[2] in self.conversations.shared and not name.startswith('conversation:'):
                        shared = True   # its server had other conversations too, and the claim does not say which
                    else:
                        held[hold['task']] = hold
        if len(held) == 1:
            hold = next(iter(held.values()))
            return (hold['workspace'], hold['task'], _role_at(hold, at), None, None)
        if held or shared:
            return self._none(key, 'several_tasks' if held else 'shared_session')
        if row['relation'] == 'child':
            if row['parent'] is None:
                return self._none(key, 'unknown_parent')
            return self.at((key[0], row['parent']), at, depth + 1)
        return self._none(key, 'no_task')


def combined_feature(run: dict) -> str | None:
    """The Feature a run reviewed as a whole."""
    from .dispatch.dispatched import combined_review
    found = combined_review(run)
    return found.get('feature') if isinstance(found, dict) else None


def assign(now: float | None = None) -> int:
    """Give each new use to its Task, and look again at those of the last
    hour in the conversations used lately; how many changed. What was
    observed stays as it is."""
    now = time.time() if now is None else now
    with usage_store.reading() as conn:
        if conn is None:
            return 0
        rows = fetch(conn, """
            SELECT client, id, conversation, at, workspace, task, role, run, why FROM increments WHERE task IS NULL AND why IS NULL
            UNION
            SELECT i.client, i.id, i.conversation, i.at, i.workspace, i.task, i.role, i.run, i.why
            FROM conversations c JOIN increments i ON i.client = c.client AND i.conversation = c.id
            WHERE c.last_at >= ? AND i.at >= ?
        """, (now - RECENT, now - REWRITTEN))
        if not rows:
            return 0
        conversations = _Conversations(conn, {(row['client'], row['conversation']) for row in rows})
    work = _Work(conversations)
    changed = []
    for row in rows:
        given = work.at((row['client'], row['conversation']), row['at'])
        if given != (row['workspace'], row['task'], row['role'], row['run'], row['why']):
            changed.append((*given, row['client'], row['id']))
    if changed:
        with usage_store.writing() as conn:
            conn.executemany('UPDATE increments SET workspace = ?, task = ?, role = ?, run = ?, why = ? WHERE client = ? AND id = ?', changed)
    return len(changed)


def meter(now: float | None = None) -> None:
    """The token meter's pass: read what is new, say what it was for, and
    tell the person of a Task near its budget."""
    from . import task_budgets
    usage_collect.collect(now)
    assign(now)
    task_budgets.check(now)
