"""Core memory records from what the person decided (ADR 0696).

Three places hold their decisions: the answers they gave to agents' prompts
and questions (``person_decisions``), their answers to the Board's Questions,
and their changes to what Mend decided. ``learn`` turns those that say
something about them into records (``core_memories``), by rules alone:

- they chose against the recommendation, or changed what Mend had decided;
- they gave a reason or an answer in their own words;
- they chose the same ``REPEATED`` times in a row when asked the same.

A single allow, and an answer that took the recommendation, says nothing.

An agent wrote what was asked; the person only chose and spoke. A record
keeps the two apart: its text opens with the person's part, and what was asked
follows ``core_memories.ASKED``, where no guideline is drafted from.

A record is evidence, for the person to read and for a guideline they may
approve. Nothing here, and nothing drawn from it, answers a prompt or a
Question or tells Mend what it may decide.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from itertools import takewhile
from typing import NamedTuple

from . import client_scope, config, core_memories, person_decisions
from .redaction import redact_all

REPEATED = 3
_ALLOWED = ('allow', 'allow_always', 'allow_session')
# Claude Code tells its model to end the label of the option it recommends with this.
_RECOMMENDED = re.compile(r'\s*\(recommended\)\s*$', re.IGNORECASE)
_MEND = {'undo': 'Undid what Mend had decided', 'take': 'Took a Task back from Mend',
         'follow_up': 'Wanted something other than what Mend had decided'}
# Characters of each part in a record's text; its evidence holds more.
_CHOICE, _WORDS = 160, 240


class Decision(NamedTuple):
    id: str                # of the kept answer, with a question's place in it, or of the Board's event
    at: float
    project: str           # '' when no project is known
    asked: str             # what was asked; the agent's words
    did: str               # what the person did, before what they chose: ``Chose``, ``Refused a request``
    chose: str = ''        # the option, or the call they allowed or refused
    said: str = ''         # their own words
    recommended: str = ''
    against: str = ''      # what they decided against: the recommendation, or what Mend had decided

    @property
    def telling(self) -> bool:
        """Whether this one decision says something about the person."""
        return bool(self.against or self.said)


# ── Where decisions are kept ─────────────────────────────────────

def _answers(kept: dict, project: str) -> list[Decision]:
    """What the person decided in one kept answer to a prompt: one decision
    for each question they answered, else one for the request."""
    if kept['decision'] == 'answer':
        found = []
        for place, (question, given) in enumerate(zip(kept['questions'], kept['answers'])):
            labels = [option['label'] for option in question['options']]
            offered = {i for i, label in enumerate(labels) if _RECOMMENDED.search(label)}
            labels = [_RECOMMENDED.sub('', label) for label in labels]
            chosen = [i for i in given['options'] if i < len(labels)]
            if chosen or given['text']:
                found.append(Decision(
                    f"{kept['id']}/{place}", kept['at'], project, question['question'], 'Chose' if chosen else 'Answered',
                    ', '.join(labels[i] for i in chosen), given['text'], ', '.join(labels[i] for i in sorted(offered)),
                    'the recommendation' if chosen and offered and not offered.intersection(chosen) else ''))
        return found
    asked = ' '.join(question['question'] for question in kept['questions']) or \
        f"{kept['tool']}: {kept['preview'] or kept['description'] or ''}"
    if kept['decision'] in _ALLOWED:
        return [Decision(kept['id'], kept['at'], project, asked, 'Allowed', asked)]
    if kept['decision'] == 'deny':
        if kept['message']:
            return [Decision(kept['id'], kept['at'], project, asked, 'Refused a request', said=kept['message'])]
        return [Decision(kept['id'], kept['at'], project, asked, 'Refused', asked)]
    return []


def _prompts() -> list[Decision]:
    """The answers kept on this device, but for those of a client or in a
    folder that nothing is learned from here (ADRs 0638, 0639)."""
    from .tasks.validation import folder_project
    projects: dict[str, str] = {}
    found, page = [], {}
    while rows := person_decisions.listing(config.get_data_dir(), limit=person_decisions.MAX_PAGE, **page):
        page = {'before': rows[-1]['at'], 'before_seq': rows[-1]['seq']}
        for kept in rows:
            folder = kept['cwd'] or ''
            if not (client_scope.allows_client(kept['client']) and client_scope.allows_folder(folder)):
                continue
            if folder not in projects:
                try:
                    projects[folder] = folder_project(folder) if folder else ''
                except ValueError:  # a path this device cannot take apart
                    projects[folder] = ''
            found += _answers(kept, projects[folder])
    return found


def _board(workspace: str) -> list[Decision]:
    """The person's answers to a Board's Questions, and their changes to what
    Mend decided there. What Istaryo assumed, or Mend answered, is not theirs."""
    from .sqlite_rows import fetch
    from .tasks.questions import recommended
    from .tasks.settlements import CHANGED
    from .tasks.store import _event, _reading, _states
    found = []
    with _reading(workspace) as conn:
        if conn is None:
            return []
        states = {state['uid']: state for state in _states(conn)}
        for state in states.values():
            for asked in state.get('questions') or []:
                answer = asked.get('answer') or {}
                if answer.get('assumed') is not False or answer['by']['kind'] != 'user':
                    continue
                chosen, mends = answer.get('option') is not None, asked.get('assumption') or {}
                against = ''
                if chosen and answer['option'] != asked.get('recommendation'):
                    against = 'the recommendation'
                elif chosen and mends and answer['option'] != mends.get('option'):
                    against = 'what Mend had chosen'
                found.append(Decision(
                    asked['id'], answer['at'], state.get('project') or '', asked['text'], 'Chose' if chosen else 'Answered',
                    answer['text'] if chosen else '', '' if chosen else answer['text'], recommended(asked), against))
        rows = fetch(conn, 'SELECT changed.*, made.data AS made FROM events changed JOIN events made '
                           "ON made.id = json_extract(changed.data, '$.of') WHERE changed.kind = ? AND changed.actor = 'user'",
                     (CHANGED,))
        for event in map(_event, rows):
            state, how = states.get(event['task']), event['data'].get('how')
            if state is None or how not in _MEND:
                continue
            made = json.loads(event['made'])
            asked = ' '.join(filter(None, (made.get('changed'), made.get('why') and f"({made['why']})")))
            found.append(Decision(event['id'], event['recorded_at'], state.get('project') or '', asked, _MEND[how],
                                  said=event['data'].get('text') or '', against='what Mend had decided'))
    return found


def decisions() -> list[Decision]:
    """Everything the person decided that this device holds, oldest first.
    One whose project is unknown would make a guideline for every project, so
    it is left out while workspaces are locked from each other (ADR 0640)."""
    found = _prompts() + [decision for name in config.get_known_workspaces() for decision in _board(name)]
    if client_scope.workspace_locked():
        found = [decision for decision in found if decision.project]
    return sorted(found, key=lambda decision: decision.at)


def signature() -> str:
    """What ``learn`` depends on, read cheaply: it has nothing new to do while
    this stays the same. Empty without a single decision."""
    from .tasks.settlements import CHANGED
    from .tasks.store import _reading
    counts = {}
    for name in config.get_known_workspaces():
        with _reading(name) as conn:
            if conn is not None:
                counts[name] = conn.execute("SELECT COUNT(*) FROM events WHERE actor = 'user' AND kind IN ('answered', ?)",
                                            (CHANGED,)).fetchone()[0]
    prompts = person_decisions.version(config.get_data_dir())
    if not prompts and not any(counts.values()):
        return ''
    limits = [client_scope.workspace_locked(), str(client_scope.clients()), client_scope.folders()]
    return hashlib.sha256(repr([prompts, sorted(counts.items()), limits]).encode()).hexdigest()


# ── What says something ──────────────────────────────────────────

def _telling(found: list[Decision]) -> list[list[Decision]]:
    """The decisions that each make a record: every telling one, with those
    that said just the same, and the latest run of the same choice wherever
    the same was asked in a project."""
    told, alike = defaultdict(list), defaultdict(list)
    for decision in found:
        if decision.telling:
            told[decision._replace(id='', at=0)].append(decision)
        alike[decision.project, core_memories._normal(decision.asked)].append(decision)
    runs = list(told.values())
    for asked in alike.values():
        def same(decision, last=asked[-1]):
            return (decision.did, decision.chose) == (last.did, last.chose)
        run = list(takewhile(same, reversed(asked)))[::-1]
        if len(run) >= REPEATED and not any(decision.telling for decision in run):
            runs.append(run)
    return sorted(runs, key=lambda run: run[-1].at)


def _short(text: str, limit: int) -> str:
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _statement(decision: Decision, repeated: bool) -> str:
    """The record's text: the person's part, then what was asked. A call they
    allowed or refused is what they chose, so it is not said again."""
    text = decision.did + (f' “{_short(decision.chose, _CHOICE)}”' if decision.chose else '')
    if decision.chose and decision.against:
        text += f' against {decision.against}'
    if decision.said:
        words = f'“{_short(decision.said, _WORDS)}”'
        text += f' {words}' if decision.did == 'Answered' else f', saying {words}'
    if repeated:
        text += ' repeatedly'
    if decision.asked and decision.asked != decision.chose:
        text += core_memories.ASKED
        text += f'“{_short(decision.asked, core_memories.MAX_TEXT - len(text) - 2)}”'
    return text


def _evidence(decision: Decision) -> dict:
    chose = decision.did if decision.did in ('Allowed', 'Refused') else decision.chose or decision.did
    return {'decision': decision.id, 'at': datetime.fromtimestamp(decision.at, timezone.utc).isoformat(timespec='seconds'),
            'project': decision.project, 'asked': decision.asked, 'recommended': decision.recommended, 'chose': chose,
            'quote': decision.said}


def learn() -> int:
    """Make the records that the decisions kept so far give and that are not
    held yet; how many were made. A record names its decisions and is kept
    when the person retires it, so none is made twice from the same ones, here
    or on a paired device, which derives the same id."""
    used = {item['decision'] for record in core_memories.list_all(tier='record')
            for item in record['evidence'] if item.get('decision')}
    made = 0
    for run in _telling(decisions()):
        if used.intersection(decision.id for decision in run):
            continue
        run = [decision._replace(**dict(zip(('asked', 'chose', 'said', 'recommended'), redact_all(
            [decision.asked, decision.chose, decision.said, decision.recommended])))) for decision in run]
        newest = run[-core_memories.EVIDENCE_ITEMS:]
        made += core_memories.record(
            _statement(run[-1], len(run) > 1), scope=run[-1].project, evidence=[_evidence(decision) for decision in newest],
            origin='organize', at=run[-1].at,
            record_id=hashlib.sha256(f'decision {run[0].id}'.encode()).hexdigest()[:32]) is not None
    return made
