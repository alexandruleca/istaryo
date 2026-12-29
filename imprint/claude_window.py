"""Which conversation a Claude Code window is in now (ADR 0697).

Claude Code tells its MCP servers the conversation's id once, as it starts
them. ``/clear``, ``/branch`` and ``/resume`` go on in another conversation in
the same process, with the same servers; only its hooks are told. So its
SessionStart hook leaves the new id in ``data/prompt-notices/window-<key>``,
where ``<key>`` is the Claude Code process, and that process's own server
reads it there.

The process is what ties the two: the hook is told it in ``CLAUDE_PID``, the
server is its child, and both compare when it started, so a file never speaks
for a later process with the same id. Nothing is looked for by folder or by
time. Where any of this does not hold, nothing is written or read, and the
server keeps the conversation it was started with.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from . import notices, processes
from .tasks import sessions

# The sources of a SessionStart by which the agent of the window goes on:
# /clear, and /branch, which continues a copy of the conversation.
SAME_AGENT = ('clear', 'fork')
# How far above a hook its client is: over the shell that ran it. A client
# started from a tool of this one is so near itself, and this one further up.
NEAR = 2
_DISTRIBUTION = re.compile(r'[A-Za-z0-9._-]{1,64}')

UNSEEN = 'Istaryo did not see which conversation this window was in before'
ELSEWHERE = 'the conversation you opened belongs to another project'
OPEN = 'another session has this conversation open'
UNCHECKED = 'Istaryo could not check the conversation you opened'


@dataclass(frozen=True)
class Window:
    """What a window's file says."""
    started: str         # the process's identity (processes.started)
    conversation: str
    folder: str | None   # where Claude Code keeps it: one folder for each project
    first: str           # the one it was in when Istaryo first saw it
    offs: int = 0        # how often Remote control had to go off in it since


@dataclass(frozen=True)
class Move:
    """A window's step from the conversation its server knew to the one it is in."""
    former: str
    now: str
    remote_off: bool


def _key(pid: int) -> str | None:
    """A process id, after the distribution's name for a client inside WSL."""
    distribution = os.environ.get('IMPRINT_WSL_DISTRO', '')
    if not distribution:
        return str(pid)
    return f'{distribution}-{pid}' if _DISTRIBUTION.fullmatch(distribution) else None


def _file(key: str) -> Path:
    return notices.folder() / f'window-{key}'


def _read(key: str) -> Window | None:
    try:
        said = json.loads(_file(key).read_text(encoding='utf-8'))
        window = Window(**said)
    except (OSError, ValueError, TypeError):
        return None
    usable = (isinstance(window.started, str) and isinstance(window.first, str) and isinstance(window.offs, int) and isinstance(window.conversation, str)
              and notices.CONVERSATION_ID.fullmatch(window.conversation))
    return window if usable else None


def _write(key: str, window: Window) -> None:
    path = _file(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'{path.name}.{os.getpid()}.tmp')
    temporary.write_text(json.dumps(asdict(window)), encoding='utf-8')
    os.replace(temporary, path)


# ── In the SessionStart hook ──────────────────────────────────────

def _of_hook(conversation: str) -> tuple[str, str] | None:
    """The key and identity of the Claude Code process that ran this hook, or
    None when it is not certain. ``CLAUDE_PID`` is inherited, so a client that
    does not set it could show the one of a window it was started in: the hook
    must be of the conversation its environment names, and right below it."""
    if os.environ.get('IMPRINT_DISPATCH_RUN') or os.environ.get('IMPRINT_HOSTED_SESSION'):
        return None  # Istaryo follows its own sessions itself.
    named = os.environ.get('CLAUDE_CODE_SESSION_ID') or os.environ.get('IMPRINT_CLIENT_SESSION')
    pid = os.environ.get('CLAUDE_PID', '')
    if named != conversation or not re.fullmatch(r'[0-9]{1,10}', pid):
        return None
    near = NEAR
    if os.environ.get('IMPRINT_WSL_DISTRO'):
        near += 1  # Istaryo's launcher
    elif sys.platform == 'win32':
        near += 1 + _virtual()  # Git's bash.exe starts another one
    if int(pid) not in processes.ancestors(near):
        return None
    key, started = _key(int(pid)), processes.client_started(int(pid))
    return (key, started) if key and started else None


def _virtual() -> bool:
    """Whether a virtual environment's python.exe, on Windows, started the real one, which is this."""
    return sys.prefix != sys.base_prefix


def _folder(transcript: object) -> str | None:
    return re.split(r'[\\/][^\\/]*$', transcript)[0] if isinstance(transcript, str) and transcript else None


def begun(payload: dict) -> str | None:
    """Note the conversation a window of Claude Code begins, resumes or goes
    on in. Returns what the person should be told: that Remote control went
    off, and why. ``payload`` has its paths as this runtime reads them."""
    from . import agent_activity, remote_control
    now, source = payload.get('session_id'), payload.get('source')
    if not isinstance(now, str) or not notices.CONVERSATION_ID.fullmatch(now):
        return None
    found = _of_hook(now)
    if found is None:
        return None
    key, started = found
    folder, before = _folder(payload.get('transcript_path')), _read(key)
    if before is None or before.started != started:
        _write(key, Window(started, now, folder, first=now))
        return _said(UNSEEN, sure=False) if source == 'clear' and remote_control.any_on() else None
    if before.conversation == now:
        return None
    former, name = sessions.conversation(before.conversation), sessions.conversation(now)
    try:
        if folder is None or folder != before.folder:
            why = ELSEWHERE
        elif agent_activity.others_of(name):
            why = OPEN
        else:
            why = None
        # Going back to a conversation the same agent had before is going on too.
        same = why is None and (source in SAME_AGENT or name in agent_activity.formers(former))
        agent_activity.record_move(former, name, same_agent=same)
        said = _said(why) if why and remote_control.any_on(before.conversation) else None
    except sqlite3.Error:
        why, said = UNCHECKED, _said(UNCHECKED, sure=False)
    _write(key, Window(started, now, folder, before.first, before.offs + (why is not None)))
    return said


def _said(why: str, *, sure: bool = True) -> str:
    off = 'Istaryo turned Remote control off for this window' if sure else 'If Remote control was on for this window, Istaryo turned it off'
    return f'{off}: {why}. /istaryo-rc on turns it on again.'


# ── In the window's own MCP server ────────────────────────────────

class Watch:
    """What the server of one window has read of its file."""

    def __init__(self) -> None:
        self._pid = _client_of_server()
        self._started: str | None = None
        self._seen: int | None = None   # the file's time when it was last read
        self._first: str | None = None
        self._offs = 0

    def look(self, mine: str) -> Move | None:
        """The window's move away from ``mine`` since the last look, if any."""
        key = _key(self._pid) if self._pid else None
        if key is None:
            return None
        try:
            at = _file(key).stat().st_mtime_ns
        except OSError:
            return None
        if at == self._seen:
            return None
        window = _read(key)
        self._started = self._started or processes.client_started(self._pid)
        if window is None or self._started is None or window.started != self._started:
            return None
        self._seen = at
        if window.first != self._first:  # the first look, or a file that was lost and begun again
            if self._first is None and window.conversation == mine:
                self._offs = window.offs  # what went off before this server had a switch is not its own
            else:
                # Seen first in another conversation, the window may have come from anywhere: then the switch goes off.
                self._offs = 0 if window.first == mine else -1
            self._first = window.first
        off, self._offs = window.offs > self._offs, window.offs
        return Move(mine, window.conversation, off) if off or window.conversation != mine else None

    def keep(self) -> None:
        """Keep the file from the folder's daily sweep while the window runs."""
        key = _key(self._pid) if self._seen is not None else None
        try:
            if key is not None:
                os.utime(_file(key))
        except OSError:
            pass  # The next SessionStart hook writes it again.


def _client_of_server() -> int | None:
    """The process that started this server. Its own environment does not name
    it: ``CLAUDE_PID`` there is one that Claude Code itself was started with."""
    if os.environ.get('IMPRINT_WSL_DISTRO'):
        parent = os.environ.get('IMPRINT_CLIENT_PARENT', '')
        return int(parent) if re.fullmatch(r'[0-9]{1,10}', parent) else None
    if sys.platform != 'win32':
        return os.getppid()
    above = processes.ancestors(1 + _virtual())
    return above[-1] if above else None
