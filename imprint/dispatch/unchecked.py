"""Reviews that could not run the tests covering the change (ADR 0688).

A client's sandbox, or a tool this device lacks, can keep a review from
running them. That says nothing about the change, so such a review decides
nothing: its session comments ``checks could not run here`` and leaves the
Task in Review, and Istaryo's note at the run's end names the client that
could not, for every paired device. The next review goes to a client or
device that has not failed at it, never to a Work session. When none is
left, or as many reviews could not as ``dispatch.review_rounds`` allows, the
Task goes to the person with that reason. Work on such a Task is offered in
the same order, but a client that cannot run the tests still does it when no
other is left, and the person then gets the Task in Review.

A review of a whole Feature (``feature_review``) goes by the same rules. It
says so in its verdict, and its list is kept with the Feature's evidence.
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


def _rounds_used(seen: list[dict]) -> bool:
    return len(seen) >= max(1, guards.limit('dispatch.review_rounds'))


def able(choices: list[str], seen: list[dict], place: str | None) -> list[str]:
    """Those of ``choices`` that may review a Task after the reviews ``seen``
    could not run its checks (``_untried``). None once the round limit is reached."""
    return [] if seen and _rounds_used(seen) else _untried(choices, seen, place)


def _untried(choices: list[str], seen: list[dict], place: str | None) -> list[str]:
    """Those of ``choices`` that may still run the checks: not one that failed
    at them on this device, and one that failed elsewhere on the same system,
    where its sandbox is the same, only when no other is left."""
    if not seen:
        return choices
    here, system = current()['id'], _os(place)
    untried = [c for c in choices if not any(e['client'] == c and e['device'] == here for e in seen)]
    return [c for c in untried if not any(e['client'] == c and e['os'] == system for e in seen)] or untried


def worker(state: dict, choices: list[str], workspace: str, place: str | None, *,
           wait: bool = False) -> str | None:
    """The client of ``choices`` that works ``state`` (``clients.for_task``):
    one that may still run its checks when there is one. Else, with ``wait``,
    None while it is another device's turn, and after that any: a change
    whose tests are left to the review is worth more than none. A client the
    Task is assigned to works it whatever its sandbox refuses."""
    from . import clients

    def pick(among: list[str]) -> str | None:
        return clients.for_task(state, among, tasks.device_name(), workspace=workspace, place=place, role='work')
    seen = of(state, workspace)
    if seen and (client := pick(_untried(choices, seen, place))):
        return client
    if seen and wait and not state['assignees'] and _others_turn('work', state, seen, workspace):
        return None
    return pick(choices)


def entry(run: dict, seen: list[dict]) -> dict:
    """``run``, a review that could not run the checks, as ``reviews`` lists
    it after those of ``seen``. ``more``: whether another client here has yet to try."""
    from . import clients
    place = run.get('distro')
    this = {'client': run['client'], 'os': _os(place), 'device': current()['id'], 'at': time.time()}
    return {**this, 'more': bool(able(clients.allowed(where=place), [*seen, this], place))}


def tag(run: dict) -> dict:
    """What Istaryo's note at the end of ``run``, a review that could not run
    the checks, tells every paired device, which knows its own name and time."""
    this = entry(run, reviews(tasks.history(run['task'], workspace=run['workspace'])))
    return {key: this[key] for key in ('client', 'os', 'more')}


def _others_turn(role: str, state: dict, seen: list[dict], workspace: str) -> bool:
    """Whether another device with ``role`` on that may still have a client
    for ``state`` has had less than ``OTHERS_WAIT`` to take it."""
    if time.time() - seen[-1]['at'] >= OTHERS_WAIT:
        return False
    here, kept = current()['id'], tasks.keeping(workspace)
    last = {e['device']: e for e in seen}  # what each device said last
    return any(role in d['roles'] and (role != 'review' or d['review_branches'])
               and last.get(d['device'], {'more': True})['more'] and not tasks.kept_away(state, kept, d['device'])
               for d in tasks.dispatching(workspace) if d['device'] != here)


def nobody(state: dict, seen: list[dict], choices: list[str], workspace: str, place: str | None) -> bool:
    """Whether nobody is left to run the checks of ``state``, a Task or a
    whole Feature, that the reviews ``seen`` could not: no client of
    ``choices`` here, and no other device's turn, or the round limit reached."""
    return bool(seen) and not able(choices, seen, place) and (
        _rounds_used(seen) or not _others_turn('review', state, seen, workspace))


def tried(seen: list[dict], workspace: str) -> str:
    """The clients of ``seen`` and their devices in words, after "not"."""
    here = current()
    names = {d['device']: d['name'] for d in tasks.dispatching(workspace)} | {here['id']: here['name']}
    labels = {name: runner.label for name, runner in runners.RUNNERS.items()}
    return ', nor '.join(dict.fromkeys(f"{labels.get(e['client'], e['client'])} on "
                                       f"{names.get(e['device'], 'another device')}" for e in seen))


def leave(state: dict, seen: list[dict], choices: list[str], workspace: str, place: str | None) -> bool:
    """Give the Task ``state`` to the person when ``nobody`` can run its checks."""
    if not nobody(state, seen, choices, workspace, place):
        return False

    def waits(_conn, _uid, state):
        if state['status'] != 'review' or state['holder'] or 'user' in state['assignees']:
            raise PermissionError(f"{state['id']} no longer waits for a review")
    try:
        tasks.assign(state['id'], add=['user'], actor=SYSTEM, workspace=workspace, check=waits, because=OUTCOME)
    except (PermissionError, LookupError):
        return False
    tasks.comment(state['id'], 'No client that may review this Task could run the tests that cover its change: not '
                  f'{tried(seen, workspace)}. The Task stays in Review and the Dispatcher leaves it to you. The reviews '
                  'above name the tests and what refused them. Run them where they can run, then move the Task to '
                  'Done, or to Ready when one fails. Or unassign yourself once a client can run them, to let agents '
                  'review it again.', to=['user'], actor=SYSTEM, workspace=workspace)
    return True


def left(events: list[dict]) -> bool:
    """Whether ``leave`` was the last to put the person on the Task of
    ``events``, and they are on it still."""
    given = next((e['data'] for e in reversed(events) if e['kind'] == 'assigned' and 'user' in (
        *(e['data'].get('add') or ()), *(e['data'].get('remove') or ()))), {})
    return 'user' in (given.get('add') or ()) and given.get('because') == OUTCOME


def leave_all(workspace: str, where) -> list[str]:
    """``leave`` for every Task in Review of ``workspace``, and for every
    Feature whose combined review waits, with the clients and places of
    ``where`` (``loop._Places``); the Tasks and Features the person got."""
    from . import feature_review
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
    return given + feature_review.leave_unchecked(workspace, where)
