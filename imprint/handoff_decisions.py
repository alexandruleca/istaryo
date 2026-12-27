"""Decisions beside a Handoff (ADR 0665): up to three notes earlier sessions
stored on purpose about the work a Task's next agent takes over.

Only an agent that asks for a Handoff gets them (``tasks_tool.read``): the
dashboard polls a Task's details, and the Dispatcher builds a prompt before a
session starts, so neither waits for a search. The search runs beside the
Handoff for at most ``SECONDS``; without an answer by then, or with an error,
the Handoff says so in one line and is otherwise whole."""

from __future__ import annotations

import logging
import math
import queue
import re
import threading

from . import config, origin
from .mcp_output import recorded_date
from .tasks.text import one_line

log = logging.getLogger(__name__)

# What someone settled or confirmed: a finding may still be a guess, and stays on the Task.
TYPES = ('decision', 'bug', 'pattern', 'architecture')
SHOWN = 3
CANDIDATES = 20
SECONDS = 3.0
EXCERPT_CHARS = 220
FILES_ASKED = 8

_searching = threading.Lock()  # one search at a time: a slow one must not pile up behind repeated Handoffs


def text(handoff: dict, workspace: str | None = None) -> str:
    """The Handoff's lines on related decisions; '' when there are none."""
    task = handoff['task']
    try:
        found = _within(SECONDS, lambda name=workspace or config.get_active_workspace(): related(handoff, name))
    except TimeoutError as slow:
        return _missing(task, str(slow))
    except Exception as error:
        log.warning('No related decisions for the Handoff of %s: %s', task['id'], error)
        return _missing(task, 'memory search failed')
    if not found:
        return ''
    return '\n'.join(['Decisions stored earlier on this project. They say how things were: check them against the '
                      'current branch.', *(line for item in found for line in _lines(item))])


def _missing(task: dict, why: str) -> str:
    return (f'Related decisions: not looked up ({why}). '
            f'search(query="…", project="{one_line(task["project"])}", type="decision") finds them.')


def _within(seconds: float, search) -> list[dict]:
    """``search()``'s answer, or TimeoutError saying why there is none yet.
    A search past its time goes on by itself, which leaves the embedding model
    loaded for the next one."""
    if not _searching.acquire(blocking=False):
        raise TimeoutError('an earlier search still runs')
    answers: queue.SimpleQueue = queue.SimpleQueue()

    def run():
        try:
            answer = search(), None
        except Exception as error:
            answer = None, error
        _searching.release()
        answers.put(answer)
    try:
        threading.Thread(target=run, name='imprint-handoff-decisions', daemon=True).start()
    except RuntimeError:
        _searching.release()
        raise
    try:
        found, error = answers.get(timeout=seconds)
    except queue.Empty:
        raise TimeoutError(f'memory search took over {seconds:g} s') from None
    if error:
        raise error
    return found


def related(handoff: dict, workspace: str) -> list[dict]:
    """The notes to show, those that name a file the last agents touched
    first, each with the files it names and the later note that names it."""
    from . import read_api, retrieval, vectorstore
    task, files = handoff['task'], handoff.get('files') or []
    names = [_file_name(path) for path in files[:FILES_ASKED]]
    query = '. '.join(part for part in (task['title'], task.get('description', '')[:400], ' '.join(names)) if part)
    rows = [row for row in vectorstore.search(query, limit=CANDIDATES, project=task['project'], type=list(TYPES),
                                              workspace=workspace, mode='semantic')
            if _kept(row, task['project']) and retrieval.relevant(row, read_api.RELEVANCE_THRESHOLD, float('inf'))]
    for row in rows:
        row['names_files'] = _named(row, files)
    rows.sort(key=lambda row: (not row['names_files'], -row['similarity']))
    rows = rows[:2 * SHOWN]
    later = _later(rows, task['project'], workspace)
    shown, listed = [], set()
    for row in rows:
        after = later.get(row['id'])
        if row['id'] in listed or after and after['id'] in listed:
            continue  # a note and the one that corrects it take one place together
        shown.append({**row, 'later': after})
        listed.update(note['id'] for note in (row, after) if note)
    return shown[:SHOWN]


def _kept(row: dict, project: str) -> bool:
    """A note an agent stored on purpose, in this project itself: not a file,
    a conversation or a page, nor a memory another project shares with it."""
    written = row.get('origin') or origin.for_write(row)
    return (row.get('project') == project and row.get('type') in TYPES and written == 'agent-store'
            and not str(row.get('source') or '').lower().startswith(('connector', 'conversation/')))


def _later(rows: list[dict], project: str, workspace: str) -> dict[str, dict]:
    """The newest later note naming each of ``rows`` by its id. Memory keeps
    no link of its own between two notes, so a correction is known by the id
    it names."""
    from . import vectorstore
    if not rows:
        return {}
    notes = [note for note in vectorstore.naming([row['id'] for row in rows], project, workspace)
             if note.get('project') == project and (note.get('origin') or origin.for_write(note)) == 'agent-store']
    found = {}
    for row in rows:
        after = [note for note in notes if note['id'] != row['id'] and row['id'] in str(note.get('content'))
                 and _stored(note) > _stored(row)]
        if after:
            found[row['id']] = max(after, key=_stored)
    return found


def _stored(row: dict) -> float:
    """When a note was first stored, on whichever device; 0 when unknown."""
    from . import vectorstore
    stored = vectorstore.first_stored(row, math.inf)
    return stored if stored < math.inf else 0.0


def _file_name(path: str) -> str:
    return re.split(r'[\\/]', str(path).rstrip('\\/'))[-1]


def _named(row: dict, files: list[str]) -> list[str]:
    """The touched files a note names, by path or by file name."""
    said = f"{row.get('content', '')}\n{row.get('source', '')}"
    names = dict.fromkeys(_file_name(path) for path in files)
    return [name for name in names
            if '.' in name and re.search(rf'(?<![\w.-]){re.escape(name)}(?![\w-])', said)]


def _excerpt(row: dict) -> str:
    content = one_line(str(row.get('content') or ''))
    return content if len(content) <= EXCERPT_CHARS else content[:EXCERPT_CHARS].rstrip() + '…'


def _lines(row: dict) -> list[str]:
    where = [f"id {row['id']}", recorded_date(row) or 'no date',
             *([f"source {one_line(str(row['source']))[:120]}"] if row.get('source') else []),
             *([f"names {', '.join(row['names_files'][:2])}"] if row['names_files'] else [])]
    lines = [f"- {row['type']} ({'; '.join(where)}): {_excerpt(row)}"]
    if later := row.get('later'):
        lines.append(f"  Later {later.get('type') or 'note'} that names it (id {later['id']}; "
                     f"{recorded_date(later) or 'no date'}), which may correct it: {_excerpt(later)}")
    return lines
