"""The person's close: their move to Done or Cancelled, which no agent undoes
(ADR 0606). ``state`` keeps it when the events are folded; here agents are
refused by it and told of it."""

from __future__ import annotations

import sqlite3

from .sessions import known_as
from .state import _fold
from .store import _events, _reading, _states
from .validation import STATUS_LABELS


def refusal(conn: sqlite3.Connection, state: dict) -> str | None:
    """Why an agent may not work or move a Task the person closed; None on any
    other Task. Read from the events: a projection an earlier release stored
    does not say who closed the Task."""
    if state['status'] not in ('done', 'cancelled'):
        return None
    if not _fold(_events(conn, state['uid'])).get('closed_by_person'):
        return None
    return (f"The person moved {state['id']} to {STATUS_LABELS[state['status']]}: only the person or Istaryo moves it "
            'from there. Stop working on it; comment to user if it should be opened again')


def closed_by_person(session: str, workspace: str | None = None) -> list[dict]:
    """The claims of ``session`` that ended, or never held, because the person
    moved the Task to Done or Cancelled, while it stands there."""
    own = known_as(session)
    with _reading(workspace) as conn:
        states = _states(conn)
    return [{'task': s['id'], 'title': s['title'], 'claim': claim['claim'], **s['closed_by_person']}
            for s in states if s.get('closed_by_person')
            for claim in s.get('closed_claims', []) if s['closed_by_person']['at'] <= own.get(claim['session'], 0)]
