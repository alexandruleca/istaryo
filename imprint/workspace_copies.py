"""Copies to another workspace that an agent prepares and the person approves (ADR 0678).

"Make a new workspace with everything about the payment gateway" crosses the
line that keeps one client's data from another's, and an agent finds what
belongs to a subject by searching, so it can take too much. It therefore
only prepares: ``find`` lists what fits, item by item, ``ask`` records which
of it should go where, and nothing is created or copied until the person
approves that very list in the dashboard, less whatever they leave out.

A copy is one row of ``data/workspace-copies.sqlite3`` on this device, never
synced, that goes from ``draft`` to ``waiting`` to ``copying`` to ``done``,
or ends ``declined`` or ``failed``. Its items name what they hold: whole
projects, topics and sources, chosen passages of conversations, single
memories, Notes and Artifacts. ``ask`` also writes down exactly what those
hold at that moment (``contents``), and only that can be copied: what is
added to a project later is not in the list the person approved.
The originals stay as they are.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import sys
import time
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

from . import config

DRAFT, WAITING, COPYING, DONE, DECLINED, FAILED = 'draft', 'waiting', 'copying', 'done', 'declined', 'failed'
COMMAND = 'copy-to-workspace'
SUBJECT_CHARS = 200
TITLE_CHARS = 120
ITEMS = 200            # one copy holds at most
PAGE = 256             # memories read at once when copying
PER_FIND = 60          # sources one search adds, best first
KEEP_SECONDS = 7 * 86400  # how long a copy that ended, or was never asked for, can still be read
_ID = re.compile(r'W-[0-9a-f]{12}')

_TABLE = """CREATE TABLE IF NOT EXISTS copies (
    id TEXT PRIMARY KEY, origin TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', subject TEXT NOT NULL,
    items TEXT NOT NULL, counts TEXT NOT NULL DEFAULT '{}', state TEXT NOT NULL, session TEXT NOT NULL DEFAULT '',
    client TEXT NOT NULL DEFAULT '', changed_at REAL NOT NULL, job TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '{}',
    decided_on TEXT NOT NULL DEFAULT '', digest TEXT NOT NULL DEFAULT '')"""
# What a list held when the person was asked: point ids, fact ids, and the sources of Notes and Artifacts, each with
# the numbers of the items that bring it, and which state of a Note or an Artifact it was.
_CONTENTS = """CREATE TABLE IF NOT EXISTS contents (
    copy TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL, items TEXT NOT NULL, shown TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (copy, kind, ref)) WITHOUT ROWID"""


class CopyError(ValueError):
    """What an agent or the person asked for cannot be done; the message says why."""


class Changed(CopyError):
    """The list is no longer the one the person was shown."""


def _path() -> Path:
    return config.get_data_dir() / 'workspace-copies.sqlite3'


@contextmanager
def _db():
    _path().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_path(), timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(_TABLE)
        conn.execute(_CONTENTS)
        conn.execute('BEGIN IMMEDIATE')
        yield conn
        conn.execute('COMMIT')
    except BaseException:
        if conn.in_transaction:
            conn.execute('ROLLBACK')
        raise
    finally:
        conn.close()


def _read(copy: str) -> dict:
    if not isinstance(copy, str) or not _ID.fullmatch(copy) or not _path().exists():
        raise LookupError(f'There is no copy {str(copy)[:40]!r} here')
    with _db() as conn:
        row = conn.execute('SELECT * FROM copies WHERE id=?', (copy,)).fetchone()
    if row is None:
        raise LookupError(f'There is no copy {copy} here')
    return _loaded(row)


def _loaded(row) -> dict:
    return {**dict(row), **{key: json.loads(row[key]) for key in ('items', 'counts', 'result')}}


def _set(conn, copy: str, **changes) -> None:
    changes = {key: json.dumps(value, ensure_ascii=False) if key in ('items', 'counts', 'result') else value
               for key, value in {**changes, 'changed_at': time.time()}.items()}
    conn.execute(f"UPDATE copies SET {', '.join(f'{key}=?' for key in changes)} WHERE id=?", (*changes.values(), copy))


def _line(text: str, limit: int = TITLE_CHARS) -> str:
    from .redaction import redact
    text = redact(' '.join(str(text or '').split()))
    return text if len(text) <= limit else text[:limit - 1] + '…'


# ── Finding what belongs to a subject ──

def _words(text: str) -> set[str]:
    from .topics import _singular
    return {_singular(word) for word in re.findall(r'[^\W_]+', text.lower())}


def _names_it(name: str, subject: set[str]) -> bool | None:
    """Whether a project or topic called ``name`` is about the subject: True
    when either holds all words of the other and they share at least half of
    the subject's, None when it is wider (one shared word), else False."""
    words = _words(name)
    shared = words & subject
    if shared and (shared == words or shared == subject) and 2 * len(shared) >= len(subject):
        return True
    return None if shared and shared == words else False


def find(subject: str, *, workspace: str, copy: str = '', session: str = '', client: str = '') -> dict:
    """What of ``workspace`` belongs to ``subject``, added to the draft
    ``copy`` or to a new one. Returns the copy with ``added``: the numbers
    of the items this search brought. Copies nothing."""
    subject = ' '.join((subject or '').split())
    if not subject:
        raise CopyError('Say what the copy is about: subject="…"')
    if len(subject) > SUBJECT_CHARS:
        raise CopyError(f'Name the subject in at most {SUBJECT_CHARS} characters; search again for its other names')
    held = _own(copy, workspace) if copy else None
    if held and held['state'] not in (DRAFT, WAITING):
        raise CopyError(f'{copy} was already {_SAID[held["state"]]}. Leave copy out to prepare another')
    found = _found(subject, workspace)
    with _db() as conn:
        _forget_old(conn)
        if held:
            # The person may have decided while this searched.
            items = _open(conn, copy, (DRAFT, WAITING))['items']
        else:
            copy, items = f'W-{secrets.token_hex(6)}', []
        known = {(item['kind'], item['key']): item for item in items}
        added = []
        for item in found:
            same = known.get((item['kind'], item['key']))
            if same is not None:
                if item['kind'] == 'passages':
                    same['ids'] = sorted({*same['ids'], *item['ids']})
                    same['fits'] = len(same['ids'])
                continue
            if len(items) >= ITEMS:
                break
            item['n'] = max((other['n'] for other in items), default=0) + 1
            items.append(item)
            added.append(item['n'])
        if held:
            # More to choose from is a draft again: what the person was shown no longer stands.
            _set(conn, copy, items=items, state=DRAFT)
        else:
            conn.execute('INSERT INTO copies (id, origin, subject, items, state, session, client, changed_at) '
                         'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                         (copy, workspace, _line(subject, SUBJECT_CHARS), json.dumps(items, ensure_ascii=False), DRAFT,
                          session, client, time.time()))
    return {**_read(copy), 'added': added}


def _open(conn, copy: str, states: tuple) -> dict:
    """The copy as it is in this write, if an agent may still change it."""
    row = conn.execute('SELECT * FROM copies WHERE id=?', (copy,)).fetchone()
    if row is None or row['state'] not in states:
        raise CopyError(f'{copy} was already {_SAID[row["state"]] if row else "removed"} meanwhile. Leave copy out to prepare another')
    return _loaded(row)


def _found(subject: str, workspace: str) -> list[dict]:
    from . import read_api, retrieval, vectorstore as vs
    words = _words(subject)
    items = []
    for kind, key in (('project', 'project'), ('topic', 'tags.topics')):
        for name, count in vs.facet_counts(key, limit=10_000, workspace=workspace):
            if name and (fits := _names_it(name, words)) is not False:
                items.append({'kind': kind, 'key': name, 'title': _line(name), 'project': '', 'memories': count,
                              'wider': kind == 'topic' or fits is None})
    items.sort(key=lambda item: (item['wider'], item['kind'], -item['memories'], item['key']))
    items = [item for item in items if not item['wider']] + [item for item in items if item['wider']][:12]
    whole = {item['key'] for item in items if item['kind'] == 'project' and not item['wider']}
    rows, offset = [], 0
    while offset < retrieval.CANDIDATE_LIMIT:
        page = vs.search(subject, limit=50, offset=offset, workspace=workspace)
        rows += [row for row in page
                 if retrieval.relevant(row, read_api.RELEVANCE_THRESHOLD, read_api.RELEVANCE_LEXICAL_MIN)]
        if len(page) < 50:
            break
        offset += 50
    by_source: dict[tuple, dict] = {}
    for row in rows:
        if row['project'] in whole:
            continue
        item = _item(row)
        same = by_source.setdefault((item['kind'], item['key']), item)
        if same is not item:
            same['fits'] += 1
            if item['kind'] == 'passages':
                same['ids'] += item['ids']
    return items + _described(list(by_source.values())[:PER_FIND], workspace)


def _item(row: dict) -> dict:
    """The item a found memory belongs to: the Note, Artifact or source it is
    part of, a conversation's passage, or the memory itself."""
    from . import origin
    from .artifacts import search as artifacts
    from .person_notes import PREFIX
    source = row['source']
    item = {'key': source, 'title': '', 'project': row['project'], 'memories': 0, 'wider': False, 'fits': 1}
    if source.startswith(PREFIX):
        return {**item, 'kind': 'note'}
    if source.startswith(artifacts.SOURCE):
        return {**item, 'kind': 'artifact'}
    if not source or (row.get('origin') or origin.for_write(row)) == 'agent-store':
        first = next((line for line in row['content'].splitlines() if line.strip()), '')
        return {**item, 'kind': 'memory', 'key': row['id'], 'title': _line(first), 'memories': 1}
    if 'conversation' in ((row.get('tags') or {}).get('lang'), (row.get('tags') or {}).get('kind')):
        return {**item, 'kind': 'passages', 'ids': [row['id']]}
    return {**item, 'kind': 'source'}


def _described(items: list[dict], workspace: str) -> list[dict]:
    """The items with their titles and sizes, without the Notes and Artifacts
    this device does not hold or has in the trash."""
    from . import source_snapshots
    sizes = _sizes([item['key'] for item in items if item['kind'] != 'memory'], workspace)
    notes = _notes([item['key'] for item in items if item['kind'] == 'note'], workspace)
    artifacts = _artifacts([item['key'] for item in items if item['kind'] == 'artifact'], workspace)
    items = [item for item in items if item['kind'] not in ('note', 'artifact') or item['key'] in {**notes, **artifacts}]
    talks = source_snapshots.conversation_titles(workspace) if any(i['kind'] == 'passages' for i in items) else {}
    for item in items:
        key = item['key']
        if item['kind'] != 'memory':
            item['memories'] = sizes.get(key, 0)
        if key in notes:
            item['title'] = _line(notes[key]['heading'])
        elif key in artifacts:
            item['title'] = _line(artifacts[key]['title'])
        item['title'] = item['title'] or _line(talks.get(key) or key)
    return items


def _sizes(sources: list[str], workspace: str) -> dict[str, int]:
    from qdrant_client import models as qm
    from . import vectorstore as vs
    if not sources:
        return {}
    client, coll = vs._ensure_collection(workspace)
    only = qm.Filter(must=[qm.FieldCondition(key='source', match=qm.MatchAny(any=sources))])
    return {hit.value: hit.count for hit in client.facet(coll, 'source', facet_filter=only, limit=len(sources), exact=True).hits}


def _notes(sources, workspace: str) -> dict[str, dict]:
    """The Notes these sources are the copies of, by source, as far as this device holds them."""
    from . import person_notes
    found = {}
    for source in sources:
        if source.startswith(person_notes.PREFIX):
            try:
                note = person_notes.get(source[len(person_notes.PREFIX):], workspace)
            except LookupError:
                continue
            if not note['trashed_at']:
                found[source] = note
    return found


def _artifacts(sources, workspace: str) -> dict[str, dict]:
    """The Artifacts these sources index, by source, as far as this device holds them."""
    from .artifacts import search, store
    found = {}
    with store.reading(workspace) as conn:
        for source in sources:
            if conn is not None and (artifact := search.artifact_of(source)):
                try:
                    found[source] = store.state_of(conn, store.uid_of(conn, artifact))
                except LookupError:
                    continue
    return found


# ── Asking the person ──

def ask(copy: str, to: str, items: list[int] | None = None, whole: list[int] | None = None, *, workspace: str,
        session: str = '', client: str = '') -> dict:
    """Ask the person to copy these items of ``copy`` to the workspace
    ``to``, which their approval creates if it is new. Without ``items``,
    everything found but what is wider than the subject. ``whole`` names
    conversations to take entirely rather than the passages that fit."""
    held = _own(copy, workspace)
    if held['state'] not in (DRAFT, WAITING, DECLINED, FAILED):
        raise CopyError(f'{copy} was already {_SAID[held["state"]]}')
    if error := config.validate_workspace_name(to):
        raise CopyError(f'{to!r} cannot name a workspace: {error}')
    if to == workspace:
        raise CopyError(f'{to} is where these memories are. Name another workspace')
    numbers = {item['n'] for item in held['items']}
    if unknown := sorted({*(items or []), *(whole or [])} - numbers):
        raise CopyError(f'{copy} has no item {", ".join(map(str, unknown))}')
    chosen = set(items) if items else {item['n'] for item in held['items'] if not item['wider']}
    chosen |= set(whole or [])
    if not chosen:
        raise CopyError('Nothing to copy: no item fits the subject closely. Name the items to take, or search again')
    kept = [{**item, 'asked': item['n'] in chosen, 'whole': item['n'] in (whole or []) and item['kind'] == 'passages'}
            for item in held['items']]
    contents, counts = _measured(workspace, to, kept)
    if not (counts['memories'] or counts['notes'] or counts['artifacts']):
        raise CopyError('These items hold nothing' + (f' but items {", ".join(map(str, counts["out"]))}, which you left out: name '
                                                      'them too' if counts['out'] else ' any more. Search again'))
    with _db() as conn:
        now = _open(conn, copy, (DRAFT, WAITING, DECLINED, FAILED))
        if now['items'] != held['items']:
            raise CopyError(f'The list of {copy} changed meanwhile. Ask again')
        conn.execute('DELETE FROM contents WHERE copy=?', (copy,))
        conn.executemany('INSERT INTO contents (copy, kind, ref, items, shown) VALUES (?, ?, ?, ?, ?)',
                         [(copy, *entry) for entry in contents])
        _set(conn, copy, target=to, items=kept, counts=counts, state=WAITING, result={}, job='', decided_on='',
             digest=sha256(json.dumps(contents).encode()).hexdigest(),
             session=session or held['session'], client=client or held['client'])
    return _read(copy)


def _measured(origin: str, target: str, items: list[dict]) -> tuple[list[tuple], dict]:
    """Exactly what the asked ``items`` hold now, as rows of ``contents``, and
    the counts the person is shown. Sets each asked item's own size, and
    takes off the list what brings nothing: a Note put in the trash since it
    was found, or a project whose sources are all listed on their own. The
    counts name those in ``empty``.

    What is listed by an item of its own (a memory, a source, a conversation,
    a Note, an Artifact) goes or stays with that item, also when a project or
    topic that goes holds it too; the counts name those in ``out``. What
    several projects or topics hold goes only if all of those are approved."""
    from . import cli_migrate, topics
    single = {item['key']: item for item in items if item['kind'] == 'memory'}
    own = {item['key']: item for item in items if item['kind'] in ('source', 'passages', 'note', 'artifact')}
    projects = {item['key']: item['n'] for item in items if item['asked'] and item['kind'] == 'project'}
    named = {item['n']: set(topics.spellings(item['key'], origin)) for item in items if item['asked'] and item['kind'] == 'topic'}

    memories, documents, out = {}, {}, set()

    def bring(payload: dict) -> set[int]:
        item = single.get(payload.get('_mid')) or own.get(payload.get('source'))
        if item is None:
            tags = set((payload.get('tags') or {}).get('topics') or [])
            return {n for key, n in projects.items() if key == payload.get('project')} | {n for n, names in named.items() if names & tags}
        if not item['asked']:
            out.add(item['n'])
            return set()
        some = item['kind'] == 'passages' and not item['whole']
        return set() if some and payload.get('_mid') not in item['ids'] else {item['n']}

    for point in _held(origin, [item for item in items if item['asked']]):
        if by := bring(point.payload):
            if _is_document(source := point.payload.get('source') or ''):
                documents.setdefault(source, set()).update(by)
            else:
                memories[str(point.id)] = (by, source, point.payload.get('project') or '')
    notes, artifacts = _notes(documents, origin), _artifacts(documents, origin)
    entirely = {item['key']: {item['n']} for item in own.values() if item['asked'] and (item['kind'] == 'source' or item.get('whole'))}
    for by, source, project in memories.values():
        if source and source not in own and project in projects:
            entirely.setdefault(source, set()).update(by)
    facts = {}
    for row in cli_migrate.facts_of(origin):
        source = row[5]
        by = entirely.get(source) or (set() if source in own or _is_document(source) else
                                      {n for key, n in projects.items() if key and source.startswith(f'{key}/')})
        if by:
            facts[row[7]] = (by, row[:7])

    def entries(kind, found, shown=lambda ref: ''):
        return [(kind, str(ref), json.dumps(sorted(by)), shown(ref)) for ref, by in sorted(found.items())]

    contents = [*entries('memory', {ref: by for ref, (by, _, _) in memories.items()}),
                *entries('note', {source: documents[source] for source in notes}, lambda source: json.dumps(
                    {'title': _line(notes[source]['heading']), 'text': _text_of(notes[source])})),
                *entries('artifact', {source: documents[source] for source in artifacts}, lambda source: json.dumps(
                    {'version': artifacts[source]['versions'][-1]['id'], **{key: artifacts[source][key] for key in ('title', 'description')}})),
                *entries('fact', {ref: by for ref, (by, _) in facts.items()})]
    sizes = Counter(n for by, _, _ in memories.values() for n in by)
    bringing = {n for _, _, by, _ in contents for n in json.loads(by)}
    empty = [item['n'] for item in items if item['asked'] and item['n'] not in bringing]
    for item in items:
        item['asked'] = item['asked'] and item['n'] in bringing
        if item['asked'] and item['kind'] not in ('memory', 'note', 'artifact'):
            item['fits' if item['kind'] == 'passages' and not item['whole'] else 'memories'] = sizes[item['n']]
    known = target in config.get_known_workspaces()
    counts = {'memories': len(memories), 'sources': len({source for _, source, _ in memories.values() if source}),
              'projects': Counter(project for _, _, project in memories.values()).most_common(20),
              'existing': _existing(target, list(memories)) if known else 0,
              'facts': cli_migrate.add_facts([row for _, row in facts.values()], target, dry_run=True),
              'notes': len(notes), 'artifacts': len(artifacts), 'target_exists': known, 'out': sorted(out),
              'empty': empty}
    return contents, counts


def _held(origin: str, items: list[dict]):
    """The memories these items can bring, without their text."""
    from qdrant_client import models as qm
    from . import topics, vectorstore as vs
    either = [topics.condition(item['key'], origin) for item in items if item['kind'] == 'topic']
    for key, values in (('project', [item['key'] for item in items if item['kind'] == 'project']),
                        ('source', [item['key'] for item in items if item['kind'] in ('source', 'note', 'artifact') or item.get('whole')])):
        if values:
            either.append(qm.FieldCondition(key=key, match=qm.MatchAny(any=values)))
    ids = [mid for item in items if not item.get('whole') for mid in ([item['key']] if item['kind'] == 'memory' else item.get('ids', []))]
    if ids:
        either.append(qm.HasIdCondition(has_id=[vs._point_uuid(mid) for mid in ids]))
    client, coll = vs._ensure_collection(origin)
    offset = None
    while True:
        points, offset = client.scroll(coll, scroll_filter=qm.Filter(should=either), limit=1024, offset=offset,
                                       with_payload=['_mid', 'source', 'project', 'tags'], with_vectors=False)
        yield from points
        if offset is None:
            return


def _is_document(source: str) -> bool:
    """Whether a source is the searchable copy of a Note or an Artifact, which goes as such and never as its copy."""
    from .artifacts import search as artifacts
    from .person_notes import PREFIX
    return source.startswith((PREFIX, artifacts.SOURCE))


def _existing(target: str, ids: list[str]) -> int:
    from . import vectorstore as vs
    client, coll = vs._ensure_collection(target)
    return sum(len(client.retrieve(coll, ids=ids[start:start + 1024], with_payload=False, with_vectors=False))
               for start in range(0, len(ids), 1024))


# ── Reading a copy ──

_SAID = {DRAFT: 'prepared', WAITING: 'asked for', COPYING: 'approved', DONE: 'copied', DECLINED: 'declined', FAILED: 'stopped'}


def _own(copy: str, workspace: str) -> dict:
    """A copy as an agent of ``workspace`` may use it: only one of its own workspace."""
    held = _read(copy)
    if held['origin'] != workspace:
        raise LookupError(f'There is no copy {copy} here')
    return _settled(held)


def _settled(held: dict) -> dict:
    """A copy whose job ended without saying so, as when Istaryo closed meanwhile, has failed."""
    if held['state'] != COPYING:
        return held
    if held['job']:
        from . import queue
        job = queue.get_job(held['job'])
        if job is not None and job['status'] in ('queued', 'running'):
            return held
    elif time.time() - held['changed_at'] < 60:  # its approval is queuing the job
        return held
    now = _read(held['id'])
    if now['state'] != COPYING:
        return now
    with _db() as conn:
        _set(conn, held['id'], state=FAILED, result={**now['result'], 'error': 'It stopped before it was finished.'})
    return _read(held['id'])


def seal(held: dict) -> str:
    """Names the exact list a person was shown: another list, target or origin has another."""
    said = [held['id'], held['origin'], held['target'], held['digest'],
            [[item['n'], item['kind'], item['key'], item.get('asked'), item.get('whole'), item.get('ids')] for item in held['items']]]
    return sha256(json.dumps(said, ensure_ascii=False).encode()).hexdigest()[:32]


def get(copy: str, workspace: str | None = None) -> dict:
    """A copy for an agent of ``workspace``, or for the person without one."""
    return _own(copy, workspace) if workspace else _settled(_read(copy))


def public(held: dict) -> dict:
    """What the dashboard shows of a copy: the list the person decides on."""
    from . import queue
    shown = [{key: item[key] for key in ('n', 'kind', 'title', 'project', 'memories')} |
             {'fits': item.get('fits', 0), 'whole': bool(item.get('whole'))} for item in held['items'] if item.get('asked')]
    job = queue.get_job(held['job']) if held['job'] and held['state'] == COPYING else None
    return {'id': held['id'], 'seal': seal(held), 'state': held['state'], 'subject': held['subject'],
            'from': held['origin'], 'to': held['target'], 'target_exists': held['target'] in config.get_known_workspaces(),
            'reaches': _reaches(held['target']), 'items': shown, 'counts': held['counts'], 'result': held['result'],
            'client': held['client'] or None, 'session': held['session'] or None, 'changed_at': held['changed_at'],
            'job': held['job'] or None, 'job_status': job['status'] if job else None}


def _reaches(target: str) -> list[str]:
    """The paired devices a copy into ``target`` goes on to: sync carries it there by itself."""
    from . import sync_pairs
    try:
        pairs = sync_pairs.pairs(public=True)
    except (OSError, sqlite3.Error, ValueError):
        return []
    return sorted({pair['peer'].get('hostname') or 'a paired device' for pair in pairs
                   if pair.get('workspace') == target and pair.get('state') == 'active' and pair.get('enabled', True)})


def waiting() -> list[dict]:
    """The copies that need the person, newest first: asked for, or stopped before the end."""
    if not _path().exists():
        return []
    with _db() as conn:
        rows = conn.execute('SELECT * FROM copies WHERE state IN (?, ?, ?) ORDER BY changed_at DESC',
                            (WAITING, COPYING, FAILED)).fetchall()
    return [held for held in (_settled(_loaded(row)) for row in rows) if held['state'] in (WAITING, FAILED)]


# ── The person decides ──

def approve(copy: str, shown: str, leave_out: list[int] | None = None, *, device: str = '') -> dict:
    """The person approves the list ``shown`` names (its ``seal``), less the
    items in ``leave_out``; the copy then runs as a job. Also what tries a
    copy that stopped again, which takes only what is still missing.
    ``device`` names the paired device they did it on, if not this one."""
    from . import queue
    if leave_out is not None and (not isinstance(leave_out, list) or any(type(n) is not int for n in leave_out)):
        raise CopyError('leave_out is a list of item numbers')
    with _db() as conn:
        row = conn.execute('SELECT * FROM copies WHERE id=?', (copy,)).fetchone()
        if row is None or row['state'] not in (WAITING, FAILED):
            raise LookupError('This copy no longer waits: it was approved, declined or changed already.')
        held = _loaded(row)
        if not isinstance(shown, str) or not secrets.compare_digest(shown.encode(), seal(held).encode()):
            raise Changed('The list changed since it was shown. Look at it again before you approve.')
        items = [{**item, 'asked': bool(item.get('asked')) and item['n'] not in (leave_out or [])} for item in held['items']]
        if not any(item['asked'] for item in items):
            raise CopyError('Nothing is left to copy. Decline it instead.')
        _set(conn, copy, state=COPYING, items=items, job='', decided_on=device)
    try:
        job = queue.submit(COMMAND, {'id': copy}, held['origin'])['job_id']
    except Exception:
        with _db() as conn:
            _set(conn, copy, state=held['state'], items=held['items'], job=held['job'])
        raise
    with _db() as conn:
        # The job may have ended already.
        conn.execute('UPDATE copies SET job=? WHERE id=?', (job, copy))
    return _read(copy)


def decline(copy: str, *, device: str = '') -> dict:
    """The person declines, or puts a copy that stopped away. Nothing is created or copied from then on."""
    with _db() as conn:
        row = conn.execute('SELECT state FROM copies WHERE id=?', (copy,)).fetchone()
        if row is None or row['state'] not in (WAITING, FAILED):
            raise LookupError('This copy no longer waits: it was approved, declined or changed already.')
        _set(conn, copy, state=DECLINED, decided_on=device)
        _prune(conn)
    return _read(copy)


def forget_workspace(workspace: str, *, target: bool = True) -> None:
    """Drop the copies from and to a workspace that is being deleted; without
    ``target``, only those from one that is being wiped."""
    if _path().exists():
        with _db() as conn:
            conn.execute(f"DELETE FROM copies WHERE ? IN ({'origin, target' if target else 'origin'})", (workspace,))
            _prune(conn)


def _forget_old(conn) -> None:
    conn.execute('DELETE FROM copies WHERE state IN (?, ?, ?) AND changed_at<?',
                 (DRAFT, DONE, DECLINED, time.time() - KEEP_SECONDS))
    _prune(conn)


def _prune(conn) -> None:
    """Forget the contents of copies that nobody can approve or run any more."""
    conn.execute('DELETE FROM contents WHERE copy NOT IN (SELECT id FROM copies WHERE state IN (?, ?, ?))', (WAITING, COPYING, FAILED))


# ── Copying ──

def run(copy: str) -> dict:
    """Copy what the person approved, and nothing that came since. Run again,
    it adds only what is missing: memories keep their ids, and a Note or
    Artifact copied before is left as it now is."""
    held = _read(copy)
    if held['state'] != COPYING:
        raise CopyError(f'{copy} is not approved')
    try:
        result = _copied(held['origin'], held['target'], _approved(held))
    except Exception as error:
        with _db() as conn:
            _set(conn, copy, state=FAILED, result={'error': _line(str(error) or type(error).__name__, 300)})
        raise
    with _db() as conn:
        _set(conn, copy, state=DONE, result=result)
        _prune(conn)
    return result


def _approved(held: dict) -> dict[str, dict[str, str]]:
    """What goes, by kind and reference, with what was shown of it: only what no item left out brings too."""
    asked = {item['n'] for item in held['items'] if item.get('asked')}
    goes = {'memory': {}, 'note': {}, 'artifact': {}, 'fact': {}}
    with _db() as conn:
        for row in conn.execute('SELECT kind, ref, items, shown FROM contents WHERE copy=?', (held['id'],)):
            if asked.issuperset(json.loads(row['items'])):
                goes[row['kind']][row['ref']] = row['shown']
    return goes


def _copied(origin: str, target: str, goes: dict[str, dict[str, str]]) -> dict:
    from . import cli_migrate, vectorstore as vs
    config.register_workspace(target)
    result = {'memories': 0, 'facts': 0, 'notes': 0, 'artifacts': 0, 'left': []}
    ids = list(goes['memory'])
    facts = [row[:7] for row in cli_migrate.facts_of(origin) if str(row[7]) in goes['fact']]
    client, coll = vs._ensure_collection(origin)
    pages = (client.retrieve(coll, ids=ids[start:start + PAGE], with_payload=True, with_vectors=True)
             for start in range(0, len(ids), PAGE))
    if ids:
        result['memories'], _, result['facts'] = cli_migrate.transfer(
            origin, target, pages, total=len(ids), copy=True, facts=lambda _: cli_migrate.add_facts(facts, target))
        # What a file held was replaced when it was indexed again, or somebody deleted it.
        for missing, one, many in ((len(ids) - _existing(target, ids), 'memory', 'memories'), (len(goes['fact']) - len(facts), 'fact', 'facts')):
            if missing:
                result['left'].append(f'{missing:,} {one if missing == 1 else many} changed or removed after the list was made')
    from .artifacts import changes
    notes, artifacts = _notes(goes['note'], origin), _artifacts(goes['artifact'], origin)
    for source, shown in [*goes['note'].items(), *goes['artifact'].items()]:
        shown = json.loads(shown)
        try:
            if source in notes:
                result['notes'] += _copy_note(source, notes[source], shown['text'], target)
            elif source in artifacts:
                result['artifacts'] += changes.copy_version({**artifacts[source], **shown}, shown['version'], origin, target)
            else:
                raise LookupError('it is no longer here')
        except (LookupError, ValueError) as error:
            result['left'].append(_line(f'{shown["title"]}: {error}', 300))
    return result


def _text_of(note: dict) -> str:
    """Names what a Note says: another title or text has another."""
    return sha256(json.dumps([note['title'], note['body']]).encode()).hexdigest()


def _copy_note(source: str, note: dict, shown: str, target: str) -> int:
    """The Note as its own in the target; 0 when it was copied there before,
    whatever became of it. ValueError when it no longer says what ``shown`` names."""
    import uuid
    from . import person_notes
    twin = uuid.uuid5(uuid.NAMESPACE_URL, f'imprint-copy:{target}:{source}').hex
    try:
        person_notes.get(twin, target)
        return 0
    except person_notes.NotFound:
        pass
    if _text_of(note) != shown:
        raise ValueError('it was changed after the list was made; ask for it again')
    try:
        person_notes.create(note['body'], note['title'], project=note['project'] if note['picked'] else None,
                            made_by=note['made_by'], agent=note['agent'], workspace=target, note_id=twin)
    except person_notes.NotFound:  # deleted there for good
        return 0
    return 1


def main() -> None:
    """``python -m imprint.workspace_copies W-…``: the job an approval queues."""
    from .text_files import utf8_output
    utf8_output()
    copy = sys.argv[1]
    try:
        result = run(copy)
    except (LookupError, ValueError) as error:
        raise SystemExit(f'error: {error}') from None
    print(f"Copied {result['memories']} memories, {result['notes']} notes, {result['artifacts']} artifacts "
          f"and {result['facts']} facts")
    for line in result['left']:
        print(f'Left out: {line}')


if __name__ == '__main__':
    main()
