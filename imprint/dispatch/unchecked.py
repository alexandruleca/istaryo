"""Reviews that could not run the tests covering the change (ADR 0688).

A client's sandbox, or a tool this device lacks, can keep a review from
running them. That says nothing about the change, so such a review decides
nothing: its session comments ``checks could not run here`` and leaves the
Task in Review, and Istaryo's note at the run's end names the client that
could not, for every paired device. The next review goes to a client or
device that has not failed at it, never to a Work session. When none is
left, or as many reviews could not as ``dispatch.review_rounds`` allows, the
Task goes to the person with that reason.
"""

from __future__ import annotations

import re
import sys
import time

from .. import tasks
from ..device import current
from ..tasks.actors import SYSTEM
from . import guards, runners, store

# How a review's comment says so: it starts with these words (T-bmz46).
SAYS = 'checks could not run here'
OUTCOME = 'unchecked'
# How long a Task no client here can check waits for another device with
# Review on: one session of the default length there, and the next one.
OTHERS_WAIT = 2 * 3600.0


def said(text: str | None) -> bool:
    return re.match(rf'\W*{SAYS}\b', text or '', re.IGNORECASE) is not None


def said_in(comments: list[dict]) -> bool:
    """Whether a review said so in its ``comments``, the data of its own."""
    return any(said(data.get('text')) for data in comments)


def found_nothing_else(comments: list[dict]) -> bool:
    """Whether none of them gives the holder anything to fix besides."""
    return all(said(data.get('text')) or 'holder' not in (data.get('to') or ()) for data in comments)


def reviews(history: list[dict]) -> list[dict]:
    """The reviews in a Task's ``history`` that could not run its checks, on
    any paired device, since the person last took themselves off it, oldest
    first: ``{'client', 'os', 'more', 'device', 'at'}``. Mend or the Shepherd
    handing the Task back changes no sandbox, so it does not start this
    list again."""
    found: list[dict] = []
    for event in history:
        data = event['data']
        if event['kind'] == 'assigned' and event['actor'] == 'user' and 'user' in (data.get('remove') or ()):
            found = []
        tag = data.get('dispatch') if event['kind'] == 'comment' and event['actor'] == 'system' else None
        refused = tag.get('unchecked') if isinstance(tag, dict) else None
        if isinstance(refused, dict):
            found.append({'client': refused.get('client'), 'os': refused.get('os'), 'more': refused.get('more') is True,
                          'device': event['device'], 'at': event['recorded_at']})
    return found


def of(state: dict, workspace: str | None) -> list[dict]:
    """``reviews`` of the Task ``state``, without reading the history of one nobody commented on."""
    return reviews(tasks.history(state['id'], workspace=workspace)) if state.get('comment_count') else []


def _os(place: str | None) -> str:
    """The system a session at ``place`` runs on: Linux in a WSL distribution."""
    return 'linux' if place else {'win32': 'windows', 'darwin': 'macos'}.get(sys.platform, sys.platform)


def able(choices: list[str], seen: list[dict], place: str | None) -> list[str]:
    """Those of ``choices`` that may review a Task after the reviews ``seen``
    could not run its checks: not one that failed at it on this device, and
    one that failed elsewhere on the same system, where its sandbox is the
    same, only when no other is left. None once the round limit is reached."""
    if not seen:
        return choices
    if len(seen) >= max(1, guards.limit('dispatch.review_rounds')):
        return []
    here, system = current()['id'], _os(place)
    untried = [c for c in choices if not any(e['client'] == c and e['device'] == here for e in seen)]
    return [c for c in untried if not any(e['client'] == c and e['os'] == system for e in seen)] or untried


def tag(run: dict) -> dict:
    """What Istaryo's note at the end of ``run``, a review that could not run
    the checks, tells every paired device: the client, its system, and whether
    another client here has yet to try."""
    from . import clients
    place = run.get('distro')
    this = {'client': run['client'], 'os': _os(place), 'device': current()['id']}
    seen = [*reviews(tasks.history(run['task'], workspace=run['workspace'])), this]
    return {'client': this['client'], 'os': this['os'], 'more': bool(able(clients.allowed(where=place), seen, place))}


def leave(state: dict, seen: list[dict], choices: list[str], workspace: str, place: str | None,
          now: float | None = None) -> bool:
    """Give the Task ``state`` to the person when nobody can run its checks:
    no client of ``choices`` here, and no other device with Review on that
    may still have one, or none that took it within ``OTHERS_WAIT``."""
    if not seen or able(choices, seen, place):
        return False
    here = current()
    devices = [d for d in tasks.dispatching(workspace) if d['device'] != here['id']]
    last = {e['device']: e for e in seen}  # what each device said last
    others = [d for d in devices if 'review' in d['roles'] and d['review_branches']
              and last.get(d['device'], {'more': True})['more']]
    rounds = len(seen) >= max(1, guards.limit('dispatch.review_rounds'))
    if others and not rounds and (time.time() if now is None else now) - seen[-1]['at'] < OTHERS_WAIT:
        return False

    def waits(_conn, _uid, state):
        if state['status'] != 'review' or state['holder'] or 'user' in state['assignees']:
            raise PermissionError(f"{state['id']} no longer waits for a review")
    try:
        tasks.assign(state['id'], add=['user'], actor=SYSTEM, workspace=workspace, check=waits, because=OUTCOME)
    except (PermissionError, LookupError):
        return False
    names = {here['id']: here['name'], **{d['device']: d['name'] for d in devices}}
    labels = {name: runner.label for name, runner in runners.RUNNERS.items()}
    tried = ', nor '.join(dict.fromkeys(f"{labels.get(e['client'], e['client'])} on "
                                        f"{names.get(e['device'], 'another device')}" for e in seen))
    tasks.comment(state['id'], 'No client that may review this Task could run the tests that cover its change: not '
                  f'{tried}. The Task stays in Review and the Dispatcher leaves it to you. The reviews above name the '
                  'tests and what refused them. Run them where they can run, then move the Task to Done, or to Ready '
                  'when one fails. Or unassign yourself once a client can run them, to let agents review it again.',
                  to=['user'], actor=SYSTEM, workspace=workspace)
    return True


def left(events: list[dict]) -> bool:
    """Whether ``leave`` was the last to put the person on the Task of
    ``events``, and they are on it still."""
    given = next((e['data'] for e in reversed(events) if e['kind'] == 'assigned' and 'user' in (
        *(e['data'].get('add') or ()), *(e['data'].get('remove') or ()))), {})
    return 'user' in (given.get('add') or ()) and given.get('because') == OUTCOME


def leave_all(workspace: str, where) -> list[str]:
    """``leave`` for every Task in Review of ``workspace``, with the clients
    and places of ``where`` (``loop._Places``); the Tasks the person got."""
    given = []
    if 'review' not in store.roles(workspace) or not store.review_branches(workspace):
        return given
    for state in tasks.listing(status='review', workspace=workspace):
        if state.get('kind') == 'feature' or state.get('holder') or 'user' in state['assignees']:
            continue
        if seen := of(state, workspace):
            choices, place = where.choices_for(state['project'])
            if leave(state, seen, choices, workspace, place):
                given.append(state['id'])
    return given
