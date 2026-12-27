"""One device's token use by local date and its recent output rate (ADR 0569)."""

from __future__ import annotations

import asyncio
import sqlite3
import sys
import threading
import time
from collections import Counter, deque
from datetime import date, timedelta

from . import agent_activity, usage_collect
from .page_reading import page_reading
from .redaction import rule_spans
from .sqlite_rows import fetch

DAYS = 30
KEEP_DAYS = 400
POINTS = 15
MIN_SPAN = 10      # seconds a rate's baseline is at least behind
FIELDS = ('new_input', 'cached_input', 'output')


def dates(now: float) -> list[str]:
    today = date.fromtimestamp(now)
    return [(today - timedelta(days=n)).isoformat() for n in reversed(range(DAYS))]


def _add(target: dict, counts: dict) -> None:
    for key in FIELDS:
        target[key] += counts[key]


class Day:
    """One pass over a day's transcripts, including conversations a server served twice."""

    def __init__(self, day: str):
        self.day = day
        self.counted: set[str] = set()
        self.rows: dict[tuple[str, str, str], dict] = {}

    def include(self, path: str, state, session: dict, client: str) -> None:
        usage_collect.note(path, client, session)
        if path in self.counted:
            return
        self.counted.add(path)
        # An unknown workspace counts here but can never match a shared workspace.
        model = state.model
        if not isinstance(model, str) or not 0 < len(model) <= 128 or not model.isprintable() or rule_spans(model):
            model = 'unknown'
        key = (session.get('workspace') or '', client, model)
        _add(self.rows.setdefault(key, dict.fromkeys(FIELDS, 0)), state.day_tokens(self.day))

    def clients(self) -> list[dict]:
        grouped = {}
        for (_, client, _), counts in self.rows.items():
            _add(grouped.setdefault(client, dict.fromkeys(FIELDS, 0)), counts)
        return [{'client': client, **counts} for client, counts in sorted(grouped.items())]

    def save(self, now: float) -> None:
        rows = [(self.day, *key, *(counts[k] for k in FIELDS), now)
                for key, counts in self.rows.items() if any(counts.values())]
        if rows:
            with agent_activity.connection() as conn, conn:
                conn.executemany("""
                    INSERT INTO token_days (day, workspace, client, model, new_input, cached_input, output, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(day, workspace, client, model) DO UPDATE SET
                        new_input = MAX(new_input, excluded.new_input),
                        cached_input = MAX(cached_input, excluded.cached_input),
                        output = MAX(output, excluded.output),
                        updated_at = MAX(updated_at, excluded.updated_at)
                    WHERE excluded.new_input > new_input OR excluded.cached_input > cached_input OR excluded.output > output
                """, rows)

    def record(self, now: float, agents: list[dict]) -> None:
        output = Counter()
        for (workspace, _, _), counts in self.rows.items():
            output[workspace] += counts['output']
        working = Counter(a.get('workspace') or '' for a in agents if a['state'] == 'working')
        rates.sample(now, output, working)
        try:
            self.save(now)
        except (OSError, sqlite3.Error, OverflowError) as error:
            # A busy store must not take away the agents or their prompt controls.
            print(f'[imprint] could not save token use: {type(error).__name__}', file=sys.stderr)


class Rates:
    """Short, synchronized samples across all workspaces. Keep only the last point per minute."""

    def __init__(self):
        self.lock = threading.Lock()
        self.samples = deque()
        self.points = deque(maxlen=POINTS)

    def sample(self, now: float, output: dict, working: dict) -> None:
        with self.lock:
            if self.samples and now < self.samples[-1][0]:
                return  # an earlier Live read finished later
            if self.samples and date.fromtimestamp(now) != date.fromtimestamp(self.samples[-1][0]):
                self.samples.clear()
            while self.samples and now - self.samples[0][0] > 120:
                self.samples.popleft()
            if self.samples and int(now) == int(self.samples[-1][0]):
                self.samples.pop()
            speed = {}
            # A baseline under ten seconds old would turn one burst into a spike.
            if baselines := [s for s in self.samples if now - s[0] >= MIN_SPAN]:
                then, before, _ = min(baselines, key=lambda s: abs(now - s[0] - 60))
                for workspace, total in output.items():
                    speed[workspace] = max(0, total - before.get(workspace, 0)) / (now - then)
            self.samples.append((now, output, working))
            if self.points and now // 60 == self.points[-1][0] // 60:
                self.points.pop()
            self.points.append((now, speed))

    def recent(self, now: float) -> bool:
        with self.lock:
            return bool(self.samples and 0 <= now - self.samples[-1][0] < 15
                        and date.fromtimestamp(now) == date.fromtimestamp(self.samples[-1][0]))

    def report(self, now: float, workspaces: frozenset | None) -> dict:
        def total(values):
            return sum(value for workspace, value in values.items() if workspaces is None or workspace in workspaces)

        with self.lock:
            series = [[at, total(speed)] for at, speed in self.points if now - at < POINTS * 60]
            fresh = (self.samples and now - self.samples[-1][0] <= 120
                     and date.fromtimestamp(now) == date.fromtimestamp(self.samples[-1][0]))
            return {'output_per_s': series[-1][1] if fresh else 0,
                    'agents': total(self.samples[-1][2]) if fresh else 0, 'series': series}


rates = Rates()


def meter(now: float) -> None:
    """Close each missed date once, including yesterday after midnight.

    Only this worker advances the marker. Live can write today before a
    first seed or a catch-up finishes, and an empty seed has no rows.
    """
    from . import agents_live
    if not rates.recent(now):
        agents_live.meter_today(now)
    days = dates(now)
    with page_reading(), agent_activity.connection() as conn:
        last = fetch(conn, 'SELECT day FROM token_meter')
    previous = last[0]['day'] if last else days[0]
    if previous != days[-1]:
        missed = [day for day in days[:-1] if day >= previous]
        for day in agents_live.past_days(missed, now):
            day.save(now)
        cutoff = (date.fromtimestamp(now) - timedelta(days=KEEP_DAYS)).isoformat()
        with agent_activity.connection() as conn, conn:
            conn.execute('DELETE FROM token_days WHERE day < ?', (cutoff,))
            conn.execute('INSERT OR REPLACE INTO token_meter (id, day) VALUES (1, ?)', (days[-1],))


async def run() -> None:
    from . import task_usage
    while True:
        try:
            await asyncio.to_thread(meter, time.time())
        except Exception as error:  # Retry the unfinished pass next minute.
            print(f'[imprint] token meter failed: {type(error).__name__}', file=sys.stderr, flush=True)
        try:
            await asyncio.to_thread(task_usage.meter)
        except Exception as error:  # noqa: BLE001 - nothing was saved of what failed, so the next pass reads it again
            print(f'[imprint] token attribution failed: {type(error).__name__}', file=sys.stderr, flush=True)
        await asyncio.sleep(60)


def read(now: float, workspaces: frozenset | None = None) -> list[dict]:
    """Take a snapshot before waiting for a send lock. None means this device alone."""
    days = dates(now)
    query = 'SELECT day, workspace, client, model, new_input, cached_input, output FROM token_days WHERE day BETWEEN ? AND ?'
    params = [days[0], days[-1]]
    if workspaces is not None:
        if not workspaces:
            return []
        query += f" AND workspace IN ({','.join('?' * len(workspaces))})"
        params.extend(workspaces)
    with page_reading(), agent_activity.connection() as conn:
        return fetch(conn, query, params)


def report(rows: list[dict], now: float, workspaces: frozenset | None = None) -> dict:
    week = dates(now)[-7]
    days, models = {}, {}
    for row in rows:
        if workspaces is not None and row['workspace'] not in workspaces:
            continue
        clients = days.setdefault(row['day'], {})
        _add(clients.setdefault(row['client'], dict.fromkeys(FIELDS, 0)), row)
        if row['day'] >= week:
            _add(models.setdefault(row['model'], dict.fromkeys(FIELDS, 0)), row)
    return {'days': days, 'models': models, 'rate': rates.report(now, workspaces)}


def _number(value, *, integer=False) -> bool:
    # Plain, finite, non-negative JSON numbers within the dashboard's exact integer range.
    return (type(value) is int or (not integer and type(value) is float)) and 0 <= value <= 2**53 - 1


def _groups(value, names: set[str]) -> dict:
    groups = {}
    if isinstance(value, dict):
        for name, counts in value.items():
            if (isinstance(name, str) and 0 < len(name) <= 128 and name.isprintable()
                    and (name in names or len(names) < 50)
                    and isinstance(counts, dict) and all(_number(counts.get(k), integer=True) for k in FIELDS)):
                names.add(name)
                groups[name] = {k: counts[k] for k in FIELDS}
                if len(groups) == 50:
                    break
    return groups


def idle() -> dict:
    return {'output_per_s': 0, 'agents': 0, 'series': []}


def validated(value, now: float) -> dict:
    """Only fields understood on both devices, also for Ranyar's read/live."""
    value = value if isinstance(value, dict) else {}
    days = {}
    supplied = value.get('days')
    if isinstance(supplied, dict):
        names = set()
        for day in reversed(dates(now)):
            if clients := _groups(supplied.get(day), names):
                days[day] = clients
    rate = idle()
    offered = value.get('rate')
    if isinstance(offered, dict):
        if _number(offered.get('output_per_s')):
            rate['output_per_s'] = offered['output_per_s']
        if _number(offered.get('agents'), integer=True):
            rate['agents'] = offered['agents']
        series = offered.get('series')
        if isinstance(series, list):
            rate['series'] = [p for p in series[-POINTS:] if isinstance(p, list) and len(p) == 2 and all(map(_number, p))]
    return {'days': days, 'models': _groups(value.get('models'), set()), 'rate': rate}


def dashboard(now: float, peers: list[dict]) -> dict:
    """The local calendar defines today and the last seven dates across devices."""
    from .agents_live import REPORT_FRESH
    from .device import device_name
    days = dates(now)
    devices = [dict(fingerprint=None, name=device_name(), here=True, online=True, report_at=now,
                    **report(read(now), now))]
    for peer in peers:
        fingerprint = peer.get('fingerprint')
        if not isinstance(fingerprint, str) or not fingerprint:
            continue
        name = peer.get('name')
        at = peer.get('report_at')
        at = at if _number(at) else None
        pushed = peer.get('report')
        online = bool(peer.get('online') and isinstance(pushed, dict) and at is not None and 0 <= now - at < REPORT_FRESH)
        sent = pushed.get('tokens') if isinstance(pushed, dict) else peer.get('last_tokens')
        tokens = validated(sent, now)
        if not online:
            tokens['rate'] = idle()
        entry = dict(fingerprint=fingerprint, name=name[:128] if isinstance(name, str) and name else fingerprint,
                     here=False, online=online, report_at=at, **tokens)
        if online and sent is None:  # an older release reports without token numbers: none to show, not zeros
            entry['unreported'] = True
        devices.append(entry)

    today, week = dict.fromkeys(FIELDS, 0), dict.fromkeys(FIELDS, 0)
    rate = {'output_per_s': 0, 'agents': 0}
    for device in devices:
        for day in days[-7:]:
            for counts in device['days'].get(day, {}).values():
                _add(week, counts)
                if day == days[-1]:
                    _add(today, counts)
        for key in rate:
            rate[key] += device['rate'][key]
    return {'now': now, 'days': days, 'devices': devices, 'totals': {'today': today, 'week': week, 'rate': rate}}
