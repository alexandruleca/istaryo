"""Which agents use this Imprint's MCP server, and what they asked of it.

Every client starts its own MCP server process (``python -m imprint``), so a
process is one agent session. It records itself here: the client's name and
version from the MCP handshake, the directory and workspace it serves, and
each tool call with its timing, outcome and a redacted, shortened copy of its
arguments. The dashboard's Agents page reads it (ADR 0117).

The database is per installation (``data/agent_activity.sqlite3``), not per
workspace: one session can switch workspaces. Recording never fails a tool
call; a write that fails is skipped.

A process keeps one connection, shared by its threads (a hosted session's
thread, the dashboard's request threads). Every use of it is a
``with connection() as conn:`` block, which holds a lock from taking the
connection to its last fetch or commit, and ``close()`` takes the same lock:
closing a connection while another thread is inside a call on it crashes the
interpreter.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from . import config, session_env
from .processes import alive, ancestors, is_alive
from .redaction import redact
from .sqlite_rows import fetch
from .sqlite_wal import enable_wal

RETENTION_DAYS = 30
VALUE_CHARS = 160      # each string argument
ARGUMENTS_CHARS = 600  # the whole argument summary
ERROR_CHARS = 300
_TIMEOUT = 2  # seconds a connection waits for another's write lock

_conn: sqlite3.Connection | None = None
_session_id: str | None = None
_client: str | None = None
# Held for every use of _conn and by close(); reentrant, so a block may call
# functions that take it again.
_lock = threading.RLock()
_held = threading.local()   # depth: how many connection() blocks this thread is in


def _db_path() -> Path:
    return config.get_data_dir() / "agent_activity.sqlite3"


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    """The shared connection, for this block only: fetch every row and
    commit inside it, and keep no cursor past it. close() waits for it."""
    with _lock:
        _held.depth = getattr(_held, "depth", 0) + 1
        try:
            yield _connect()
        finally:
            _held.depth -= 1


def _connect() -> sqlite3.Connection:
    """Open the shared connection once; only inside a connection() block."""
    from . import checkout_edits, remote_control
    global _conn
    if not getattr(_held, "depth", 0):
        raise RuntimeError("agent_activity's connection is used only inside `with agent_activity.connection()`")
    if _conn is not None:
        return _conn
    config.get_data_dir().mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_db_path()), check_same_thread=False, timeout=_TIMEOUT)
    conn.row_factory = sqlite3.Row
    enable_wal(conn, _TIMEOUT)  # a first connection may find another creating the file
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS agent_sessions (
            id             TEXT PRIMARY KEY,
            pid            INTEGER NOT NULL,
            client         TEXT,
            client_version TEXT,
            directory      TEXT,
            workspace      TEXT,
            started_at     REAL NOT NULL,
            last_seen      REAL NOT NULL,
            ended_at       REAL
        );
        CREATE INDEX IF NOT EXISTS idx_agent_sessions_seen
            ON agent_sessions(last_seen DESC);

        -- Device totals outlive their sessions. The meter advances even on an empty day (ADR 0569).
        CREATE TABLE IF NOT EXISTS token_days (
            day          TEXT NOT NULL,
            workspace    TEXT NOT NULL,
            client       TEXT NOT NULL,
            model        TEXT NOT NULL,
            new_input    INTEGER NOT NULL,
            cached_input INTEGER NOT NULL,
            output       INTEGER NOT NULL,
            updated_at   REAL NOT NULL,
            PRIMARY KEY (day, workspace, client, model)
        );
        CREATE TABLE IF NOT EXISTS token_meter (
            id  INTEGER PRIMARY KEY CHECK (id = 1),
            day TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agent_calls (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id  TEXT NOT NULL REFERENCES agent_sessions(id) ON DELETE CASCADE,
            tool        TEXT NOT NULL,
            started_at  REAL NOT NULL,
            duration_ms REAL NOT NULL,
            ok          INTEGER NOT NULL,
            error       TEXT,
            arguments   TEXT,
            result_chars INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_agent_calls_session
            ON agent_calls(session_id, id DESC);

        -- Where a client keeps a conversation's transcript, from its hooks (ADR 0233).
        CREATE TABLE IF NOT EXISTS agent_transcripts (
            conversation TEXT PRIMARY KEY,
            client       TEXT,
            cwd          TEXT,
            path         TEXT NOT NULL,
            recorded_at  REAL NOT NULL
        );

        -- The conversation a Claude Code window left for another, and whether the same agent went on (ADR 0699).
        CREATE TABLE IF NOT EXISTS conversation_moves (
            conversation TEXT NOT NULL,
            former       TEXT NOT NULL,
            left_at      REAL NOT NULL,
            same_agent   INTEGER NOT NULL,
            PRIMARY KEY (conversation, former)
        );

        -- The person's messages to an agent session, kept with it on this device (ADR 0245).
        CREATE TABLE IF NOT EXISTS agent_messages (
            id            TEXT PRIMARY KEY,
            board_session TEXT NOT NULL,
            text          TEXT NOT NULL,
            sent_at       REAL NOT NULL,
            state         TEXT NOT NULL DEFAULT 'waiting',
            via           TEXT,
            delivered_at  REAL,
            seen_at       REAL,
            note          TEXT,
            task          TEXT,
            workspace     TEXT,
            inbox_at      REAL,
            files         TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_agent_messages_session
            ON agent_messages(board_session, sent_at);
        """
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(agent_sessions)")}
    for column in ("board_session", "agent_name"):  # The Board's session and the name it chose (ADR 0216).
        if column not in columns:
            conn.execute(f"ALTER TABLE agent_sessions ADD COLUMN {column} TEXT")
    message_columns = {row[1] for row in conn.execute("PRAGMA table_info(agent_messages)")}
    if "inbox_at" not in message_columns:  # When a message went to Claude Code's inbox (ADR 0245).
        conn.execute("ALTER TABLE agent_messages ADD COLUMN inbox_at REAL")
    if "files" not in message_columns:  # What came with a message, and where its agent reads it (ADR 0601).
        conn.execute("ALTER TABLE agent_messages ADD COLUMN files TEXT")
    # A finished session's model and token totals, read once from its transcript (ADR 0233).
    for column, kind in (("model", "TEXT"), ("transcript", "TEXT"), ("tokens_new", "INTEGER"), ("tokens_cached", "INTEGER"),
                         ("tokens_out", "INTEGER"), ("totals_at", "REAL")):
        if column not in columns:
            conn.execute(f"ALTER TABLE agent_sessions ADD COLUMN {column} {kind}")
    # Hosted sessions (ADR 0283): the session Imprint hosts, and the MCP
    # bridge a hosted process started (suppressed on Live so it is not a card).
    for column in ("hosted_id", "hosted_run"):
        if column not in columns:
            conn.execute(f"ALTER TABLE agent_sessions ADD COLUMN {column} TEXT")
    # ADR 0478: the processes above a Grok session's server, one of which its conversation's
    # lease names; and, for a conversation an OpenCode server held, that server's session.
    # ADR 0601: where the session's agent runs, from its own server; none from an earlier
    # release, which would tell a message without its files.
    for column in ("client_pids", "served_by", "place"):
        if column not in columns:
            conn.execute(f"ALTER TABLE agent_sessions ADD COLUMN {column} TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_agent_sessions_served ON agent_sessions(served_by)")
    remote_control.install(conn)
    checkout_edits.install(conn)
    conn.commit()
    _conn = conn
    return conn


def close() -> None:
    """Close the shared connection once no thread is using it; the next use opens it again."""
    global _conn
    with _lock:
        if _conn is not None:
            try:
                _conn.close()
            except sqlite3.Error:
                pass
            _conn = None


def _write(sql: str, params: tuple) -> None:
    try:
        with connection() as conn, conn:
            conn.execute(sql, params)
    except (sqlite3.Error, OSError):
        pass


# ── Recording, in the MCP server process ──────────────────────────────────

def _place() -> str:
    """Where the client of this server runs, for the files sent to it (ADR
    0601): its WSL distribution and home folder, whether the server is in a
    container that the client may be outside of, and its Dispatched run."""
    distro = os.environ.get('IMPRINT_WSL_DISTRO', '').strip()
    return json.dumps({'distro': distro or None, 'home': os.environ.get('IMPRINT_WSL_HOME') if distro else None,
                       'container': _in_container(),
                       'run': os.environ.get('IMPRINT_DISPATCH_RUN') or None})


def _in_container() -> bool:
    return any(map(os.path.exists, ('/.dockerenv', '/run/.containerenv')))


def _forget(before: float) -> None:
    """Forget the sessions last seen, and the transcripts and messages
    recorded, before ``before``. While a message's files are kept (ADR 0601)
    its session stays, by which they are shown, and the running ones; while
    it waits, its conversation's transcript too: they say whom it is for. It
    goes with its files (``message_files.tidy``)."""
    kept = "SELECT board_session FROM agent_messages WHERE files IS NOT NULL"
    waiting = f"{kept} AND state != 'delivered'"
    try:
        with connection() as conn, conn:
            running = _running(conn) if conn.execute(f'{kept} LIMIT 1').fetchone() else ()
            conn.executemany('DELETE FROM agent_sessions WHERE id = ?', [
                (row['id'],) for row in conn.execute(
                    f"SELECT id FROM agent_sessions WHERE last_seen < ? AND 'process:' || id NOT IN ({kept})"
                    f" AND COALESCE(board_session, '') NOT IN ({kept})", (before,)).fetchall()
                if row['id'] not in running])
            conn.execute(f"DELETE FROM agent_transcripts WHERE recorded_at < ? AND 'conversation:' || conversation NOT IN ({waiting})",
                         (before,))
            conn.execute('DELETE FROM agent_messages WHERE sent_at < ? AND files IS NULL', (before,))
            conn.execute('DELETE FROM conversation_moves WHERE left_at < ?', (before,))
    except (sqlite3.Error, OSError):
        pass


def start_session(directory: str | None, workspace: str | None) -> str:
    """Record this process as a session; its client is named at initialize.

    When this process was started by a hosted session
    (``IMPRINT_HOSTED_SESSION``), the run id is kept so Live can hide this
    MCP bridge and show the hosted card instead (ADR 0283).
    """
    from . import remote_control
    global _session_id
    _session_id = uuid.uuid4().hex
    now = time.time()
    hosted_run = (os.environ.get('IMPRINT_HOSTED_SESSION') or '').strip() or None
    # Asking costs a moment, and only Grok's leases name a process.
    above = ','.join(map(str, ancestors())) if session_env.client_name(None) == 'grok' else None
    _forget(now - RETENTION_DAYS * 86400)
    try:
        with connection() as conn, conn:
            conn.execute(
                "INSERT INTO agent_sessions (id, pid, directory, workspace, started_at, last_seen, hosted_run, client_pids, place) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (_session_id, os.getpid(), directory, workspace, now, now, hosted_run, above, _place()),
            )
            if not hosted_run:
                remote_control.start(conn, _session_id, dispatched=bool(os.environ.get('IMPRINT_DISPATCH_RUN')))
    except (sqlite3.Error, OSError):
        pass
    return _session_id


def own_session() -> dict:
    """This process's session as it recorded itself: its client, and where that runs."""
    if _session_id and _db_path().exists():
        with connection() as conn:
            row = conn.execute('SELECT * FROM agent_sessions WHERE id = ?', (_session_id,)).fetchone()
        if row:
            return dict(row)
    return {'client': _client, 'place': _place(), 'hosted_run': os.environ.get('IMPRINT_HOSTED_SESSION') or None}


def name_client(name: str | None, version: str | None) -> None:
    global _client
    _client = (name or "")[:120] or None
    if _session_id:
        _write("UPDATE agent_sessions SET client = ?, client_version = ?, last_seen = ? WHERE id = ?",
               ((name or "")[:120] or None, (version or "")[:60] or None, time.time(), _session_id))


def set_board(board_session: str, name: str | None = None) -> None:
    """Record this process's Board session and, when known, its agent name."""
    from . import remote_control
    from .tasks.sessions import conversation_id
    if not _session_id:
        return
    try:
        with connection() as conn, conn:
            conn.execute("UPDATE agent_sessions SET board_session = ?, agent_name = COALESCE(?, agent_name)"
                         " WHERE id = ? AND ended_at IS NULL", (board_session, name, _session_id))
            conversation = conversation_id(board_session)
            if conversation and conn.execute("SELECT 1 FROM agent_sessions WHERE id = ? AND ended_at IS NULL"
                                             " AND hosted_run IS NULL", (_session_id,)).fetchone():
                remote_control.identify(conn, _session_id, conversation)
    except (sqlite3.Error, OSError):
        pass


def rename(board_session: str, name: str) -> None:
    """Show ``name`` for every session of this Board session."""
    _write("UPDATE agent_sessions SET agent_name = ? WHERE board_session = ?", (name, board_session))


# ── A Claude Code window in its next conversation (ADR 0699) ──────────────

def record_move(former: str, now: str, *, same_agent: bool) -> None:
    """A window went on from the Board session ``former`` as ``now``. Raises when it cannot be written."""
    with connection() as conn, conn:
        conn.execute('INSERT OR REPLACE INTO conversation_moves (conversation, former, left_at, same_agent) VALUES (?, ?, ?, ?)',
                     (now, former, time.time(), int(same_agent)))


def formers(board_session: str) -> dict[str, float]:
    """The Board sessions the agent of ``board_session`` went by before in its
    window, each with the time it left it: what came later under that name is
    not its own, since another window may have opened that conversation again."""
    if not board_session.startswith('conversation:') or not _db_path().exists():
        return {}
    with connection() as conn:
        rows = fetch(conn, 'SELECT * FROM conversation_moves WHERE same_agent')
    return _before(board_session, rows)


def _before(board_session: str, moves: list[dict]) -> dict[str, float]:
    """The sessions that ``moves`` lead from to ``board_session``, and when each was left last."""
    found: dict[str, float] = {}
    waiting = [(board_session, float('inf'))]
    while waiting:
        name, until = waiting.pop()
        for move in moves:
            former, left = move['former'], move['left_at']
            if move['conversation'] == name and left <= until and former != board_session and left > found.get(former, 0):
                found[former] = left
                waiting.append((former, left))
    return found


def earlier_transcripts(board_sessions: list[str]) -> dict[str, list[str]]:
    """Per session, the transcripts of the conversations its window was in
    before, whoever's they are: their tokens were used in it too."""
    if not _db_path().exists():
        return {}
    with connection() as conn:
        moves = fetch(conn, 'SELECT * FROM conversation_moves')
    before = {name: _before(name, moves) for name in board_sessions} if moves else {}
    paths = {f"conversation:{t['conversation']}": t['path'] for t in transcripts(
        [name.partition(':')[2] for name in {former for left in before.values() for former in left}])}
    return {name: [paths[former] for former in left if paths.get(former)] for name, left in before.items() if left}


def others_of(board_session: str) -> bool:
    """Whether another running session than this process's is ``board_session``."""
    with connection() as conn:
        rows = conn.execute('SELECT pid FROM agent_sessions WHERE board_session = ? AND ended_at IS NULL AND id IS NOT ?',
                            (board_session, _session_id)).fetchall()
    return bool(alive(row['pid'] for row in rows))


def move_on(former: str, now: str, *, name: str | None, same_agent: bool, remote_off: bool) -> bool:
    """Put this process's session under ``now``, the conversation its window
    is in after ``former``, with its Remote control, which ``remote_off``
    turns off. With ``same_agent`` what waits for ``former``, and the files it
    announced, are for ``now`` too, unless another running session is
    ``former`` as well: then they may be that one's. Returns whether they
    went along. All of it or nothing: raises when the store cannot be written,
    and may be asked again."""
    from . import remote_control
    from .tasks.sessions import conversation_id
    with connection() as conn, conn:
        conn.execute('BEGIN IMMEDIATE')  # Of two servers of one window, the last to leave takes them along.
        same_agent = same_agent and former != now and not others_of(former)
        conn.execute('UPDATE agent_sessions SET board_session = ?, agent_name = COALESCE(?, CASE WHEN ? THEN agent_name END)'
                     ' WHERE id = ? AND hosted_run IS NULL', (now, name, same_agent or former == now, _session_id))
        if conn.execute('SELECT 1 FROM agent_sessions WHERE id = ? AND hosted_run IS NULL AND ended_at IS NULL', (_session_id,)).fetchone():
            remote_control.identify(conn, _session_id, conversation_id(now))
            if remote_off:
                remote_control.turn_off(conn, _session_id)
        if same_agent:
            conn.execute("UPDATE agent_messages SET board_session = ? WHERE board_session = ? AND state != 'delivered'", (now, former))
            conn.execute('UPDATE OR REPLACE checkout_edits SET session = ? WHERE session = ?', (now, former))
    return same_agent


def record_transcript(conversation: str, client: str | None, cwd: str | None, path: str) -> None:
    """Where a client keeps a conversation's transcript, told by its
    SessionStart or Stop hook (ADR 0233). The first record's time stays: it
    is when the conversation started, which matches a Codex or Cursor
    session to it. An empty path is not known yet (Cursor's sessionStart,
    ADR 0262) and never replaces a known one."""
    _write("INSERT INTO agent_transcripts (conversation, client, cwd, path, recorded_at) VALUES (?, ?, ?, ?, ?)"
           " ON CONFLICT (conversation) DO UPDATE SET path = CASE WHEN excluded.path = '' THEN path ELSE excluded.path END,"
           " client = COALESCE(excluded.client, client), cwd = COALESCE(excluded.cwd, cwd)",
           (conversation[:200], client, cwd, path, time.time()))


def transcripts(conversations: list[str] | None = None, *, since: float | None = None) -> list[dict]:
    """Recorded transcripts: of the given conversations, or recorded since a time."""
    if not _db_path().exists():
        return []
    if conversations is not None and not conversations:
        return []
    try:
        with connection() as conn:
            if conversations is not None:
                return fetch(conn, f"SELECT * FROM agent_transcripts WHERE conversation IN ({','.join('?' * len(conversations))})",
                             conversations)
            else:
                return fetch(conn, "SELECT * FROM agent_transcripts WHERE recorded_at >= ?", (since or 0,))
    except (sqlite3.Error, OSError):
        return []


def connected_sessions(*, seen_since: float | None = None) -> list[dict]:
    """Sessions whose process still runs, and, with ``seen_since``, those
    that ended after it, newest first."""
    if not _db_path().exists():
        return []
    with connection() as conn:
        live = _running(conn)
        rows = fetch(conn, f"SELECT {_SESSION_COLUMNS} FROM agent_sessions s WHERE s.ended_at IS NULL OR s.ended_at >= ?"
                           " ORDER BY s.last_seen DESC", (seen_since if seen_since is not None else time.time() + 1,))
    sessions = [_session(row, live) for row in rows]
    return [s for s in sessions if s["connected"] or (seen_since is not None and s["ended_at"] >= seen_since)]


def current() -> dict:
    """This process's session id (None before start_session) and the client
    that named itself in the handshake."""
    return {"session": _session_id, "client": _client}


def summarize_arguments(arguments: dict | None) -> str:
    """The arguments as compact JSON, each string cut short, then redacted."""
    def short(value):
        if isinstance(value, str):
            return value if len(value) <= VALUE_CHARS else value[:VALUE_CHARS] + "…"
        if isinstance(value, dict):
            return {k: short(v) for k, v in value.items()}
        if isinstance(value, list):
            return [short(v) for v in value[:20]]
        return value
    text = json.dumps(short(arguments or {}), ensure_ascii=False, default=str)
    text = redact(text)
    return text if len(text) <= ARGUMENTS_CHARS else text[:ARGUMENTS_CHARS] + "…"


def record_call(tool: str, started_at: float, duration_ms: float, *, ok: bool,
                error: str | None = None, arguments: dict | None = None,
                result_chars: int | None = None, workspace: str | None = None) -> None:
    from . import remote_control
    if not _session_id:
        return
    try:
        summary = summarize_arguments(arguments)
        error = redact(error)[:ERROR_CHARS] if error else None
    except Exception:  # Redaction must not cost the agent its result.
        summary, error = None, "error" if error else None
    _write(
        "INSERT INTO agent_calls (session_id, tool, started_at, duration_ms, ok, error, arguments, result_chars)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (_session_id, tool, started_at, round(duration_ms, 1), int(ok), error, summary, result_chars),
    )
    try:
        with connection() as conn, conn:
            # A terminal session ended because its process looked gone runs
            # again when it calls. Its switch ended with it (ADR 0527), so it
            # gets one back, off. A hosted session's bridge stays ended, so a
            # late call from it cannot reach the session reopened in its place.
            if conn.execute("UPDATE agent_sessions SET ended_at = NULL"
                            " WHERE id = ? AND ended_at IS NOT NULL AND hosted_run IS NULL", (_session_id,)).rowcount:
                remote_control.revive(conn, _session_id)
            conn.execute("UPDATE agent_sessions SET last_seen = ?, workspace = COALESCE(?, workspace)"
                         " WHERE id = ? AND ended_at IS NULL", (time.time(), workspace, _session_id))
    except (sqlite3.Error, OSError):
        pass


def last_call_at() -> float | None:
    """When any agent on this device last called an Imprint tool (an update
    waits for agents to go quiet, ADR 0175); None when none ever did or the
    record cannot be read."""
    try:
        with connection() as conn:
            row = conn.execute("SELECT MAX(started_at) FROM agent_calls").fetchone()
    except sqlite3.Error:
        return None
    return float(row[0]) if row and row[0] is not None else None


def recent_directories(limit: int = 200) -> list[str]:
    """The folders agent sessions worked in, most recently seen first, each once."""
    try:
        with connection() as conn:
            rows = conn.execute(
                "SELECT directory, MAX(last_seen) AS seen FROM agent_sessions WHERE directory IS NOT NULL "
                "AND directory != '' GROUP BY directory ORDER BY seen DESC LIMIT ?", (limit,)).fetchall()
    except (sqlite3.Error, OSError):
        return []
    return [row['directory'] for row in rows]


def end_session() -> None:
    """Mark the session ended and close the database; later calls do nothing."""
    global _session_id
    if _session_id:
        _write("UPDATE agent_sessions SET ended_at = ? WHERE id = ? AND ended_at IS NULL",
               (time.time(), _session_id))
        _session_id = None
    close()


def end_conversation(conversation: str, *, server: str | None = None) -> None:
    """Retire a switch while its client's MCP server is still running."""
    owner = server or _session_id
    if owner:
        _write("DELETE FROM agent_remote_control WHERE session_id = ? AND conversation = ?", (owner, conversation))
        _write("DELETE FROM checkout_edits WHERE server = ? AND session = ?", (owner, f"conversation:{conversation}"))


def is_hosted(session: dict) -> bool:
    """Whether a session, as recorded or as Live shows it, is one Istaryo
    hosts: its client is named ``<client>-hosted`` (ADRs 0283, 0477)."""
    return bool(session.get('hosted') or session.get('hosted_id')) or str(session.get('client') or '').endswith('-hosted')


def upsert_hosted(session_id: str, *, client: str, pid: int, directory: str | None, workspace: str | None,
                  model: str | None, started_at: float, run_id: str, agent_name: str | None = None,
                  board_session: str | None = None, start_remote: bool = False) -> None:
    """Record or refresh a hosted session for Live and History (ADR 0283).

    The row's id is the hosted session id; ``client`` is ``cursor-hosted`` or
    another of its kind, so History and filters tell it apart from a terminal
    session. Its MCP bridge is a separate row with ``hosted_run`` set.
    """
    from . import remote_control
    now = time.time()
    board = board_session or f'hosted:{session_id}'
    try:
        with connection() as conn, conn:
            existing = conn.execute('SELECT pid, ended_at, hosted_run FROM agent_sessions WHERE id = ?', (session_id,)).fetchone()
            if existing:
                conn.execute(
                    'UPDATE agent_sessions SET pid = ?, directory = ?, workspace = COALESCE(?, workspace), '
                    'last_seen = ?, ended_at = NULL, model = COALESCE(?, model), hosted_id = ?, hosted_run = ?, '
                    'client = ?, board_session = COALESCE(?, board_session), agent_name = COALESCE(?, agent_name) '
                    'WHERE id = ?',
                    (pid, directory, workspace, now, model, session_id, run_id, client, board, agent_name,
                     session_id))
            else:
                conn.execute(
                    'INSERT INTO agent_sessions (id, pid, client, directory, workspace, started_at, last_seen, '
                    'model, board_session, agent_name, hosted_id, hosted_run) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    (session_id, pid, client, directory, workspace, started_at, now, model, board, agent_name,
                     session_id, run_id))
            # Reopen keeps the History id, but starts a fresh switch.
            if not existing or existing['ended_at'] is not None or existing['pid'] != pid or existing['hosted_run'] != run_id:
                conn.execute('DELETE FROM agent_remote_control WHERE session_id = ?', (session_id,))
                remote_control.start(conn, session_id, hosted=True, requested=start_remote)
    except (sqlite3.Error, OSError):
        pass


def end_hosted(session_id: str, *, ended_at: float | None = None) -> None:
    """Mark a hosted session finished so History lists it (ADR 0283)."""
    at = ended_at if ended_at is not None else time.time()
    # Reopen reuses the hosted id. A bridge of the old run must never
    # reach the new run's switch, even if it is still shutting down.
    _write('UPDATE agent_sessions SET ended_at = ?, last_seen = ? WHERE ended_at IS NULL AND'
           ' (id = ? OR hosted_run = (SELECT hosted_run FROM agent_sessions WHERE id = ?))',
           (at, at, session_id, session_id))
    _write('UPDATE agent_sessions SET last_seen = ? WHERE hosted_id = ? OR id = ?', (at, session_id, session_id))


def forget_hosted(session_id: str, run_id: str) -> None:
    """Forget a hosted session whose workspace is being deleted, with the MCP
    bridge it started: its conversation is gone, so History has nothing to show."""
    if not _db_path().exists():
        return
    with connection() as conn, conn:
        conn.execute('DELETE FROM agent_sessions WHERE id = ? OR hosted_run = ?', (session_id, run_id))


def bridge_of(run_id: str) -> dict | None:
    """The MCP bridge session a hosted run started, if any: its Board name."""
    if not run_id or not _db_path().exists():
        return None
    try:
        with connection() as conn:
            row = conn.execute(
                f'SELECT {_SESSION_COLUMNS} FROM agent_sessions s WHERE s.hosted_run = ? AND s.hosted_id IS NULL '
                'ORDER BY s.last_seen DESC LIMIT 1', (run_id,)).fetchone()
    except (sqlite3.Error, OSError):
        return None
    return _session(row) if row else None


# ── Reading, for the dashboard ────────────────────────────────────────────

def _running(conn: sqlite3.Connection) -> set[str]:
    """The sessions whose process runs. One killed with its client never said
    that it ended: it ends here, when it was last seen, so it is looked at
    once and not at every read of a list that only grew."""
    unended = fetch(conn, "SELECT id, pid FROM agent_sessions WHERE ended_at IS NULL")
    pids = alive(row["pid"] for row in unended)
    gone = [(row["id"],) for row in unended if row["pid"] not in pids]
    if gone:
        try:
            conn.executemany("UPDATE agent_sessions SET ended_at = last_seen WHERE id = ? AND ended_at IS NULL", gone)
            conn.commit()
        except sqlite3.Error:
            conn.rollback()  # another process is writing: the next read ends them
    return {row["id"] for row in unended if row["pid"] in pids}


def _session(row: sqlite3.Row | dict, live: set[str] | None = None) -> dict:
    """A session as the dashboard shows it; ``live``: the running ones, when
    the caller has asked for many (``_running``)."""
    session = dict(row)
    session["connected"] = session["ended_at"] is None and (
        is_alive(session["pid"]) if live is None else session["id"] in live)
    if session["ended_at"] is None and not session["connected"]:
        session["ended_at"] = session["last_seen"]
    return session


_SESSION_COLUMNS = """
    s.*,
    (SELECT COUNT(*) FROM agent_calls c WHERE c.session_id = s.id) AS calls,
    (SELECT COUNT(*) FROM agent_calls c WHERE c.session_id = s.id AND c.ok = 0) AS errors,
    (SELECT tool FROM agent_calls c WHERE c.session_id = s.id ORDER BY c.id DESC LIMIT 1) AS last_tool
"""


def _cursor(session: dict) -> str:
    return f"{session['last_seen']!r}|{session['id']}"


def _parse_cursor(cursor: str) -> tuple[float, str]:
    """``<last_seen>|<id>`` from a page's ``next``; ValueError when malformed."""
    seen, sep, sid = cursor.partition("|")
    if not sep or not sid:
        raise ValueError("cursor must be <last_seen>|<id>")
    return float(seen), sid


def save_totals(session_id: str, *, model: str | None, transcript: str | None, tokens: dict | None) -> None:
    """Keep what a finished session's transcript said, so it is read once:
    ``tokens`` None when it has no transcript (ADR 0233)."""
    tokens = tokens or {}
    _write("UPDATE agent_sessions SET model = ?, transcript = ?, tokens_new = ?, tokens_cached = ?, tokens_out = ?,"
           " totals_at = ? WHERE id = ?",
           (model, transcript, tokens.get("new_input"), tokens.get("cached_input"), tokens.get("output"), time.time(),
            session_id))


def set_transcript(session_id: str, transcript: str) -> None:
    """Where a running session's conversation is, so that History finds it
    once the session has ended (ADR 0478)."""
    _write("UPDATE agent_sessions SET transcript = ? WHERE id = ?", (transcript, session_id))


def record_served(session_id: str, server: dict, *, started_at: float, last_seen: float, transcript: str) -> None:
    """A conversation that an OpenCode server's session held and that is over,
    as a session of History's own (ADR 0478). One that was used again since is
    counted anew."""
    end_conversation(session_id, server=server["id"])
    _write("INSERT INTO agent_sessions (id, pid, client, client_version, directory, workspace, started_at, last_seen, ended_at,"
           " transcript, served_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET last_seen = excluded.last_seen,"
           " ended_at = excluded.ended_at, transcript = excluded.transcript, served_by = excluded.served_by, totals_at = NULL"
           " WHERE excluded.last_seen > last_seen + 1",
           (session_id, server["pid"], server["client"], server.get("client_version"), server.get("directory"), server.get("workspace"),
            started_at, last_seen, last_seen, transcript, server["id"]))


def unsettled() -> list[dict]:
    """The sessions whose conversations History may not know of yet:
    OpenCode's servers, and Grok's whose conversation was never found. Not
    the server inside a hosted session, which Istaryo records itself."""
    if not _db_path().exists():
        return []
    with connection() as conn:
        live = _running(conn)
        rows = fetch(conn, f"SELECT {_SESSION_COLUMNS} FROM agent_sessions s WHERE s.served_by IS NULL AND s.totals_at IS NULL"
                           " AND s.hosted_run IS NULL AND s.hosted_id IS NULL"
                           " AND (s.client = 'opencode' OR s.client = 'grok' AND s.transcript IS NULL)")
    return [_session(row, live) for row in rows]


def _project_directories(project: str) -> list[str]:
    """The recorded folders whose project, as the Board names it, is ``project``."""
    from .agents_live import _project
    with connection() as conn:
        rows = conn.execute("SELECT DISTINCT directory FROM agent_sessions WHERE directory IS NOT NULL").fetchall()
    return [row["directory"] for row in rows if _project(row["directory"]) == project]


def options() -> dict:
    """What History's project and agent filters offer."""
    if not _db_path().exists():
        return {"projects": [], "agents": []}
    from .agents_live import _project
    with connection() as conn:
        folders = [row["directory"] for row in conn.execute("SELECT DISTINCT directory FROM agent_sessions WHERE directory IS NOT NULL")]
        agents = [row["agent_name"] for row in conn.execute(
            "SELECT DISTINCT agent_name FROM agent_sessions WHERE agent_name IS NOT NULL ORDER BY agent_name")]
    return {"projects": sorted({p for p in map(_project, folders) if p}), "agents": agents}


# A session shorter than this that called nothing and has no agent name is
# a process that started Imprint's server and left (a hook, a CLI check).
BRIEF_SECONDS = 60


def _filters(client: str | None, query: str | None, project: str | None = None, agent: str | None = None,
             substantial: bool = False) -> tuple[str, list]:
    """SQL conditions for a client name (as ``clients`` names it), a project,
    an agent's name and a case-insensitive substring of the folder,
    workspace or client; ``substantial`` leaves out brief, empty sessions
    (no call, no agent name, under :data:`BRIEF_SECONDS`)."""
    sql, params = "", []
    if substantial:
        # Hosted sessions (ADR 0283), OpenCode's conversations and Grok sessions with one (ADR 0478) are
        # never brief empty MCP probes.
        sql += (" AND (EXISTS (SELECT 1 FROM agent_calls c WHERE c.session_id = s.id)"
                " OR s.agent_name IS NOT NULL OR s.hosted_id IS NOT NULL OR s.served_by IS NOT NULL"
                " OR (s.client = 'grok' AND s.transcript IS NOT NULL) OR s.last_seen - s.started_at >= ?)")
        params.append(BRIEF_SECONDS)
    if project:
        folders = _project_directories(project)
        sql += f" AND s.directory IN ({','.join('?' * len(folders))})" if folders else " AND 0"
        params += folders
    if agent:
        sql += " AND s.agent_name = ?"
        params.append(agent)
    if client:
        sql += " AND COALESCE(s.client, 'Unknown client') = ?"
        params.append(client)
    if query and query.strip():
        like = "%" + query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        sql += (" AND (s.directory LIKE ? ESCAPE '\\' OR s.workspace LIKE ? ESCAPE '\\'"
                " OR COALESCE(s.client, 'Unknown client') LIKE ? ESCAPE '\\')")
        params += [like, like, like]
    return sql, params


def page_sessions(limit: int = 50, before: str | None = None, *, client: str | None = None,
                  query: str | None = None, project: str | None = None, agent: str | None = None,
                  substantial: bool = False) -> dict:
    """One page of the session history (ADR 0151).

    ``running`` holds every connected session, on the first page only, so
    they stay at the top whatever the history holds. ``sessions`` holds the
    others, most recently active first, ordered by ``(last_seen, id)``; a
    finished session's ``last_seen`` no longer changes, so ``next`` (pass
    it back as ``before``) resumes exactly where the page ended even while
    new sessions arrive. ``total`` counts the history that matches.
    ``substantial`` leaves brief, empty sessions out of the history, not
    out of ``running``.
    """
    empty = {"running": [], "sessions": [], "next": None, "total": 0}
    if not _db_path().exists():
        return empty
    # A session that just started has called nothing yet: running ones show whatever they hold.
    open_where, open_params = _filters(client, query, project, agent)
    where, params = _filters(client, query, project, agent, substantial)
    cursor = _parse_cursor(before) if before else None
    limit = max(1, min(limit, 500))
    # MCP bridges of hosted sessions are not History rows of their own (ADR 0283).
    bridge = " AND (s.hosted_run IS NULL OR s.hosted_id IS NOT NULL)"
    # Nor is an OpenCode server whose conversations have rows and that called nothing (ADR 0478).
    bridge += (" AND (s.ended_at IS NULL OR NOT EXISTS (SELECT 1 FROM agent_sessions o WHERE o.served_by = s.id)"
               " OR EXISTS (SELECT 1 FROM agent_calls c WHERE c.session_id = s.id))")
    with connection() as conn:
        alive_now = _running(conn)
        open_rows = conn.execute(
            f"SELECT {_SESSION_COLUMNS} FROM agent_sessions s WHERE s.ended_at IS NULL{bridge}{open_where}"
            " ORDER BY s.last_seen DESC, s.id DESC", open_params).fetchall()
        running = [s for s in (_session(row, alive_now) for row in open_rows) if s["connected"]]
        live = [s["id"] for s in running]
        not_live = f" AND s.id NOT IN ({','.join('?' * len(live))})" if live else ""
        total = conn.execute(f"SELECT COUNT(*) FROM agent_sessions s WHERE 1=1{bridge}{where}{not_live}",
                             [*params, *live]).fetchone()[0]
        page_sql = f"SELECT {_SESSION_COLUMNS} FROM agent_sessions s WHERE 1=1{bridge}{where}{not_live}"
        page_params = [*params, *live]
        if cursor:
            seen, sid = cursor
            page_sql += " AND (s.last_seen < ? OR (s.last_seen = ? AND s.id < ?))"
            page_params += [seen, seen, sid]
        rows = conn.execute(page_sql + " ORDER BY s.last_seen DESC, s.id DESC LIMIT ?",
                            [*page_params, limit + 1]).fetchall()
    sessions = [_session(row, alive_now) for row in rows[:limit]]
    return {
        "running": [] if before else running,
        "sessions": sessions,
        "next": _cursor(sessions[-1]) if len(rows) > limit else None,
        "total": total,
    }


def client_totals() -> list[dict]:
    """Every session totalled by client: sessions, connected, calls, errors
    and last activity, the clients with connected sessions first."""
    if not _db_path().exists():
        return []
    with connection() as conn:
        live = _running(conn)
        rows = fetch(
            conn, """
            SELECT s.id, COALESCE(s.client, 'Unknown client') AS client, s.last_seen,
                   COALESCE(c.calls, 0) AS calls, COALESCE(c.errors, 0) AS errors
            FROM agent_sessions s
            LEFT JOIN (SELECT session_id, COUNT(*) AS calls, SUM(ok = 0) AS errors
                       FROM agent_calls GROUP BY session_id) c ON c.session_id = s.id
            """)
    return clients([{**dict(row), "connected": row["id"] in live} for row in rows])


def get_session(session_id: str) -> dict | None:
    if not _db_path().exists():
        return None
    with connection() as conn:
        row = conn.execute(f"SELECT {_SESSION_COLUMNS} FROM agent_sessions s WHERE s.id = ?", (session_id,)).fetchone()
    return _session(row) if row else None


# Terminal sessions: not one that Istaryo hosts, nor the MCP server inside one.
_TERMINAL = "s.hosted_id IS NULL AND s.hosted_run IS NULL AND COALESCE(s.client, '') NOT LIKE '%-hosted'"


def terminal_folders() -> list[str]:
    """The folders terminal sessions are recorded in, as they were given."""
    if not _db_path().exists():
        return []
    with connection() as conn:
        return [row["directory"] for row in fetch(
            conn, f"SELECT DISTINCT s.directory FROM agent_sessions s WHERE s.directory IS NOT NULL AND {_TERMINAL}")]


def terminal_sessions(*, folders: list[str] | None = None, conversation: str | None = None, limit: int = 100) -> list[dict]:
    """Terminal sessions recorded in one of ``folders``, or that held the
    client's ``conversation``: running ones first, then the last to end."""
    if not _db_path().exists():
        return []
    if conversation is not None:
        # Its transcript is named after it (``hosted.sessions.CONVERSATION_FILES``).
        name = conversation.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where, params = "(s.board_session = ? OR s.transcript LIKE ? ESCAPE '\\')", [f"conversation:{conversation}", f"%{name}.jsonl"]
    else:
        where, params = f"s.directory IN ({','.join('?' * len(folders or []))})", list(folders or [])
    with connection() as conn:
        live = _running(conn)
        rows = fetch(conn, f"SELECT {_SESSION_COLUMNS} FROM agent_sessions s WHERE {where} AND {_TERMINAL}"
                           " ORDER BY s.ended_at IS NOT NULL, s.ended_at DESC, s.last_seen DESC LIMIT ?", (*params, limit))
    return [_session(row, live) for row in rows]


def session_calls(session_id: str, limit: int = 200, before: int | None = None) -> list[dict]:
    """A session's calls, newest first; ``before`` pages back by call id."""
    if not _db_path().exists():
        return []
    sql = "SELECT * FROM agent_calls WHERE session_id = ?"
    params: list = [session_id]
    if before is not None:
        sql += " AND id < ?"
        params.append(before)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(max(1, min(limit, 1000)))
    with connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def clients(sessions: list[dict]) -> list[dict]:
    """Sessions grouped by client: how many are connected, calls, last seen.
    ``client_totals`` applies it to every recorded session."""
    grouped: dict[str, dict] = {}
    for s in sessions:
        name = s["client"] or "Unknown client"
        entry = grouped.setdefault(name, {"client": name, "sessions": 0, "connected": 0,
                                          "calls": 0, "errors": 0, "last_seen": 0.0})
        entry["sessions"] += 1
        entry["connected"] += int(s["connected"])
        entry["calls"] += s["calls"]
        entry["errors"] += s["errors"]
        entry["last_seen"] = max(entry["last_seen"], s["last_seen"])
    return sorted(grouped.values(), key=lambda c: (-c["connected"], -c["last_seen"]))
