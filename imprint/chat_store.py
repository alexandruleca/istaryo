"""SQLite persistence for dashboard chat sessions.

Per-workspace database (`chat.sqlite3` or `chat_{ws}.sqlite3`) sitting in the
imprint data directory. Stores session metadata and full message transcripts so
conversations survive dashboard restart. A session's ``kind`` says where it
started: ``chat`` on the Chat page, ``voice`` in Echo (ADR 0146).

They go with their workspace when it is deleted, and stay when it is wiped
(ADR 0703). A reply or a conversation still going on then is written to no
file of that name again: ``WorkspaceGone``.
"""

from __future__ import annotations

import atexit
import contextlib
import json
import re
import shutil
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from . import chat_attachments as attachments, config
from .private_store import add_column
from .sqlite_wal import enable_wal, file_identity, leave_wal

KINDS = ("chat", "voice")

_TIMEOUT = 5  # sqlite3.connect's default; a first connection may wait for another creating the file
_conns: dict[str, sqlite3.Connection] = {}
_files: dict[str, tuple[int, int] | None] = {}  # the file each connection opened
# Held while a workspace's connection is opened and pooled, so threads making
# a process's first call share one: a connection the pool drops stays open
# until the cycle collector runs, and Windows cannot delete its files until then.
_pool_lock = threading.Lock()


class WorkspaceGone(ValueError):
    """The chat's workspace was deleted, maybe while it was being written."""


def _db_path(workspace: str | None = None) -> Path:
    ws = workspace or config.get_active_workspace()
    if ws == "default":
        return config.get_data_dir() / "chat.sqlite3"
    return config.get_data_dir() / f"chat_{ws}.sqlite3"


def _attachments_dir(workspace: str | None = None) -> Path:
    return _db_path(workspace).with_suffix(".attachments")


def _get_conn(workspace: str | None = None) -> sqlite3.Connection:
    ws = workspace or config.get_active_workspace()
    let_go_of_deleted()
    conn = _conns.get(ws)
    if conn is not None:
        return conn
    with _pool_lock:
        conn = _conns.get(ws)
        if conn is None:
            path = _db_path(ws)
            if not path.exists() and not config.has_workspace(ws):
                raise WorkspaceGone(f"The workspace {ws} was deleted, and its chats with it.")
            conn = _open(ws)
            _conns[ws], _files[ws] = conn, file_identity(path)
        return conn


def let_go_of_deleted() -> None:
    """Drop the connections whose file another process deleted with its
    workspace: they would go on showing its chats, also to a new workspace of
    that name, and keep the file's content on the disk. Each closes once the
    threads that may still use it are done: closing it here could crash them."""
    for ws, opened in list(_files.items()):
        if opened is None or opened != file_identity(_db_path(ws)):
            with _pool_lock:
                if _files.get(ws) == opened and ws in _conns:
                    del _files[ws]
                    leave_wal(_conns.pop(ws))


def _open(ws: str) -> sqlite3.Connection:
    config.get_data_dir().mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_db_path(ws)), check_same_thread=False, timeout=_TIMEOUT)
    conn.row_factory = sqlite3.Row
    enable_wal(conn, _TIMEOUT)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS chat_sessions (
            id         TEXT PRIMARY KEY,
            title      TEXT NOT NULL,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sessions_updated
            ON chat_sessions(updated_at DESC);

        CREATE TABLE IF NOT EXISTS chat_messages (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
            seq        INTEGER NOT NULL,
            role       TEXT NOT NULL,
            content    TEXT NOT NULL,
            tool_name  TEXT,
            tool_args  TEXT,
            created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_messages_session
            ON chat_messages(session_id, seq);

        -- The running summary of a session's earliest messages, up to and
        -- including seq ``covers`` (ADR 0141). One row per session.
        CREATE TABLE IF NOT EXISTS chat_summaries (
            session_id  TEXT PRIMARY KEY REFERENCES chat_sessions(id) ON DELETE CASCADE,
            summary     TEXT NOT NULL,
            covers      INTEGER NOT NULL,
            retry_after INTEGER NOT NULL DEFAULT 0,
            updated_at  REAL NOT NULL
        );
        """
    )
    # Where a session started; older databases have only Chat sessions.
    add_column(conn, "chat_sessions", "kind", "TEXT NOT NULL DEFAULT 'chat'")
    # What a reply says about how it was written, such as which model stood in for another.
    add_column(conn, "chat_messages", "note", "TEXT")
    add_column(conn, "chat_messages", "attachments", "TEXT NOT NULL DEFAULT '[]'")
    conn.commit()
    return conn


def _close_all() -> None:
    with _pool_lock:
        for conn in _conns.values():
            try:
                conn.close()
            except Exception:
                pass
        _conns.clear()
        _files.clear()


atexit.register(_close_all)


# ── Sessions ─────────────────────────────────────────────────

def create_session(workspace: str | None = None, title: str = "New chat", kind: str = "chat") -> str:
    if kind not in KINDS:
        raise ValueError(f"Unknown chat kind: {kind}")
    workspace = workspace or config.get_active_workspace()
    conn = _get_conn(workspace)
    sid = uuid.uuid4().hex
    now = time.time()
    conn.execute(
        "INSERT INTO chat_sessions (id, title, created_at, updated_at, kind) VALUES (?, ?, ?, ?, ?)",
        (sid, title, now, now, kind),
    )
    conn.commit()
    # Asked once it is written: a delete takes the workspace off the list and then
    # looks for its chats again, so one of the two always sees this one.
    if not config.has_workspace(workspace):
        conn.execute("DELETE FROM chat_sessions WHERE id = ?", (sid,))
        conn.commit()
        raise WorkspaceGone(f"The workspace {workspace} was deleted.")
    return sid


def list_sessions(workspace: str | None = None, limit: int = 100) -> list[dict]:
    conn = _get_conn(workspace)
    rows = conn.execute(
        """
        SELECT s.id, s.title, s.created_at, s.updated_at, s.kind,
               (SELECT COUNT(*) FROM chat_messages m WHERE m.session_id = s.id) AS message_count
        FROM chat_sessions s
        -- Two chats changed in one clock tick (about 15 ms on Windows in
        -- Python 3.12) share updated_at: the one made later comes first.
        ORDER BY s.updated_at DESC, s.created_at DESC, s.rowid DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_session(session_id: str, workspace: str | None = None) -> dict | None:
    conn = _get_conn(workspace)
    row = conn.execute(
        "SELECT id, title, created_at, updated_at, kind FROM chat_sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    return dict(row) if row else None


def rename_session(session_id: str, title: str, workspace: str | None = None) -> bool:
    conn = _get_conn(workspace)
    cur = conn.execute(
        "UPDATE chat_sessions SET title = ?, updated_at = ? WHERE id = ?",
        (title, time.time(), session_id),
    )
    conn.commit()
    return cur.rowcount > 0


def delete_session(session_id: str, workspace: str | None = None) -> bool:
    conn = _get_conn(workspace)
    cur = conn.execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))
    conn.commit()
    if cur.rowcount and _ID.fullmatch(session_id):
        folder = _folder(session_id, workspace)
        if folder.exists():
            shutil.rmtree(folder)
    return cur.rowcount > 0


def places(workspace: str) -> tuple[Path, Path]:
    """Where a workspace's chats are kept: the store, and the folder of the
    files attached to them."""
    return _db_path(workspace), _attachments_dir(workspace)


def count(workspace: str) -> int | None:
    """How many chats a workspace has, without making a store for one that
    has none; None when they cannot be counted."""
    path = _db_path(workspace)
    if not path.exists():
        return 0
    try:
        with contextlib.closing(sqlite3.connect(str(path), timeout=_TIMEOUT)) as conn:
            return conn.execute("SELECT COUNT(*) FROM chat_sessions").fetchone()[0]
    except sqlite3.Error:
        return None


# ── Files private to a chat ─────────────────────────────────

_ID = re.compile(r"[0-9a-f]{32}")


def _folder(sid: str, workspace: str | None) -> Path:
    root = _attachments_dir(workspace)
    if not _ID.fullmatch(sid) or (root / sid).resolve() != root.parent.resolve() / root.name / sid:
        raise FileNotFoundError("Invalid chat folder")
    return root / sid


def _file(sid: str, aid: str, workspace: str | None, *, extracted=False) -> Path:
    if not _ID.fullmatch(aid):
        raise FileNotFoundError("Invalid attachment")
    folder = _folder(sid, workspace)
    path = folder / (aid + ".txt" if extracted else aid)
    if path.is_symlink() or path.resolve().parent != folder.resolve():
        raise FileNotFoundError("Invalid attachment")
    return path


def download(sid: str, aid: str, workspace: str) -> tuple[bytes, dict]:
    path = _file(sid, aid, workspace)
    for message in get_messages(sid, workspace):
        for info in message["attachments"]:
            if info["id"] == aid:
                return path.read_bytes(), attachments.headers(info)
    raise FileNotFoundError("No such attachment in this chat")


def _save_question(sid: str, workspace: str, text: str, files: list[attachments.Upload]) -> None:
    created = []
    try:
        for upload in files:
            path = _file(sid, upload.info["id"], workspace)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as target:
                created.append(path)
                target.write(upload.data)
            if upload.info["kind"] == "document":
                extracted = _file(sid, upload.info["id"], workspace, extracted=True)
                with extracted.open("x", encoding="utf-8", newline="") as target:
                    created.append(extracted)
                    target.write(upload.text)
        append_message(sid, "user", text, workspace=workspace, files=[u.info for u in files])
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        for folder in dict.fromkeys(path.parent for path in created):
            with contextlib.suppress(OSError):  # it holds the files of an earlier message
                folder.rmdir()
                folder.parent.rmdir()
        raise


def _load(sid: str, workspace: str, info: dict, images: bool) -> attachments.Upload:
    image = info["kind"] == "image"
    if image and not images:
        return attachments.Upload(info, b"")
    try:
        path = _file(sid, info["id"], workspace, extracted=info["kind"] == "document")
        if image:
            return attachments.Upload(info, path.read_bytes())
        with path.open(encoding="utf-8", newline="") as source:
            return attachments.Upload(info, b"", source.read())
    except (OSError, UnicodeDecodeError):
        raise attachments.Refused(f"Cannot read the saved file {info['name']}.") from None


def _same_files(sid: str, workspace: str, saved: list[dict], sent: list[attachments.Upload]) -> bool:
    """The desktop retries by resending. A different file with the same caption is a new turn."""
    if len(saved) != len(sent):
        return False
    for info, upload in zip(saved, sent):
        if any(info[key] != upload.info[key] for key in ("name", "kind", "mime", "size")):
            return False
        try:
            if _file(sid, info["id"], workspace).read_bytes() != upload.data:
                return False
        except OSError:
            raise attachments.Refused(f"Cannot read the saved file {info['name']}.") from None
    return True


def question(sid: str, workspace: str, prior: list[dict], text: str, files: list[attachments.Upload],
             *, retry: bool, images: bool) -> tuple[str | list, Callable[[], None] | None]:
    """Return model input and the write to run once chat_replies claims this session.
    A failed question already on disk is heard once on retry, even without a re-upload."""
    last = prior[-1] if prior else {}
    if last.get("role") == "user" and last["content"] == text:
        saved = last["attachments"]
        if files and _same_files(sid, workspace, saved, files):
            prior.pop()
            return attachments.content(text, files), None
        if retry and not files:
            if not images and any(f["kind"] == "image" for f in saved):
                raise attachments.Refused(attachments.LOCAL_NOTE)
            prior.pop()
            return attachments.content(text, [_load(sid, workspace, info, images) for info in saved]), None
    if not text.strip() and not files:
        raise attachments.Refused("Enter a message or attach a file.")
    return attachments.content(text, files), lambda: _save_question(sid, workspace, text, files)


def model_history(sid: str, workspace: str, prior: list[dict], current: str | list, *, images: bool) -> list[dict]:
    """Build the provider's history without reading older image bytes."""
    remaining = attachments.IMAGE_TURNS - int(isinstance(current, list)) if images else 0
    history = list(prior)
    for i in reversed(range(len(history))):
        row = history[i]
        if row.get("attachments"):
            files = [_load(sid, workspace, info, remaining > 0) for info in row["attachments"]]
            history[i] = {**row, "content": attachments.content(row["content"], files)}
            if any(f.info["kind"] == "image" for f in files):
                remaining -= 1
    return history


# ── Messages ─────────────────────────────────────────────────

def get_messages(session_id: str, workspace: str | None = None) -> list[dict]:
    conn = _get_conn(workspace)
    rows = conn.execute(
        """
        SELECT seq, role, content, tool_name, tool_args, created_at, note, attachments
        FROM chat_messages
        WHERE session_id = ?
        ORDER BY seq ASC
        """,
        (session_id,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["attachments"] = [{**info, "url": f"/api/chat/sessions/{session_id}/attachments/{info['id']}"}
                            for info in json.loads(d["attachments"])]
        if d.get("tool_args"):
            try:
                d["tool_args"] = json.loads(d["tool_args"])
            except (json.JSONDecodeError, TypeError):
                pass
        out.append(d)
    return out


def last_seq(session_id: str, workspace: str | None = None) -> int:
    """The number of the session's latest message; 0 when it has none."""
    row = _get_conn(workspace).execute(
        "SELECT COALESCE(MAX(seq), 0) AS last FROM chat_messages WHERE session_id = ?", (session_id,)
    ).fetchone()
    return row["last"]


def get_summary(session_id: str, workspace: str | None = None) -> dict | None:
    """The session's running summary: ``text``, ``covers`` (the last message
    seq it stands in for), ``exchanges`` (user messages it covers),
    ``retry_after`` and ``updated_at``; None before the first one."""
    conn = _get_conn(workspace)
    row = conn.execute(
        """
        SELECT summary, covers, retry_after, updated_at,
               (SELECT COUNT(*) FROM chat_messages m
                WHERE m.session_id = s.session_id AND m.role = 'user' AND m.seq <= s.covers) AS exchanges
        FROM chat_summaries s WHERE session_id = ?
        """,
        (session_id,),
    ).fetchone()
    if not row:
        return None
    return {"text": row["summary"], "covers": row["covers"], "exchanges": row["exchanges"],
            "retry_after": row["retry_after"], "updated_at": row["updated_at"]}


def set_summary(session_id: str, text: str, covers: int, retry_after: int = 0,
                workspace: str | None = None) -> None:
    """Replace the session's running summary. A session that no longer
    exists keeps none."""
    conn = _get_conn(workspace)
    conn.execute(
        """
        INSERT INTO chat_summaries (session_id, summary, covers, retry_after, updated_at)
        SELECT ?, ?, ?, ?, ? WHERE EXISTS (SELECT 1 FROM chat_sessions WHERE id = ?)
        ON CONFLICT(session_id) DO UPDATE SET summary = excluded.summary, covers = excluded.covers,
            retry_after = excluded.retry_after, updated_at = excluded.updated_at
        """,
        (session_id, text, int(covers), int(retry_after), time.time(), session_id),
    )
    conn.commit()


def append_message(
    session_id: str,
    role: str,
    content: str,
    tool_name: str | None = None,
    tool_args: dict | None = None,
    workspace: str | None = None,
    note: str | None = None,
    files: list[dict] | None = None,
) -> int:
    """Append a message. Auto-bumps seq, touches session updated_at,
    and sets the session title to the first user message if still default."""
    conn = _get_conn(workspace)
    now = time.time()
    if not conn.execute("SELECT 1 FROM chat_sessions WHERE id = ?", (session_id,)).fetchone():
        # Before anything is written: a refused insert would leave its transaction
        # open, and the store locked for whoever deletes the workspace.
        raise sqlite3.IntegrityError("This chat was deleted.")
    seq_row = conn.execute(
        "SELECT COALESCE(MAX(seq), 0) + 1 AS next FROM chat_messages WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    seq = seq_row["next"] if seq_row else 1

    cur = conn.execute(
        """
        INSERT INTO chat_messages
            (session_id, seq, role, content, tool_name, tool_args, created_at, note, attachments)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_id,
            seq,
            role,
            content,
            tool_name,
            json.dumps(tool_args) if tool_args is not None else None,
            now,
            note,
            json.dumps(files or []),
        ),
    )

    # Touch session; seed title from first user message if still "New chat"
    if role == "user" and seq == 1:
        title = content.strip().splitlines()[0][:60] if content.strip() else "New chat"
        conn.execute(
            "UPDATE chat_sessions SET updated_at = ?, title = CASE WHEN title = 'New chat' THEN ? ELSE title END WHERE id = ?",
            (now, title, session_id),
        )
    else:
        conn.execute(
            "UPDATE chat_sessions SET updated_at = ? WHERE id = ?",
            (now, session_id),
        )

    conn.commit()
    return cur.lastrowid


def recorded(session_id: str, events: Iterable[dict], workspace: str | None = None) -> Iterator[dict]:
    """Pass a reply's events through, recording them in the session as they go (ADRs 0141, 0159):
    the running summary, tool results, the finished reply, and in `finally` the text already
    streamed when no assistant_message came (a stop or a closed watcher)."""
    pending_tool = None
    # The reply as streamed so far. When the user stops the reply (or this
    # generator is closed), what was already shown stays in the conversation.
    partial, answered, note = [], False, None
    try:
        for ev in events:
            etype = ev.get("type")
            if etype == "summary":
                set_summary(session_id, ev.get("text", ""), ev.get("covers", 0), ev.get("retry_after", 0),
                            workspace=workspace)
            elif etype == "fallback":
                note = ev.get("text")
            elif etype == "token":
                partial.append(ev.get("text", ""))
            elif etype == "tool_call":
                partial.append("\n")
                pending_tool = ev
            elif etype == "tool_result" and pending_tool:
                append_message(
                    session_id, role="tool", content=ev.get("result", ""),
                    tool_name=pending_tool.get("name"),
                    tool_args=pending_tool.get("args"),
                    workspace=workspace,
                )
                pending_tool = None
            elif etype == "assistant_message":
                answered = True
                append_message(
                    session_id, role="assistant", content=ev.get("text", ""), workspace=workspace,
                    **({"note": note} if note else {}),
                )
            yield ev
    finally:
        text = "".join(partial).strip()
        if not answered and text:
            append_message(session_id, role="assistant", content=text, workspace=workspace,
                           **({"note": note} if note else {}))
