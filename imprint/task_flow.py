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

import math
import time

from . import config, landing, tasks
from .page_reading import page_reading
from .tasks.state import _fold
from .tasks.validation import project_filter

DAY = 86400
PERIODS = (1, 7, 30)  # days
STAGES = ('new', 'started', 'review', 'landed')
_STAGE_OF = {'in_progress': 'started', 'review': 'review'}


def _deployed(event: dict) -> bool:
    note = event['data'].get('dispatch')
    return (event['kind'] == 'comment' and event['actor'] == 'system' and isinstance(note, dict)
            and note.get('outcome') == 'deployed')


def _on_unlanded_feature_branch(state: dict, events: list[dict]) -> bool:
    branch = state.get('feature_branch')
    if not branch or branch.get('landing') == 'landed':
        return False
    # Opting out leaves the shared branch on the Feature. Earlier Tasks keep
    # their recorded base while later Tasks go straight to the project base.
    if origin := tasks.work.checkpoint_base(events):
        return tasks.feature_branches.is_feature_branch(origin[0])
    return branch.get('mode') != 'per-task'


def _reached(state: dict, events: list[dict], answer: dict | None) -> dict[str, float]:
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
    # A note on a shared branch dates only that merge. A manual merge of
    # the Feature can still reach the project base without a second note.
    if not _on_unlanded_feature_branch(state, events):
        for event in events:
            if _deployed(event):
                note('landed', event['recorded_at'])
    if 'landed' not in times and state['status'] == 'done' and state['ended_at']:
        if answer and answer['landed']:
            note('landed', state['ended_at'])
        elif not answer or answer.get('unknown'):
            note('unknown', state['ended_at'])
    return times


def _answers(states: list[dict], workspace: str, synced_only: bool) -> dict[str, dict]:
    """Include archived Tasks and merges confirmed on another device."""
    done = [s for s in states if s['status'] == 'done']
    with landing.cached_only():
        cached = landing.refresh(workspace) if done and not synced_only else {}
    # This checkout may lack the work or predate a merge a peer confirmed.
    unconfirmed = [s for s in done if not cached.get(s['id'], {}).get('landed')]
    return cached | landing.portable_answers(unconfirmed, workspace) if unconfirmed else cached


def flow(*, project: str | None = None, workspace: str | None = None, synced_only: bool = False) -> dict:
    """Rolling 24-hour buckets, oldest first, and totals for their last 1, 7 and 30 days."""
    now = time.time()
    workspace = workspace or config.get_active_workspace()
    selected = project_filter(project)
    with page_reading():
        # A project may have only archived Tasks in the last 30 days.
        board = [s for s in tasks.listing(archived=True, workspace=workspace) if s['kind'] != 'feature']
        states = [s for s in board if (not selected or s['project'] == selected)
                  and s['updated_at'] >= now - max(PERIODS) * DAY]
        answers = _answers(states, workspace, synced_only)
        events = tasks.histories((s['id'] for s in states), workspace=workspace)

    daily = {stage: [0] * max(PERIODS) for stage in (*STAGES, 'unknown')}
    for state in states:
        task = state['id']
        # Only the last visit contributes, so the bars add up even after a return from review.
        for stage, at in _reached(state, events[task], answers.get(task)).items():
            age = now - at
            if 0 <= age <= max(PERIODS) * DAY:
                # Exactly 24 hours ago belongs to the last 24 hours.
                daily[stage][-max(1, math.ceil(age / DAY))] += 1
    periods = [{'days': days, **{stage: sum(counts[-days:]) for stage, counts in daily.items()}}
               for days in PERIODS]
    return {'project': project or None, 'projects': sorted({s['project'] for s in board}),
            'periods': periods, 'daily': daily}


def flow_text(report: dict) -> str:
    names = {1: '24 hours', 7: '7 days', 30: '30 days'}
    columns = f"{'New':>8}{'Started':>10}{'In review':>11}{'Landed':>9}{'Unchecked':>12}"

    def row(label, counts):
        return (f"{label:<10}{counts['new']:>8}{counts['started']:>10}{counts['review']:>11}"
                f"{counts['landed']:>9}{counts['unknown']:>12}")

    lines = [f"Tasks in {report['project'] or 'every project'}:", f"{'Last':<10}{columns}"]
    lines += [row(names[p['days']], p) for p in report['periods']]
    if unknown := report['periods'][-1]['unknown']:
        lines.append(f'Not in Landed: {unknown} Done in 30 days whose work no device could check.')
    lines += ['', 'Day by day, ending with the last 24 hours:', f"{'Days ago':<10}{columns}"]
    for ago in reversed(range(max(PERIODS))):
        lines.append(row(ago, {stage: counts[-ago - 1] for stage, counts in report['daily'].items()}))
    return '\n'.join(lines)
