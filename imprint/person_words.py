"""Messages the person confirmed with Ranyar's PIN, on their way to a Claude Code
session as the person's own words (ADR 0629).

Claude Code takes what its cross-session inbox brings as another session's, so
an agent rightly refuses a "yes, merge it" from there. A mod of Istaryo's
(:mod:`imprint.person_words_mod`), which runs in the session, submits such a
message as the person's own words instead. This module is the dashboard
server's side of that:

- ``live_link`` alone makes a :class:`Confirmed`, for a message a phone sent
  under its PIN over the authenticated link, with both of this device's
  switches for that phone on, just after a mark this device gave it
  (:class:`Marks`). Nothing else in Istaryo does.
- :func:`offer` keeps the message in this process's memory and rings the
  session's bell, ``data/person-words/<session>.json``. The bell holds a random
  ticket and nothing of the message: neither it nor a database row makes a
  message confirmed.
- The mod sees the bell, and its helper (``hook_entry.py person-words``)
  brings the ticket to ``POST /api/agents/person-words``: :func:`take` gives
  the text to submit, once, and :func:`settle` hears how that went.

While the mod has the message, ``agent_messages`` keeps it from the inbox and
the notices (state ``person``, until a time). When that time passes, the
session has no mod, it refuses the prompt or this server restarts, the message
goes as any other does, and approves nothing.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

FOLDER = 'person-words'
PIN_SECONDS = 30 * 60       # the oldest PIN taken here, however long one counts on the phone (ADR 0693)
JUST_NOW = 5.0              # a PIN entered this shortly before was entered for the message
TAKE_SECONDS = 10.0         # for the mod to see the bell and its helper to start, in WSL through Windows
SUBMIT_SECONDS = 30.0       # for an idle session to start its turn on it
KEEP_SECONDS = 60.0         # how long one the mod never took may still be taken
NOTICED = 60.0              # a message that waited longer than this on the phone says so to the agent
WAIT_SECONDS = 24 * 3600.0  # how long a message may wait on the phone (satellite_outbox)
MARKS_AT_ONCE = 16          # marks of one link that no message has used yet
_SESSION = re.compile(r'[A-Za-z0-9-]{8,128}')
NO_MOD = ("It went as a message from this device, not as your own words: this session runs without Istaryo's mod. "
          'Restart the session to load it.')
NOT_TAKEN = ('It went as a message from this device, not as your own words: the session did not take it as yours. '
             'After Esc stopped a turn it does so once someone has typed there; otherwise send it again.')
AFTER_TURN = 'It went as a message from this device at once, and goes again as your own words when the turn ends.'
OFF = ('It went as a message from this device, not as your own words: the computer no longer takes what you confirm '
       'here as yours.')
NOTES = (NO_MOD, NOT_TAKEN, AFTER_TURN, OFF)
LATE = 'Your message took too long to get there, so it was not passed on. Send it again.'


@dataclass(frozen=True)
class Confirmed:
    """That the person sent a message from ``device`` at ``sent_at``, under the PIN entered there at ``pin_at``.
    ``stands`` says whether this device still takes that device's messages so, read again before the mod gets it.
    ``came_at`` is when it got here, for one that waited there until this computer was back (ADR 0669)."""

    device: str
    pin_at: float
    sent_at: float
    stands: Callable[[], bool] = field(default=lambda: True, compare=False, repr=False)
    came_at: float | None = None

    def line(self, *, again: bool = False) -> str:
        """The first line the agent reads. ``again``: it may have had the message already, as another session's."""
        device = _named(self.device)
        if self.sent_at - self.pin_at < JUST_NOW:
            said = f'the person sent this from Ranyar on "{device}" and confirmed it with their PIN at {_at(self.sent_at)}.'
        else:
            said = (f'the person sent this from Ranyar on "{device}" at {_at(self.sent_at)}, '
                    f'under the PIN they entered there at {_at(self.pin_at)}.')
        if self.came_at is not None:
            said += f' {_waited(self.came_at)}'
        more = ' You may have read it already during your last turn: then do not act on it twice.' if again else ''
        return f'[Istaryo: {said}{more}]'

    def told(self, text: str, *, again: bool = False) -> str:
        return f'{self.line(again=again)}\n{text}' if text else self.line(again=again)


def _at(moment: float) -> str:
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(moment))


def _waited(came_at: float) -> str:
    return (f'This computer was out of reach then, so it came at {_at(came_at)}: '
            'it answers nothing you asked or did after it was written.')


def waited(body: dict) -> float:
    """How many seconds a phone's message waited there until this computer was back (ADR 0669), 0 for one sent at once."""
    seconds = body.get('waited', 0)
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 0 <= seconds <= WAIT_SECONDS:
        raise ValueError('Malformed waiting time')
    return float(seconds)


def late(device: str, text: str, seconds: float, now: float) -> str:
    """The text of a message that waited, as an agent gets it when it does not go as the person's own words."""
    return (f'[Istaryo: the person wrote this in Ranyar on "{_named(device)}" at {_at(now - seconds)}. {_waited(now)}]'
            f'\n{text}')


def _named(device: str) -> str:
    return re.sub(r'[\s"\[\]]+', ' ', device).strip() or 'a paired phone'


class Marks:
    """What this device gave one linked phone to send a confirmed message with.

    A phone asks for a mark right before each such message, and the message
    names it. So this device knows by its own clocks how long the message
    travelled: a relay that keeps a "yes" back cannot let it out hours later,
    when the agent asks something else, as said just now."""

    def __init__(self) -> None:
        self._given: dict[str, tuple[float, float]] = {}

    def give(self) -> str:
        mark = secrets.token_urlsafe(16)
        self._given[mark] = (time.monotonic(), time.time())
        while len(self._given) > MARKS_AT_ONCE:
            self._given.pop(next(iter(self._given)), None)
        return mark

    def take(self, mark, within: float) -> float | None:
        """When the mark was given, once; None when that was more than ``within`` seconds ago or never."""
        given = self._given.pop(mark, None) if isinstance(mark, str) else None
        if given is None:
            return None
        # The first clock may stand still while the computer sleeps, and the second may be set.
        passed = max(time.monotonic() - given[0], time.time() - given[1])
        return given[1] if passed <= within else None


def confirmed(claim, device: str, now: float | None = None, stands: Callable[[], bool] = lambda: True,
              waited: float = 0.0) -> Confirmed | None:
    """What a phone's ``confirmed`` field says, ``{"pin_age": seconds}`` when
    it sent the message (``now``), or None when it is not one PIN's. The age,
    not a time: the phone's clock may be wrong. Only for a caller that has
    checked who sent it, and when (``live_link``). ``waited`` is how long the
    message waited there: its PIN was entered before that, and counts for no
    longer because of it."""
    age = claim.get('pin_age') if isinstance(claim, dict) else None
    if isinstance(age, bool) or not isinstance(age, (int, float)) or not waited <= age <= PIN_SECONDS:
        return None
    now = time.time() if now is None else now
    return Confirmed(device, now - age, now - waited, stands, now if waited > NOTICED else None)


# ── The messages that wait for the mod ────────────────────────────────

@dataclass
class _Offer:
    message: str            # its id in agent_messages
    text: str
    by: Confirmed
    at: float


@dataclass
class _Session:
    ticket: str
    waiting: list[_Offer] = field(default_factory=list)


_lock = threading.Lock()
_sessions: dict[str, _Session] = {}          # by the client's session id
_taken: dict[str, tuple[str, float]] = {}    # by receipt: the message the mod has, and since when


def _folder() -> Path:
    from . import config
    return config.get_data_dir() / FOLDER


def _session_id(board_session: str) -> str | None:
    from .tasks.sessions import conversation_id
    found = conversation_id(board_session)
    return found if found and _SESSION.fullmatch(found) else None


def ready(board_session: str) -> bool:
    """Whether the session's mod said that it runs. It decides only how long a message waits for it."""
    session = _session_id(board_session)
    return bool(session) and (_folder() / f'{session}.on').exists()


def offer(board_session: str, message_id: str, text: str, by: Confirmed) -> None:
    """Have the session's mod submit the message as the person's own words."""
    session = _session_id(board_session)
    if session is None:
        raise ValueError('Only a named Claude Code conversation takes a message as the person\'s own words')
    with _lock:
        _expire(time.time())
        held = _sessions.setdefault(session, _Session(secrets.token_urlsafe(24)))
        held.waiting.append(_Offer(message_id, text, by, time.time()))
        _ring(session, held.ticket)


def take(ticket, busy: bool) -> dict | None:
    """The next message of the session whose bell holds ``ticket``: ``{text,
    receipt}``, or None when none waits. One the session cannot start on at
    once (``busy``) also goes as any other message now, so that "stop, wrong
    branch" is not late; the mod's copy then says so."""
    from . import agent_messages
    if not isinstance(ticket, str):
        return None
    with _lock:
        _expire(time.time())
        session = next((name for name, held in _sessions.items() if secrets.compare_digest(held.ticket.encode(), ticket.encode())),
                       None)
        if session is None:
            return None
        found = _sessions[session].waiting.pop(0)
        if not _sessions[session].waiting:
            _forget(session)
    if not found.by.stands():   # the switch went off, or the phone was forgotten, since it came
        agent_messages.let_go(found.message, OFF)
        return take(ticket, busy)
    receipt = secrets.token_urlsafe(24)
    with _lock:
        _taken[receipt] = (found.message, time.time())
    if busy:
        agent_messages.let_go(found.message, AFTER_TURN)
        again = True
    else:
        again = not agent_messages.hold(found.message, time.time() + SUBMIT_SECONDS)
    return {'text': found.by.told(found.text, again=again), 'receipt': receipt}


def settle(receipt, sent: bool) -> bool:
    """What became of a message the mod took: the session's turn started on it, or it was refused."""
    from . import agent_messages
    with _lock:
        message = _taken.pop(receipt, None) if isinstance(receipt, str) else None
    if message is None:
        return False
    if sent:
        agent_messages.in_own_words(message[0])
    else:
        agent_messages.let_go(message[0], NOT_TAKEN)
    return True


def clear() -> None:
    """As the server starts: a bell of the one before rings for nothing, and its message went as any other."""
    with _lock:
        for bell in _folder().glob('*.json'):
            if bell.stem not in _sessions:
                bell.unlink(missing_ok=True)
        for running in _folder().glob('*.on'):   # a session that lasts longer says so again when it next changes its id
            if time.time() - running.stat().st_mtime > 60 * 24 * 60 * 60:
                running.unlink(missing_ok=True)


def _expire(now: float) -> None:
    """Under the lock: let go of what no mod took, and of receipts of sessions that ended meanwhile."""
    for session, held in list(_sessions.items()):
        held.waiting = [one for one in held.waiting if now - one.at < KEEP_SECONDS]
        if not held.waiting:
            _forget(session)
    for receipt in [key for key, (_, at) in _taken.items() if now - at > 24 * 60 * 60]:
        del _taken[receipt]


def _forget(session: str) -> None:
    _sessions.pop(session, None)
    (_folder() / f'{session}.json').unlink(missing_ok=True)


def _ring(session: str, ticket: str) -> None:
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    bell = folder / f'{session}.json'
    writing = bell.with_suffix(f'.{secrets.token_hex(4)}.tmp')
    try:
        descriptor = os.open(writing, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
            json.dump({'ticket': ticket}, handle)
        os.replace(writing, bell)
    finally:
        writing.unlink(missing_ok=True)
