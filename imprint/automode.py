"""Automode: while a paired phone has it on, this device allows its agents'
permission requests itself (ADR 0554).

The person turns it on from Ranyar, after Android's own biometric or
screen-lock confirmation, for 1, 8 or 24 hours. An extension leaves at most
24 hours to run (ADR 0565). This device keeps it, so it goes on while the
phone is locked or offline. It acts only in the workspaces whose pair with
that phone is active here, sends from here,
and has both of this device's own switches on: "Let <phone> answer my agents"
(ADR 0252) and "Let <phone> turn on automode". Turning either off ends it.

It allows a permission request once, as Allow would, never Allow always. A
question, a plan, a switch of mode and a Cursor CLI call, which takes Allow
only in its terminal (ADR 0277), still wait for the person. Each answer names
the phone with "(automode)", where a remote answer names its device.

The state is ``data/automode.json``, this device's alone and never synced.
Each answer is written under the lock that turning it off takes, after a last
look at that state and the switches, so none is written once turning it off,
or a switch, has returned.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from pathlib import Path

FILE = 'automode.json'
HOURS = (1, 8, 24)      # how long the phone offers to turn it on or extend it
TICK = 1.0              # seconds between looks at the pending prompts
RETRY = 30.0            # a prompt it could not answer is tried again after this
UNMATCHED = 10.0        # and one of an agent it does not cover, or none, looked at again after this
PLANS = ('ExitPlanMode',)
_lock = threading.Lock()
_tried: dict[str, float] = {}   # prompt id -> when it may be looked at again


def label(device: str) -> str:
    """How an answer automode gave names its phone."""
    return f'{device} (automode)'


def _path() -> Path:
    from . import config
    return Path(config.get_data_dir()) / FILE


def _load() -> dict:
    try:
        data = json.loads(_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {fingerprint: entry for fingerprint, entry in data.items()
            if isinstance(entry, dict) and isinstance(entry.get('device'), str)
            and all(isinstance(entry.get(key), (int, float)) for key in ('since', 'until'))}


def _save(state: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f'.{FILE}.{os.getpid()}.{threading.get_ident()}.tmp')
    temp.write_text(json.dumps(state, sort_keys=True), encoding='utf-8')
    os.replace(temp, path)


def granted() -> dict[str, set[str]]:
    """By paired device, this device's workspaces where it may keep automode
    on: an active, enabled pair that sends from here and has both switches."""
    from . import sync_pairs, sync_ws
    found: dict[str, set[str]] = {}
    for record in sync_pairs.pairs():
        if record.get('state') != 'active' or record.get('enabled') is not True:
            continue
        if record.get('lets_peer_answer') is not True or record.get('lets_peer_automode') is not True:
            continue
        if not sync_ws.SyncPolicy.parse(record['direction']).send:
            continue
        found.setdefault(record['peer']['fingerprint'], set()).add(record['workspace'])
    return found


def turn_on(fingerprint: str, device: str, hours, now: float | None = None, *, extend: bool = False) -> dict:
    """Have this device allow its agents' requests for ``hours`` for the
    paired device ``fingerprint``, whose grants the caller checked. Extend
    from the current end if still on, otherwise start from now."""
    if type(hours) is not int or hours not in HOURS:
        raise ValueError('Automode stays on for 1, 8 or 24 hours')
    with _lock:
        now = time.time() if now is None else now
        state = _current(now)
        if extend and fingerprint in state:
            entry = state[fingerprint]
            until = min(entry['until'] + hours * 3600, now + 24 * 3600)
            entry['until'] = max(entry['until'], until)
        else:
            state[fingerprint] = {'device': device, 'since': now, 'until': now + hours * 3600}
        _save(state)
    return view(fingerprint, now)


def turn_off(fingerprint: str | None = None) -> None:
    """End it for one paired device, or for every one."""
    with _lock:
        state = _load()
        kept = {} if fingerprint is None else {key: entry for key, entry in state.items() if key != fingerprint}
        if kept != state:
            _save(kept)


def entries(now: float | None = None, allowed: dict[str, set[str]] | None = None) -> dict[str, dict]:
    """What is on now, by paired device. One past its time, or whose device
    no longer has both switches here, ends."""
    now = time.time() if now is None else now
    with _lock:
        return _current(now, allowed)


def _current(now: float, allowed: dict[str, set[str]] | None = None) -> dict[str, dict]:
    """:func:`entries`, for a caller that holds :data:`_lock`."""
    state = _load()
    if not state:
        return {}
    allowed = granted() if allowed is None else allowed
    live = {key: entry for key, entry in state.items() if entry['until'] > now and allowed.get(key)}
    if live != state:
        _save(live)
    return live


def view(fingerprint: str, now: float | None = None) -> dict:
    """What a paired device hears of its own automode here, and ``at``, when
    this device read it: the phone keeps the answer to its own action until a
    report read later arrives (ADR 0554)."""
    with _lock:
        at = time.time() if now is None else now
        entry = _current(at).get(fingerprint)
    return {'on': entry is not None, 'since': entry['since'] if entry else None,
            'until': entry['until'] if entry else None, 'at': at}


def recheck() -> None:
    """After this device's switches or pairs changed: return once no answer
    allowed under the old ones is being written. Every answer after it looks
    at the new ones first."""
    with _lock:
        pass


def public(now: float | None = None) -> list[dict]:
    """For this device's own dashboard: who has it on, until when, and where."""
    from . import sync_pairs
    allowed, names = granted(), sync_pairs.names()
    return [{'fingerprint': key, 'device': names.get(key) or entry['device'], 'since': entry['since'], 'until': entry['until'],
             'workspaces': sorted(allowed.get(key, ()))}
            for key, entry in sorted(entries(now, allowed).items(), key=lambda item: item[1]['since'])]


def allowing(record: dict) -> dict | None:
    """The answer automode gives a pending prompt: Allow once, or None where
    it waits for the person."""
    if record.get('answered') or record.get('kind') != 'permission' or record.get('tool') in PLANS:
        return None
    if record.get('terminal_allow') or record.get('switches_mode'):
        return None
    if record.get('hosted'):
        # A record from before switches_mode was kept may be a plan: it waits.
        offered = {option.get('kind') for option in record.get('options') or [] if isinstance(option, dict)}
        return {'decision': 'allow'} if 'allow_once' in offered and record.get('switches_mode') is False else None
    return {'decision': 'allow'}


def tick(now: float | None = None) -> list[str]:
    """Allow what waits in the workspaces automode covers now; the ids of
    the prompts it answered."""
    from . import agents_live, config, permission_prompts, processes
    now = time.time() if now is None else now
    started = time.monotonic()
    allowed = granted()
    on = entries(now, allowed)
    for prompt_id, at in list(_tried.items()):
        if at <= now:
            del _tried[prompt_id]
    if not on:
        return []
    data_dir = config.get_data_dir()
    waiting = {record['id']: record for record in permission_prompts.pending(data_dir, now, alive=processes.is_alive)
               if record['id'] not in _tried and allowing(record)}
    if not waiting:
        return []
    covered = {workspace for fingerprint in on for workspace in allowed.get(fingerprint, ())}
    # Reading every agent is not done each second for prompts it cannot take.
    for prompt_id in waiting:
        _tried[prompt_id] = now + UNMATCHED
    answered = []
    for agent in agents_live.answer_report(now).get('agents') or []:
        if agent.get('workspace') not in covered:
            continue
        for prompt in agent.get('prompts') or []:
            record = waiting.get(prompt.get('id'))
            if record is None:
                continue
            _tried[record['id']] = now + RETRY
            # Reading the agents takes a while: what was on when it began may
            # have been turned off since. Look again, and answer before turning
            # it off can return (ADR 0554).
            with _lock:
                device = _covering(agent.get('workspace'), now + time.monotonic() - started)
                if device is None:
                    continue
                try:
                    permission_prompts.answer(data_dir, record['id'], allowing(record), now, settle=0,
                                              remote_device=label(device), remote_agent=agent['id'],
                                              automatic=True)
                except (LookupError, ValueError):
                    continue  # answered meanwhile, or it takes no Allow from here
            answered.append(record['id'])
    return answered


def _covering(workspace, now: float) -> str | None:
    """Under :data:`_lock`: the phone whose automode covers ``workspace``
    now, by this device's state and switches as they are, the first to turn
    it on if several do."""
    allowed = granted()
    on = sorted(_current(now, allowed).items(), key=lambda item: item[1]['since'])
    return next((entry['device'] for fingerprint, entry in on if workspace in allowed.get(fingerprint, ())), None)


async def run() -> None:
    """Until cancelled, from the dashboard server: look every :data:`TICK` seconds."""
    while True:
        try:
            await asyncio.to_thread(tick)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # the next look may succeed; automode must not end the server
            print(f'[imprint] automode: {type(error).__name__}: {error}', file=sys.stderr, flush=True)
        await asyncio.sleep(TICK)
