"""What each token use, conversation and Task budget of this device is kept
in: ``data/usage.sqlite3`` (ADRs 0661, 0663). Never synced.

- ``files``: how far each transcript was read, and the reader's place in it.
- ``conversations``: who started each, as its client reported it, and
  ``served``: the agent sessions each was in.
- ``increments``: each use once, by the client's identity for it, with the
  Task it was given to. What was observed never changes with a price or a
  Task; only the assignment columns are written again.
- ``budgets``: what the person set for a Task.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config, page_reading
from .sqlite_wal import enable_wal

KEEP_DAYS = 400   # as the daily totals (token_days)
_TIMEOUT = 5      # seconds a connection waits for another's write lock
COUNTS = ('input', 'cache_read', 'cache_write_5m', 'cache_write_1h', 'cache_write', 'output', 'thinking')

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS files (
    path         TEXT PRIMARY KEY,
    client       TEXT NOT NULL,
    conversation TEXT,
    offset       INTEGER NOT NULL,
    state        TEXT NOT NULL,
    read_at      REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
    client    TEXT NOT NULL,
    id        TEXT NOT NULL,
    relation  TEXT,               -- child, fork, or none: the person started it
    parent    TEXT,               -- a child without one: the client did not say whose
    label     TEXT,               -- the sub-agent's type
    plan      TEXT,               -- the subscription the client reports
    session   TEXT,               -- the agent session that serves it (agent_sessions.id)
    workspace TEXT,
    path      TEXT,
    first_at  REAL,
    last_at   REAL,
    PRIMARY KEY (client, id)
);
CREATE INDEX IF NOT EXISTS conversations_by_parent ON conversations (parent);
CREATE INDEX IF NOT EXISTS conversations_by_session ON conversations (session);
CREATE TABLE IF NOT EXISTS served (
    session      TEXT NOT NULL,   -- agent_sessions.id: a conversation has several after reconnects,
    client       TEXT NOT NULL,   -- and one server may have several conversations
    conversation TEXT NOT NULL,
    run          TEXT,            -- the Dispatched run that started the session
    PRIMARY KEY (session, client, conversation)
);
CREATE INDEX IF NOT EXISTS served_by_conversation ON served (client, conversation);
CREATE TABLE IF NOT EXISTS increments (
    client       TEXT NOT NULL,
    id           TEXT NOT NULL,
    at           REAL NOT NULL,
    conversation TEXT NOT NULL,
    model        TEXT,
    provider     TEXT,
    tier         TEXT,             -- served in another way than the standard one
    prompt       INTEGER NOT NULL, -- the tokens given: a price may depend on them
    single       INTEGER NOT NULL, -- 1 for one request, 0 when they are several together
    {', '.join(f'{name} INTEGER NOT NULL' for name in COUNTS)},
    workspace    TEXT,
    task         TEXT,             -- the Board's uid
    role         TEXT,
    run          TEXT,
    why          TEXT,             -- why it has no Task; neither is set until it was looked at
    PRIMARY KEY (client, id)
);
CREATE INDEX IF NOT EXISTS increments_by_conversation ON increments (client, conversation);
CREATE INDEX IF NOT EXISTS increments_by_task ON increments (workspace, task);
CREATE INDEX IF NOT EXISTS increments_by_time ON increments (at);
CREATE INDEX IF NOT EXISTS increments_waiting ON increments (client, conversation) WHERE task IS NULL AND why IS NULL;
CREATE TABLE IF NOT EXISTS budgets (
    workspace TEXT NOT NULL,
    task      TEXT NOT NULL,      -- the Board's uid
    unit      TEXT NOT NULL,      -- tokens, or usd at API prices
    amount    REAL NOT NULL,
    pause     INTEGER NOT NULL,   -- 1: no new Dispatched session at the limit
    warned_at REAL,
    set_at    REAL NOT NULL,
    PRIMARY KEY (workspace, task)
);
CREATE TABLE IF NOT EXISTS passes (
    one INTEGER PRIMARY KEY CHECK (one = 1),
    at  REAL NOT NULL
);
"""

_ready: set[tuple[str, int]] = set()   # the files this process prepared, with their inode


def db_path() -> Path:
    return config.get_data_dir() / 'usage.sqlite3'


def _open(path: Path) -> page_reading.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=_TIMEOUT, factory=page_reading.Connection)
    conn.row_factory = sqlite3.Row
    try:
        known = (str(path), path.stat().st_ino)
        if known not in _ready:
            enable_wal(conn, _TIMEOUT)
            conn.executescript(_SCHEMA)
            _ready.add(known)
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def reading():
    """A connection to read with, or None before anything was recorded."""
    path = db_path()
    if not path.exists():
        yield None
        return
    conn = page_reading.connection(str(path), lambda: _open(path))
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def writing():
    """A connection whose block is one change; an error leaves everything as it was."""
    conn = _open(db_path())
    try:
        conn.execute('BEGIN IMMEDIATE')
        with conn:
            yield conn
    finally:
        conn.close()


def save_file(conn: sqlite3.Connection, path: str, client: str, conversation: str | None, offset: int, state: dict, now: float) -> None:
    conn.execute('INSERT OR REPLACE INTO files (path, client, conversation, offset, state, read_at) VALUES (?, ?, ?, ?, ?, ?)',
                 (path, client, conversation, offset, json.dumps(state), now))


def save_conversation(conn: sqlite3.Connection, client: str, name: str, *, relation: str | None, parent: str | None,
                      label: str | None = None, plan: str | None = None, path: str | None = None) -> None:
    """What is known of a conversation. A parent once reported stays: a later
    line that says less of it does not make it unknown."""
    conn.execute("""
        INSERT INTO conversations (client, id, relation, parent, label, plan, path)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (client, id) DO UPDATE SET
            relation = COALESCE(excluded.relation, relation), parent = COALESCE(excluded.parent, parent),
            label = COALESCE(excluded.label, label), plan = COALESCE(excluded.plan, plan),
            path = COALESCE(excluded.path, path)
    """, (client, name, relation, parent, label, plan, path))


def save_served(conn: sqlite3.Connection, client: str, conversation: str, sessions: dict[str, dict]) -> None:
    """The agent sessions a conversation was seen in; the one started last has it now."""
    latest = max(sessions, key=lambda name: sessions[name]['started_at'])
    conn.execute('UPDATE conversations SET session = ?, workspace = COALESCE(?, workspace) WHERE client = ? AND id = ?',
                 (latest, sessions[latest]['workspace'], client, conversation))
    conn.executemany('INSERT INTO served (session, client, conversation, run) VALUES (?, ?, ?, ?)'
                     ' ON CONFLICT DO UPDATE SET run = COALESCE(excluded.run, run)',
                     [(name, client, conversation, session['run']) for name, session in sessions.items()])


def save_increments(conn: sqlite3.Connection, client: str, found: list[dict]) -> None:
    """Each use once. A reply whose usage is written again as it grows keeps
    its first time and its largest numbers; of a copied history the
    conversation it began in has it, whichever of the two was read first."""
    names = ('id', 'at', 'conversation', 'model', 'provider', 'tier', 'prompt', 'single', *COUNTS)
    grows = ', '.join(f'{name} = MAX({name}, excluded.{name})' for name in ('prompt', *COUNTS) if name != 'cache_write')
    conn.executemany(f"""
        INSERT INTO increments (client, {', '.join(names)}) VALUES (?, {', '.join('?' * len(names))})
        ON CONFLICT (client, id) DO UPDATE SET at = MIN(at, excluded.at), {grows},
            cache_write = CASE WHEN excluded.cache_write_5m + excluded.cache_write_1h > 0 THEN excluded.cache_write
                               ELSE MAX(cache_write, excluded.cache_write) END,
            model = COALESCE(excluded.model, model), tier = COALESCE(excluded.tier, tier),
            conversation = CASE WHEN substr(excluded.id, 1, length(excluded.conversation) + 1) = excluded.conversation || ':'
                                THEN excluded.conversation ELSE conversation END
    """, [(client, *(row[name] if row[name] is not None or name != 'prompt' else 0 for name in names)) for row in found])
    spans: dict[str, list[float]] = {}
    for row in found:
        spans.setdefault(row['conversation'], []).append(row['at'])
    conn.executemany('UPDATE conversations SET first_at = MIN(COALESCE(first_at, ?1), ?1), last_at = MAX(COALESCE(last_at, ?2), ?2)'
                     ' WHERE client = ?3 AND id = ?4', [(min(at), max(at), client, name) for name, at in spans.items()])


def tidy(conn: sqlite3.Connection, now: float) -> None:
    """Forget what is older than the daily totals are kept."""
    before = now - KEEP_DAYS * 86400
    conn.execute('DELETE FROM increments WHERE at < ?', (before,))
    conn.execute('DELETE FROM conversations WHERE last_at < ?', (before,))
    conn.execute('DELETE FROM served WHERE NOT EXISTS (SELECT 1 FROM conversations c'
                 ' WHERE c.client = served.client AND c.id = served.conversation)')
    conn.execute('DELETE FROM files WHERE read_at < ?', (before,))
