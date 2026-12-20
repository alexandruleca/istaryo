"""The agent sessions of the phone's paired devices: a conversation read over
the live link, what a new session may start with there, and the History of
sessions the phone saw run (ADRs 0539, 0540, 0542).

A conversation is read on the agent's own device, redacted there, as that
device's own panel reads it (``trail``, ADR 0251), and only while it is shown:
the phone keeps none of it.

History holds what names a session the phone saw in a Live report while it
was open: its device, client, project, title and Task, and when it started
and was last seen. A session goes there once its device stops reporting it,
because it ended or the device went offline, and leaves it when it is
reported again. The newest 50 of the last 7 days are kept in the data folder
beside the stores; no sync dataset reads the file.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time

from imprint import config, live_link

SEEN = 'agents-seen.json'
KEEP = 50
DAYS = 7
REFRESH = 60  # seconds a running session's saved last-seen time may lag, so a restart keeps it close
# A start may wait for a WSL distribution to start on that device, as a
# controller's forwarded one does (ADR 0531): given up on sooner, a start that
# goes through there would read as failed, and be made again.
START_WAIT = 90.0

_lock = threading.Lock()
_states: dict[str, dict] = {}  # by data folder: {'running': {key: entry}, 'ended': {key: entry}} once read


def conversation(body: dict) -> dict:
    """One page of an agent's conversation on a paired device: ``{fingerprint,
    agent, after?, before?}``. An offline device answers ``{offline: true,
    error}`` so the page keeps what it loaded; one that refuses raises."""
    fingerprint, agent = body.get('fingerprint'), body.get('agent')
    if not isinstance(fingerprint, str) or not isinstance(agent, str) or not agent or len(agent) > 200:
        raise ValueError('Name the device and the agent')
    peer = next((p for p in live_link.peers() if p.get('fingerprint') == fingerprint), None)
    name = (peer or {}).get('name') or 'That device'
    if peer is None or not peer.get('online'):
        return {'offline': True, 'error': f'{name} is offline'}
    asked = {'agent': agent}
    for key in ('after', 'before'):
        value = body.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            asked[key] = value
    try:
        return live_link.call(fingerprint, 'trail', asked)
    except live_link.Refused as error:  # that device answered: its reason, never "offline"
        raise ValueError(str(error)) from None
    except live_link.LinkError as error:
        return {'offline': True, 'error': str(error) or f'{name} is offline'}
    except TimeoutError:
        return {'offline': True, 'error': f'{name} did not answer'}


def start_options(body: dict) -> dict:
    """What ``{fingerprint}``'s device lets this phone start there (ADR 0542):
    the workspaces it grants, their projects, its clients and modes, and how
    many hosted sessions run of how many it allows. An offline device answers
    ``{offline: true, error}``; one that refuses raises with its reason. The
    start itself goes only through the native confirmation."""
    fingerprint = body.get('fingerprint')
    if not isinstance(fingerprint, str) or not fingerprint:
        raise ValueError('Name the device')
    peer = next((p for p in live_link.peers() if p.get('fingerprint') == fingerprint), None)
    name = (peer or {}).get('name') or 'That device'
    if peer is None or not peer.get('online'):
        return {'offline': True, 'error': f'{name} is offline'}
    try:
        return live_link.call(fingerprint, 'start_options', {}, START_WAIT)
    except live_link.Refused as error:  # that device answered: its reason, never "offline"
        if str(error).startswith("unknown op 'start_options'"):
            raise ValueError(f'{name} runs an earlier Istaryo, which starts no session from here: update it') from None
        raise ValueError(str(error)) from None
    except live_link.LinkError as error:
        return {'offline': True, 'error': str(error) or f'{name} is offline'}
    except TimeoutError:
        return {'offline': True, 'error': f'{name} did not answer'}


def _key(fingerprint: str, agent_id: str) -> str:
    return f'{fingerprint}:{agent_id}'


def _entry(peer: dict, agent: dict, now: float) -> dict:
    task = agent.get('task') if isinstance(agent.get('task'), dict) else {}
    return {'id': agent['id'], 'fingerprint': peer['fingerprint'], 'device': peer.get('name') or 'Paired device',
            'client': agent.get('client'), 'name': agent.get('name'), 'project': agent.get('project'),
            'title': agent.get('title'), 'hosted': bool(agent.get('hosted')),
            'task': {'id': task['id'], 'title': task.get('title')} if task.get('id') else None,
            'started_at': agent.get('started_at'), 'seen_at': now}


def _path():
    return config.get_data_dir() / SEEN


def _load() -> dict:
    try:
        saved = json.loads(_path().read_text(encoding='utf-8'))
    except FileNotFoundError:
        saved = {}
    except (OSError, ValueError) as error:
        logging.warning('The agents History was unreadable and starts again (%s)', type(error).__name__)
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    return {part: {_key(e['fingerprint'], e['id']): e for e in saved.get(part) or []
                   if isinstance(e, dict) and isinstance(e.get('fingerprint'), str) and isinstance(e.get('id'), str)}
            for part in ('running', 'ended')}


def _save(state: dict, now: float) -> None:
    ended = sorted(state['ended'].values(), key=lambda e: -(e.get('seen_at') or 0))
    state['ended'] = {_key(e['fingerprint'], e['id']): e for e in ended[:KEEP]
                      if (e.get('seen_at') or 0) >= now - DAYS * 86400}
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({part: list(state[part].values()) for part in ('running', 'ended')}),
                         encoding='utf-8')
    os.replace(temporary, path)
    state['saved_at'] = now


def _current() -> dict:
    """The data folder's state, read once (under the lock)."""
    folder = str(config.get_data_dir())
    if folder not in _states:
        _states[folder] = _load()
    return _states[folder]


def note(peers: list[dict], now: float | None = None) -> None:
    """Remember the sessions running in ``peers`` (``live_link.peers()``).
    One no longer reported goes to History, last seen at the read before;
    one reported again leaves it. The file is written when that changes, and
    at least every REFRESH seconds while sessions run, for their last-seen time."""
    now = time.time() if now is None else now
    with _lock:
        state = _current()
        before = state['running']
        running: dict[str, dict] = {}
        for peer in peers:
            if not isinstance(peer, dict) or not peer.get('online') or not isinstance(peer.get('fingerprint'), str):
                continue
            report = peer.get('report')
            if not isinstance(report, dict):
                # Online but no report yet: what it ran is still running as far as the phone knows.
                running.update({k: e for k, e in before.items() if e['fingerprint'] == peer['fingerprint']})
                continue
            for agent in report.get('agents') or []:
                if isinstance(agent, dict) and isinstance(agent.get('id'), str):
                    running[_key(peer['fingerprint'], agent['id'])] = _entry(peer, agent, now)
        gone = before.keys() - running.keys()
        back = running.keys() & state['ended'].keys()
        # Running sessions' last-seen times are saved at least every REFRESH
        # seconds too: else a restart would read them as last seen when saved.
        stale = bool(running) and now - state.get('saved_at', 0) >= REFRESH
        changed = bool(gone or back or running.keys() - before.keys() or stale)
        for key in gone:
            state['ended'][key] = before[key]
        for key in back:
            del state['ended'][key]
        state['running'] = running
        if changed:
            try:
                _save(state, now)
            except OSError as error:
                state['saved_at'] = now  # tried: the next refresh waits as long as after a save
                logging.warning('The agents History could not be saved (%s)', type(error).__name__)


def history(now: float | None = None) -> list[dict]:
    """The sessions in History, last seen first."""
    now = time.time() if now is None else now
    with _lock:
        state = _current()
        ended = [dict(e) for e in state['ended'].values() if (e.get('seen_at') or 0) >= now - DAYS * 86400]
    return sorted(ended, key=lambda e: -(e.get('seen_at') or 0))[:KEEP]
