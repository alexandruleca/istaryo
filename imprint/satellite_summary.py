"""The last memory summary on a satellite, local to the pair that sent it (ADR 0557).

Pair changes and the phone's dashboard share this lock. A pause can discard
both the file and a pending reply without waiting for the network.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable, Collection

from . import config, satellite
from .page_reading import page_reading

FILE = 'laptop-summary.json'
_lock = threading.Lock()
_pending: dict[object, str] = {}


def _active(pair_id: str) -> bool:
    from . import sync_pairs
    with page_reading():
        return any(pair['id'] == pair_id and pair['enabled'] and pair['state'] == 'active'
                   and not pair.get('peer_paused') for pair in sync_pairs.pairs(public=True))


def _load() -> dict | None:
    path = config.get_data_dir() / FILE
    try:
        kept = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    except (ValueError, RecursionError):
        kept = None
    # Older files named only a fingerprint. No pair can safely inherit one.
    if (isinstance(kept, dict) and isinstance(kept.get('pair_id'), str) and kept['pair_id']
            and isinstance(kept.get('summary'), dict) and type(kept.get('received_at')) in (int, float)
            and kept['received_at'] > 0):
        return kept
    path.unlink(missing_ok=True)
    return None


def discard(pair_ids: Collection[str]) -> None:
    """Called after the pairing change commits, also for a peer's pause."""
    if not pair_ids or not satellite.enabled():
        return
    with _lock:
        for token, pair_id in list(_pending.items()):
            if pair_id in pair_ids:
                del _pending[token]
        path = config.get_data_dir() / FILE
        path.with_suffix('.tmp').unlink(missing_ok=True)
        kept = _load()
        if kept and kept['pair_id'] in pair_ids:
            path.unlink(missing_ok=True)


def read(pair_id: str | None) -> dict | None:
    """When offline there is no selected pair. The last one's own pairing must still be active."""
    with _lock:
        kept = _load()
        if kept and not _active(kept['pair_id']):
            (config.get_data_dir() / FILE).unlink(missing_ok=True)
            return None
        if kept and (pair_id is None or kept['pair_id'] == pair_id):
            return kept
        return None


def refresh(pair_id: str, ask: Callable[[], dict]) -> dict | None:
    """Keep only an answer whose pair stayed active throughout the request."""
    token = object()
    with _lock:
        _pending[token] = pair_id
    try:
        summary = ask()
        answer = {'received_at': time.time(), 'summary': summary}
        with _lock:
            if token not in _pending or not _active(pair_id):
                return None
            _save({'pair_id': pair_id, **answer})
            return answer
    finally:
        with _lock:
            _pending.pop(token, None)


def _save(kept: dict) -> None:
    path = config.get_data_dir() / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    try:
        temporary.write_text(json.dumps(kept), encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
