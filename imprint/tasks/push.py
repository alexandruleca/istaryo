"""Notify a paired phone about local Board events after commit, about an agent
on this device that waits for the person's answer (ADR 0513), and about a
visitor's Comment on an Artifact that this device took (ADR 0700)."""
from __future__ import annotations

import logging
import queue
import threading
import time
from pathlib import Path

from .. import config

log = logging.getLogger(__name__)
_pending = queue.Queue(maxsize=128)
_lock = threading.Lock()
_worker = None

# A prompt answered at the terminal within this long sends nothing; one still
# waiting then is a Needs you row the person is not looking at.
PROMPT_GRACE = 15.0
# How far apart a phone hears of visitors' Comments on one Artifact, however
# many come: the first at once, those after it together.
COMMENTS_APART = 600.0
# The Comments that wait for that time to pass, by data folder, workspace and Artifact.
_quiet: dict[tuple, list[str]] = {}
_CLIENTS = {'cursor': 'Cursor', 'codex': 'Codex', 'grok': 'Grok', 'opencode': 'OpenCode'}


def enqueue(workspace: str, notices: list) -> None:
    """Never wait for a push service or an opening in the queue."""
    global _worker
    directory = config.get_data_dir()
    if not (directory / 'sync-pairs.sqlite3').exists():
        return
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_run, name='board-push', daemon=True)
            _worker.start()
    for notice in notices:
        try:
            _pending.put_nowait((directory, workspace, notice))
        except queue.Full:
            log.warning('Board notification queue full')
            break


def _run() -> None:
    while True:
        directory, workspace, notice = _pending.get()
        try:
            if directory == config.get_data_dir():
                _deliver(workspace, notice)
        except Exception:
            log.warning('Could not prepare Board notification')
        finally:
            _pending.task_done()


def _payload(workspace, uid, kind, event_id, at):
    """Check that the event still waits for the person, as on Needs you."""
    if kind == 'visitor':
        return _visitor_payload(workspace, uid, event_id)
    from .. import needs_you, redaction
    from . import questions, store
    with store._reading(workspace) as conn:
        if conn is None:
            return None
        state = store._state(conn, uid)
    if state['status'] == 'cancelled':
        return None
    if kind == 'moved':
        # Reordering a Task already in Review leaves status_at unchanged.
        if (state['status'] != 'review' or state['status_at'] != at or state['holder']
                or 'user' in state['assignees'] or needs_you._reviewed_somewhere(workspace)):
            return None
        kind = 'review'
    elif kind == 'blocked':
        asked = questions.pending(state)
        if not asked or asked['id'] != event_id or state['status'] == 'done' and not asked.get('landing'):
            return None
        kind = 'question'
    elif kind != 'comment' or state['status'] == 'done':
        return None
    return {'kind': kind, 'title': redaction.redact(state['title'])[:200],
            'task': state['id'], 'uid': uid, 'event': event_id}


def _targets(workspace: str | None, *, answers: bool = False):
    """The phones to notify, each endpoint once: those of active, unpaused
    pairs that send to the phone, of ``workspace`` or, for None, of any.
    ``answers``: only those that may answer this device's agents."""
    from .. import satellite, sync_pairs, web_push
    sent = set()
    for pair in sync_pairs.pairs():
        if ((workspace is not None and pair['workspace'] != workspace) or pair['state'] != 'active'
                or not pair['enabled'] or pair.get('peer_paused') or pair['direction'] not in ('both', 'send')):
            continue
        if answers and not (pair.get('lets_peer_answer') is True and satellite.paired_with(pair)):
            continue
        target = web_push.subscription(pair.get('peer_push'), paired=True)
        if target and target['endpoint'] not in sent:
            sent.add(target['endpoint'])
            yield target


def _send(target: dict, payload: dict, what: str) -> None:
    from .. import web_push
    try:
        status = web_push.send(target['endpoint'], target['keys'], payload, urgency='high')
        if not 200 <= status < 300:
            log.warning('%s notification refused (HTTP %d)', what, status)
    except Exception:
        # Even a transport's exception text can carry the full URL.
        log.warning('%s notification delivery failed', what)


def _deliver(workspace: str, notice: tuple) -> None:
    from ..config_schema import resolve
    if not resolve('sync.push')[0]:
        return
    payload = None
    for target in _targets(workspace):
        if payload is None:
            payload = _payload(workspace, *notice)
            if not payload:
                return
        _send(target, payload, 'Board')


def visitor_commented(workspace: str, artifact: str, comments: list[str]) -> None:
    """This device kept ``comments`` that visitors left on ``artifact`` through
    a Public link. Never raises: a Comment is kept whether or not a phone hears."""
    try:
        directory = config.get_data_dir()
        if not (directory / 'sync-pairs.sqlite3').exists():
            return
        key = (directory, workspace, artifact)
        with _lock:
            if key in _quiet:
                _quiet[key] += comments
                return
            _quiet[key] = []
        timer = threading.Timer(COMMENTS_APART, _quiet_over, args=(key,))
        timer.daemon = True
        timer.name = 'comment-push'
        timer.start()
        enqueue(workspace, [(artifact, 'visitor', comments, None)])
    except Exception:
        log.warning('Could not queue a visitor Comment notification')


def _quiet_over(key: tuple) -> None:
    with _lock:
        comments = _quiet.pop(key)
    if comments and key[0] == config.get_data_dir():
        visitor_commented(*key[1:], comments)


def _visitor_payload(workspace: str, artifact: str, comments: list[str]) -> dict | None:
    """The Artifact's own title and id. What a visitor wrote, their name too,
    is a stranger's and stays out; so does how many commented."""
    from .. import artifacts, redaction
    try:
        state = artifacts.get(artifact, workspace=workspace)
    except LookupError:
        return None
    if not any(comment['id'] in comments and comment['state'] == 'open' for comment in state['comments']):
        return None  # resolved or deleted meanwhile
    return {'kind': 'visitor', 'title': redaction.redact(state['title'])[:200], 'artifact': state['id']}


def prompt_waiting(path, record: dict, grace: float | None = None) -> None:
    """An agent on this device waits for the person's answer at ``path``:
    if it still waits after ``grace`` seconds, tell every phone paired with
    this device, once. Never waits and never raises, for a hook must not."""
    try:
        if not (config.get_data_dir() / 'sync-pairs.sqlite3').exists():
            return
        timer = threading.Timer(PROMPT_GRACE if grace is None else grace, _deliver_prompt,
                                args=(Path(path), dict(record)))
        timer.daemon = True
        timer.name = 'prompt-push'
        timer.start()
    except Exception:
        log.warning('Could not schedule an agent notification')


def change_waiting(id: str, grace: float | None = None) -> None:
    """As :func:`prompt_waiting`, for a change an agent asks to make in a
    connector (ADR 0702): only the phones the person can decide it on."""
    try:
        directory = config.get_data_dir()
        if not (directory / 'sync-pairs.sqlite3').exists():
            return
        timer = threading.Timer(PROMPT_GRACE if grace is None else grace, _deliver_change, args=(directory, id))
        timer.daemon = True
        timer.name = 'change-push'
        timer.start()
    except Exception:
        log.warning('Could not schedule a notification of a change')


def _deliver_change(directory: Path, id: str) -> None:
    """Never what would change or where: the phone reads that over the pair."""
    from ..config_schema import resolve
    from ..connectors import changes
    from ..needs_you import CLIENTS
    try:
        if directory != config.get_data_dir() or not resolve('sync.push')[0]:
            return
        asked = changes.get(id)
        if asked['state'] != changes.WAITING:
            return  # decided or ended meanwhile
        payload = {'kind': 'change', 'title': f"{CLIENTS.get(asked['client'], 'An agent')} asks to change something in a connector",
                   'event': id}
        for target in _targets(asked['workspace'], answers=True):
            _send(target, payload, 'Change')
    except Exception:
        log.warning('Could not send a notification of a change')


def _prompt_payload(record: dict) -> dict:
    """Which client asks and what kind of answer: never the command, the
    question or the folder, which the phone reads over the pair if allowed."""
    client = _CLIENTS.get(record.get('client'), 'Claude Code')
    asks = 'asks you a question' if record.get('kind') == 'question' else 'asks for your permission'
    return {'kind': 'agent', 'title': f'{client} {asks}', 'prompt': record['id'], 'event': record['id']}


def _deliver_prompt(path: Path, record: dict) -> None:
    from ..config_schema import resolve
    try:
        expires = record.get('expires_at')
        if (not resolve('sync.push')[0] or not path.exists()
                or isinstance(expires, (int, float)) and expires <= time.time()):
            return  # answered, ended or expired meanwhile
        payload = _prompt_payload(record)
        for target in _targets(None):
            _send(target, payload, 'Agent')
    except Exception:
        log.warning('Could not send an agent notification')
