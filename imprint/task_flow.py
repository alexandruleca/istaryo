"""How many Tasks were new, started, went to review and landed lately.

Counted from the Board's events, which keep every move, so the past is
covered from the first read. A Task counts once per stage and period however
often it went there; Features and deleted Tasks do not count.

Land records the work it merges. Work merged by hand has no such record: it
counts as landed when its Task became Done, once this device or a paired one
knows the work is on its base (``landing``). Work nobody could check is left
out of ``landed`` and counted in ``unknown``, so a low number explains itself.
"""

from __future__ import annotations

import time

from . import landing, tasks
from .page_reading import page_reading
from .sqlite_rows import fetch
from .tasks.state import _fold
from .tasks.store import _events_of, _reading

DAY = 86400
PERIODS = (1, 7, 30)  # days
STAGES = ('new', 'started', 'review', 'landed')
_STAGE_OF = {'in_progress': 'started', 'review': 'review'}


def _landed_by_land(event: dict) -> bool:
    note = event['data'].get('dispatch')
    return (event['kind'] == 'comment' and event['actor'] == 'system' and isinstance(note, dict)
            and note.get('outcome') == 'deployed')


def _reached(state: dict, events: list[dict]) -> dict[str, float]:
    """When the Task last reached each stage, and ``unknown`` when it became
    Done and nothing says whether its work landed."""
    times: dict[str, float] = {}

    def note(stage: str, at: float) -> None:
        times[stage] = max(at, times.get(stage, 0))

    def changed(status: str, at: float) -> None:
        if stage := _STAGE_OF.get(status):
            note(stage, at)

    note('new', state['created_at'])
    _fold(events, changed)
    for event in events:
        if _landed_by_land(event):
            note('landed', event['recorded_at'])
    if 'landed' not in times and state['status'] == 'done' and state['ended_at']:
        answer = state.get('landing')
        if answer and answer['landed']:
            note('landed', state['ended_at'])
        elif not answer or answer.get('unknown'):
            note('unknown', state['ended_at'])
    return times


def flow(*, project: str | None = None, workspace: str | None = None) -> dict:
    """``{'project', 'periods': [{'days', 'new', 'started', 'review',
    'landed', 'unknown'}]}`` for the last 24 hours, 7 days and 30 days."""
    now = time.time()
    with page_reading():
        # A Task nothing happened to in the longest period reached no stage in it.
        states = [s for s in tasks.listing(project=project, archived=True, workspace=workspace)
                  if s['kind'] != 'feature' and s['updated_at'] >= now - max(PERIODS) * DAY]
        with landing.cached_only():
            landing.attach(states, workspace)
        with _reading(workspace) as conn:
            uids = {row['id']: row['uid'] for row in fetch(conn, 'SELECT id, uid FROM tasks')} if conn else {}
            events = _events_of(conn, [uids[s['id']] for s in states if s['id'] in uids]) if conn else {}
    reached = [_reached(state, events[uids[state['id']]]) for state in states if state['id'] in uids]
    return {'project': project or None, 'periods': [
        {'days': days, **{stage: sum(1 for times in reached if times.get(stage, 0) >= now - days * DAY)
                          for stage in (*STAGES, 'unknown')}}
        for days in PERIODS]}


def flow_text(report: dict) -> str:
    names = {1: '24 hours', 7: '7 days', 30: '30 days'}
    lines = [f"Tasks in {report['project'] or 'every project'}:",
             f"{'Last':<10}{'New':>8}{'Started':>10}{'In review':>11}{'Landed':>9}"]
    lines += [f"{names[p['days']]:<10}{p['new']:>8}{p['started']:>10}{p['review']:>11}{p['landed']:>9}"
              for p in report['periods']]
    if unknown := report['periods'][-1]['unknown']:
        lines.append(f'Not in Landed: {unknown} Done in 30 days whose work no device could check.')
    return '\n'.join(lines)
