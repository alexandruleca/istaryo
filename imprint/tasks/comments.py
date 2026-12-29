"""Comments (ADR 0212): addressed messages on Tasks, and each session's unread ones."""

from __future__ import annotations

import json
import re
import sqlite3

from ..sqlite_rows import fetch
from . import asks
from .actors import _actor, _who
from .changes import _change
from .claims import take_unseen
from .sessions import known_as
from .store import _append, _event, _project, _reading, _state, _uid, _until_changed, _writing
from .validation import ASSIGNEES, TEXT_CHARS, _redacted, _text
from .view import _View, _view


_MENTION = re.compile(r'(?<![\w@])@([A-Za-z0-9][A-Za-z0-9._-]*(?:@[A-Za-z0-9][A-Za-z0-9._-]*)?)')


_FENCE = re.compile(r' {0,3}(`{3,}|~{3,})')
_PARAGRAPH_BREAK = re.compile(r'(\n[ \t\r]*\n)')
_BACKTICKS = re.compile(r'`+')


def _mentions(text: str) -> list[str]:
    """The ``@name`` mentions of a comment's prose: what its Markdown code
    says (``@dataclass``, ``npm install -g @github/copilot``) addresses nobody,
    nor does an ``@name`` followed by ``/``, a package scope or a path
    (``@types/node``)."""
    prose = ''.join(_outside_code_spans(part) for part in _PARAGRAPH_BREAK.split(_outside_fences(text)))
    return [match.group(1).rstrip('.') for match in _MENTION.finditer(prose)
            if not prose.startswith('/', match.end())]


def _outside_fences(text: str) -> str:
    """``text`` with each fenced code block's lines emptied, as CommonMark
    reads fences: up to three spaces, then three or more backticks or tildes,
    closed by a run of the same character at least as long, or by the end."""
    lines, fence = [], ''
    for line in text.split('\n'):
        run = _FENCE.match(line)
        rest = line[run.end():] if run else ''
        if fence:
            if run and run.group(1)[0] == fence[0] and len(run.group(1)) >= len(fence) and not rest.strip():
                fence = ''
            line = ''
        elif run and not (run.group(1)[0] == '`' and '`' in rest):  # ```x``` on one line is a code span
            fence, line = run.group(1), ''
        lines.append(line)
    return '\n'.join(lines)


def _outside_code_spans(paragraph: str) -> str:
    """``paragraph`` with each inline code span replaced by a space. A span
    opens with a run of backticks and closes at the next run of the same
    length; a run nothing closes is a literal backtick."""
    runs = list(_BACKTICKS.finditer(paragraph))
    kept, at, index = [], 0, 0
    while index < len(runs):
        opening = runs[index]
        closing = next((later for later in range(index + 1, len(runs))
                        if len(runs[later].group()) == len(opening.group())), None)
        if closing is None:
            index += 1
            continue
        kept += [paragraph[at:opening.start()], ' ']
        at, index = runs[closing].end(), closing + 1
    return ''.join(kept) + paragraph[at:]


_ADDRESS = re.compile(r'^(?:@?[a-z0-9][a-z0-9._-]{0,63}|[a-z0-9][a-z0-9._-]{0,63}@[a-z0-9][a-z0-9._-]{0,63})$')


INBOX = 20


def _addresses(values, text: str) -> list[str]:
    found = []
    for value in [*(values or []), *_mentions(text)]:
        address = str(value or '').strip().lower()
        if not _ADDRESS.match(address):
            raise ValueError(f'{value!r} is not an address: use "user", "holder", a name, a client, '
                             '"@device" or "client@device"')
        if address not in found:
            found.append(address)
    return found[:ASSIGNEES]


DISPATCH_OUTCOMES = ('passed', 'returned', 'failed', 'stopped', 'deployed', 'conflict', 'handed-back', 'kept',
                     'prepared', 'mended', 'refined', 'unchecked')
DISPATCH_ROLES = ('work', 'review', 'refine', 'land', 'deploy', 'shepherd', 'landing', 'mend')


def comment(task: str, text: str, *, to=(), actor: dict | None = None, workspace: str | None = None,
            dispatch: dict | None = None, check=None, ask: bool = False, answers: str | None = None) -> dict:
    """Comment on a Task, optionally addressed; ``@name`` in the text
    addresses too, outside Markdown code and unless ``/`` follows it.
    ``ask`` makes it a Peer question, open until a comment ``answers`` it by
    its id (ADR 0664). ``dispatch`` tags Imprint's own note at the end of a
    Dispatched run: ``{'run', 'role', 'outcome', 'started'}``, and
    ``'counted': False`` for a failure outside the Task (ADR 0255), which
    every paired device counts (ADR 0234). A Land deployment can carry its
    reviewed and landed commit IDs (ADR 0292). Only Imprint may tag a note."""
    text = _redacted([_text(text, 'comment', TEXT_CHARS, required=True)])[0]
    data = {'text': text, 'to': _addresses(to, text)}
    if dispatch is not None:
        data['dispatch'] = _dispatch_tag(dispatch, actor)
    elif ask or answers:
        return _peer(task, data, ask=ask, answers=answers, actor=actor, workspace=workspace)
    state = _change(task, 'comment', data, actor, workspace, check)
    _poke(state, data['to'], workspace)
    return state


def _peer(task: str, data: dict, *, ask: bool, answers: str | None, actor: dict | None,
          workspace: str | None) -> dict:
    """Write a Peer question or an answer to one (ADR 0664). A question goes
    to agents, by default whoever holds the Task; an answer also goes to
    whoever asked. A retry of either adds nothing."""
    actor = _actor(actor)
    if actor['kind'] == 'system':
        raise PermissionError('Only agents and the person ask and answer Peer questions')
    with _writing(workspace) as conn:
        uid = _uid(conn, task)
        state = _state(conn, uid)
        if answers:
            asked = asks.find(state, answers)
            data['answers'] = asked['id']
            asker = asks.asker(asked)
            if asker and asker not in data['to'] and not asks.same_writer(asked['by'], actor):
                data['to'] = [*data['to'], asker]
        if ask:
            data['ask'] = True
            _check_question(state, data, actor)
        if not asks.repeated(state, data, actor):
            _append(conn, uid, 'comment', data, actor)
            _project(conn, uid)
        view = _view(conn)
    shown = view.public(view.by_uid[uid])
    _poke(shown, data['to'], workspace)
    return shown


def _check_question(state: dict, data: dict, actor: dict) -> None:
    """Address a new Peer question to the holder unless it names someone, and
    refuse one no other agent would hear."""
    if 'user' in data['to']:
        raise ValueError('A Peer question is for agents. Ask the person with action "block", options and a category')
    data['to'] = data['to'] or ['holder']
    holder = state['holder']
    if data['to'] == ['holder'] and holder and holder['session'] == actor.get('session'):
        raise ValueError(f"You hold {state['id']}: name in to the agent you ask")
    if len(asks.open_in(state)) >= asks.OPEN_MAX and not asks.repeated(state, data, actor):
        raise ValueError(f"{state['id']} has {asks.OPEN_MAX} Peer questions open: answer some first")


def _poke(state: dict, to: list[str], workspace: str | None) -> None:
    """Have the sessions a comment reaches hear it within seconds rather than
    at their server's next renewal (ADR 0240): the Task's holder when the
    comment is for it, and the sessions it names. Clients and devices it
    names hear it at the renewal."""
    try:
        from .. import notices
        sessions = []
        holder = state.get('holder')
        if holder and (not to or 'holder' in to):
            sessions.append(holder['session'])
        names = {a.lstrip('@').lower() for a in to if '@' not in a[1:]} - {'user', 'holder'}
        if names:
            with _reading(workspace) as conn:
                if conn is not None:
                    marks = ','.join('?' * len(names))
                    sessions += [row['session'] for row in
                                 conn.execute(f'SELECT session FROM names WHERE lower IN ({marks})', tuple(names))]
        notices.poke(sessions)
    except Exception:  # A comment is never refused because a notice could not be hurried.
        pass


def _dispatch_tag(tag: dict, actor: dict | None) -> dict:
    if (actor or {}).get('kind') != 'system':
        raise PermissionError('Only Istaryo tags its note at the end of a Dispatched run')
    if not isinstance(tag, dict) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', str(tag.get('run') or '')) \
            or tag.get('role') not in DISPATCH_ROLES or tag.get('outcome') not in DISPATCH_OUTCOMES \
            or not isinstance(tag.get('started'), bool):
        raise ValueError('a dispatch tag requires run, role, outcome and started, with counted false when supplied')
    if 'counted' in tag and tag['counted'] is not False:
        raise ValueError('a dispatch tag requires run, role, outcome and started, with counted false when supplied')
    kept = {key: tag[key] for key in ('run', 'role', 'outcome', 'started')}
    if tag.get('counted') is False:
        kept['counted'] = False
    if 'landing' in tag:
        evidence = tag['landing']
        if (tag['role'] != 'land' or tag['outcome'] != 'deployed' or not isinstance(evidence, dict)
                or set(evidence) != {'reviewed', 'commit'} or any(
                    not isinstance(oid, str) or not re.fullmatch(r'(?:[a-f0-9]{40}|[a-f0-9]{64})', oid)
                    for oid in evidence.values())):
            raise ValueError('landing evidence requires reviewed and landed Git object IDs on a Land deployment')
        kept['landing'] = evidence
    if 'unchecked' in tag:
        # The client whose session could not run the change's checks, and where (ADR 0688).
        refused = tag['unchecked']
        if (tag['role'] != 'review' or not isinstance(refused, dict) or set(refused) != {'client', 'os', 'more'}
                or not isinstance(refused['more'], bool)
                or any(not isinstance(refused[key], str) or not re.fullmatch(r'[a-z0-9_-]{1,64}', refused[key])
                       for key in ('client', 'os'))):
            raise ValueError("a review's unchecked tag requires its client, os and whether more clients there can try")
        kept['unchecked'] = refused
    if 'conflicts' in tag:
        # The files Git stopped on when a landing session began, which Mend counts on
        # every device (ADR 0299).
        files = tag['conflicts']
        if (tag['role'] != 'landing' or not isinstance(files, list) or not 0 < len(files) <= 20
                or any(not isinstance(name, str) or not 0 < len(name) <= 300 for name in files)):
            raise ValueError('conflicts requires 1 to 20 file names on a landing session')
        kept['conflicts'] = list(files)
    return kept


def _addressed(to: list[str], holder: dict | None, session: str, name: str | None, client: str | None,
               device: str | None) -> bool:
    name, client, device = (name or '').lower(), (client or '').lower(), (device or '').lower()
    is_holder = bool(holder) and holder['session'] == session
    if not to:
        return is_holder
    for address in to:
        if address == 'holder' and is_holder:
            return True
        if '@' in address[1:]:
            if client and device and address == f'{client}@{device}':
                return True
            continue
        bare = address.lstrip('@')  # "@grimforge", "@codex" and "@studio-pc" read as the bare word.
        if bare in {a for a in (name, client, device) if a} and bare not in ('user', 'holder'):
            return True
    return False


def _comment_rows(conn: sqlite3.Connection, view: _View, reader: str) -> list[tuple[dict, dict]]:
    """(comment event, its Task's state) for every comment ``reader`` could
    have been sent, oldest first: for the user, those that name them."""
    named = """ AND actor IN ('agent', 'system') AND data LIKE '%"user"%'""" if reader == 'user' else ''

    def read() -> list[dict]:
        return [_event(row) for row in
                fetch(conn, f"SELECT * FROM events WHERE kind = 'comment'{named} ORDER BY hlc, id")]
    rows = _until_changed(conn, 'comments to the user', read) if named else read()
    return [(event, view.by_uid[event['task']]) for event in rows if event['task'] in view.by_uid]


def _inbox_item(event: dict, state: dict) -> dict:
    data = event['data']
    peer = {key: data[key] for key in ('ask', 'answers') if data.get(key)}  # a Peer question, or an answer to one
    return {'id': event['id'], 'task': state['id'], 'title': state['title'], 'project': state.get('project'),
            'text': data.get('text', ''), 'to': data.get('to', []), 'by': _who(event),
            'at': event['recorded_at'], **peer}


def _unread(reader: str, wanted, mark: bool, workspace: str | None, limit: int | None = INBOX) -> list[dict]:
    """The newest ``limit`` comments (all with None) ``wanted(event, state,
    view)`` picks that ``reader`` has not read and did not write, oldest
    first; ``mark`` marks them read."""
    with _reading(workspace) as conn:
        if conn is None:
            return []
        view, own = _view(conn), known_as(reader)
        sent = [(event, state) for event, state in _comment_rows(conn, view, reader)
                if event['recorded_at'] > own.get(event.get('session'), 0) and wanted(event, state, view)]
        read = {row['key'] for row in fetch(
            conn, 'SELECT key FROM seen WHERE session = ? AND key IN (SELECT value FROM json_each(?))',
            (reader, json.dumps([f"read:{event['id']}" for event, _ in sent])))} if sent else set()
        found = [_inbox_item(event, state) for event, state in sent if f"read:{event['id']}" not in read]
    if limit is not None:
        found = found[-limit:]
    if mark and found:
        take_unseen(reader, [f"read:{item['id']}" for item in found], workspace=workspace)
    return found


def inbox(session: str, *, name: str | None = None, client: str | None = None, device: str | None = None,
          mark: bool = True, workspace: str | None = None) -> list[dict]:
    """Unread comments addressed to this session, oldest first (at most the
    20 newest); ``mark`` marks them read."""
    def addressed(event, state, view):
        holder = None if view.claim(state)[1] else state['holder']
        return _addressed(event['data'].get('to', []), holder, session, name, client, device)
    return _unread(session, addressed, mark, workspace)


ENDED = ('done', 'cancelled')


def open_asks(session: str, *, name: str | None = None, client: str | None = None, device: str | None = None,
              workspace: str | None = None) -> list[dict]:
    """The Peer questions still waiting for this session's answer, read or
    not, oldest first: those addressed to it, on Tasks not ended. One to
    ``holder`` waits for whoever holds the Task now, so a takeover passes it on."""
    with _reading(workspace) as conn:
        if conn is None:
            return []
        view, own = _view(conn), known_as(session)
        found = []
        for state in view.by_uid.values():
            waiting = asks.open_in(state) if state['status'] not in ENDED else []
            holder = state['holder'] if waiting and not view.claim(state)[1] else None
            found += [{**{key: asked[key] for key in ('id', 'text', 'to', 'by', 'at')}, 'ask': True,
                       'task': state['id'], 'title': state['title'], 'project': state.get('project')}
                      for asked in waiting if asked['at'] > own.get(asked['by'].get('session'), 0)
                      and _addressed(asked['to'], holder, session, name, client, device)]
    return sorted(found, key=lambda item: item['at'])


def _for_user(event: dict, state: dict, view: _View) -> bool:
    return event['actor'] in ('agent', 'system') and 'user' in event['data'].get('to', []) \
        and state['status'] not in ENDED


def user_inbox(*, mark: bool = True, workspace: str | None = None) -> list[dict]:
    """Every unread comment agents, or Imprint itself (the Dispatcher, ADR
    0220), addressed to the user on a Task still open, oldest first. A Done
    or Cancelled Task's comments wait for no one (ADR 0265), and none is left
    out for being old: each one read is gone, never replaced by an older one."""
    return _unread('user', _for_user, mark, workspace, limit=None)


def mark_user_read(ids: list[str], workspace: str | None = None) -> int:
    """Mark these comments to the user read; returns how many were unread."""
    return len(take_unseen('user', [f'read:{i}' for i in ids if isinstance(i, str) and i], workspace=workspace))


def read_task_for_user(conn: sqlite3.Connection, uid: str) -> int:
    """Within a write, mark every comment to the user on one Task read
    (Ready for pickup, ADR 0266); returns how many were unread."""
    rows = conn.execute("SELECT id, data FROM events WHERE task = ? AND kind = 'comment'", (uid,)).fetchall()
    return mark_read(conn, [row['id'] for row in rows if 'user' in (json.loads(row['data']).get('to') or [])])


def mark_read(conn: sqlite3.Connection, ids: list[str]) -> int:
    """Within a write, mark these comments read for the user; returns how many were unread."""
    return sum(conn.execute("INSERT OR IGNORE INTO seen (session, key) VALUES ('user', ?)", (f'read:{ref}',)).rowcount
               for ref in ids)
