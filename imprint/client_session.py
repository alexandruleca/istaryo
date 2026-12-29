"""The client conversation each tool call belongs to, and whether that
client's hooks tell it what waits (ADRs 0210, 0275, 0475).

Claims, comments and notices belong to a conversation, and a client's hooks
name the same one. How this server learns it depends on the client:

- a Dispatched session that gets one from the Dispatcher: the server's
  environment, for as long as it runs;
- Claude Code: the same, until its window goes on in another conversation
  (``/clear``, ``/branch``, ``/resume``), which only its hooks are told.
  They leave it for this server (``claude_window``, ADR 0699);
- Codex: its session id in each call's ``_meta``. The first one stays: it is
  the root thread's, which its subagents share;
- OpenCode: its session id in each call's ``_meta``, under a key of its own.
  One server serves every session of a folder, so each call is asked. A
  subagent has a session id of its own: Istaryo's plugin leaves its main
  session's in ``<conversation>.root``;
- Cursor and Grok: only their hooks are told. The hook that runs before one
  of Istaryo's tools writes ``client-<key>.<conversation>`` in the notice
  folder, with the tool's name in it, where ``<key>`` is the process that
  started this server: the client's own, which is an ancestor of the hook
  too. This server leaves ``client-<key>`` there for the hook to find while
  it walks up its ancestors. For a subagent's call the hook names the main
  conversation.

So a subagent acts as the conversation that started it, in every client: it
may checkpoint that one's Task, and the Agents page shows that one. A call
that names no conversation belongs to the last one named, and before any was
named to this server's process. Shared Cursor hosts are the exception:
only a one-use announcement attached to the request identifies its caller.

A hook that tells notices leaves a stamp each time it runs. A reply carries
what waits only while no stamp says that the hook after the call will. Codex
on Windows would start PowerShell for a command hook, so there its hook is a
call of this server, which leaves the stamp itself (``tasks_tool.hook_reply``).
"""

from __future__ import annotations

import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from . import claude_window, cursor_call, notices

OPENCODE_KEY = 'ai.opencode/sessionID'
CODEX_KEYS = ('sessionId', 'threadId')
# Of two conversations of one client process about to call the same tool, the
# later one is taken for the caller only when it is this much later.
APART_SECONDS = 2.0
# How long this server goes on looking after a conversation that calls nothing.
KEEP_SECONDS = 86400

# A call this soon after another may have come before that one's hook ran, so
# an unchanged stamp says nothing yet.
TOGETHER_SECONDS = 1.0
# A stamp this much older than the server still counts for its first call:
# some clients run the prompt's hook before they start their servers.
RECENT_SECONDS = 600.0

# The conversation being answered; '' for a call that belongs to none known,
# None outside a call.
_called: ContextVar[str | None] = ContextVar('imprint_conversation', default=None)
_served: dict[str | None, float] = {}  # conversation, or None for this process -> its last call
_state: dict = {'last': None, 'key': None, 'named_by_hook': False, 'host': '', 'several': False,
                'watch': None, 'window': None}


def fixed() -> str | None:
    """The conversation this server's environment names, or the one its Claude
    Code window has gone on in since."""
    if cursor_host():
        return None
    return (_state['window'] or os.environ.get('CLAUDE_CODE_SESSION_ID') or os.environ.get('IMPRINT_CLIENT_SESSION')
            or None)


def window_moved() -> claude_window.Move | None:
    """The step this server's Claude Code window made to another conversation
    since the last time this was asked, if any. The calls are that one's from
    now on. The one it left is still looked after, until ``left_for_good``."""
    own = fixed()
    if own is None or os.environ.get('IMPRINT_DISPATCH_RUN') or os.environ.get('IMPRINT_HOSTED_SESSION'):
        return None
    if _state['watch'] is None:
        _state['watch'] = claude_window.Watch()
    move = _state['watch'].look(own)
    if move is not None and move.now != own:
        _state['window'] = move.now
        _served.pop(move.now, None)
        _served[own] = time.time()
    return move


def left_for_good(name: str) -> None:
    """Nothing is left to look after under this name: its agent goes on under another."""
    _served.pop(name, None)


def conversation() -> str | None:
    """The conversation of the call being answered, else the last one named;
    None while this server knows only its own process."""
    called = _called.get()
    if cursor_host():
        return called or None
    if own := fixed():
        return called or own
    return (_state['last'] if called is None else called) or None


def served() -> list[str | None]:
    """The conversations whose claims and notices this server looks after;
    None stands for its process, which calls that named no conversation
    belong to."""
    now = time.time()
    for name, at in list(_served.items()):
        if now - at > KEEP_SECONDS and name != _state['last']:
            _retire(name)
    if own := fixed():
        return [own, *(name for name in _served if name and name != own)]  # and those its window left
    return list(_served) or ([] if cursor_host() else [None])


def _retire(name: str | None) -> None:
    """A shared server can outlive a conversation and its switch."""
    from . import agent_activity
    _served.pop(name, None)
    if name:
        agent_activity.end_conversation(name)


@contextmanager
def acting_as(name: str | None):
    """Work for one of the ``served`` conversations outside its calls."""
    token = _called.set(name or '')
    try:
        yield
    finally:
        _called.reset(token)


def begin(client: str | None, meta: dict | None, tool: str = '') -> bool:
    """Settle whose call this is before its tool runs. Returns whether it is
    another conversation than the last one named."""
    _state['named_by_hook'] = False
    if fixed():
        return False
    named = _named_in(client, meta if isinstance(meta, dict) else {})
    if tool == 'remote_control' and client == 'opencode' and not named and not os.environ.get('IMPRINT_DISPATCH_RUN'):
        # A shared server's last caller could be another conversation.
        raise ValueError('OpenCode did not identify this call')
    found = named or _named_by_hook(tool)
    _called.set(found or '')
    _served[found] = time.time()
    if found is None or found == _state['last']:
        return False
    _state['last'] = found
    return True


def joined() -> list[str]:
    """The conversations this server served as their own until their hook said
    that they are subagents of the current one, each told once."""
    now = conversation()
    found = [name for name in list(_served) if name and name != now and notices.root_of(name) == now]
    for name in found:
        _retire(name)
    return found


def introduce(name: str) -> bool:
    """A client's hook called this server itself and named its conversation,
    maybe before the agent's first call could. Returns whether it is news."""
    if fixed() or _state['last'] is not None or not _usable(name):
        return False
    _state['last'] = name
    _served[name] = time.time()
    return True


def owns_process_history(client: str | None) -> bool:
    """Whether the first identified conversation made the earlier unnamed calls.

    Codex keeps one root thread. Cursor CLI hooks can reveal multiple callers.
    In Cursor's editor, Grok and OpenCode, another conversation may have
    received the messages even when only one has introduced itself so far.
    """
    from .tasks import client_id
    known = client_id(client)
    if known == 'codex':
        return True
    return known == 'cursor' and (client or '').strip().lower() != 'cursor-vscode' and not _state['several']


def forget() -> None:
    """Start over, as a new process does."""
    _called.set(None)
    _served.clear()
    _hearing.clear()
    _state.update(last=None, key=None, named_by_hook=False, host='', several=False, watch=None, window=None)


# ── Whether the hook after a call tells what waits ───────────────


@dataclass
class _Hearing:
    stamp: tuple | None  # the hook's stamp when the last call began
    by_hook: bool
    running: int = 0
    ended: float = 0.0


_hearing: dict[str, _Hearing] = {}
_STARTED = time.time()


def hears_by_hook() -> bool:
    """Whether the call that begins now is followed by a hook that tells the
    session what waits, so its reply need not. A stamp that changed since
    the last call began says so; one that did not says that the hook no
    longer runs. Stamps are compared with each other, not with the clock.
    ``ended`` must follow."""
    name = conversation()
    stamp = notices.stamp(name) if name else None
    if name is None:
        return False
    known = _hearing.get(name)
    if known is None:
        recent = stamp is not None and _STARTED - stamp[0] / 1e9 < RECENT_SECONDS
        known = _hearing[name] = _Hearing(stamp, _state['named_by_hook'] or recent)
    elif stamp != known.stamp:
        known.by_hook = True
    elif not known.running and time.monotonic() - known.ended > TOGETHER_SECONDS:
        known.by_hook = False
    known.stamp = stamp
    known.running += 1
    return known.by_hook


def ended() -> None:
    """The call ``hears_by_hook`` was asked about has its result."""
    known = _hearing.get(conversation() or '')
    if known is not None:
        known.running, known.ended = max(0, known.running - 1), time.monotonic()


def _usable(value: object) -> str | None:
    """``value`` when it can name a conversation's files."""
    return value if isinstance(value, str) and notices.CONVERSATION_ID.fullmatch(value) else None


def _named_in(client: str | None, meta: dict) -> str | None:
    """The conversation a call's ``_meta`` names."""
    named = _usable(meta.get(OPENCODE_KEY))
    if named:
        return notices.root_of(named)
    if client != 'codex':
        return None
    return _state['last'] or next((found for key in CODEX_KEYS if (found := _usable(meta.get(key)))), None)


# ── Cursor and Grok: the hook before one of Istaryo's tools names it ──

_DISTRIBUTION = re.compile(r'[A-Za-z0-9._-]{1,64}')


def client_key() -> str | None:
    """The process that started this server, as its hooks find it: its id,
    after the distribution's name for a client inside WSL, whose process ids
    are its own. None on Windows itself, where no shell walks processes."""
    distribution, parent = os.environ.get('IMPRINT_WSL_DISTRO', ''), os.environ.get('IMPRINT_CLIENT_PARENT', '')
    if distribution:
        usable = _DISTRIBUTION.fullmatch(distribution) and re.fullmatch(r'[0-9]{1,10}', parent)
        return f'{distribution}-{parent}' if usable else None
    return None if os.name == 'nt' else str(os.getppid())


def cursor_host() -> bool:
    return bool(_state['host'])


def enable_cursor_host() -> None:
    """At handshake, tell preToolUse this server needs per-call evidence."""
    if cursor_host():
        return
    _state['host'] = f'{os.getpid()}:cursor:{secrets.token_hex(16)}'
    announce()


@dataclass(frozen=True)
class CursorLocation:
    """A main conversation can be known even when its folder has no owner."""
    recorded: bool = False
    folder: str | None = None
    owner: str | None = None


def cursor_location(name: str | None) -> CursorLocation:
    """The recorded Cursor folder and its owner, checked afresh. SessionStart
    knows the folder before Stop supplies a transcript path (ADR 0549)."""
    from . import agent_activity, agents_live
    from .wsl_paths import native_path
    if not name:
        return CursorLocation()
    try:
        rows = agent_activity.transcripts([name])
        if len(rows) != 1 or rows[0]['client'] != 'cursor':
            return CursorLocation()
        # Cursor starts children with subagentStart. A record made later
        # by Stop must also identify this id as the main conversation.
        path = rows[0]['path']
        if path and cursor_call.from_transcript(name, path).conversation != name:
            return CursorLocation()
    except (OSError, ValueError, sqlite3.Error, RuntimeError):
        return CursorLocation()
    folder = rows[0]['cwd']
    try:
        if not folder or not Path(native_path(folder)).is_absolute():
            return CursorLocation(recorded=True)
        return CursorLocation(True, folder, agents_live.conversation_workspace(folder))
    except (OSError, ValueError, sqlite3.Error, RuntimeError):  # Path.resolve can report a symlink loop.
        return CursorLocation(recorded=True)


def cursor_ticket(tool: str, arguments: dict) -> cursor_call.Ticket:
    return cursor_call.take(_state['key'], _state['host'], tool, arguments)


def remember_cursor(conversation: str) -> None:
    """Renew this conversation's claims without making it the next caller."""
    _served[conversation] = time.time()


def announce() -> None:
    """Have the folder where hooks leave their stamps, and in it, kept fresh,
    the file that tells the client's hooks that a server of its process
    waits to be told its conversations. It holds this server's process id, so
    that a server the client has replaced does not take its successor's."""
    folder = notices.folder()
    try:
        folder.parent.mkdir(parents=True, exist_ok=True)
        notices.tell_required()  # first: the script leaves stamps once the folder is there
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return  # Its notices then come with the replies.
    if _state['watch'] is not None:
        _state['watch'].keep()
    known, key = _state['key'], _state['key'] or client_key()
    if fixed() or key is None:
        return
    _state['key'] = key
    path = folder / f'client-{key}'
    try:
        if known is None:  # What an earlier server of the same client never read.
            for entry in _entries(key):
                entry.unlink(missing_ok=True)
        if (known is None or not path.exists()
                or cursor_host() and path.read_text(encoding='utf-8') == str(os.getpid())):
            path.write_text(_state['host'] or str(os.getpid()), encoding='utf-8')
        else:
            path.touch()
    except (OSError, ValueError):
        pass  # Without a marker, a shared host requires an explicit workspace.


def withdraw() -> None:
    """Take this server's files for the client's hooks away as it ends,
    unless the client has started the next one, whose they are then."""
    key, _state['key'] = _state['key'], None
    if key is None:
        return
    path = notices.folder() / f'client-{key}'
    try:
        if path.read_text(encoding='utf-8') != (_state['host'] or str(os.getpid())):
            return
        for file in [path, *_entries(key)]:
            file.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass  # The folder's sweep takes them a day later.


def _entries(key: str) -> list[Path]:
    prefix = f'client-{key}.'
    try:
        return [entry for entry in notices.folder().iterdir() if entry.name.startswith(prefix)]
    except OSError:
        return []


def _named_by_hook(tool: str) -> str | None:
    """The conversation whose hook announced this call of ``tool``, taking
    the announcement away. Of several about the same tool the latest, unless
    they came too close to tell apart: then the last one named, if it is
    among them."""
    key = _state['key']
    if key is None:
        return None
    found = []
    for path in _entries(key):
        name = _usable(path.name[len(f'client-{key}.'):])
        try:
            said, at = path.read_text(encoding='utf-8').strip(), path.stat().st_mtime
        except (OSError, ValueError):
            continue
        if name:
            found.append((at, name, said, path))
    if len(found) > 1:  # One file per conversation. Remember this even after the hooks' files go.
        _state['several'] = True
    same = sorted((entry for entry in found if entry[2] == tool), reverse=True) or \
        sorted((entry for entry in found if not entry[2]), reverse=True)
    if not same:
        return _state['last']
    _state['named_by_hook'] = True
    chosen = same[0]
    if len(same) > 1 and same[0][0] - same[1][0] < APART_SECONDS:
        if tool == 'remote_control':
            raise ValueError('Several conversations announced this call')
        chosen = next((entry for entry in same if entry[1] == _state['last']), None)
        if chosen is None:
            return None
    try:
        chosen[3].unlink(missing_ok=True)
    except OSError:
        pass
    return chosen[1]
