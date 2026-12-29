"""What the person wrote to a paired device's agent while that device was out
of reach (ADR 0669).

Android confirms each message as it always does, and :func:`send` tries it at
once. When the laptop cannot be reached, the message waits here and
:func:`deliver_forever` sends it once the laptop is back: one at a time and
in order for each agent, so a message that cannot go holds back the ones
after it until the person takes it back.

- A message carries a key. The link may drop as it goes, which leaves the
  phone not knowing whether it arrived; sending it again under the same key
  does nothing twice. A laptop from an earlier release does not read the key,
  so there the person decides (``unsure``).
- That a PIN confirmed it is known to this process only, as the PIN itself is
  (ADR 0623). It counts for as long as the person lets a PIN count and for half
  an hour at most, which is what a laptop takes (ADR 0681): the laptop gets the
  PIN's age and how long the message waited. After that, or a restart, it
  goes as a message from this device, which approves nothing.
- One that waited a day does not go by itself any more.

The texts are in the app's private storage, in a file no sync dataset reads,
until they went. Nothing the page can call adds one: only
``confirmed_action`` does, after the person confirmed it.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import threading
import time

from imprint import config, device, live_link, person_words, sync_pairs

OUTBOX = 'agent-outbox.json'
KEEP = person_words.WAIT_SECONDS
AT_ONCE = 50         # messages that may wait
SETTLES = 60.0       # seconds a laptop that is back has to find its sessions again
LONGEST = 3600       # characters, so that the laptop's line saying it waited fits beside them
FIELDS = {'id', 'op', 'fingerprint', 'agent', 'text', 'title', 'at', 'state', 'tried', 'error'}
WAITING, SENDING, UNSURE, REFUSED, OLD = 'waiting', 'sending', 'unsure', 'refused', 'old'

_lock = threading.Lock()
_loaded: dict[str, list[dict]] = {}          # by data folder, in the order written
_confirmed: dict[str, tuple[float, float]] = {}  # by message: when its PIN was entered and until when it counts, by _clock
_written: dict[str, float] = {}              # by message: when it was written, by _clock
_going: set[tuple[str, str]] = set()         # the agents a message is on its way to


def _clock() -> float:
    """Seconds that no change of the date moves and that count while the phone sleeps."""
    if hasattr(time, 'CLOCK_BOOTTIME'):
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    return time.monotonic()   # where only the tests run it


def _path():
    return config.get_data_dir() / OUTBOX


def _items() -> list[dict]:
    """The waiting messages of this data folder (under the lock)."""
    folder = str(config.get_data_dir())
    if folder not in _loaded:
        try:
            kept = json.loads(_path().read_text(encoding='utf-8'))
        except FileNotFoundError:
            kept = []
        except (OSError, ValueError) as error:
            logging.warning('The messages waiting for agents were unreadable (%s)', type(error).__name__)
            kept = []
        _loaded[folder] = [item for item in kept if isinstance(item, dict) and FIELDS <= item.keys()] \
            if isinstance(kept, list) else []
        for item in _loaded[folder]:
            if item['state'] == SENDING:   # the process ended before its answer came
                item.update(state=WAITING, tried=True)
    return _loaded[folder]


def _save() -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(_items(), ensure_ascii=False), encoding='utf-8')
    os.replace(temporary, path)


def _waited(item: dict) -> float:
    written = _written.get(item['id'])
    return max(0.0, _clock() - written if written is not None else time.time() - item['at'])


def _pin_age(item: dict, *, first: bool = False) -> float | None:
    """How long ago the PIN that confirmed it was entered, while that counts.
    ``first``: Android has just said that it does, also where it asks every time."""
    if item['id'] not in _confirmed:
        return None
    entered, until = _confirmed[item['id']]
    now = _clock()
    return now - entered if first or now <= until else None


def pin_counts(seconds: float) -> None:
    """The person chose how long a PIN counts: a shorter time ends the waiting
    messages' sooner, and a longer one revives none."""
    with _lock:
        for message, (entered, until) in list(_confirmed.items()):
            _confirmed[message] = entered, min(until, entered + seconds)


def _forget(item: dict) -> None:
    _confirmed.pop(item['id'], None)
    _written.pop(item['id'], None)


def waiting() -> list[dict]:
    """Each waiting message for the page, oldest first, with whether it still goes under the person's PIN."""
    with _lock:
        return [{**{key: item.get(key) for key in ('id', 'fingerprint', 'agent', 'title', 'text', 'at', 'state', 'error')},
                 'confirmed': _pin_age(item) is not None} for item in _items()]


def due() -> bool:
    """Whether a message waits only for its laptop."""
    with _lock:
        return any(item['state'] == WAITING for item in _items())


def take_back(item_id) -> dict:
    """Let a waiting message go, for the person who removes or rewrites it: ``{taken}``, false once it is on its way."""
    with _lock:
        items = _items()
        found = next((item for item in items if item['id'] == item_id), None)
        if found is None or found['state'] == SENDING:
            return {'taken': False}
        items.remove(found)
        _forget(found)
        _save()
    return {'taken': True}


def send(op: str, fingerprint: str, body: dict, title: str, pin_age: float | None, pin_counts: float) -> dict:
    """Send a message the person just confirmed, or keep it until its laptop
    is back: that device's answer, or ``{waiting: id}``. ``pin_age``: seconds
    since the PIN that confirmed it, and ``pin_counts`` how many it counts for.
    Raises what the laptop refuses."""
    peer = _peer(fingerprint)
    now = _clock()
    item = {'id': secrets.token_hex(12), 'op': op, 'fingerprint': fingerprint, 'agent': body['agent'],
            'text': body['text'], 'title': title, 'at': time.time(), 'state': WAITING, 'tried': False, 'error': None}
    _written[item['id']] = now
    if pin_age is not None:
        entered = now - pin_age
        _confirmed[item['id']] = entered, entered + min(pin_counts, person_words.PIN_SECONDS)
    queue = fingerprint, item['agent']
    with _lock:
        behind = queue in _going or any((other['fingerprint'], other['agent']) == queue for other in _items())
        if behind:
            _keep(item)
        else:
            _going.add(queue)
    if behind:
        return {'waiting': item['id']}
    try:
        return live_link.call(fingerprint, op, _body(item, peer, first=True))
    except live_link.Refused:
        _forget(item)
        raise
    except (live_link.LinkError, TimeoutError) as error:
        item['tried'] = not isinstance(error, live_link.Unsent)
        with _lock:
            _keep(item)
        return {'waiting': item['id']}
    finally:
        with _lock:
            _going.discard(queue)


def _keep(item: dict) -> None:
    """Under the lock."""
    try:
        if len(item['text']) > LONGEST:
            raise ValueError(f'That device is out of reach, and a message that waits for it is at most {LONGEST} characters')
        if len(_items()) >= AT_ONCE:
            raise ValueError(f'{AT_ONCE} messages wait already: remove some first')
    except ValueError:
        _forget(item)
        raise
    _items().append(item)
    _save()


def _peer(fingerprint: str) -> dict | None:
    return next((peer for peer in live_link.peers() if peer.get('fingerprint') == fingerprint), None)


def _body(item: dict, peer: dict | None, *, first: bool = False) -> dict:
    body = {'agent': item['agent'], 'text': item['text'], 'key': item['id']}
    reads = bool((peer or {}).get('waiting'))
    age = _pin_age(item, first=first)
    if reads and not first:
        body['waited'] = _waited(item)
    elif not first and _waited(item) > person_words.NOTICED:
        # An earlier release does not say so, and "yes" must not answer what the agent asked since.
        body['text'] = person_words.late(device.device_name(), item['text'], _waited(item), time.time())
    # An earlier release would say that a message which waited was sent just now.
    if age is not None and (reads or first):
        body['confirmed'] = {'pin_age': max(age, body.get('waited', 0.0))}
    return body


async def deliver_forever(every: float = 2.0) -> None:
    """Beside sync while it runs, as the shares are sent (``satellite_home``)."""
    while True:
        await asyncio.sleep(every)
        try:
            with _lock:
                some = bool(_items())
            if some:
                await asyncio.to_thread(deliver)
        except Exception as error:  # a busy store: the next round tries again
            logging.warning('Waiting messages could not be sent (%s)', type(error).__name__)


def deliver() -> None:
    """Send what waits for each laptop that is there, one after the other, for as long as they go."""
    with _lock:
        queues = dict.fromkeys((item['fingerprint'], item['agent']) for item in _items())
    if not queues:
        return
    paired = {pair['peer']['fingerprint']: pair['peer'].get('hostname') for pair in sync_pairs.pairs()
              if pair['state'] == 'active'}
    for queue in queues:
        while _next(queue, paired):
            pass


def _next(queue: tuple[str, str], paired: dict) -> bool:
    """Send the first message that waits for an agent; whether the one after it may go."""
    fingerprint, agent = queue
    peer = _peer(fingerprint)
    with _lock:
        item = next((item for item in _items() if (item['fingerprint'], item['agent']) == queue), None)
        if item is None or item['state'] != WAITING or queue in _going:
            return False
        if fingerprint not in paired:
            return _stop(item, REFUSED, 'This device is no longer paired with it.')
        if _waited(item) > KEEP:
            return _stop(item, OLD, None)
        if not (peer or {}).get('online'):
            return False
        if item['tried'] and not peer.get('waiting'):
            return _stop(item, UNSURE, None)
        body = _body(item, peer)
        item['state'] = SENDING
        _going.add(queue)
        _save()
    change = {'state': WAITING, 'tried': True}   # it may have arrived, though no answer came
    try:
        live_link.call(fingerprint, item['op'], body)
        change = None
    except live_link.Refused as error:
        # A laptop that is just back may not know its own sessions yet.
        early = str(error) == live_link.NOT_SHARED and time.time() - (peer.get('since') or 0) < SETTLES
        change = {'state': WAITING} if early or str(error) == 'busy' else {'state': REFUSED, 'error': str(error)}
    except live_link.Unsent:
        change = {'state': WAITING}
    except (live_link.LinkError, TimeoutError):
        pass
    finally:
        with _lock:
            _going.discard(queue)
            if change is None:
                _items().remove(item)
                _forget(item)
            else:
                item.update(change)
            _save()
    return change is None


def _stop(item: dict, state: str, error: str | None) -> bool:
    """Under the lock: it waits for the person now."""
    item.update(state=state, error=error)
    _save()
    return False
