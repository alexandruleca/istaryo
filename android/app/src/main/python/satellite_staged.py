"""A message's files for a paired device's agent, held on the phone between
the page and Android's confirmation (ADR 0602).

The page posts them to the phone's own loopback server before it asks Android
to confirm the message, and the action it asks for names them by id and
count, so megabytes never pass through the WebView's prompt. Once the person
confirms, ``confirmed_action`` takes them and sends them over the live link
with the message (ADR 0596).

They live in this process's memory only and are never written to storage.
The send takes them whatever its outcome; the page drops them when the
confirmation is cancelled or the send never started; locking the app drops
every one; a restart leaves none. The draft keeps its own copy for another try.
"""
from __future__ import annotations

import secrets
import threading
import time

from imprint import chat_attachments, live_link

KEEP_FOR = 600.0   # seconds staged files wait for their confirmation
AT_ONCE = 2        # messages whose files wait at once, each under chat_attachments.MAX_REQUEST
# What the phone counts on sending at least, about 1 Mbit/s: a message close to
# 16 MB then waits about three minutes beyond what the laptop takes to read it.
UPLOAD_RATE = 128 << 10

GONE = 'The attached files are no longer on this phone: send the message again.'

_lock = threading.Lock()
_staged: dict[str, tuple[float, list[dict]]] = {}  # by id, oldest first: when staged, and the files


def _expire(now: float) -> None:
    for staged in [key for key, (at, _) in _staged.items() if now - at > KEEP_FOR]:
        del _staged[staged]


def _sweep() -> None:
    """Let files go once their time is up, also when no later call looks."""
    with _lock:
        _expire(time.monotonic())


def add(body: dict) -> dict:
    """Keep ``{attachments}``, checked as Chat checks them, until a confirmed
    action takes them or the page drops them: ``{id, count}``."""
    items = body.get('attachments')
    if not isinstance(items, list) or not items:
        raise chat_attachments.Refused('Attach a file first.')
    chat_attachments.unpack({'attachments': items})  # their number, kinds and sizes; the laptop checks again
    kept = [{'name': item['name'], 'mime': item['mime'], 'data': item['data']} for item in items]
    staged = secrets.token_urlsafe(18)
    now = time.monotonic()
    with _lock:
        _expire(now)
        while len(_staged) >= AT_ONCE:
            del _staged[next(iter(_staged))]
        _staged[staged] = (now, kept)
    sweep = threading.Timer(KEEP_FOR + 1, _sweep)
    sweep.daemon = True
    sweep.start()
    return {'id': staged, 'count': len(kept)}


def drop(staged) -> bool:
    """Let staged files go: the page's confirmation was cancelled, or its action failed before it was sent."""
    with _lock:
        return isinstance(staged, str) and _staged.pop(staged, None) is not None


def clear() -> None:
    """The dashboard closed: nothing it staged can be confirmed any more."""
    with _lock:
        _staged.clear()


def take(ref) -> list[dict]:
    """The files that ``{id, count}`` names, which leave the phone's memory now.
    The count is what Android's confirmation said would go."""
    staged = ref.get('id') if isinstance(ref, dict) else None
    with _lock:
        _expire(time.monotonic())
        held = _staged.pop(staged, None) if isinstance(staged, str) else None
    if held is None:
        raise ValueError(GONE)
    if type(ref.get('count')) is not int or len(held[1]) != ref['count']:
        raise ValueError('Those are not the files you confirmed: send the message again.')
    return held[1]


def attached(op: str, body: dict) -> dict:
    """``body`` as it goes over the live link: with the files its ``staged``
    names in their place. Files given in the action itself are refused, so
    none goes that the confirmation did not count."""
    if 'attachments' in body:
        raise ValueError('Attach files in the message box: they go once Android confirms how many')
    if 'staged' not in body:
        return body
    if op not in live_link.FILE_OPS:
        drop(body['staged'].get('id') if isinstance(body['staged'], dict) else None)
        raise ValueError('Only a message or a prompt takes files')
    return {**{key: value for key, value in body.items() if key != 'staged'}, 'attachments': take(body['staged'])}


def wait(body: dict) -> float:
    """How long a confirmed action waits for its answer: with files, the
    laptop's own allowance and their upload at UPLOAD_RATE."""
    timeout = live_link.action_timeout(body)
    if body.get('attachments'):
        timeout += sum(len(item['data']) for item in body['attachments']) / UPLOAD_RATE
    return timeout
