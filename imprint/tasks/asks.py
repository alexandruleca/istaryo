"""Peer questions (ADR 0664): a comment that asks another agent something and
stays open until a later comment answers it by its id.

Everything here reads a Task's state; ``comments`` writes. Both sides are
comments, so an earlier release shows them as ordinary ones, and which are
open follows from the events alone, the same on every paired device. A Peer
question is not a Question to the person (``questions``, ADR 0256): an answer
is what one agent told another, and nothing reads it as an approval."""

from __future__ import annotations

import re

from .actors import _who


ANSWERED_KEPT = 20   # with a Task's state; its history keeps every one
OPEN_MAX = 20        # at once on one Task
ANSWERED_SHOWN = 3   # the newest, in a Handoff and a Task's details
REF_CHARS = 8        # of an event id, as agents read and type it


def apply(state: dict, event: dict) -> None:
    """Fold one comment: an answer closes the question it names, once (the
    first answer stands and a later one is only a comment), and a question
    opens."""
    data, wrote = event['data'], {'by': _who(event), 'at': event['recorded_at']}
    named = data.get('answers')
    if isinstance(named, str):
        for asked in state.get('asks', []):
            if asked['id'] == named and not asked['answer']:
                asked['answer'] = {'id': event['id'], 'text': data['text'], **wrote}
    if data.get('ask') is True and event['actor'] in ('agent', 'user'):
        asks = [*state.get('asks', []), {'id': event['id'], 'text': data['text'], 'to': list(data.get('to', [])),
                                         **wrote, 'answer': None}]
        settled = [asked['id'] for asked in asks if asked['answer']][:-ANSWERED_KEPT]
        state['asks'] = [asked for asked in asks if asked['id'] not in settled]


def open_in(state: dict) -> list[dict]:
    """A Task's unanswered Peer questions, oldest first."""
    return [asked for asked in state.get('asks') or [] if not asked['answer']]


def answered_in(state: dict) -> list[dict]:
    """The Peer questions of a Task answered last, oldest first."""
    answered = [asked for asked in state.get('asks') or [] if asked['answer']]
    return sorted(answered, key=lambda asked: asked['answer']['at'])[-ANSWERED_SHOWN:]


def ref(asked: dict | str) -> str:
    """How a Peer question is named to agents: the start of its id."""
    return (asked if isinstance(asked, str) else asked['id'])[:REF_CHARS]


def find(state: dict, named: str) -> dict:
    """The Peer question of this Task that ``named`` starts the id of."""
    text = str(named or '').strip().lower()
    if not re.fullmatch(r'[0-9a-f]{6,32}', text):
        raise ValueError(f'{named!r} is not the id of a Peer question: tasks(action="get") shows them')
    found = [asked for asked in state.get('asks') or [] if asked['id'].startswith(text)]
    if len(found) == 1:
        return found[0]
    if found:
        raise ValueError(f'{named!r} starts the id of {len(found)} Peer questions on {state["id"]}: give more of it')
    if any(question['id'].startswith(text) for question in state.get('questions') or []):
        raise PermissionError(f'That is a Question to the person on {state["id"]}: only they answer it')
    raise LookupError(f'No Peer question {named} on {state["id"]}')


def asker(asked: dict) -> str:
    """The address of whoever asked, so that the answer reaches them; ''
    for an agent without a name."""
    by = asked['by']
    return 'user' if by['kind'] == 'user' else (by.get('name') or '').lower()


def same_writer(by: dict, actor: dict) -> bool:
    return by['kind'] == actor['kind'] and by.get('session') == actor.get('session')


def repeated(state: dict, data: dict, actor: dict) -> bool:
    """Whether this comment is a retry of one already on the Task: the same
    answer to the same question, or the same question still open, from the
    same session."""
    if data.get('answers'):
        answer = next((asked['answer'] for asked in state.get('asks') or [] if asked['id'] == data['answers']), None)
        return bool(answer) and answer['text'] == data['text'] and same_writer(answer['by'], actor)
    return any(asked['text'] == data['text'] and asked['to'] == data['to'] and same_writer(asked['by'], actor)
               for asked in open_in(state))
