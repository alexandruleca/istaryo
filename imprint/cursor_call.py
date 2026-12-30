"""One shared Cursor host's announcement of a call and the matching MCP call.

Run by prompt_notices.sh and hook_entry.py with the standard library alone.
Cursor can refuse a call after a hook, reorder calls or omit a hook entirely.
Where preToolUse can rewrite the call, only a request carrying the hook's
random ticket can claim that announcement. The Cursor app's preToolUse names
no server and refuses a rewritten MCP call, so there beforeMCPExecution
announces the call and the server matches it by tool and arguments (ADR 0710).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ARGUMENT = '_istaryo_call'
MAX_AGE = 30  # seconds from the hook to tool dispatch
# How far ahead of this process's clock a file just written may be dated. Python 3.12 on Windows rounds the two
# differently within one 15 ms tick, and a hook inside WSL has a clock of its own.
CLOCK_SLACK = 1.0
ANNOUNCED = 'cursor-mcp-'  # beforeMCPExecution's announcements, for every shared host server
SERVERS = frozenset({'imprint', 'user-imprint'})  # Cursor 3.36 prefixes a user-level server


def _digest(arguments: dict) -> str:
    """Check that the tool input survived the rewrite, without storing it."""
    return hashlib.sha256(json.dumps(arguments, sort_keys=True).encode()).hexdigest()


def _recent(age: float) -> bool:
    """Whether a file ``age`` seconds old was announced for a call made now."""
    return -CLOCK_SLACK <= age <= MAX_AGE


def announce(server: str, marker: str, payload: dict) -> None:
    tool = payload.get('tool_name', '')
    arguments = payload.get('tool_input')
    caller = payload.get('conversation_id')
    if (payload.get('mcp_server_name') != 'imprint' or not tool.startswith('MCP:')
            or not isinstance(arguments, dict) or not caller or payload.get('session_id', caller) != caller):
        return
    arguments.pop(ARGUMENT, None)
    token = secrets.token_hex(16)
    with open(f'{server}.call-{token}', 'x', encoding='utf-8') as file:
        json.dump([marker, tool[4:], _digest(arguments), caller, payload.get('transcript_path')], file)
    # Continue to Cursor's own permission checks (ADR 0277).
    print(json.dumps({'permission': 'allow', 'updated_input': {**arguments, ARGUMENT: token}}))


def announce_call(folder: Path, payload: dict) -> None:
    """beforeMCPExecution, for a call of Istaryo's that Istaryo did not refuse:
    leave the caller, the tool and a digest of its arguments for whichever
    shared host server receives the call. A caller the payload cannot vouch
    for is announced as nobody, so that the call names nobody either. A call
    already carrying a ticket (Cursor CLI passes on what preToolUse rewrote)
    needs none. Without a shared host, nothing would read it."""
    arguments = payload.get('tool_input')
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            return
    tool = payload.get('tool_name')
    if (payload.get('hook_event_name') != 'beforeMCPExecution' or payload.get('mcp_server_name') not in SERVERS
            or not isinstance(tool, str) or not isinstance(arguments, dict) or ARGUMENT in arguments
            or not _shared_host(folder)):
        return
    caller, transcript = payload.get('conversation_id'), payload.get('transcript_path')
    if not isinstance(caller, str) or payload.get('session_id', caller) != caller or not (
            transcript is None or isinstance(transcript, str)):
        caller = transcript = None
    token = secrets.token_hex(16)
    temporary = folder / f'.{ANNOUNCED}{token}.tmp'
    temporary.write_text(json.dumps([tool, _digest(arguments), caller, transcript]), encoding='utf-8')
    os.replace(temporary, folder / f'{ANNOUNCED}{token}')  # whole, or not there


def _shared_host(folder: Path) -> bool:
    """Whether a shared host server waits for announcements, dropping on the
    way those too old to be used."""
    found, now = False, time.time()
    try:
        entries = list(folder.iterdir())
    except OSError:
        return False
    for path in entries:
        try:
            if path.name.startswith(ANNOUNCED):
                if now - path.stat().st_mtime > MAX_AGE:
                    path.unlink()
            elif not found and path.name.startswith('client-') and '.' not in path.name:
                found = ':cursor:' in path.read_text(encoding='utf-8')
        except (OSError, ValueError):
            continue
    return found


@dataclass(frozen=True)
class Ticket:
    """Whose hook will run after the call. Before the first transcript,
    this may still be a child's id, so it needs a main conversation record."""
    conversation: str | None = None
    subagent: bool = False
    needs_record: bool = False


def from_transcript(caller: str, transcript: str) -> Ticket:
    """Match the id to Cursor's main or subagent transcript layout."""
    from . import notices
    _, found, relative = transcript.replace('\\', '/').rpartition('/agent-transcripts/')
    if not found:
        return Ticket()
    folder, _, filename = relative.partition('/')
    if folder == caller and filename == f'{caller}.jsonl':
        return Ticket(caller)
    if folder != caller and filename == f'subagents/{caller}.jsonl' and notices.CONVERSATION_ID.fullmatch(folder):
        return Ticket(folder, subagent=True)
    return Ticket()


def take(key: str | None, marker: str, tool: str, arguments: dict) -> Ticket:
    """Pop the ticket before logging or validating the tool arguments.
    Only the reader that removes the file may use it. A call without one
    may have been announced by beforeMCPExecution."""
    from . import notices
    token = arguments.pop(ARGUMENT, None)
    if key and token is None:
        return _announced(notices.folder(), tool, arguments)
    if not key or not isinstance(token, str) or not re.fullmatch('[a-f0-9]{32}', token):
        return Ticket()
    try:
        path = notices.folder() / f'client-{key}.call-{token}'
        age = time.time() - path.stat().st_mtime
        data = path.read_text(encoding='utf-8')
        path.unlink()
        sent, said, digest, caller, transcript = json.loads(data)
        if not _recent(age) or marker != sent or said != tool or digest != _digest(arguments):
            return Ticket()
        return _ticket(caller, transcript)
    except (OSError, ValueError, TypeError):
        return Ticket()


def _announced(folder: Path, tool: str, arguments: dict) -> Ticket:
    """The conversation whose beforeMCPExecution announced this tool with
    these arguments in the last MAX_AGE seconds. A call reaches the server
    only after its own hook has written, so when every such announcement
    names one conversation, the call is that one's. Of two, or of one named
    nobody, it cannot be told whose: then nobody's, and those are spent."""
    digest, now, found = _digest(arguments), time.time(), []
    try:
        entries = [path for path in folder.iterdir() if path.name.startswith(ANNOUNCED)]
    except OSError:
        return Ticket()
    for path in entries:
        try:
            age = now - path.stat().st_mtime
            said, sent, caller, transcript = json.loads(path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            continue  # another call took it
        except (OSError, ValueError, TypeError):
            _spend(path)  # written whole, so never readable
            continue
        if not _recent(age):
            _spend(path)
        elif said == tool and sent == digest:
            found.append((age, path, caller, transcript))
    callers = {json.dumps(caller) for _, _, caller, _ in found}
    if len(callers) > 1 or not all(isinstance(caller, str) for _, _, caller, _ in found):
        for _, path, _, _ in found:
            _spend(path)
        return Ticket()
    for _, path, caller, transcript in sorted(found, key=lambda match: -match[0]):  # the oldest first
        try:
            path.unlink()
        except OSError:
            continue  # the same conversation's other call took it
        return _ticket(caller, transcript)
    return Ticket()


def _spend(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass  # taken already, or the folder's sweep takes it


def _ticket(caller, transcript) -> Ticket:
    from . import notices
    if not isinstance(caller, str) or not notices.CONVERSATION_ID.fullmatch(caller):
        return Ticket()
    if transcript in (None, ''):
        # A subagent's first call carries its own id but no parent yet
        # (ADR 0475). Never give that id a claim of its own.
        return Ticket(caller, needs_record=True)
    if isinstance(transcript, str):
        return from_transcript(caller, transcript)
    return Ticket()


if __name__ == '__main__':
    announce(sys.argv[1], sys.argv[2], json.load(sys.stdin.buffer))
