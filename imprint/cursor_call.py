"""One shared Cursor host's preToolUse announcement and the matching MCP call.

Run by prompt_notices.sh with the standard library alone. Cursor can refuse
a call after preToolUse, reorder calls or omit a hook entirely. Only a
request carrying the hook's random ticket can claim that announcement.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sys
import time
from dataclasses import dataclass

ARGUMENT = '_istaryo_call'
MAX_AGE = 30  # seconds from the hook to tool dispatch


def _digest(arguments: dict) -> str:
    """Check that the tool input survived the rewrite, without storing it."""
    return hashlib.sha256(json.dumps(arguments, sort_keys=True).encode()).hexdigest()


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
    Only the reader that removes the file may use it."""
    from . import notices
    token = arguments.pop(ARGUMENT, None)
    if not key or not isinstance(token, str) or not re.fullmatch('[a-f0-9]{32}', token):
        return Ticket()
    try:
        path = notices.folder() / f'client-{key}.call-{token}'
        age = time.time() - path.stat().st_mtime
        data = path.read_text(encoding='utf-8')
        path.unlink()
        sent, said, digest, caller, transcript = json.loads(data)
        if (not 0 <= age <= MAX_AGE or marker != sent or said != tool or digest != _digest(arguments)
                or not isinstance(caller, str) or not notices.CONVERSATION_ID.fullmatch(caller)):
            return Ticket()
        if transcript in (None, ''):
            # A subagent's first call carries its own id but no parent yet
            # (ADR 0475). Never give that id a claim of its own.
            return Ticket(caller, needs_record=True)
        if isinstance(transcript, str):
            return from_transcript(caller, transcript)
        return Ticket()
    except (OSError, ValueError, TypeError):
        return Ticket()


if __name__ == '__main__':
    announce(sys.argv[1], sys.argv[2], json.load(sys.stdin.buffer))
