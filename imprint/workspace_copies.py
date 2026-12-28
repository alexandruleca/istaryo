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
memories, Notes and Artifacts. The originals stay as they are.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import sys
import time
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

from . import config

DRAFT, WAITING, COPYING, DONE, DECLINED, FAILED = 'draft', 'waiting', 'copying', 'done', 'declined', 'failed'
COMMAND = 'copy-to-workspace'
SUBJECT_CHARS = 200
TITLE_CHARS = 120
ITEMS = 200            # one copy holds at most
PER_FIND = 60          # sources one search adds, best first
KEEP_SECONDS = 7 * 86400  # how long a copy that ended, or was never asked for, can still be read
_ID = re.compile(r'W-[0-9a-f]{12}')

_TABLE = """CREATE TABLE IF NOT EXISTS copies (
    id TEXT PRIMARY KEY, origin TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', subject TEXT NOT NULL,
    items TEXT NOT NULL, counts TEXT NOT NULL DEFAULT '{}', state TEXT NOT NULL, session TEXT NOT NULL DEFAULT '',
    client TEXT NOT NULL DEFAULT '', changed_at REAL NOT NULL, job TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '{}',
    decided_on TEXT NOT NULL DEFAULT '')"""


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
            row = conn.execute('SELECT * FROM copies WHERE id=?', (copy,)).fetchone()
            items = json.loads(row['items']) if row else held['items']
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
    """The items with their titles and sizes; one whose Note or Artifact is
    not on this device is a plain source, whose memories go."""
    from . import source_snapshots
    sizes = _sizes([item['key'] for item in items if item['kind'] != 'memory'], workspace)
    notes = _notes([item['key'] for item in items if item['kind'] == 'note'], workspace)
    artifacts = _artifacts([item['key'] for item in items if item['kind'] == 'artifact'], workspace)
    talks = source_snapshots.conversation_titles(workspace) if any(i['kind'] == 'passages' for i in items) else {}
    for item in items:
        key = item['key']
        if item['kind'] != 'memory':
            item['memories'] = sizes.get(key, 0)
        if key in notes:
            item['title'] = _line(notes[key]['heading'])
        elif key in artifacts:
            item['title'] = _line(artifacts[key]['title'])
        elif item['kind'] in ('note', 'artifact'):
            item['kind'] = 'source'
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
    counts = measure(workspace, to, [item for item in kept if item['asked']])
    if not (counts['memories'] or counts['notes'] or counts['artifacts']):
        raise CopyError('These items hold nothing any more. Search again')
    with _db() as conn:
        _set(conn, copy, target=to, items=kept, counts=counts, state=WAITING, result={}, job='',
             session=session or held['session'], client=client or held['client'])
    return _read(copy)


def measure(origin: str, target: str, items: list[dict]) -> dict:
    """What copying these items would take, changing nothing: memories (and
    how many of them the target has already), the sources and projects they
    are from, Notes, Artifacts and the facts that would be new there."""
    from . import cli_migrate, vectorstore as vs
    picked = Picked(origin, items)
    client, coll = vs._ensure_collection(origin)
    known = target in config.get_known_workspaces()
    counts = {'memories': 0, 'existing': 0, 'sources': 0, 'projects': [], 'facts': 0,
              'notes': len(picked.notes), 'artifacts': len(picked.artifacts), 'target_exists': known}
    if picked.filter is None:
        return counts
    memories = client.count(coll, count_filter=picked.filter, exact=True).count
    if memories:
        sources = {hit.value for hit in client.facet(coll, 'source', facet_filter=picked.filter, limit=100_000).hits if hit.value}
        projects = client.facet(coll, 'project', facet_filter=picked.filter, limit=20).hits
        counts.update(memories=memories, sources=len(sources), projects=[[hit.value, hit.count] for hit in projects],
                      existing=cli_migrate.held_by(target, client, coll, picked.filter) if known else 0,
                      facts=cli_migrate._migrate_kg_facts(origin, target, picked.factual(client, coll), picked.projects, True))
    return counts


class Picked:
    """What a copy's items stand for in its origin workspace: a filter for
    the memories, and the Notes and Artifacts, which are copied as such
    rather than as the memories that index them."""

    def __init__(self, origin: str, items: list[dict]):
        from qdrant_client import models as qm
        from . import topics, vectorstore as vs
        from .artifacts import search as artifacts
        from .person_notes import PREFIX

        def named(kind):
            return [item['key'] for item in items if item['kind'] == kind]

        self.projects = named('project')
        self.sources = named('source') + [item['key'] for item in items if item['kind'] == 'passages' and item.get('whole')]
        ids = named('memory') + [mid for item in items if item['kind'] == 'passages' and not item.get('whole')
                                 for mid in item['ids']]
        either = [topics.condition(name, origin) for name in named('topic')]
        for key, values in (('project', self.projects), ('source', self.sources)):
            if values:
                either.append(qm.FieldCondition(key=key, match=qm.MatchAny(any=values)))
        if ids:
            either.append(qm.HasIdCondition(has_id=[vs._point_uuid(mid) for mid in ids]))
        documents = named('note') + named('artifact')
        if self.projects or named('topic'):
            client, coll = vs._ensure_collection(origin)
            inside = client.facet(coll, 'source', facet_filter=qm.Filter(should=either), limit=100_000).hits
            documents += [hit.value for hit in inside if str(hit.value).startswith((PREFIX, artifacts.SOURCE))]
        self.notes = _notes(dict.fromkeys(documents), origin)
        self.artifacts = _artifacts(dict.fromkeys(documents), origin)
        copied = [*self.notes, *self.artifacts]
        leave = [qm.FieldCondition(key='source', match=qm.MatchAny(any=copied))] if copied else None
        self.filter = qm.Filter(should=either, must_not=leave) if either else None

    def whole(self, payload: dict) -> bool:
        """Whether a copied memory went with everything of its source, and so with the facts about it."""
        return payload.get('project') in self.projects or payload.get('source') in self.sources

    def factual(self, client, coll: str) -> set[str]:
        from qdrant_client import models as qm
        if not self.projects:
            return set(self.sources)
        only = qm.Filter(must=[self.filter, qm.FieldCondition(key='project', match=qm.MatchAny(any=self.projects))])
        return {*self.sources, *(hit.value for hit in client.facet(coll, 'source', facet_filter=only, limit=100_000).hits)}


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
    said = [held['id'], held['origin'], held['target'],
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
    return _read(copy)


def forget_workspace(workspace: str) -> None:
    """Drop the copies from and to a workspace that is being deleted."""
    if _path().exists():
        with _db() as conn:
            conn.execute('DELETE FROM copies WHERE ? IN (origin, target)', (workspace,))


def _forget_old(conn) -> None:
    conn.execute('DELETE FROM copies WHERE state IN (?, ?, ?) AND changed_at<?',
                 (DRAFT, DONE, DECLINED, time.time() - KEEP_SECONDS))


# ── Copying ──

def run(copy: str) -> dict:
    """Copy what the person approved. Run again, it adds only what is missing:
    memories keep their ids, and a Note or Artifact copied before is left as it now is."""
    from . import cli_migrate
    held = _read(copy)
    if held['state'] != COPYING:
        raise CopyError(f'{copy} is not approved')
    origin, target = held['origin'], held['target']
    try:
        picked = Picked(origin, [item for item in held['items'] if item.get('asked')])
        config.register_workspace(target)
        result = {'memories': 0, 'facts': 0, 'notes': 0, 'artifacts': 0, 'left': []}
        if picked.filter is not None:
            result['memories'], _, result['facts'] = cli_migrate.transfer(
                origin, target, picked.filter, sources=picked.sources, projects=picked.projects, whole=picked.whole, copy=True)
        for source, note in picked.notes.items():
            result['notes'] += _copy_note(source, note, target)
        for source, artifact in picked.artifacts.items():
            try:
                result['artifacts'] += _copy_artifact(artifact, origin, target)
            except (LookupError, ValueError) as error:
                result['left'].append(_line(f'{artifact["title"]}: {error}'))
    except Exception as error:
        with _db() as conn:
            _set(conn, copy, state=FAILED, result={'error': _line(str(error) or type(error).__name__, 300)})
        raise
    with _db() as conn:
        _set(conn, copy, state=DONE, result=result)
    return result


def _copy_note(source: str, note: dict, target: str) -> int:
    """The Note as its own in the target, with the person's words and title
    as they are now; 0 when it was copied there before, whatever became of it."""
    import uuid
    from . import person_notes
    twin = uuid.uuid5(uuid.NAMESPACE_URL, f'imprint-copy:{target}:{source}').hex
    try:
        person_notes.get(twin, target)
        return 0
    except person_notes.NotFound:
        pass
    try:
        person_notes.create(note['body'], note['title'], project=note['project'] if note['picked'] else None,
                            made_by=note['made_by'], workspace=target, note_id=twin)
    except person_notes.NotFound:  # deleted there for good
        return 0
    return 1


def _copy_artifact(artifact: dict, origin: str, target: str) -> int:
    from .artifacts import changes
    return int(changes.copy_latest(artifact, origin, target))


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
