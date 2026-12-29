"""Core memory records from what the person decided (ADR 0696).

Three places hold their decisions: the answers they gave to agents' prompts
and questions (``person_decisions``), their answers to the Board's Questions,
and their changes to what Mend decided. ``learn`` turns those that say
something about them into records (``core_memories``), by rules alone:

- they chose against the recommendation, or changed what Mend had decided;
- they gave a reason or an answer in their own words;
- they chose the same ``REPEATED`` times in a row when asked the same.

A single allow, and an answer that took the recommendation, says nothing,
until they say why (ADR 0705). A reason given after the decision has made its
record is put into that record (``reword``).

An agent wrote what was asked; the person only chose and spoke. A record
keeps the two apart: its text opens with the person's part, and what was asked
follows ``core_memories.ASKED``, where no guideline is drafted from.

A record is evidence, for the person to read and for a guideline they may
approve. Nothing here, and nothing drawn from it, answers a prompt or a
Question or tells Mend what it may decide.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from datetime import datetime, timezone
from itertools import takewhile
from typing import NamedTuple

from . import client_scope, config, core_memories, person_decisions
from .redaction import redact_all

REPEATED = 3
ALLOWED = ('allow', 'allow_always', 'allow_session')
# What the person did with a request: allowed or refused the call they were asked for.
_CALLS = ('Allowed', 'Refused')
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
    did: str               # what the person did, before what they chose: ``Chose``, ``Refused``
    chose: str = ''        # the option, or the call they allowed or refused
    said: str = ''         # their own words: an answer they typed, their reason, or both
    recommended: str = ''
    against: str = ''      # what they decided against: the recommendation, or what Mend had decided
    since: float = 0       # when they last changed the reason; ``at`` until they do

    @property
    def telling(self) -> bool:
        """Whether this one decision says something about the person."""
        return bool(self.against or self.said)


# ── Where decisions are kept ─────────────────────────────────────

def _words(*said: str | None) -> str:
    """An answer they typed and their reason, as one."""
    return ' — '.join(filter(None, said))


def recommended_option(label: str) -> tuple[str, bool]:
    """An option's label without its mark, and whether it had one."""
    plain = _RECOMMENDED.sub('', label)
    return plain, plain != label


def _answers(kept: dict, project: str) -> list[Decision]:
    """What the person decided in one kept answer to a prompt: one decision
    for each question they answered, else one for the request. Their reason is
    for the whole answer, so each of its decisions has it."""
    why, since = kept['message'] or '', kept['explained_at'] or kept['at']
    if kept['decision'] == 'answer':
        found = []
        for place, (question, given) in enumerate(zip(kept['questions'], kept['answers'])):
            marked = [recommended_option(option['label']) for option in question['options']]
            labels, offered = [label for label, _ in marked], {i for i, (_, best) in enumerate(marked) if best}
            chosen = [i for i in given['options'] if i < len(labels)]
            if chosen or given['text']:
                found.append(Decision(
                    f"{kept['id']}/{place}", kept['at'], project, question['question'], 'Chose' if chosen else 'Answered',
                    ', '.join(labels[i] for i in chosen), _words(given['text'], why),
                    ', '.join(labels[i] for i in sorted(offered)),
                    'the recommendation' if chosen and offered and not offered.intersection(chosen) else '', since))
        return found
    asked = ' '.join(question['question'] for question in kept['questions']) or \
        f"{kept['tool']}: {kept['preview'] or kept['description'] or ''}"
    if kept['decision'] == 'skip':  # without a reason it says nothing, however often
        return [Decision(kept['id'], kept['at'], project, asked, 'Skipped a question', said=why, since=since)] if why else []
    did = 'Allowed' if kept['decision'] in ALLOWED else 'Refused' if kept['decision'] == 'deny' else ''
    return [Decision(kept['id'], kept['at'], project, asked, did, asked, why, since=since)] if did else []


def project_of(folder: str) -> str:
    """The project a session's folder holds; '' when none is known."""
    from .tasks.validation import folder_project
    try:
        return folder_project(folder) if folder else ''
    except ValueError:  # a path this device cannot take apart
        return ''


def _prompts() -> list[Decision]:
    """The answers kept on this device, but for those of a client or in a
    folder that nothing is learned from here (ADRs 0638, 0639)."""
    kept = [answer for answer in person_decisions.listing(config.get_data_dir())
            if client_scope.allows_client(answer['client']) and client_scope.allows_folder(answer['cwd'] or '')]
    projects = {folder: project_of(folder) for folder in {answer['cwd'] or '' for answer in kept}}
    return [decision for answer in kept for decision in _answers(answer, projects[answer['cwd'] or ''])]


def against(held: dict) -> str:
    """What the person's answer to a Question on the Board went against, or ''."""
    if held['chose'] is None:
        return ''
    if held['chose'] != held['recommended']:
        return 'the recommendation'
    return 'what Mend had chosen' if held['mend'] is not None and held['chose'] != held['mend'] else ''


def _board(workspace: str) -> list[Decision]:
    """What the person decided on a Board (``tasks.decided``)."""
    from .tasks import decided
    found = []
    for held in decided.decided(workspace):
        said, since = _words(held['said'], held['why']), held['explained_at'] or held['at']
        if held['how'] != 'answer':
            found.append(Decision(held['id'], held['at'], held['project'], held['asked'], _MEND[held['how']], said=said,
                                  against='what Mend had decided', since=since))
            continue
        options, chose = dict(enumerate(held['options'])), held['chose']
        found.append(Decision(held['id'], held['at'], held['project'], held['asked'], 'Answered' if chose is None else 'Chose',
                              options.get(chose, ''), said, options.get(held['recommended'], ''), against(held), since))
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
    """What ``learn`` and ``reword`` depend on, read cheaply: they have
    nothing new to do while this stays the same. Empty without a single
    decision."""
    from .tasks import decided
    boards = {name: version for name in config.get_known_workspaces() if (version := decided.version(name))}
    prompts = person_decisions.version(config.get_data_dir())
    if not prompts and not boards:
        return ''
    limits = [client_scope.workspace_locked(), str(client_scope.clients()), client_scope.folders()]
    return hashlib.sha256(repr([prompts, sorted(boards.items()), limits]).encode()).hexdigest()


# ── What says something ──────────────────────────────────────────

def _telling(found: list[Decision]) -> list[list[Decision]]:
    """The decisions that each make a record: every telling one, with those
    that said just the same, and the latest run of the same choice wherever
    the same was asked in a project. A telling one ends a run: it has a
    record of its own."""
    told, alike = defaultdict(list), defaultdict(list)
    for decision in found:
        if decision.telling:
            told[decision._replace(id='', at=0, since=0)].append(decision)
        alike[decision.project, core_memories._normal(decision.asked)].append(decision)
    runs = list(told.values())
    for asked in alike.values():
        def same(decision, last=asked[-1]):
            return not decision.telling and (decision.did, decision.chose) == (last.did, last.chose)
        run = list(takewhile(same, reversed(asked)))[::-1]
        if len(run) >= REPEATED:
            runs.append(run)
    return sorted(runs, key=lambda run: run[-1].at)


def _short(text: str, limit: int) -> str:
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _statement(decision: Decision, repeated: bool) -> str:
    """The record's text: the person's part, then what was asked. A call they
    allowed or refused is what they chose, so it is not said again. With
    their reason it is only what was asked: the reason is what they said, and
    a guideline is drafted from that, not from the agent's command."""
    text = decision.did + (f' “{_short(decision.chose, _CHOICE)}”' if decision.chose else '')
    if decision.did in _CALLS and decision.said:
        decision = decision._replace(chose='')
        text = f'{decision.did} a request'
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
    if decision.did in _CALLS:
        chose = f'{decision.did} a request' if decision.said else decision.did
    else:
        chose = decision.chose or decision.did
    return {'decision': decision.id, 'at': datetime.fromtimestamp(decision.at, timezone.utc).isoformat(timespec='seconds'),
            'project': decision.project, 'asked': decision.asked, 'recommended': decision.recommended, 'chose': chose,
            'quote': decision.said}


def _redacted(decision: Decision) -> Decision:
    fields = ('asked', 'chose', 'said', 'recommended')
    return decision._replace(**dict(zip(fields, redact_all([getattr(decision, field) for field in fields]))))


def _named() -> dict[str, list[tuple[dict, dict]]]:
    """The records that name each decision, with what they say of it."""
    named = defaultdict(list)
    for record in core_memories.list_all(tier='record'):
        for item in record['evidence']:
            if item.get('decision'):
                named[item['decision']].append((record, item))
    return named


def _alone(record: dict) -> bool:
    """Whether a record is of one decision only, not of the same one made several times."""
    return len(record['evidence']) == 1


def _quoted(item: dict, decision: Decision) -> bool:
    """Whether a record's evidence holds what the person said with this decision."""
    return item.get('quote', '') == decision.said[:core_memories.QUOTE]


def _record_id(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()[:32]


def learn(found: list[Decision] | None = None) -> int:
    """Make the records that the decisions kept so far give and that are not
    held yet; how many were made. A record names its decisions and is kept
    when the person retires it, so none is made twice from the same ones, here
    or on a paired device, which derives the same id.

    One thing makes a second record: a reason given later for one of several
    decisions that a record names together (ADR 0705). That record is of what
    they do again and again, and the reason is for one of those times."""
    named, made = _named(), 0
    for run in _telling(decisions() if found is None else found):
        held = [pair for decision in run for pair in named[decision.id]]
        if held and (not run[-1].said or any(_alone(record) or _quoted(item, run[-1]) for record, item in held)):
            continue
        run = [_redacted(decision) for decision in run]
        if any(_quoted(item, run[-1]) for _, item in held):
            continue
        record_id = _record_id(f'decision {run[0].id}')
        if run[-1].said and core_memories.get(record_id):  # it is of all the times they decided the same
            record_id = _record_id(f'explained {run[0].id}')
        made += core_memories.record(
            _statement(run[-1], len(run) > 1), scope=run[-1].project,
            evidence=[_evidence(decision) for decision in run[-core_memories.EVIDENCE_ITEMS:]],
            origin='organize', at=run[-1].at, record_id=record_id) is not None
    return made


def reword(found: list[Decision] | None = None) -> list[str]:
    """Put a reason the person gave or changed later into the record of that
    one decision (ADR 0705); the ids of the records reworded. One they edited
    or retired stays as they left it, and so does what a record says when
    they take the reason away, as when they delete the decision."""
    named, changed = _named(), []
    for decision in decisions() if found is None else found:
        for record, item in named[decision.id] if decision.said else ():
            # Of two devices that each hold a reason, the later one's stands.
            newer = not item.get('quote') or decision.since > record['updated_at']
            if not (_alone(record) and record['state'] == 'active' and newer) or _quoted(item, decision):
                continue
            now = _redacted(decision)
            before = now._replace(said=item.get('quote', ''))
            if _quoted(item, now) or core_memories._normal(record['text']) != core_memories._normal(_statement(before, False)):
                continue
            try:
                core_memories.update(record['id'], text=_statement(now, False), evidence=[_evidence(now)],
                                     version=record['updated_at'])
            except (KeyError, core_memories.Changed):
                continue  # changed as it was read: the person's change stands
            changed.append(record['id'])
    return changed
