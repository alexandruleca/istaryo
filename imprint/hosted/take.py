"""Which terminal conversation ``istaryo rc take`` means (ADR 0688).

The person names it, by its agent session's id or by the client's own id of
it, or takes the one that ended last in the terminal's folder. It is only
found here: the person continues it in their dashboard (``sessions.carry_on``).
"""
from __future__ import annotations

import os
from collections.abc import Iterator

from .. import agent_activity
from ..tasks.sessions import conversation_id
from . import sessions

# Of a folder's ended sessions, how many are looked at for one that can go on.
LOOKED_AT = 20


def _settled(rows: list[dict]) -> Iterator[dict]:
    """``rows`` as History shows them, which looks for the transcript of a few
    that ended at a time (``agents_live.history``)."""
    from .. import agents_live
    for start in range(0, len(rows), agents_live.HISTORY_TOTALS):
        yield from agents_live.history(rows[start:start + agents_live.HISTORY_TOTALS])


def _same_folders(folder: str) -> list[str]:
    """The recorded spellings of ``folder``. Links are followed only on its
    own drive: following one into a WSL distribution would start it."""
    from ..remote_control import _same_folder
    here, drive = _same_folder(folder), os.path.normcase(os.path.splitdrive(os.path.realpath(folder))[0])
    given = os.path.normcase(os.path.splitdrive(folder)[0])
    return [path for path in agent_activity.terminal_folders()
            if os.path.normcase(os.path.splitdrive(path)[0]) in (drive, given) and _same_folder(path) == here]


def named(session: str) -> dict:
    """The conversation with this id, in any folder; LookupError or
    ValueError with why it cannot continue."""
    session = session.strip()
    row = agent_activity.get_session(session)
    if row is None:
        # One that was resumed has several sessions: the running one says why not, else the last to end.
        row = next((found for found in agent_activity.terminal_sessions(conversation=session)
                    if session in (conversation_id(found.get('board_session')), sessions.conversation_of(found))), None)
    if row is None:
        raise LookupError(f'No Claude Code or Codex conversation {session} is known on this device')
    if not row['connected']:
        row = next(_settled([row]))
    sessions.to_carry_on(row)
    return row


def latest(folder: str) -> dict:
    """The conversation that ended last in ``folder`` and can continue;
    LookupError when none can. A Dispatched session's is not the person's."""
    if not os.path.isabs(folder):
        raise ValueError('Give an absolute folder path')
    rows = [row for row in agent_activity.terminal_sessions(folders=_same_folders(folder)) if sessions.continues(row)]
    # One already looked at that has no transcript held no conversation: a check that started the client and left.
    ended = [row for row in rows if not row['connected'] and (row['totals_at'] is None or row['transcript'])]
    for row in _settled(ended[:LOOKED_AT]):
        if row.get('dispatched_role') or row.get('outcome'):
            continue
        try:
            sessions.to_carry_on(row)
        except (LookupError, ValueError):
            continue
        return row
    running = next((row for row in rows if row['connected']), None)
    if running:
        raise LookupError(f'Nothing that ended in {folder} can continue. {sessions.still_open(running)}')
    raise LookupError(f'No ended Claude Code or Codex conversation of {folder} can continue. '
                      'Name another one by its id: `istaryo rc take <session>`')
