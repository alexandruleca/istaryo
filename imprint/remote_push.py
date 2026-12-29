"""Observe local Live transitions even while the controller page is closed (ADR 0532).

The remote host owns the one monitor for this data directory. Only event
identities and controller ids cross the queue. The shared Web Push sender
gets a subscription only after checking the event and recipient again.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass

from . import agents_live, remote_controllers, web_push

log = logging.getLogger(__name__)
_CLIENTS = {'claude-code': 'Claude Code', 'codex': 'Codex', 'cursor': 'Cursor', 'grok': 'Grok', 'opencode': 'OpenCode'}
_TITLES = {'needs_you': 'needs your answer', 'finished': 'finished its turn'}
_typing_until: dict[str, float] = {}


def typing(session: str) -> None:
    """A pulse from any controller silences just this session, even if
    the person types on one browser and receives notices on another."""
    now = time.monotonic()
    for key, until in list(_typing_until.items()):
        if until <= now:
            del _typing_until[key]
    _typing_until[session] = now + 8


@dataclass(frozen=True)
class Event:
    session: str
    workspace: str
    enabled_at: float | None
    kind: str | None
    since: float | None
    prompt: str | None


def _events():
    """Use the switch's stable session id. A shared server can move a
    conversation between Live cards while the person opens a notification."""
    for agent in agents_live.live(tokens=False)['agents']:
        switch = agent.get('remote_control') or {}
        if not switch.get('on'):
            continue
        activity = agent['activity']
        state = agent['state']
        prompt = None
        if state == 'needs_answer':
            kind = 'needs_you'
            prompts = agent.get('prompts') or []
            if prompts:
                prompt = next((p['id'] for p in prompts if not p.get('answered')), None)
                if not prompt:
                    kind = None
            elif activity.get('rule') == 'subagent':
                kind = None  # told when it asked; only the session's terminal answers it now (ADR 0692)
        elif state == 'waiting':
            kind = 'finished'
        else:
            kind = None
        yield Event(switch['id'], agent['workspace'], switch.get('at'), kind, activity.get('since'), prompt), agent


def _recipients(controller=None):
    if not remote_controllers.path().exists():
        return
    with remote_controllers.connection() as conn:
        rows = conn.execute('SELECT id, paired_at, permissions, workspaces, push FROM controllers'
                            ' WHERE push IS NOT NULL AND revoked_at IS NULL'
                            ' AND COALESCE(last_seen, paired_at) > ? AND (? IS NULL OR id = ?)',
                            (time.time() - remote_controllers.EXPIRES_AFTER, controller, controller)).fetchall()
    for row in rows:
        if 'see' in json.loads(row['permissions']):
            yield row, json.loads(row['push'])


def _allowed(event, row, settings):
    return (event.workspace in json.loads(row['workspaces']) and event.kind in settings['events']
            and _typing_until.get(event.session, 0) <= time.monotonic())


class Monitor:
    def __init__(self):
        self.previous = {}
        self.since = time.time()

    def poll(self):
        """One notice per new question, prompt or completed turn. Avoid
        replaying old waiting cards on startup or when a switch comes on."""
        now = time.time()
        recipients = list(_recipients())
        current = {(event.session, event.enabled_at): event for event, _ in _events()} if recipients else {}
        notices = []
        for key, event in current.items():
            if not event.kind or self.previous.get(key) == event:
                continue
            if key not in self.previous and (event.since or 0) < max(self.since, event.enabled_at or 0):
                continue
            for row, settings in recipients:
                if _allowed(event, row, settings):
                    notices.append((row['id'], row['paired_at'], event))
        self.previous = current
        self.since = now
        return notices


def deliver(notice):
    controller, paired_at, event = notice
    agent = next((agent for current, agent in _events() if event == current), None)
    if not agent:
        return
    for row, settings in _recipients(controller):
        if row['paired_at'] != paired_at or not _allowed(event, row, settings):
            return
        target = web_push.subscription(settings['subscription'], browser=True)
        if not target:
            return
        # A fixed client label only. Even a session name can contain a secret.
        client = _CLIENTS.get((agent.get('client') or '').removesuffix('-hosted'), 'Agent')
        payload = {'session': event.session, 'kind': event.kind, 'title': f'{client} {_TITLES[event.kind]}'}
        status = web_push.send(target['endpoint'], target['keys'], payload, urgency='high')
        if status in (404, 410):
            # Do not retire a replacement subscribed during the request.
            with remote_controllers.connection() as conn:
                conn.execute('UPDATE controllers SET push = NULL WHERE id = ? AND paired_at = ? AND push = ?',
                             (controller, paired_at, row['push']))
        elif not 200 <= status < 300:
            log.warning('Remote notification refused (HTTP %d)', status)


async def _worker(pending):
    while True:
        notice = await pending.get()
        try:
            await asyncio.to_thread(deliver, notice)
        except Exception:
            # A transport exception can contain the endpoint or response.
            log.warning('Could not deliver a remote notification')
        finally:
            pending.task_done()


async def run(interval: float) -> None:
    monitor = Monitor()
    pending = asyncio.Queue(maxsize=128)
    async with asyncio.TaskGroup() as group:
        group.create_task(_worker(pending))
        while True:
            try:
                for notice in await asyncio.to_thread(monitor.poll):
                    pending.put_nowait(notice)
            except asyncio.QueueFull:
                log.warning('Remote notification queue full')
            except Exception:
                log.warning('Could not prepare remote notifications')
            await asyncio.sleep(interval)
