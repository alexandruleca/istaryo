"""Chaquopy entry points. Only the unlocked Activity opens a dashboard.

The foreground service and periodic worker share one sync owner. Neither
needs a WebView, a dashboard credential or an agent-action endpoint. The
recorder service and the alarm receivers call in here too (ADRs 0523, 0524).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import sqlite3
import threading
import time

import satellite_webm


def setup(files_dir, keys, host=None, zone='', device_name=''):
    # Set these before importing even the config module. The phone cannot
    # transcribe: its recordings travel to a paired device that does (ADR 0514).
    os.environ.update(IMPRINT_DATA_DIR=os.path.join(files_dir, 'istaryo'), IMPRINT_DEVICE_NAME=str(device_name or ''),
                      IMPRINT_SYNC_SATELLITE='1', IMPRINT_SYNC_RECORDINGS='1', USER='android', HOME=files_dir)
    from imprint import sync_pairs
    sync_pairs.set_secret_store(keys)
    if host is not None:
        from imprint import schedule
        schedule.attach(_Alarms(host))
    if zone:
        set_zone(zone)
    finish_orphans()


def set_name(name):
    """The name this device has in Android's settings now, which every sync
    says to the paired devices (ADR 0624)."""
    os.environ['IMPRINT_DEVICE_NAME'] = str(name or '')


_push = {}


def set_push(subscription):
    """This phone's Web Push subscription as JSON, or None to withdraw it
    (ADR 0513). Every exchange offers the current one; a change while this
    process runs asks the pairs for an exchange now."""
    from imprint import sync_pairs
    value = json.loads(subscription) if subscription else None
    changed = 'value' in _push and _push['value'] != value
    sync_pairs.set_push_subscription(value)
    _push['value'] = value
    if changed:
        sync_pairs.request_exchange()


def push_host():
    """Where push messages for this phone go, for the Settings page."""
    from urllib.parse import urlsplit
    value = _push.get('value')
    return urlsplit(value['endpoint']).netloc if value else None


def update_channel():
    from imprint.config_schema import resolve
    return resolve('update.channel')[0]


class Sync:
    def __init__(self):
        self.lock = threading.Lock()
        self.users = set()
        self.thread = None

    def _run(self):
        async def watch():
            from imprint import sync_pairs, live_link
            import satellite_home, satellite_outbox
            self.loop = asyncio.get_running_loop()
            self.stop = asyncio.Event()
            self.ready.set()
            # This device never hosts agents or inspects local clients.
            async with asyncio.TaskGroup() as group:
                links = group.create_task(live_link.run(report=lambda: {'agents': []}))
                pairs = group.create_task(sync_pairs.run())
                shares = group.create_task(satellite_home.deliver_forever())
                messages = group.create_task(satellite_outbox.deliver_forever())
                await self.stop.wait()
                links.cancel()
                pairs.cancel()
                shares.cancel()
                messages.cancel()
        asyncio.run(watch())

    def acquire(self, owner):
        from imprint import sync_pairs
        import satellite_home
        with self.lock:
            if not self.thread or not self.thread.is_alive():
                satellite_home.opening()
                self.ready = threading.Event()
                self.thread = threading.Thread(target=self._run, daemon=True, name='paired-sync')
                self.thread.start()
                if not self.ready.wait(10):
                    raise RuntimeError('Could not start sync')
            self.users.add(owner)
            return sync_pairs.request_exchange()

    def release(self, owner):
        with self.lock:
            self.users.discard(owner)
            if not self.users and self.thread and self.thread.is_alive():
                self.loop.call_soon_threadsafe(self.stop.set)
                self.thread.join()


_sync = Sync()


def foreground(active, owner='service'):
    """Sync, and the live links with it, while ``owner`` shows: Ranyar itself
    ('service') or Echo's window over other apps ('echo')."""
    if active:
        _sync.acquire(owner)
    else:
        _sync.release(owner)


def periodic(seconds=120):
    """Give the laptop time to join its room, even if it just checked.
    Whether every active pair finished an exchange that began after the
    call: the worker that sends a stopped recording or a reminder marked
    done tries again later when one did not, say while the network was down.
    A message that waits for its laptop gets a moment for its link (ADR 0669)."""
    from imprint import sync_pairs
    import satellite_outbox
    owner = object()  # A retry may start while an earlier run still waits.
    try:
        start = _sync.acquire(owner)
        until = time.monotonic() + float(seconds)
        linked = time.monotonic() + 20
        while time.monotonic() < until:
            exchanged = all((pair.get('last_exchange_began') or 0) >= start
                            for pair in sync_pairs.pairs() if pair['enabled'] and pair['state'] == 'active')
            if exchanged and (time.monotonic() > linked or not satellite_outbox.due()):
                return True
            time.sleep(2)
        return False
    finally:
        _sync.release(owner)


# ── Recordings (ADRs 0514, 0523) ─────────────────────────────

def begin_recording(title, consent):
    """A new recording, whose audio the native recorder writes straight into
    its folder: JSON with its id, the audio's path and the size limit."""
    from imprint import recordings
    from imprint.config_schema import resolve
    meta = recordings.start(str(title or ''), others=False, consent=consent is True)
    return json.dumps({'id': meta['id'], 'path': str(recordings.root() / meta['id'] / 'audio.webm'),
                       'limit': int(resolve('audio.max_file_size_mb')[0]) * 1024 * 1024})


def _finish_recording(meta, seconds):
    from imprint import recordings
    if meta['status'] == 'recording':
        # stop makes the audio visible to sync, including exchanges already running.
        satellite_webm.index(recordings.root() / meta['id'] / 'audio.webm')
    return recordings.stop(meta['id'], seconds)


def end_recording(recording_id, seconds):
    """Stop a recording the native recorder finished: it names the paired
    device that transcribes it and waits for sync to carry it there. A
    recording that holds no audio is removed."""
    from imprint import recordings, sync_pairs
    meta = recordings.get(str(recording_id))
    if not meta['audio_bytes']:
        _discard(meta['id'])
        return json.dumps({'error': 'Nothing was recorded. Check that Ranyar may use the microphone.'})
    meta = _finish_recording(meta, float(seconds))
    sync_pairs.request_exchange()
    return json.dumps({'id': meta['id'], 'status': meta['status'], 'transcribe_on': meta.get('transcribe_on')})


def _discard(recording_id):
    """Remove a recording that never held audio. It was never listed to a
    paired device, so no deletion needs to travel, and the phone holds none
    of the memories ``recordings.delete`` would remove."""
    import shutil
    from imprint import recordings
    shutil.rmtree(recordings.root() / recording_id, ignore_errors=True)


def finish_orphans():
    """Stop recordings whose recorder ended with the app's process, keeping
    the audio written until then. Called once when the process starts, so no
    recorder of this process is running yet."""
    from imprint import recordings
    for meta in recordings.list_all():
        if meta['status'] != 'recording':
            continue
        audio = recordings.root() / meta['id'] / 'audio.webm'
        if not meta['audio_bytes']:
            _discard(meta['id'])
            continue
        _finish_recording(meta, max(0.0, audio.stat().st_mtime - meta['started_at']))


# ── Reminders (ADRs 0515, 0524) ──────────────────────────────

class _Alarms:
    """Android's exact alarm stands in for the API process's scheduler
    thread: any change, a synced one included, asks the host to read the
    schedule again, on a thread of its own."""

    def __init__(self, host):
        self.host = host

    def poke(self):
        self.host.changed()

    def stop(self):
        pass


def _zone_path():
    from imprint import config
    return config.get_data_dir() / 'phone-zone.txt'


def set_zone(zone):
    """The phone's time zone, at each start and when Android says it changed.
    Alerts are described in it, and reminders repeating at a time of day in
    the zone the phone left move to its clock (ADR 0589). The zone is kept in
    a file, so a change while no process ran is noticed at the next start."""
    from imprint import schedule, sync_pairs
    zone = str(zone)
    os.environ['TZ'] = zone
    if hasattr(time, 'tzset'):
        time.tzset()
    schedule.forget_local_zone()
    if schedule.local_zone_name() != zone:
        return  # a zone the schedule cannot name, such as GMT+02:00: reminders keep theirs
    path = _zone_path()
    try:
        left = path.read_text(encoding='utf-8').strip() if path.exists() else ''
        if left == zone:
            return
        moved = schedule.move_reminders(left, zone) if left else 0
        path.parent.mkdir(parents=True, exist_ok=True)
        staged = path.with_suffix('.tmp')
        staged.write_text(zone, encoding='utf-8')
        staged.replace(path)
    except (OSError, sqlite3.Error) as error:
        # The app still opens; the old zone stays on file, so the next start tries again.
        logging.warning('Reminders could not follow the time zone (%s)', type(error).__name__)
        return
    if moved:
        sync_pairs.request_exchange()


# Alerts the phone notifies: a job alerts only where it runs (ADR 0515).
_NOTIFIED_KINDS = ('reminder', 'timer', 'prompt')
_shown_lock = threading.Lock()


def _shown_path():
    from imprint import config
    return config.get_data_dir() / 'phone-alerts.json'


def _read_shown():
    """Each alert's id and the ring its notification was last posted for."""
    try:
        return json.loads(_shown_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _write_shown(shown):
    path = _shown_path()
    staged = path.with_suffix('.tmp')
    staged.write_text(json.dumps(shown), encoding='utf-8')
    staged.replace(path)


def alarms(fire=False):
    """What the phone shows and when it wakes next, as JSON (ADR 0524).

    With ``fire``, what is due fires first, as the scheduler thread fires it
    on a laptop. ``next`` is the time in milliseconds for the one exact alarm,
    or null. ``alerts`` are those waiting for the person; ``new`` is true for
    one whose notification was not yet posted at its current ``ring``. It
    stays new until the app reports it posted with ``alerts_shown``, so one
    the process ended before posting, or whose post failed, is posted at the
    next read."""
    from imprint import schedule
    zone = schedule.local_zone_name()
    if fire:
        schedule.run_due(schedule.default_act())
    with _shown_lock:
        shown = _read_shown()
        listed = []
        for alert in schedule.alerts():
            if alert['kind'] not in _NOTIFIED_KINDS:
                continue
            if alert['kind'] == 'prompt' and not schedule.owns(alert):
                named = alert.get('owner_name') or schedule.owner_name(alert) or 'the device that asked'
                text = f'Answered in chat on {named}'
            else:
                # On the phone's own clock, whatever zone the reminder was made in.
                when = schedule.describe(alert['occurrence_at'], zone)
                text = alert['message'] or ('Was due ' if alert['late'] else 'Due ') + when
            listed.append({'id': alert['id'], 'entry': alert['entry_id'], 'kind': alert['kind'],
                           'title': alert['title'], 'text': text, 'by': alert['agent'], 'snooze': alert['kind'] in ('reminder', 'timer'),
                           'ring': int(alert['ring']), 'new': int(shown.get(alert['id']) or 0) < int(alert['ring'])})
        # An alert no longer waiting is forgotten.
        kept = {alert['id']: shown[alert['id']] for alert in listed if alert['id'] in shown}
        if kept != shown:
            _write_shown(kept)
    upcoming = schedule.next_wake()
    return json.dumps({'next': None if upcoming is None else int(upcoming * 1000), 'alerts': listed})


def alerts_shown(rings):
    """The app posted these alerts' notifications: JSON of each alert's id
    and the ring ``alarms`` listed it at. Each counts as shown up to that
    ring, so it is posted again only when it rings again (ADR 0524)."""
    posted = json.loads(str(rings))
    with _shown_lock:
        shown = _read_shown()
        for alert_id, ring in posted.items():
            shown[str(alert_id)] = max(int(shown.get(str(alert_id)) or 0), int(ring))
        _write_shown(shown)


def alert_action(entry_id, action):
    """Done or snoozed from a notification; the change reaches the other
    devices at the next exchange. An alert already done elsewhere is left."""
    from imprint import schedule, sync_pairs
    try:
        if action == 'done':
            schedule.done(str(entry_id))
        elif action == 'snooze':
            schedule.snooze(str(entry_id), 10)
        else:
            raise ValueError('Unknown alert action')
    except (schedule.ScheduleError, schedule.NotFound):
        pass
    sync_pairs.request_exchange()
    return alarms()


class Pairing:
    """One offer at a time. Display the authenticated peer before consenting."""

    def __init__(self):
        self.state = {}
        self.lock = threading.Lock()
        self.pending = None
        self.decision = threading.Event()
        self.closed = False
        # The session the person confirmed: the page may send its confirm
        # again before its status poll shows the stage after it.
        self.confirmed = None

    def start(self, code):
        from imprint import sync_ws
        target = sync_ws.parse_code(code)
        with self.lock:
            if self.pending or self.closed:
                raise ValueError('Pairing already in progress or dashboard locked')
            self.state = {'stage': 'waiting'}
            self.confirmed = None
            self.decision.clear()
            self.pending = threading.Thread(target=self._join, args=(target,), daemon=True)
            self.pending.start()

    def confirm(self, session):
        with self.lock:
            if not self.closed and session and session == self.confirmed:
                return
            if self.closed or not session or self.state.get('session') != session:
                raise ValueError('That pairing request has expired')
            self.confirmed = session
            self.decision.set()

    def cancel(self):
        with self.lock:
            self.decision.set()
            self.confirmed = None
            if self.pending:
                self.state = {'stage': 'cancelled'}
                if hasattr(self, 'loop') and self.loop.is_running():
                    self.loop.call_soon_threadsafe(self.joining.cancel)

    def _join(self, target):
        try:
            asyncio.run(asyncio.wait_for(self.join(target), timeout=180))
            result = {'stage': 'paired'}
        except asyncio.CancelledError:
            result = {}
        except (RuntimeError, ValueError) as error:
            result = {'stage': 'error', 'error': str(error)}
        except Exception:
            result = {'stage': 'error', 'error': 'Could not pair. Check the connection and use a new code.'}
        with self.lock:
            self.state = result
            self.pending = None

    async def join(self, target):
        from imprint import sync_ws, sync_pairs, live_link
        with self.lock:
            if self.closed or self.decision.is_set():
                raise asyncio.CancelledError
            self.loop = asyncio.get_running_loop()
            self.joining = asyncio.current_task()
        session = sync_ws.receive_session(*target, 'default', sync_ws.SyncPolicy.parse('both'), remember=True)
        async with contextlib.aclosing(session):
            async for event in session:
                kind = event['type']
                if kind == 'session':
                    sid = event['session_id']
                elif kind == 'confirm_push':
                    self.state = {'stage': 'confirm', 'session': sid, 'name': event['hostname'],
                                  'fingerprint': event['fingerprint']}
                    while not self.decision.is_set():
                        await asyncio.sleep(.1)
                    if self.closed or self.state.get('session') != sid:
                        raise asyncio.CancelledError
                    self.state = {'stage': 'connecting'}
                    sync_ws.submit_approval(sid, 'accept')
                elif kind == 'plan' and not (event['pull'] and event['push']):
                    # Stop before receive_session can persist a one-way offer.
                    raise ValueError('Select both directions on the laptop and start a new code.')
                elif kind == 'warning':
                    raise ValueError('Enable automatic sync on the laptop and start a new code.')
                elif kind == 'error':
                    raise ValueError('Pairing failed. Check the code and approve this phone on the laptop.')
                elif kind == 'paired':
                    sync_pairs.request_exchange([event['pair_id']])
                    live_link.recheck()
                    return
        raise ValueError('The laptop did not confirm pairing.')


# What the person confirms on the phone for a paired device's agent (ADR 0252):
# its answer, a message, a Dispatched run's stop, and for a session that
# device hosts, a prompt and the running turn's stop (ADRs 0530, 0539); and a
# new session on a device that lets this phone start one there (ADR 0542).
AGENT_OPS = ('answer', 'message', 'stop', 'prompt', 'cancel', 'start', 'automode', 'copy',  # automode: ADR 0554, copy: ADR 0678
             'connector_change')  # ADR 0702


# What the person writes to an agent, which the laptop may take as their own words (ADR 0629).
WORDS_OPS = ('message', 'prompt')


def confirmed_action(payload, pin_age=None, pin_counts=None):
    """Native-only entry point after a fresh authentication for this payload.
    A message's files come from the page's staged ones, which go now (ADR 0602).
    ``pin_age`` is how long ago the PIN that counts was entered, in ms: a
    message or prompt says so to the laptop, unless it is older than any the
    laptop takes for the person's own words (ADR 0693). Only this says it, so
    what the page wrote under that name goes. ``pin_counts`` is how long the
    person lets a PIN count, in ms. A text whose body has ``waits``, with the
    session's title, waits on the phone when its laptop is out of reach (ADR 0669)."""
    from imprint import live_link, person_words
    import satellite_agents, satellite_outbox, satellite_staged
    request = json.loads(payload)
    op = request['op']
    if op not in AGENT_OPS:
        raise ValueError('Unknown agent action')
    asked = {key: value for key, value in request['body'].items() if key not in ('confirmed', 'waits', 'waited', 'key')}
    waits = request['body'].get('waits')
    longest = person_words.PIN_SECONDS
    age = None if pin_age is None or pin_age > longest * 1000 else pin_age / 1000
    if op in WORDS_OPS and isinstance(waits, dict) and 'staged' not in asked and 'attachments' not in asked:
        try:
            return json.dumps(satellite_outbox.send(op, request['fingerprint'], asked, str(waits.get('title') or '')[:200],
                                                    age, longest if pin_counts is None else pin_counts / 1000))
        except (live_link.LinkError, ValueError) as error:
            return json.dumps({'error': str(error)})
    if op in WORDS_OPS and age is not None:
        asked['confirmed'] = {'pin_age': age}
    try:
        body = satellite_staged.attached(op, asked)
    except ValueError as error:
        return json.dumps({'error': str(error)})
    # A start may wait for that device to start a WSL distribution first, and files for their upload.
    wait = satellite_agents.START_WAIT if op == 'start' else live_link.action_wait(body)
    try:
        return json.dumps(live_link.call(request['fingerprint'], op, body, wait))
    except (live_link.LinkError, TimeoutError) as error:
        return json.dumps({'error': str(error) or 'The laptop did not respond.'})


def dispatcher_change(payload, confirmed):
    """Native-only entry point for a change of a laptop's Dispatcher (ADR 0701).
    ``confirmed``: the person's PIN counts for this payload. Without it, a
    change that takes the PIN is not sent, and the answer says what to ask."""
    import satellite_dispatch
    return satellite_dispatch.change(payload, confirmed)


def artifact_share(payload, confirmed):
    """Native-only entry point for making a Public link (ADR 0711).
    ``confirmed``: the person's PIN counts for this payload. Without it no
    link is made, and the answer says what to ask the PIN for."""
    import satellite_share
    return satellite_share.create(payload, confirmed)


def pin_counts(milliseconds):
    """Native-only: the person chose in Settings how long a PIN counts (ADR 0693)."""
    import satellite_outbox
    satellite_outbox.pin_counts(milliseconds / 1000)


def share(text, seconds=20):
    """The Share target, after the person confirmed: keep the URL or text,
    then run sync for up to ``seconds`` so it can reach the home device.
    JSON with its state: sent, waiting, failed or unconfirmed (ADR 0512)."""
    import satellite_home
    item = satellite_home.share(text)
    owner = object()
    try:
        _sync.acquire(owner)
        item = satellite_home.wait_sent(item['id'], float(seconds))
    except RuntimeError:
        pass  # sync did not start: it waits on the phone for the next one
    finally:
        _sync.release(owner)
    return json.dumps(satellite_home.public(item))


def open_dashboard(assets, cloud=None, real_size=1, model=None):
    from satellite_http import Dashboard
    return Dashboard(assets, Pairing(), cloud, real_size, model)
