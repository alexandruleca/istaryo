"""The person's messages to an agent session on this device (ADR 0245).

The dashboard's Live view lets the person write to any running agent
session, with or without a Task. A message is redacted and kept with the
session in ``agent_activity.sqlite3`` on this device, never synced. It
reaches the agent through the notice registry (ADRs 0240, 0475), each
message once: after its next tool call or on its next prompt where its
client's hook runs, else on its next Imprint tool reply. Sending pokes the session's
server, which prepares the hook's notice within seconds.

When the session holds a Task, a copy of the message lands on the Task as
the person's comment, already marked told to that session, so the Task's
history and paired devices see it and the agent hears it once.

A Claude Code session's own server also writes each new message into the
session's inbox (``claude_inbox``), which reaches it at once, idle or mid-turn.
While it is out there (``inbox``) the notice path leaves it alone; once the
session's transcript shows Claude Code queued it, it is delivered by
``inbox``. One the transcript has not shown after :data:`INBOX_WAIT` seconds
is ``held`` (Claude Code may hold it for approval or refuse it; the two
cannot be told apart), and one that could not be written is ``failed``;
both go to the notice path.

One the person confirmed with Ranyar's PIN goes first to Istaryo's mod in the
session (``person_words``, ADR 0629), which submits it as the person's own
words. Until its time is up the inbox and the notices leave it alone (state
``person``, shown as waiting; ``inbox_at`` is when the time is up); then it goes
as any other. That state only delays: it never makes a message confirmed.

A message may come with files (ADR 0601). They are written where the session
runs (``message_files``), and what tells the message lists their paths.

A message's state is ``waiting`` until it is told, then ``delivered`` with
how (``via``: ``reply``, ``tool``, ``prompt``, ``inbox`` or ``person``) and when.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import time
import uuid

from . import agent_activity, message_files, notices, tasks
from .redaction import redact

PREFIX = 'msg'
TEXT_CHARS = 4000
# How the files are told where a notice has little room, widest first: the characters of each name, and whether with its kind.
TIGHT = ((None, True), (40, True), (40, False), (24, False), (16, False), (8, False))
HEADING = "From the user, sent from Istaryo's dashboard:"
MORE = "More messages from the user wait: they are on Istaryo's dashboard."
STATES = ('waiting', 'inbox', 'delivered', 'held', 'refused', 'failed')
UNNAMED = ("Cursor's hooks have not named this conversation to Istaryo, so its server cannot tell a message for it "
           'from one for its other conversations: run `istaryo connect cursor`, restart Cursor, and send it again '
           'once the agent has taken a step')
UNNAMED_HOST = ('That Cursor conversation has not called Istaryo yet, so its server cannot tell a message for it from one for '
                "its other conversations: send it again once the agent has called one of Istaryo's tools. If it already "
                'has, run `istaryo connect cursor` and restart Cursor')
MOVED = "That agent's session changed while the files were prepared, so nothing was sent: send it again"
ENDED = "That agent's session has ended on this device, so it can no longer be told anything"
INBOX_WAIT = 30.0     # seconds a message may be out in Claude Code's inbox before the notice path takes it
HELD_NOTE = ("Claude Code has not taken it in: it may be holding it for your approval in the session, or refusing "
             "messages from other sessions. It hears it on its next Istaryo call instead.")


def running(board_session: str) -> dict | None:
    """The running session on this device that ``board_session`` names, if
    any: also a server that serves it as one of several conversations
    (OpenCode, and Cursor's hosts, ADR 0551)."""
    from . import agents_live, live_stores
    for session in agent_activity.connected_sessions():
        if (session.get('board_session') == board_session or f"process:{session['id']}" == board_session
                or board_session in live_stores.boards_of(session['id'])
                or board_session in agents_live.host_boards(session['id'])):
            return session
    return None


def _addressable(board_session: str, session: dict) -> None:
    """Refuse a message to a Cursor host's process, which names none of its
    conversations, or to one of them whose hooks have never run (ADR 0551):
    its server hears of a conversation only from them, so the message would
    wait for ever."""
    from . import agents_live
    from .tasks.sessions import conversation_id
    if message_files._unnamed_host(session, board_session):
        raise LookupError(UNNAMED_HOST)
    conversation = conversation_id(board_session)
    if (conversation and board_session != session.get('board_session')
            and board_session in agents_live.host_boards(session['id']) and notices.stamp(conversation) is None):
        raise LookupError(UNNAMED)


def _target_workspace(board_session: str, session: dict) -> str | None:
    """Recheck a Cursor host's conversation at send time, even when it
    was the last one named on the server. Neither that server's workspace
    nor the dashboard process's pin establishes which peer may write: the
    conversation's folder does, as it does for the conversation's Live card."""
    from . import agents_live
    from .tasks.sessions import conversation_id
    if not (agents_live.host_boards(session['id'])
            or (agents_live._client(session.get('client')) == 'cursor' and agents_live._is_host(session))):
        return session.get('workspace') or None
    conversation = conversation_id(board_session)
    if not conversation:
        return None  # A process address names none of its conversations.
    records = agent_activity.transcripts([conversation])
    if not records or records[0]['client'] != 'cursor':
        return None
    try:
        return agents_live.conversation_workspace(records[0]['cwd'])
    except (ValueError, OSError, sqlite3.Error) as error:
        raise LookupError("Cannot verify this conversation's workspace") from error


def board_session_of(session_id: str, *, running: bool = True) -> str | None:
    """The Board's name for the session with this record id (as Live lists
    it): only a session running on this device, unless ``running`` is False.
    For Grok and OpenCode it is the conversation the session's card shows,
    where they tell it (ADR 0475), and for a Cursor host's card the one
    Live shows on it (ADR 0551)."""
    from . import agents_live, live_stores
    shown = live_stores.board_of(session_id) or agents_live.host_board(session_id)
    if running:
        for session in agent_activity.connected_sessions():
            if shown and session['id'] == session_id.partition('~')[0]:
                return shown
            if session['id'] == session_id:
                return session.get('board_session') or f"process:{session['id']}"
        return None
    if shown:
        return shown
    if not agent_activity._db_path().exists():
        return None
    with agent_activity.connection() as conn:
        row = conn.execute('SELECT id, board_session FROM agent_sessions WHERE id = ?', (session_id,)).fetchone()
    return (row['board_session'] or f"process:{row['id']}") if row else None


def _held_task(board_session: str, workspace: str | None) -> dict | None:
    """The Task this session holds on its workspace's Board, if any."""
    try:
        for state in tasks.listing(workspace=workspace):
            if (state.get('holder') or {}).get('session') == board_session and not state.get('stale'):
                return state
    except (LookupError, ValueError, OSError):
        return None
    return None


def copy_to_task(board_session: str, workspace: str | None, text: str) -> str | None:
    """Keep the message on the held Task without delivering it a second time."""
    held = _held_task(board_session, workspace)
    if held is None:
        return None
    try:
        state = tasks.comment(held['id'], text, to=['holder'], workspace=workspace)
        told = [c for c in state.get('comments', []) if c.get('text') == text and c['by'].get('kind') == 'user']
        if told:
            tasks.take_unseen(board_session, [f"notified:{told[-1]['id']}"], workspace=workspace)
        return held['id']
    except (LookupError, ValueError, PermissionError) as error:
        print(f'[imprint] the message was not copied to {held["id"]}: {error}', file=sys.stderr, flush=True)
        return None


def send(board_session: str, text: str | None, *, remote_device: str | None = None,
         expected_workspace: str | None = None, files=None, card: str | None = None, words=None) -> dict:
    """Store the person's message to a running session and have its server
    tell it within seconds; a copy goes on the Task it holds. Refused, with
    the reason, when the text is empty or the session no longer runs here.
    ``files`` are uploads as Chat takes them (ADR 0601), with or without a
    text: a message with one that is refused, that cannot be written where the
    session reads it, or whose path does not fit a notice beside the text, is
    not sent and leaves nothing. ``card`` is the Live card it was sent
    through, by which its files are fetched while that card stands for the
    conversation (:func:`attachment`). ``words`` is what confirms that the
    person sent it (``person_words.Confirmed``, which only ``live_link``
    makes): a session with Istaryo's mod then gets it as their own words."""
    from . import person_words
    if text is not None and not isinstance(text, str):
        raise ValueError('The message must be text')
    text = (text or '').strip()
    text = redact(text) if text else ''
    if not text and not files:
        raise ValueError('Write a message first')
    if len(text) > TEXT_CHARS:
        raise ValueError(f'A message is at most {TEXT_CHARS} characters')
    session = running(board_session)
    if session is None:
        raise LookupError(ENDED)
    workspace = _checked_workspace(board_session, session, remote_device, expected_workspace)
    uploads = _checked(files, board_session, session) if files is not None else []
    plain = text
    if remote_device:
        text = f'From {remote_device}: {text}' if text else f'From {remote_device}'
    message_id = uuid.uuid4().hex
    kept = message_files.save(message_id, uploads, session, board_session, card) if uploads else []
    try:
        if kept:
            _check_room(text, kept, session)
            # Preparing them can take a while.
            board_session, now = _still(board_session, session)
            workspace = _checked_workspace(board_session, now, remote_device, expected_workspace)
        own = words is not None and tasks.client_id(session.get('client')) == 'claude-code'
        modded = own and person_words.ready(board_session)
        message = {'id': message_id, 'board_session': board_session, 'text': text, 'sent_at': time.time(),
                   'state': 'person' if modded else 'waiting', 'via': None, 'delivered_at': None, 'seen_at': None,
                   # Why it did not go as the person's own words, for as long as it has not.
                   'note': (person_words.NOT_TAKEN if modded else person_words.NO_MOD) if own else None,
                   'task': copy_to_task(board_session, workspace, _task_copy(text, kept)) if workspace else None,
                   'workspace': workspace, 'files': json.dumps(kept, ensure_ascii=False) if kept else None}
        with agent_activity.connection() as conn:
            # In one statement: a server that learns its conversation now has either
            # recorded it, or hands on this message afterwards (follow).
            conn.execute('INSERT INTO agent_messages (id, board_session, text, sent_at, state, note, inbox_at, task, '
                         "workspace, files) VALUES (?, COALESCE((SELECT board_session FROM agent_sessions WHERE "
                         "'process:' || id = ?), ?), ?, ?, ?, ?, ?, ?, ?, ?)",
                         (message_id, board_session, board_session, text, message['sent_at'], message['state'],
                          message['note'], message['sent_at'] + person_words.TAKE_SECONDS if modded else None,
                          message['task'], workspace, message['files']))
            [[message['board_session']]] = conn.execute('SELECT board_session FROM agent_messages WHERE id = ?',
                                                        (message_id,)).fetchall()
            conn.commit()
    except BaseException:
        if kept:
            message_files.discard(message_id)
        raise
    if modded:
        try:
            person_words.offer(message['board_session'], message_id, _with_files(plain, message_files.told(kept)) if kept else plain,
                               words)
        except (OSError, ValueError) as error:
            print(f'[imprint] the message goes as any other: {error}', file=sys.stderr, flush=True)
            let_go(message_id, person_words.NOT_TAKEN)
    notices.poke([message['board_session']])
    return _view(message)


def _checked_workspace(board_session: str, session: dict, remote_device: str | None, expected: str | None) -> str | None:
    """The workspace of a session that may be written to from ``remote_device``; LookupError when it may not."""
    workspace = _target_workspace(board_session, session)
    if (expected is not None and workspace != expected) or (remote_device is not None and not expected):
        raise LookupError('That agent is not shared with this device')
    _addressable(board_session, session)
    return workspace


def _still(board_session: str, session: dict) -> tuple[str, dict]:
    """The address and record of ``session`` now that its files are written:
    it may have learned its conversation since. LookupError when it ended, or
    now runs where the files are not."""
    now = running(board_session)
    if now is None:
        raise LookupError(ENDED)
    if now.get('place') != session.get('place') or message_files.refusal(now):
        raise LookupError(MOVED)
    if board_session == f"process:{now['id']}":
        board_session = now.get('board_session') or board_session
    return board_session, now


def _checked(files, board_session: str, session: dict) -> list:
    """The files of a message, checked and redacted as a hosted session's are (ADR 0596)."""
    from .hosted import attachments
    if files and (refused := message_files.refusal(session, board_session)):
        raise LookupError(refused)
    uploads = attachments.check(files, True, '')
    if uploads and running(board_session) is None:   # reading them can take a while
        raise LookupError(ENDED)
    return uploads


def _check_room(text: str, files: list[dict], session: dict) -> None:
    """Refuse a message that, told as briefly as it can be, would not fit one
    notice of its client: it would wait for ever, and all after it."""
    briefest = '- ' + _with_files(text, message_files.told(files, *TIGHT[-1]))
    over = len('\n'.join([HEADING, briefest, MORE])) + notices.OTHERS - notices.cap_of(tasks.client_id(session.get('client')))
    if over > 0:
        raise ValueError(f'The text and the paths of its files do not fit in what that session can be told at once: '
                         f'shorten the text by {over} characters, or send fewer files')


def _task_copy(text: str, files: list[dict]) -> str:
    if not files:
        return text
    from .hosted import attachments
    from .tasks.validation import TEXT_CHARS as COMMENT_CHARS
    return attachments.task_copy(text, files, COMMENT_CHARS).strip()


def _files(row) -> list[dict]:
    """The files of a stored message, each with the path its agent is told."""
    return json.loads(row['files']) if row['files'] else []


def _view(row) -> dict:
    """A message as the dashboard and paired devices see it: its files without their paths."""
    message = dict(row)
    if message['state'] == 'person':
        message['state'], message['note'] = 'waiting', None
    files = _files(message)
    del message['files']
    if files:
        message['attachments'] = [{key: value for key, value in file.items() if key != 'path'} for file in files]
    return message


def _told(message: dict, why: str | None = None, name_chars: int | None = None, kinds: bool = True) -> str:
    """What the agent reads: the person's text, then where the files are or,
    with ``why`` (:func:`_unreachable`), that it cannot open them."""
    files = _files(message)
    if not files:
        return message['text']
    return _with_files(message['text'], message_files.withheld(message['id'], files, why, name_chars) if why
                       else message_files.told(files, name_chars, kinds))


def _with_files(text: str, files: str) -> str:
    return f'{text}\n\n{files}' if text else files


def _unreachable(message: dict) -> str | None:
    """In the session's own server: why its agent cannot open the files of a message, if it cannot."""
    return message_files.unreachable(message['id'], agent_activity.own_session()) if message['files'] else None


def snippet(message: dict) -> str:
    """What shows, in a transcript, that the agent got ``message``: the start
    of its text, or its id, which is told with its files."""
    if message.get('files') or message.get('attachments'):
        return message['id']
    text = message['text'].strip()
    return text.splitlines()[0][:60] if text else ''


def attachment(session_id: str, attachment_id: str) -> tuple[bytes, dict]:
    """A file sent to the session with this record id, as its agent got it,
    and the headers it is served with; FileNotFoundError when it is not this
    session's or is no longer kept. A card of one conversation among several
    names it, so its files are found when Live no longer lists it. So does
    the card a message was sent through, which may have stood for its
    conversation only while Live showed it (an OpenCode or Grok server's
    only card), unless that card now stands for another conversation."""
    from . import agents_live, live_stores
    from .tasks.sessions import conversation
    if not message_files.is_id(attachment_id):
        raise FileNotFoundError('No such attachment in this session')
    _, _, named = session_id.partition('~')
    names = {board_session_of(session_id, running=False), f'process:{session_id}', conversation(named) if named else None}
    shown = live_stores.board_of(session_id) or agents_live.host_board(session_id)
    if agent_activity._db_path().exists():
        with agent_activity.connection() as conn:
            rows = conn.execute('SELECT id, board_session, files FROM agent_messages WHERE files LIKE ?',
                                (f'%"{attachment_id}"%',)).fetchall()
        for row in rows:
            for info in _files(row):
                if info['id'] == attachment_id and (
                        row['board_session'] in names
                        or (message_files.card(row['id']) == session_id and shown in (None, row['board_session']))):
                    return message_files.read(row['id'], info)
    raise FileNotFoundError('No such attachment in this session')


def follow(before: str, now: str, *, include_delivered: bool = True) -> None:
    """Move messages to the session's new name without changing delivery state.
    Leave delivered messages behind when another conversation may have heard them.
    """
    if before == now or not agent_activity._db_path().exists():
        return
    with agent_activity.connection() as conn:
        conn.execute("UPDATE agent_messages SET board_session = ? WHERE board_session = ? AND (? OR state != 'delivered')",
                     (now, before, include_delivered))
        conn.commit()


def messages(board_session: str, *, limit: int = 200) -> list[dict]:
    """A session's messages, oldest first."""
    if not agent_activity._db_path().exists():
        return []
    with agent_activity.connection() as conn:
        rows = conn.execute('SELECT * FROM agent_messages WHERE board_session = ? ORDER BY sent_at DESC LIMIT ?',
                            (board_session, limit)).fetchall()
    return [_view(row) for row in reversed(rows)]


def recent(board_sessions: list[str], per_session: int = 3) -> dict[str, list[dict]]:
    """The last few messages of each session, oldest first, for Live's cards."""
    if not board_sessions or not agent_activity._db_path().exists():
        return {}
    marks = ','.join('?' * len(board_sessions))
    with agent_activity.connection() as conn:
        rows = conn.execute(f'SELECT * FROM agent_messages WHERE board_session IN ({marks}) ORDER BY sent_at DESC',
                            board_sessions).fetchall()
    found: dict[str, list[dict]] = {}
    for row in rows:
        shown = found.setdefault(row['board_session'], [])
        if len(shown) < per_session:
            shown.insert(0, _view(row))
    return found


def _waiting(board_session: str) -> list[dict]:
    """What the notice path should tell: every message not yet delivered,
    except one out in Claude Code's inbox for less than :data:`INBOX_WAIT` or
    kept for Istaryo's mod there."""
    if not agent_activity._db_path().exists():
        return []
    with agent_activity.connection() as conn:
        rows = conn.execute("SELECT * FROM agent_messages WHERE board_session = ? AND state != 'delivered'"
                            " AND NOT (state = 'inbox' AND inbox_at > ?) AND NOT (state = 'person' AND inbox_at > ?)"
                            ' ORDER BY sent_at',
                            (board_session, time.time() - INBOX_WAIT, time.time())).fetchall()
    return [dict(row) for row in rows]


def _section(me: dict, workspace: str | None):
    """The messages a session has not been told, for the notice registry."""
    from . import client_session
    pending = _waiting(me['session'])
    if client_session.cursor_host():
        # A local message to this conversation while its folder was
        # unassigned can wait for an owner. A workspace's message stays there.
        pending = [message for message in pending if message.get('workspace') in (None, workspace)]
    if not pending:
        return None
    reasons = [_unreachable(message) for message in pending]
    lines = ['- ' + _told(message, why).replace('\n', '\n  ') for message, why in zip(pending, reasons)]

    def tight(told: int, room: int) -> list[str] | None:
        """Not indented, as many short lines would outgrow a notice, and with
        the files' names as long as there is room for."""
        for name_chars, kinds in TIGHT:
            shorter = ['- ' + _told(message, why, name_chars, kinds) for message, why in zip(pending[:told], reasons)]
            if len('\n'.join(shorter)) <= room:
                return shorter
        return None
    return notices.Section(HEADING, [f"{PREFIX}:{m['id']}" for m in pending], lines, more=MORE, tight=tight)


def _settle(keys: list[str], session: str, via: str, at: float, *, workspace: str | None = None) -> list[str]:
    """Mark the messages ``keys`` name delivered to ``session`` by ``via``;
    returns the keys newly marked, so no path tells a message twice. A
    message whose files its agent could not open says so to the person."""
    told = []
    with agent_activity.connection() as conn:
        for key in keys:
            message_id = key.split(':', 1)[1]
            cursor = conn.execute("UPDATE agent_messages SET state = 'delivered', via = ?, delivered_at = ?, note = ? "
                                  "WHERE id = ? AND board_session = ? AND state != 'delivered'",
                                  (via, at, _files_note(conn, message_id), message_id, session))
            if cursor.rowcount:
                told.append(key)
        conn.commit()
    return told


def _files_note(conn: sqlite3.Connection, message_id: str) -> str | None:
    from .person_words import NOTES
    row = conn.execute('SELECT id, files, note FROM agent_messages WHERE id = ?', (message_id,)).fetchone()
    try:
        why = _unreachable(row) if row else None
    except OSError:   # it was told all the same
        return None
    if why:
        return f'Its files did not reach the agent. {why}'
    return row['note'] if row and row['note'] in NOTES else None


def mark(message_id: str, state: str, note: str | None = None) -> None:
    """Record what became of a message on a path that did not tell it: held
    or refused by the client, or a send that failed (the inbox, ADR 0245).
    A delivered message stays delivered."""
    if state not in STATES or state == 'delivered':
        raise ValueError(f'state is one of {", ".join(s for s in STATES if s != "delivered")}')
    with agent_activity.connection() as conn:
        conn.execute("UPDATE agent_messages SET state = ?, note = ? WHERE id = ? AND state != 'delivered'",
                     (state, note, message_id))
        conn.commit()


def hold(message_id: str, until: float) -> bool:
    """Keep a message from the inbox and the notices until then, while Istaryo's
    mod submits it (ADR 0629); False when it went one of those ways already."""
    with agent_activity.connection() as conn:
        held = conn.execute("UPDATE agent_messages SET inbox_at = ? WHERE id = ? AND state = 'person' AND inbox_at > ?",
                            (until, message_id, time.time())).rowcount
        conn.commit()
    return bool(held)


def let_go(message_id: str, note: str) -> None:
    """Send a message kept for Istaryo's mod as any other, now, with why (``person_words.NOTES``)."""
    from .person_words import NOTES
    with agent_activity.connection() as conn:
        conn.execute("UPDATE agent_messages SET state = 'waiting', inbox_at = NULL WHERE id = ? AND state = 'person'",
                     (message_id,))
        conn.execute(f"UPDATE agent_messages SET note = ? WHERE id = ? AND note IN ({','.join('?' * len(NOTES))})",
                     (note, message_id, *NOTES))
        row = conn.execute('SELECT board_session FROM agent_messages WHERE id = ?', (message_id,)).fetchone()
        conn.commit()
    if row:
        notices.poke([row['board_session']])


def in_own_words(message_id: str, at: float | None = None) -> None:
    """The session's turn started on the message, submitted as the person's own
    words (ADR 0629): delivered and seen so, also when it came another way first."""
    at = at or time.time()
    with agent_activity.connection() as conn:
        conn.execute("UPDATE agent_messages SET state = 'delivered', via = 'person', delivered_at = ?, seen_at = ?, note = NULL"
                     ' WHERE id = ?', (at, at, message_id))
        conn.commit()


def mark_seen(message_ids: list[str], at: float | None = None) -> None:
    """The agent's transcript shows these delivered messages (ADR 0244)."""
    if not message_ids:
        return
    with agent_activity.connection() as conn:
        conn.executemany("UPDATE agent_messages SET seen_at = ? WHERE id = ? AND state = 'delivered' AND seen_at IS NULL",
                         [(at or time.time(), message_id) for message_id in message_ids])
        conn.commit()


def _queued(raw: bytes, first: str) -> bool:
    """Whether a part of a Claude Code transcript shows the inbox message
    that holds ``first`` (``snippet``) queued for the agent: an enqueue, a
    queued command or a turn started on it. A notice about a held message
    does not count."""
    needle = json.dumps(first, ensure_ascii=False)[1:-1].encode('utf-8') if first else b''
    if not needle or needle not in raw:
        return False
    for line in raw.split(b'\n'):
        if needle not in line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        kind = record.get('type') if isinstance(record, dict) else None
        attached = record.get('attachment') if isinstance(record.get('attachment'), dict) else {}
        if (kind == 'queue-operation' and record.get('operation') == 'enqueue') or kind == 'user' \
                or (kind == 'attachment' and attached.get('type') == 'queued_command'):
            return True
    return False


def _transcript(board_session: str) -> str | None:
    from .tasks.sessions import conversation_id
    conversation = conversation_id(board_session)
    found = agent_activity.transcripts([conversation]) if conversation else []
    return found[0]['path'] if found else None


TRANSCRIPT_TAIL = 2 * 1024 * 1024


def _tail(path: str) -> bytes:
    try:
        with open(path, 'rb') as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - TRANSCRIPT_TAIL))
            return handle.read()
    except OSError:
        return b''


def by_inbox(board_session: str, now: float | None = None) -> None:
    """In a Claude Code session's own server: write its new messages into
    the session's inbox, and settle those Claude Code took in, by its
    transcript (ADR 0245). Without an inbox, or a transcript to confirm by,
    the notice path tells them. Nothing here fails the caller."""
    from . import claude_inbox
    inbox = claude_inbox.address()
    if inbox is None or not board_session.startswith('conversation:') or not agent_activity._db_path().exists():
        return
    now = time.time() if now is None else now
    with agent_activity.connection() as conn:
        # One kept for Istaryo's mod whose time is up goes as any other (ADR 0629).
        rows = [dict(r) for r in conn.execute("SELECT * FROM agent_messages WHERE board_session = ? AND (state IN"
                                              " ('waiting', 'inbox') OR (state = 'person' AND inbox_at <= ?)) ORDER BY sent_at",
                                              (board_session, now)).fetchall()]
    if not rows:
        return
    path = _transcript(board_session)
    out = [m for m in rows if m['state'] == 'inbox']
    if out:
        raw = _tail(path) if path else b''
        for message in out:
            if _queued(raw, snippet(message)):
                _settle([f"{PREFIX}:{message['id']}"], board_session, 'inbox', now)
            elif now - (message['inbox_at'] or now) > INBOX_WAIT:
                mark(message['id'], 'held', HELD_NOTE)
    if path is None:
        return  # Nothing to confirm a send by: the notice path tells them.
    for message in (m for m in rows if m['state'] in ('waiting', 'person')):
        with agent_activity.connection() as conn:
            claimed = conn.execute("UPDATE agent_messages SET state = 'inbox', inbox_at = ? WHERE id = ? AND "
                                   "(state = 'waiting' OR (state = 'person' AND inbox_at <= ?))",
                                   (now, message['id'], now)).rowcount
            conn.commit()
        if not claimed:
            continue  # A reply told it, or Istaryo's mod took it, meanwhile.
        try:
            claude_inbox.send(_told(message, _unreachable(message)), inbox)
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            mark(message['id'], 'failed', f'Its inbox could not be reached ({error}). It hears it on its next Istaryo call instead.')


def _register() -> None:
    notices.register_provider('messages', _section)
    notices.register_settler(PREFIX, _settle)


_register()
