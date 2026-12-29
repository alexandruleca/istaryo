"""SQLite databases in WAL mode that several processes open, and one may delete.

Switching to WAL when other connections may be opening the database too:

``PRAGMA journal_mode=WAL`` on a database still in rollback mode (a file just
created, say) needs that file's write lock. When another connection holds it,
SQLite returns SQLITE_BUSY at once, without calling the busy handler, since
waiting could deadlock: the connection's ``timeout`` does not apply. Two first
connections to an absent database therefore race, and one of them fails with
"database is locked". The retry here waits for the other connection instead.

A process that keeps a connection open goes on in a file that another one
deleted: ``file_identity`` tells whether the path still leads to the file it
opened, and ``let_go`` closes a connection whose file is gone, or
``leave_wal`` readies it for that where other threads may still use it.
"""

from __future__ import annotations

import contextlib
import sqlite3
import time
from pathlib import Path

_BUSY = (5, 6)  # SQLITE_BUSY, SQLITE_LOCKED (primary codes)


def _busy(error: sqlite3.OperationalError) -> bool:
    code = getattr(error, 'sqlite_errorcode', None)
    if code is not None:
        return code & 0xFF in _BUSY
    message = str(error)
    return 'locked' in message or 'busy' in message


def enable_wal(conn: sqlite3.Connection, timeout: float) -> None:
    """Put ``conn``'s database in WAL mode, retrying for up to ``timeout``
    seconds while another connection holds its write lock."""
    deadline = time.monotonic() + timeout
    delay = 0.005
    while True:
        try:
            conn.execute('PRAGMA journal_mode=WAL')
            return
        except sqlite3.OperationalError as error:
            if not _busy(error) or time.monotonic() >= deadline:
                raise
        time.sleep(delay)
        delay = min(delay * 2, 0.1)


def file_identity(path: Path) -> tuple[int, int] | None:
    """Which file ``path`` leads to now; None without one."""
    try:
        found = path.stat()
    except OSError:
        return None
    return found.st_dev, found.st_ino


def leave_wal(conn: sqlite3.Connection) -> None:
    """Let the end of a connection whose file was deleted leave the WAL alone:
    closing the last connection deletes it by name, which may belong to a new
    file of that name by now."""
    with contextlib.suppress(sqlite3.Error):
        if hasattr(conn, 'setconfig'):  # Python 3.12
            conn.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)


def let_go(conn: sqlite3.Connection) -> None:
    """Close a connection whose file was deleted, and that no other thread uses."""
    leave_wal(conn)
    with contextlib.suppress(sqlite3.Error):
        conn.close()
