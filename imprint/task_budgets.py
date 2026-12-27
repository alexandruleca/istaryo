"""What the person lets a Task use on this device (ADR 0663).

A budget is off until the person sets one in the Task's drawer, in tokens or
in dollars estimated at API prices (ADR 0662). It counts every use given to
the Task on this device (ADR 0661): its runs, its claims and their
sub-agents. ``check`` tells the person once when the use reaches
``tasks.budget_warn_percent`` of it. ``held`` keeps new Dispatched sessions
from starting at the limit when the person asked for that. Nothing here
stops a session that runs, and only the dashboard's person actions change a
budget: no MCP tool and no command does.
"""

from __future__ import annotations

import math
import sqlite3
import sys
import time

from . import usage_report, usage_store
from .sqlite_rows import fetch

UNITS = {'tokens': 10 ** 12, 'usd': 10 ** 6}   # and the largest amount of each
SETTING = 'tasks.budget_warn_percent'


def _warn_percent() -> int:
    from .config_schema import resolve
    return int(resolve(SETTING)[0])


def _amount(unit: str, amount) -> float:
    if not isinstance(unit, str) or unit not in UNITS:
        raise ValueError(f"A budget is in {' or '.join(UNITS)}")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or not 0 < amount <= UNITS[unit]:
        raise ValueError(f'A budget is a number above 0 and at most {UNITS[unit]:,}')
    if unit == 'tokens' and amount != int(amount):
        raise ValueError('A budget in tokens is a whole number')
    return float(amount)


def _state(budget: dict, figures: dict) -> dict:
    """The budget with what was used of it: ``used`` and ``share`` are None
    when nothing was recorded, or nothing recorded has a price."""
    estimate = figures['estimate'] or {}
    used = figures['tokens'] if budget['unit'] == 'tokens' else estimate.get('usd')
    share = used / budget['amount'] if used is not None else None
    amount = int(budget['amount']) if budget['unit'] == 'tokens' else budget['amount']
    return {'unit': budget['unit'], 'amount': amount, 'pause': bool(budget['pause']), 'warned_at': budget['warned_at'],
            'used': used, 'share': share, 'reached': share is not None and share >= 1}


def _of(conn, workspace: str, uid: str) -> dict | None:
    return next(iter(fetch(conn, 'SELECT * FROM budgets WHERE workspace = ? AND task = ?', (workspace, uid))), None) if conn else None


def with_budget(report: dict) -> dict:
    """A Task's usage report with its ``budget``: None when it has none. A
    Feature's report stays as it is, for a budget is a Task's."""
    if report['kind'] == 'feature':
        return report
    with usage_store.reading() as conn:
        budget = _of(conn, report['workspace'], report['uid'])
    return {**report, 'budget': budget and {**_state(budget, report), 'warn_percent': _warn_percent()}}


def set_for(task: str, unit: str, amount, pause: bool = False, *, workspace: str | None = None, now: float | None = None) -> dict:
    """The person sets or changes a Task's budget: its report with it. They
    see what is used of it as they do, so a Task that is already past the
    warning is not told of again."""
    now = time.time() if now is None else now
    amount = _amount(unit, amount)
    if not isinstance(pause, bool):
        raise ValueError('pause is true or false')
    report = usage_report.of_task(task, workspace, now)
    if report['kind'] == 'feature':
        raise ValueError(f"{report['task']} is a Feature: set a budget for each of its Tasks")
    budget = {'unit': unit, 'amount': amount, 'pause': pause, 'warned_at': None}
    share = _state(budget, report)['share']
    warned = now if share is not None and share * 100 >= _warn_percent() else None
    with usage_store.writing() as conn:
        conn.execute('INSERT OR REPLACE INTO budgets (workspace, task, unit, amount, pause, warned_at, set_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
                     (report['workspace'], report['uid'], unit, amount, int(pause), warned, now))
    return with_budget(report)


def remove(task: str, *, workspace: str | None = None) -> dict:
    """The person takes a Task's budget away: its report without one."""
    report = usage_report.of_task(task, workspace)
    with usage_store.writing() as conn:
        conn.execute('DELETE FROM budgets WHERE workspace = ? AND task = ?', (report['workspace'], report['uid']))
    return with_budget(report)


# ── The warning ─────────────────────────────────────────────────

def _said(unit: str, *amounts) -> str:
    """``820 of 1,000 tokens`` or ``$4.00 of $5.00 at API prices``."""
    return ' of '.join(f'{amount:,}' if unit == 'tokens' else f'${amount:,.2f}' for amount in amounts) + (
        ' tokens' if unit == 'tokens' else ' at API prices')


def _warning(state: dict, report: dict) -> str:
    text = f"This Task used {math.floor(state['share'] * 100)}% of the budget you set for it on this device: {_said(state['unit'], state['used'], state['amount'])}."
    if state['unit'] == 'usd' and (unpriced := sum(part['tokens'] for part in report['estimate']['unpriced'])):
        text += f' {unpriced:,} more tokens have no price and are not in this.'
    if state['pause']:
        text += (' New Dispatched sessions for it wait until you raise or remove the budget.' if state['reached']
                 else ' At the limit, new Dispatched sessions for it wait for you.')
    return text + ' A session that runs goes on.'


def check(now: float | None = None) -> list[str]:
    """Tell the person of each Task whose use reached the warning: one
    comment a budget, whichever run, claim or sub-agent used it. The ids of
    the Tasks told of."""
    from . import tasks
    from .tasks.actors import SYSTEM
    from .tasks.store import _reading
    now = time.time() if now is None else now
    with usage_store.reading() as conn:
        waiting = fetch(conn, 'SELECT * FROM budgets WHERE warned_at IS NULL') if conn else []
        found = [(budget, usage_report.used(conn, budget['workspace'], budget['task'])) for budget in waiting]
    percent, told = _warn_percent() if waiting else 0, []
    for budget, report in found:
        state = _state(budget, report)
        if state['share'] is None or state['share'] * 100 < percent:
            continue
        key = budget['workspace'], budget['task']
        with _reading(budget['workspace']) as board:
            named = next(iter(fetch(board, 'SELECT id FROM tasks WHERE uid = ?', (budget['task'],))), None) if board else None
        if named is None:   # the Task was deleted
            with usage_store.writing() as conn:
                conn.execute('DELETE FROM budgets WHERE workspace = ? AND task = ?', key)
            continue
        with usage_store.writing() as conn:   # marked first: two passes at once give one comment
            marked = conn.execute('UPDATE budgets SET warned_at = ? WHERE workspace = ? AND task = ? AND set_at = ? AND warned_at IS NULL',
                                  (now, *key, budget['set_at'])).rowcount
        if not marked:
            continue
        try:
            tasks.comment(named['id'], _warning(state, report), to=['user'], actor=SYSTEM, workspace=budget['workspace'])
        except (LookupError, ValueError, OSError, sqlite3.Error) as error:   # said again on the next pass
            print(f"[imprint] could not warn of the budget of {named['id']}: {error}", file=sys.stderr, flush=True)
            with usage_store.writing() as conn:
                conn.execute('UPDATE budgets SET warned_at = NULL WHERE workspace = ? AND task = ? AND warned_at = ?', (*key, now))
            continue
        told.append(named['id'])
    return told


# ── The pause ───────────────────────────────────────────────────

def held(task: dict, workspace: str) -> str | None:
    """Why no new Dispatched session may start on this Task, or None: its
    budget is reached and the person asked to pause there. A combined review
    is a Feature's, so no Task's budget holds it. A budget that cannot be
    read holds too: the person set it to be kept."""
    from .tasks.store import _reading, _uid
    if task.get('combined') or not task.get('id'):
        return None
    try:
        with usage_store.reading() as conn:
            paused = {row['task']: row for row in fetch(conn, 'SELECT * FROM budgets WHERE pause = 1 AND workspace = ?', (workspace,))} if conn else {}
            if not paused:
                return None
            with _reading(workspace) as board:
                budget = paused.get(_uid(board, task['id']))
            state = budget and _state(budget, usage_report.used(conn, workspace, budget['task']))
    except sqlite3.Error as error:
        return f'the Task budgets of this device could not be read ({error})'
    if not state or not state['reached']:
        return None
    # Without the use itself, which may still grow: the same reason is told once.
    return f"its budget of {_said(state['unit'], state['amount'])} on this device is used up: raise or remove it in the Task to go on"
