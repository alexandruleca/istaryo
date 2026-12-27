"""Read the uses of this device's sessions and of the sub-agents they started
(ADR 0661).

Live already finds each session's transcript. It tells the path here
(:func:`note`, a dictionary write), and the token meter's worker calls
:func:`collect` once a minute, which reads the bytes added since the last
time. How far a file was read is kept in the database with its uses, so a
restart reads none twice.

Sub-agents are found next to their parent, each where its client keeps them:
Claude Code in a folder beside the session's transcript, Codex among the
rollouts of the days, OpenCode in the exports of its database. The place only
says where to look. Whose child it is comes from what the file says.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from . import usage_store
from .sqlite_rows import fetch
from .usage_log import EXPORTED, Reader

CHUNK = 8 * 1024 * 1024      # what is read of a file before its place is saved
PASS = 64 * 1024 * 1024      # and of all files in one pass: a first look at long sessions takes several
KEEP = 3600.0                # a session nobody noted for this long is read no more
REPORTS_CHILDREN = {'claude-code', 'codex', 'opencode'}   # clients that write their sub-agents down

_noted: dict[str, dict] = {}                   # transcript → its client and agent sessions
_told: dict[str, tuple] = {}                   # transcript → its conversation and sessions as last saved
_rollouts: dict[str, dict | None] = {}         # a Codex rollout → whose child its first line says it is
_lock = threading.Lock()                       # of _noted
_passing = threading.RLock()                   # one reader at a time
_ROLLOUT_DAY = re.compile(r'(\d{4})[\\/](\d{2})[\\/](\d{2})[\\/][^\\/]+$')


def note(path: str, client: str, session: dict) -> None:
    """Live matched this transcript to this session."""
    if not session.get('id'):
        return
    try:
        run = (json.loads(session.get('place') or '{}') or {}).get('run')   # as its server recorded it (ADR 0601)
    except (ValueError, AttributeError):
        run = None
    with _lock:
        source = _noted.setdefault(path, {'client': client, 'sessions': {}})
        source['at'] = time.monotonic()
        source['sessions'][session['id']] = {'workspace': session.get('workspace') or None, 'started_at': session.get('started_at') or 0.0,
                                             'run': run if isinstance(run, str) and run else None}


def forget() -> None:
    """Drop what this process remembers (tests)."""
    with _lock:
        _noted.clear()
    _rollouts.clear()
    _told.clear()
    usage_store._ready.clear()


def _size(path: str | Path) -> int:
    try:
        return os.stat(path).st_size
    except OSError:
        return -1


def _first_line(path: Path) -> dict:
    try:
        with open(path, 'rb') as file:
            record = json.loads(file.readline(4 * 1024 * 1024))
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def _claude_children(path: Path) -> list[Path]:
    folder = path.with_suffix('') / 'subagents'
    try:
        return sorted(folder.rglob('agent-*.jsonl')) if folder.is_dir() else []
    except OSError:
        return []


def _codex_children(path: Path, conversations: set[str]) -> list[Path]:
    """The rollouts that say one of ``conversations`` started them, or that
    another session did without saying which: those of the day the session
    began, of yesterday and of today."""
    found = _ROLLOUT_DAY.search(str(path))
    if not found:
        return []
    root, today = path.parents[3], date.today()
    days = {'/'.join(found.groups()), *((today - timedelta(days=n)).strftime('%Y/%m/%d') for n in (0, 1))}
    for day in days:
        try:
            files = list((root / day).glob('*.jsonl'))
        except OSError:
            continue
        for file in files:
            if str(file) not in _rollouts and (first := _first_line(file)):
                reader = Reader('codex')
                reader.feed(first)
                _rollouts[str(file)] = ({'id': reader.conversation, 'parent': reader.parent}
                                        if reader.relation == 'child' and reader.conversation else None)
    children, known, grew = {}, set(conversations), True
    while grew:   # a sub-agent may start others
        grew = False
        for file, child in list(_rollouts.items()):
            if child and file not in children and (child['parent'] in known or child['parent'] is None):
                children[file] = Path(file)
                known.add(child['id'])
                grew = True
    return list(children.values())


def _children(path: str, client: str, conversations: set[str]) -> list[Path]:
    if client == 'claude-code':
        return _claude_children(Path(path))
    if client == 'codex':
        return _codex_children(Path(path), conversations)
    if client == 'opencode':
        try:
            return sorted((Path(path).parent / 'children').glob('*.jsonl'))
        except OSError:
            return []
    return []


def _label(path: Path) -> str | None:
    """The type Claude Code gives a sub-agent, in the file beside its transcript."""
    try:
        meta = json.loads(path.with_suffix('.meta.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    kind = meta.get('agentType') if isinstance(meta, dict) else None
    return kind[:60] if isinstance(kind, str) and kind else None


def _read(path: str, client: str, now: float, *, held: dict | None, noted: bool, budget: int) -> tuple[int, set[str]]:
    """Take up what a file has grown by: how many bytes, and the
    conversations in it."""
    size = _size(path)
    if held and size < held['offset']:
        held = None   # written anew: its uses keep their identity, so none counts twice
    offset = held['offset'] if held else 0
    if size < 0 or size == offset:
        return 0, set()
    reader = Reader(client, json.loads(held['state']) if held else None)
    taken, touched = 0, set()
    while offset < size and taken < budget:
        with open(path, 'rb') as file:
            file.seek(offset)
            data = file.read(min(CHUNK, size - offset))
            end = data.rfind(b'\n')
            while end < 0 and offset + len(data) < size:   # one line longer than a chunk
                more = file.read(CHUNK)
                if not more:
                    break
                data += more
                end = data.rfind(b'\n')
        if end < 0:
            break   # a line still being written
        reader.seen.clear()
        found = reader.lines(data[:end])
        if noted and reader.conversation:
            reader.seen.setdefault(reader.conversation, (reader.relation, reader.parent))
        offset += end + 1
        taken += end + 1
        label = reader.label or (_label(Path(path)) if client == 'claude-code' and not noted else None)
        with usage_store.writing() as conn:
            for name, (relation, parent) in reader.seen.items():
                usage_store.save_conversation(conn, client, name, relation=relation, parent=parent, plan=reader.plan,
                                              label=label if relation == 'child' else None, path=path if name == reader.conversation else None)
            usage_store.save_increments(conn, client, found)
            usage_store.save_file(conn, path, client, reader.conversation, offset, reader.state(), now)
        touched |= reader.seen.keys()
    return taken, touched


def _tell(sources: dict[str, dict], names: dict[str, str | None]) -> set[tuple[str, str]]:
    """Save which agent sessions each conversation was in, where that is news."""
    told = {path: (names[path], tuple(sorted(source['sessions']))) for path, source in sources.items()
            if names.get(path) and source['sessions']}
    news = {path: said for path, said in told.items() if _told.get(path) != said}
    if news:
        with usage_store.writing() as conn:
            for path, (conversation, _) in news.items():
                usage_store.save_served(conn, sources[path]['client'], conversation, sources[path]['sessions'])
        _told.update(news)
    return {(sources[path]['client'], conversation) for path, (conversation, _) in news.items()}


def _pass(sources: dict[str, dict], now: float, budget: int) -> set[tuple[str, str]]:
    """Read these transcripts and their sub-agents'; the conversations that changed."""
    touched: set[tuple[str, str]] = set()
    with usage_store.reading() as conn:
        rows = fetch(conn, 'SELECT * FROM files') if conn else []
    held = {row['path']: row for row in rows}

    def take(path: str, client: str, noted: bool) -> None:
        nonlocal budget
        if budget <= 0:
            return
        try:
            taken, names = _read(path, client, now, held=held.get(path), noted=noted, budget=budget)
        except OSError as error:   # one file must not keep the others from being read
            print(f'[imprint] could not read the token use of a session: {type(error).__name__}', file=sys.stderr)
            return
        budget -= taken
        touched.update((client, name) for name in names)

    for path, source in sources.items():
        take(path, source['client'], True)
    with usage_store.reading() as conn:
        rows = fetch(conn, 'SELECT path, conversation FROM files') if conn else []
    names = {row['path']: row['conversation'] for row in rows}
    touched |= _tell(sources, names)
    done = set(sources)
    codex = {names[path] for path, source in sources.items() if source['client'] == 'codex' and names.get(path)}
    for path, source in sources.items():
        for child in _children(path, source['client'], codex):
            if str(child) not in done:
                done.add(str(child))
                take(str(child), source['client'], False)
    return touched


def collect(now: float | None = None) -> set[tuple[str, str]]:
    """Read what Live's sessions used since the last time."""
    now = time.time() if now is None else now
    with _passing:
        with _lock:
            for path in [path for path, source in _noted.items() if time.monotonic() - source['at'] > KEEP]:
                del _noted[path]
            sources = {path: {**source, 'sessions': dict(source['sessions'])} for path, source in _noted.items()}
        touched = _pass(sources, now, PASS) if sources else set()
        with usage_store.writing() as conn:
            conn.execute('INSERT OR REPLACE INTO passes (one, at) VALUES (1, ?)', (now,))
            usage_store.tidy(conn, now)
    return touched


def refresh(client: str, path: str) -> None:
    """Look at one session's sub-agents now, for a question about them."""
    try:
        with _passing:
            _pass({path: {'client': client, 'sessions': {}}}, time.time(), CHUNK)
    except sqlite3.Error as error:
        print(f'[imprint] could not look for sub-agents: {type(error).__name__}', file=sys.stderr)
