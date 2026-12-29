"""The dashboard's Decisions page: what the person decided, newest first (ADR 0705).

It joins the two places that hold the person's decisions: their answers to
agents' prompts, kept on this device (``person_decisions``), and what they
decided on the Boards (``tasks.decided``). Under each stands what was learned
from it (``decision_records``). They can say why afterwards (``explain``) and
delete one (``forget``).

These are the person's own words, so the routes that call this need the
dashboard's secret (``dashboard_auth``). Nothing here is sent to a paired
device.
"""

from __future__ import annotations

import time
from functools import lru_cache

from . import config, core_memories, decision_records, person_decisions
from .page_reading import page_reading
from .permission_prompts import ANSWER_CHARS
from .tasks import decided

LINES = 50          # what one page shows, a row of routine allows counting as one line
MAX_ENTRIES = 400   # what one page holds, however long its rows of routine allows are

# What the page can show: everything, or only what one of these says of an entry.
SHOWN = {
    'against': lambda entry: entry['against'],
    'why': lambda entry: bool(entry['why']),
    'learned': lambda entry: bool(entry['learned']),
}
_LEARNED = ('active', 'proposed', 'recorded')  # what is said of an entry, the furthest first


def page(*, before: str = '', q: str = '', project: str = '', show: str = '') -> dict:
    """The decisions after the place ``before`` (an earlier page's ``next``)
    whose words hold ``q``, of one ``project``, and of one kind (``SHOWN``).
    ``counts`` is how many there are of each kind, ``total`` how many are
    kept, unfiltered. A place names a time and an id, so that several
    decisions of one moment are each shown once."""
    if show and show not in SHOWN:
        raise ValueError(f"show is one of {', '.join(SHOWN)}")
    place = _place(before) if before else None
    with page_reading():
        every = _entries()
    words = q.casefold().split()
    found = [entry for entry in every if (not project or entry['project'] == project)
             and (not words or all(word in _text(entry) for word in words))]
    counts = {'all': len(found), **{kind: sum(map(of, found)) for kind, of in SHOWN.items()}}
    if show:
        found = list(filter(SHOWN[show], found))
    if place:
        found = [entry for entry in found if (entry['at'], entry['id']) < place]
    shown = _first(found)
    return {'entries': shown, 'counts': counts, 'total': len(every), 'projects': sorted({e['project'] for e in every} - {''}),
            'next': f"{shown[-1]['at']!r} {shown[-1]['id']}" if len(shown) < len(found) else None}


def _place(before: str) -> tuple[float, str]:
    at, _, ref = before.partition(' ')
    try:
        return float(at), ref
    except ValueError:
        raise ValueError('before is the next of an earlier page') from None


def _first(found: list[dict]) -> list[dict]:
    lines, routine = 0, False
    for count, entry in enumerate(found[:MAX_ENTRIES]):
        lines += not (routine and entry['routine'])
        if lines > LINES:
            return found[:count]
        routine = entry['routine']
    return found[:MAX_ENTRIES]


def _text(entry: dict) -> str:
    """What a search looks in."""
    task = entry['task'] or {}
    parts = [entry['asked'], entry['command'], entry['said'], entry['why'], entry['project'], task.get('id'), task.get('title')]
    for question in entry['questions']:
        parts += [question['question'], question['said'], *(option['label'] for option in question['options'])]
    return ' '.join(filter(None, parts)).casefold()


# ── The entries ──────────────────────────────────────────────────

def _entries() -> list[dict]:
    """Every decision as the page shows it, newest first."""
    found = _from_prompts() + [entry for name in config.get_known_workspaces() for entry in _from_board(name)]
    learned = _learned()
    for entry in found:
        refs = [entry['id'], *(f"{entry['id']}/{place}" for place in range(len(entry['questions'])))]
        entry['learned'] = min((learned[ref] for ref in refs if ref in learned), default=None,
                               key=lambda known: _LEARNED.index(known['state']))
        entry['routine'] = entry['outcome'] in decision_records.ALLOWED and not entry['why'] and not entry['learned']
    return sorted(found, key=lambda entry: (entry['at'], entry['id']), reverse=True)


def _entry(ref: str, at: float, source: str, outcome: str, **given) -> dict:
    """``source`` says who asked: an agent for a ``request`` or with a
    ``question``, the Board's Question (``board``), or nobody, when the person
    changed what ``mend`` had decided. ``why_at`` is None for a reason they
    gave with the decision."""
    return {'id': ref, 'at': at, 'source': source, 'outcome': outcome, 'client': '', 'project': '', 'workspace': '', 'task': None,
            'asked': '', 'command': '', 'tool': '', 'questions': [], 'said': '', 'why': '', 'why_at': None, 'against': False,
            'answered_in': '', 'answered_from': '', **given}


@lru_cache(maxsize=4096)
def _project(folder: str, _lately: int) -> str:
    """A folder's project, looked for on the disk once in ten minutes: each
    word of a search reads the page again, and agents work in many folders."""
    return decision_records.project_of(folder)


def _from_prompts() -> list[dict]:
    kept = person_decisions.listing(config.get_data_dir())
    lately = int(time.time() // 600)
    found = []
    for answer in kept:
        given = answer['answers'] if answer['decision'] == 'answer' else [{'options': [], 'text': ''}] * len(answer['questions'])
        questions = []
        for question, chosen in zip(answer['questions'], given):
            marked = [decision_records.recommended_option(option['label']) for option in question['options']]
            questions.append(_question(
                question['question'], [{'label': label, 'detail': option.get('description') or ''}
                                       for (label, _), option in zip(marked, question['options'])],
                [i for i, (_, best) in enumerate(marked) if best], chosen['options'], chosen['text']))
        found.append(_entry(
            answer['id'], answer['at'], 'question' if answer['questions'] else 'request', answer['decision'],
            client=answer['client'], project=_project(answer['cwd'] or '', lately), tool=answer['tool'] or '',
            asked=answer['description'] or '', command=answer['preview'] or '', questions=questions,
            why=answer['message'] or '', why_at=answer['explained_at'], against=any(
                question['chose'] and question['recommended'] and not set(question['chose']) & set(question['recommended'])
                for question in questions),
            answered_in=answer['answered_in'], answered_from=answer['answered_from'] or ''))
    return found


def _question(text: str, options: list[dict], recommended: list[int], chose: list[int], said: str, mend: int | None = None) -> dict:
    return {'question': text, 'options': options, 'recommended': recommended, 'chose': chose, 'said': said, 'mend': mend}


def _from_board(workspace: str) -> list[dict]:
    found = []
    for held in decided.decided(workspace):
        shared = {'project': held['project'], 'workspace': workspace, 'task': {'id': held['task'], 'title': held['title']},
                  'why': held['why'], 'why_at': held['explained_at']}
        if held['how'] != 'answer':
            found.append(_entry(held['id'], held['at'], 'mend', held['how'], asked=held['asked'], said=held['said'], against=True,
                                **shared))
            continue
        places = [[held[of]] if held[of] is not None else [] for of in ('recommended', 'chose')]
        found.append(_entry(held['id'], held['at'], 'board', 'answer', against=bool(decision_records.against(held)), questions=[
            _question(held['asked'], [{'label': label, 'detail': ''} for label in held['options']], *places, held['said'],
                      held['mend'])], **shared))
    return found


def _learned() -> dict[str, dict]:
    """What was learned from each decision: the guideline that a record of it
    is part of, active or proposed, else the record. ``times`` is how many
    decisions the record names. What the person retired is not shown."""
    covering = {}
    for guideline in core_memories.list_all(tier='guideline'):
        if guideline['state'] != 'retired':
            for record in guideline['covers']:
                covering.setdefault(record, guideline)  # active ones are listed first
    found = {}
    for record in core_memories.list_all('active', 'record'):
        guideline = covering.get(record['id'])
        named = [item['decision'] for item in record['evidence'] if item.get('decision')]
        said = {'state': guideline['state'] if guideline else 'recorded', 'id': (guideline or record)['id'],
                'text': (guideline or record)['text'], 'times': len(named)}
        for ref in named:
            if ref not in found or _LEARNED.index(said['state']) < _LEARNED.index(found[ref]['state']):
                found[ref] = said
    return found


# ── What the person changes ──────────────────────────────────────

def reason(value) -> str:
    """A reason as it was sent, without the space around it; ValueError for one that cannot be kept."""
    if value is not None and not isinstance(value, str):
        raise ValueError('A reason is text')
    text = (value or '').strip()
    if len(text) > ANSWER_CHARS:
        raise ValueError(f'A reason is at most {ANSWER_CHARS} characters')
    return text


def explain(decision: str, why) -> dict:
    """Keep the person's reason for a decision, redacted, in place of the one
    it had; an empty one takes it away. The reason as it is kept, and when."""
    from .redaction import redact
    why = reason(why)
    why = redact(why) if why else ''
    at = person_decisions.explain(config.get_data_dir(), decision, why, time.time())
    if at is None:
        at = next(filter(None, (decided.explain(name, decision, why) for name in config.get_known_workspaces())), None)
    if at is None:
        raise LookupError('That decision is no longer kept')
    return {'id': decision, 'why': why, 'why_at': at if why else None}


def forget(decision: str) -> bool:
    """Delete a decision; whether there was one."""
    return person_decisions.forget(config.get_data_dir(), decision) or \
        any(decided.forget(name, decision) for name in config.get_known_workspaces())
