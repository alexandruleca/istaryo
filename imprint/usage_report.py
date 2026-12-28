"""What this device's agents used, by Task, by session and in a workspace
(ADR 0661), with an estimate at API prices (ADR 0662). Each answer is of one
workspace, and says what is missing: a use nobody recorded is never shown as
zero.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from contextlib import closing
from datetime import date, timedelta

from . import task_usage, token_prices, usage_store
from .page_reading import page_reading
from .sqlite_rows import fetch

STALE = 300.0       # the meter runs once a minute; after this long its last look is old
SHORT = 60.0        # a claim shorter than this may have used nothing
FAILED = ('failed', 'lost', 'stopped')   # how a run that did not finish its work ended
NO_SESSION = ('refused', 'prepared')     # and one that started no agent
GIT_ONLY = ('land', 'deploy')
SHOWN = 20          # Tasks and models a workspace's report names

_SUMS = ', '.join(f'SUM({name}) AS {name}' for name in usage_store.COUNTS)


def _tokens(row: dict) -> int:
    """Everything given to a model and written by it. ``thinking`` is part of
    the output, or the client does not say whether it is."""
    return sum(row[name] for name in usage_store.COUNTS if name != 'thinking')


def _figures(rows: list[dict]) -> dict:
    return {'tokens': sum(map(_tokens, rows)), 'counts': {name: sum(row[name] for row in rows) for name in usage_store.COUNTS},
            'estimate': token_prices.estimate(rows)}


def _recorded(rows: list[dict]) -> dict:
    """The same, and nothing at all rather than zero when none was recorded."""
    return _figures(rows) if rows else {'tokens': None, 'counts': None, 'estimate': None}


# What a use can be grouped by that is no column: its local date.
_WORKED_OUT = {'day': "date(at, 'unixepoch', 'localtime') AS day"}


def _grouped(conn, by: tuple[str, ...], where: str, params: tuple) -> list[dict]:
    """The uses added up by these columns and by what decides their price."""
    if conn is None:
        return []
    by = (*by, *(name for name in token_prices.BY if name not in by))
    return fetch(conn, f"SELECT {', '.join(_WORKED_OUT.get(name, name) for name in by)}, {token_prices.BAND} AS band, {_SUMS} FROM increments WHERE {where}"
                       f" GROUP BY {', '.join(by)}, band", params)


def used(conn, workspace: str, uid: str) -> dict:
    """What one Task used in all, as its report says it."""
    return _recorded(_grouped(conn, (), 'increments.workspace = ? AND task = ?', (workspace, uid)))


def _plans(conn, where: str, params: tuple) -> list[dict]:
    """The subscriptions the clients report for these uses: such use is not paid by the token."""
    return fetch(conn, 'SELECT DISTINCT c.client AS client, c.plan AS plan FROM conversations c WHERE c.plan IS NOT NULL AND EXISTS ('
                       f'SELECT 1 FROM increments WHERE increments.client = c.client AND increments.conversation = c.id AND {where})'
                       ' ORDER BY c.client, c.plan', params) if conn else []


def _counted(conn, now: float) -> dict:
    """``counted_at``, when the meter last looked (None before it did), and whether that is ``stale``."""
    at = next((row['at'] for row in fetch(conn, 'SELECT at FROM passes')), None) if conn else None
    return {'counted_at': at, 'stale': at is None or now - at > STALE}


# ── A Task or a Feature ─────────────────────────────────────────

def _runs(workspace: str, uids: dict[str, str]) -> list[dict]:
    """The Dispatched runs that started an agent on these Tasks (uid → id), each with its ``uid``."""
    from .dispatch import store
    if not store._db_path().exists():
        return []
    with closing(store._connect()) as conn:
        found = fetch(conn, 'SELECT id, task, task_uid, client, role, started_at, ended_at, outcome, refs FROM runs WHERE workspace = ?1 AND ('
                            ' task IN (SELECT value FROM json_each(?2)) OR task_uid IN (SELECT value FROM json_each(?3))'
                            """ OR refs LIKE '%"combined"%')""",
                      (workspace, json.dumps(list(uids.values())), json.dumps(list(uids))))
    by_id = {name: uid for uid, name in uids.items()}
    kept = []
    for run in found:
        feature = task_usage.combined_feature(run)
        uid = by_id.get(feature) if feature else run['task_uid'] or by_id.get(run['task'])
        if uid in uids and run['outcome'] not in NO_SESSION and run['role'] not in GIT_ONLY:
            kept.append({**run, 'uid': uid})
    return kept


def _missing(conn, histories: dict[str, dict], runs: list[dict], used: list[dict]) -> tuple[list[dict], int]:
    """The work whose use is not known, by role, client and why, and how
    many claims were held on other devices, which count for themselves."""
    from .agents_live import TOKENLESS
    from .tasks.actors import _device, client_id
    counted_runs = {row['run'] for row in used if row['run']}
    device, elsewhere, found = _device(), 0, Counter()

    def why(client: str | None, running: bool) -> str:
        known = client_id(client) or ''
        return 'not_reported' if known in TOKENLESS or known.endswith('-hosted') else 'running' if running else 'not_found'

    for run in runs:
        if run['id'] not in counted_runs:
            role = task_usage.run_role(run, histories[run['uid']]['returned'])
            found[(role, client_id(run['client']) or 'unknown', why(run['client'], run['ended_at'] is None))] += 1
    claims = [(uid, hold) for uid, history in histories.items() for hold in history['holds']
              if not hold['run'] and (hold['to'] is None or hold['to'] - hold['from'] >= SHORT)]
    names = {hold['session'].partition(':')[2] for _, hold in claims}
    seen = {(row['task'], row['name']) for row in fetch(conn, """
        SELECT DISTINCT i.task AS task, i.conversation AS name FROM increments i WHERE i.task IN (SELECT value FROM json_each(?1))
        UNION SELECT DISTINCT i.task, s.session FROM increments i JOIN served s ON s.client = i.client AND s.conversation = i.conversation
        WHERE i.task IN (SELECT value FROM json_each(?1))
    """, (json.dumps(list(histories)),))} if conn and names else set()
    for uid, hold in claims:
        if hold['device'] != device:
            elsewhere += 1
        elif (uid, hold['session'].partition(':')[2]) not in seen:
            found[(hold['roles'][0][1], client_id(hold['client']) or 'unknown', why(hold['client'], hold['to'] is None))] += 1
    return [{'role': role, 'client': client, 'why': reason, 'count': count} for (role, client, reason), count in sorted(found.items())], elsewhere


def of_task(task: str, workspace: str | None = None, now: float | None = None) -> dict:
    """What a Task used, or a Feature with its Tasks: ``roles`` with their
    tokens and how much of them went to runs that ``failed``, ``missing``
    (work whose use is not known), ``elsewhere`` (claims held on other
    devices) and when it was counted. A role is named only when it was used
    or is missing."""
    from .tasks.store import _events_of, _reading, _uid, _workspace
    from .tasks.view import _view
    now = time.time() if now is None else now
    with page_reading():
        with _reading(workspace) as board:
            uid = _uid(board, task)
            view = _view(board)
            state = view.by_uid[uid]
            members = view.tasks_of.get(uid, []) if uid in view.features else []
            uids = {uid: state['id'], **{member['uid']: member['id'] for member in members}}
            histories = {name: task_usage.history(events) for name, events in _events_of(board, uids).items()}
        place = _workspace(workspace)
        runs = _runs(place, uids)
        with usage_store.reading() as conn:
            which = 'increments.workspace = ? AND task IN (SELECT value FROM json_each(?))', (place, json.dumps(list(uids)))
            rows, plans = _grouped(conn, ('task', 'role', 'run'), *which), _plans(conn, *which)
            missing, elsewhere = _missing(conn, histories, runs, rows)
            told = _counted(conn, now)
    ended = {run['id']: run['outcome'] for run in runs}
    roles = []
    for role in task_usage.ROLES:
        mine = [row for row in rows if row['role'] == role]
        lacking = [item for item in missing if item['role'] == role]
        if mine or lacking:
            failed = [row for row in mine if ended.get(row['run']) in FAILED]
            roles.append({'role': role, **_recorded(mine),
                          'failed': sum(map(_tokens, failed)), 'missing': lacking})
    return {'task': state['id'], 'uid': uid, 'kind': 'feature' if uid in view.features else 'task', 'workspace': place, **_recorded(rows), 'roles': roles, 'plans': plans,
            'missing': missing, 'elsewhere': elsewhere, **told,
            'tasks': [{'id': member['id'], 'title': member['title'], **_recorded(mine)}
                      for member in members for mine in [[row for row in rows if row['task'] == member['uid']]]]}


# ── A workspace ─────────────────────────────────────────────────

def of_workspace(workspace: str, days: int = 7, now: float | None = None) -> dict:
    """The last days of a workspace on this device, sub-agents included: the
    ``tokens``, those ``assigned`` to a Task by Task, those ``unassigned`` by
    why, and by model. Assigned and unassigned add up to the total."""
    now = time.time() if now is None else now
    since = _since(days, now)
    from .tasks.store import _reading
    from .tasks.view import _view
    with page_reading():
        with usage_store.reading() as conn:
            which = 'increments.workspace = ? AND at >= ?', (workspace, since)
            rows, plans = _grouped(conn, ('task', 'why'), *which), _plans(conn, *which)
            lost = _grouped(conn, ('why',), 'workspace IS NULL AND at >= ?', (since,))
            told = _counted(conn, now)
        with _reading(workspace) as board:
            known = _view(board).by_uid if board else {}
    given = [row for row in rows if row['task']]

    def split(name: str, among: list[dict]) -> list[tuple[str | None, list[dict]]]:
        parts: dict[str | None, list[dict]] = {}
        for row in among:
            parts.setdefault(row[name], []).append(row)
        return sorted(parts.items(), key=lambda part: -sum(map(_tokens, part[1])))

    return {
        'workspace': workspace, 'days': days, **_figures(rows), 'plans': plans, 'assigned': _figures(given),
        'tasks': [{'id': known.get(uid, {}).get('id'), 'title': known.get(uid, {}).get('title'), **_figures(mine)}
                  for uid, mine in split('task', given)[:SHOWN]],
        'more_tasks': max(0, len({row['task'] for row in given}) - SHOWN),
        'unassigned': [{'why': why or 'not_yet', **_figures(mine)} for why, mine in split('why', [row for row in rows if not row['task']])],
        'models': [{'model': model, **_figures(mine)} for model, mine in split('model', rows)[:SHOWN]],
        # Sessions whose workspace this device never knew: a total, and in no workspace.
        'unplaced': sum(map(_tokens, lost)), **told,
    }


def by_day(workspace: str, days: int = 7, now: float | None = None) -> dict:
    """The last ``days`` local dates of a workspace on this device, sub-agents
    included, the latest first: each with what every client and model used. A
    date without a recorded use is left out."""
    now = time.time() if now is None else now
    with page_reading(), usage_store.reading() as conn:
        rows = _grouped(conn, ('day',), 'increments.workspace = ? AND at >= ?', (workspace, _since(days, now)))
        told = _counted(conn, now)

    def split(among: list[dict], *names: str) -> list[tuple[tuple, list[dict]]]:
        parts: dict[tuple, list[dict]] = {}
        for row in among:
            parts.setdefault(tuple(row[name] for name in names), []).append(row)
        return sorted(parts.items(), key=lambda part: -sum(map(_tokens, part[1])))

    return {'workspace': workspace, 'days': days, **_figures(rows), **told,
            'dates': [{'date': day, **_figures(mine),
                       'used': [{'client': client, 'model': model, 'tokens': sum(map(_tokens, some))}
                                for (client, model), some in split(mine, 'client', 'model')]}
                      for (day,), mine in sorted(split(rows, 'day'), reverse=True)]}


def _since(days: int, now: float) -> float:
    """When the first of the last ``days`` local dates began."""
    return time.mktime((date.fromtimestamp(now) - timedelta(days=days - 1)).timetuple())


# ── Sessions ────────────────────────────────────────────────────

_kept: dict = {'at': None, 'sessions': {}}   # History asks every few seconds, and the meter adds once a minute


def of_sessions(names: list[tuple[str, str]]) -> dict[tuple[str, str], dict]:
    """What each conversation and its sub-agents used, by client and
    conversation; one that recorded nothing is left out."""
    global _kept
    with usage_store.reading() as conn:
        at = next((row['at'] for row in fetch(conn, 'SELECT at FROM passes')), None) if conn else None
        if at is None:
            return {}
        if _kept['at'] != (at, str(usage_store.db_path())):
            _kept = {'at': (at, str(usage_store.db_path())), 'sessions': {}}
        known = _kept['sessions']
        if asked := [name for name in dict.fromkeys(names) if name not in known]:
            by = ', '.join(f'i.{name} AS {name}' for name in token_prices.BY if name != 'client')
            rows = fetch(conn, f"""
                WITH RECURSIVE tree (client, top, id, depth) AS (
                    SELECT client, id, id, 0 FROM conversations WHERE id IN (SELECT value FROM json_each(?))
                    UNION
                    SELECT c.client, t.top, c.id, t.depth + 1 FROM conversations c JOIN tree t ON c.client = t.client AND c.parent = t.id
                    WHERE c.relation = 'child' AND t.depth < {task_usage.DEPTH} AND c.id != t.top
                )
                SELECT t.top AS top, i.client AS client, {by}, {token_prices.BAND} AS band, {_SUMS}
                FROM (SELECT DISTINCT client, top, id FROM tree) t JOIN increments i ON i.client = t.client AND i.conversation = t.id
                GROUP BY t.top, i.client, i.provider, i.model, i.tier, i.single, band
            """, (json.dumps([name for _, name in asked]),))
            parts: dict[tuple[str, str], list[dict]] = {}
            for row in rows:
                parts.setdefault((row['client'], row['top']), []).append(row)
            for name in asked:
                known[name] = _figures(parts[name]) if name in parts else None
    return {name: known[name] for name in names if known.get(name)}
