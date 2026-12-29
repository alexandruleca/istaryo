"""Changes an agent asks to make in a connector, each decided by the person (ADR 0697).

A mail or a page an agent reads can tell it to send, delete or invite. So an
agent never runs a tool that changes something: it asks (``ask``), and the
person is shown which connector and account, which tool, and every argument
in full. Only their approval of that very change (``approve``) runs it, once,
in the process that took the approval.

A change is one row of ``data/connector-changes.sqlite3`` on this device,
never synced. It waits for an hour at most, and only as long as the switch,
the sign-in and the workspace are those it was asked with. What it would do
is erased once it is decided, and what the service answered once an agent
could read it for an hour; that the same change was asked for before is
remembered for a day, to tell the person.

Nothing else answers one. It is no client's permission prompt, which is what
automode, "always allow", Mend and learned guidelines act on.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .. import config
from . import calls, catalog, store
from .oauth import ConnectorError

log = logging.getLogger("imprint.connectors")

WAITING, DOING, DONE = "waiting", "doing", "done"
FAILED = "failed"  # the service answered with an error
NOT_DONE = "not done"  # it certainly did not happen
LOST = "lost"  # it was sent, and nobody can tell from here whether it happened
DECLINED = "declined"
ENDED = "ended"  # nobody decided in time, or what it was asked with is no longer so

WAIT_SECONDS = 3600.0  # for the person
ANSWER_SECONDS = 3600.0  # how long the service's answer can be read
TIDY_SECONDS = 600.0
KEEP_SECONDS = 86400.0  # how long a change is remembered, without what it held
LOST_AFTER = 2 * calls.CALL_SECONDS + 90  # a call that takes longer went down with its process
SETTLE_SECONDS = 5.0  # how long an approval waits for the outcome before it returns
MOST = 10  # changes that may wait at once
ARGUMENT_BYTES = 32 * 1024  # what the person can be asked to read
NESTED = 20  # lists and objects inside each other
_ID = re.compile(r"X-[0-9a-f]{12}")

_TABLE = """CREATE TABLE IF NOT EXISTS changes (
    id TEXT PRIMARY KEY, state TEXT NOT NULL, workspace TEXT NOT NULL, connector TEXT NOT NULL, tool TEXT NOT NULL,
    same TEXT NOT NULL, client TEXT NOT NULL, asked_at REAL NOT NULL, changed_at REAL NOT NULL, decided_on TEXT NOT NULL DEFAULT '',
    held TEXT NOT NULL DEFAULT '', answer TEXT NOT NULL DEFAULT '')"""


class Changed(ConnectorError):
    """This is not the change the person was shown."""


def _path() -> Path:
    return config.get_data_dir() / "connector-changes.sqlite3"


@contextmanager
def _db():
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.touch(mode=0o600)  # it holds what the person's mail would say
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA secure_delete=ON")
        conn.execute(_TABLE)
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def _settle(conn) -> None:
    """End what waited too long or no longer holds, and forget what is over."""
    now = time.time()
    for row in conn.execute("SELECT * FROM changes WHERE state=?", (WAITING,)).fetchall():
        if why := _over(row, now):
            _end(conn, row["id"], ENDED, why)
    conn.execute("UPDATE changes SET state=?, held='', changed_at=? WHERE state=? AND changed_at<?", (LOST, now, DOING, now - LOST_AFTER))
    conn.execute("UPDATE changes SET answer='' WHERE state NOT IN (?,?) AND changed_at<?", (WAITING, DOING, now - ANSWER_SECONDS))
    conn.execute("DELETE FROM changes WHERE state NOT IN (?,?) AND changed_at<?", (WAITING, DOING, now - KEEP_SECONDS))


def _over(row, now: float) -> str:
    """Why a waiting change can no longer be approved, or ""."""
    if now - row["asked_at"] > WAIT_SECONDS:
        return "nobody answered within an hour"
    found, held = store.of(row["workspace"], row["connector"]), json.loads(row["held"])
    if found is None:
        return "the connector is no longer there for this workspace"
    if not found.writes:
        return f"the person no longer lets agents change things in {found.name}"
    if not found.ready or [found.url, found.signed_in_at] != held["sign_in"]:
        return f"{found.name} was signed in to anew"
    return ""


def _end(conn, id: str, state: str, answer: str = "", device: str = "") -> None:
    conn.execute("UPDATE changes SET state=?, answer=?, held='', decided_on=?, changed_at=? WHERE id=?", (state, answer, device, time.time(), id))


# ── For the agent ────────────────────────────────────────────

def ask(found: store.Connector, tool: str, arguments: dict | None, *, workspace: str, client: str = "") -> dict:
    """Put a change before the person. The same one asked for again while it
    waits, or is being made, is that one."""
    arguments = {} if arguments is None else arguments
    if not found.writes:
        raise ConnectorError(f"The person does not let agents change things in {found.name}. They turn that on {store.WHERE}; "
                             "tell them if the task needs it")
    row = next((row for row in calls.changing(found.id) if row["name"] == tool), None)
    if row is None:
        reads = any(other["name"] == tool for other in calls.tools(found.id))
        raise ConnectorError(f"{tool} only reads: call it through the connectors tool" if reads else
                             f'{found.name} has no tool named {tool}. connectors(action="tools", connector="{found.id}") lists what it has')
    _refuse_unreadable(arguments)
    missing = _check(row["input"], arguments)
    held = {"connector": found.name, "kind": found.kind, "sign_in": [found.url, found.signed_in_at], "account": found.account,
            "says": calls.first_line(row["description"]), "destructive": row["destructive"], "arguments": arguments, "left_out": missing}
    same = sha256(_plain([found.id, found.url, tool, arguments], sort_keys=True).encode()).hexdigest()
    with _db() as conn:
        _settle(conn)
        known = conn.execute("SELECT id FROM changes WHERE same=? AND workspace=? AND state IN (?,?)", (same, workspace, WAITING, DOING)).fetchone()
        if known is None:
            if conn.execute("SELECT COUNT(*) FROM changes WHERE state=?", (WAITING,)).fetchone()[0] >= MOST:
                raise ConnectorError(f"{MOST} changes wait for the person already. Let them answer those first")
            before = conn.execute("SELECT state, changed_at FROM changes WHERE same=? AND state NOT IN (?,?) ORDER BY changed_at DESC LIMIT 1",
                                  (same, ENDED, NOT_DONE)).fetchone()
            held["before"] = [before["state"], before["changed_at"]] if before else None
            id, now = f"X-{secrets.token_hex(6)}", time.time()
            conn.execute("INSERT INTO changes (id, state, workspace, connector, tool, same, client, asked_at, changed_at, held) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?)", (id, WAITING, workspace, found.id, tool, same, client, now, now, _plain(held)))
        else:
            id = known["id"]
    if known is None:
        _tell_phones(id)
    return get(id)


def _plain(value: Any, **options) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, **options)


def _refuse_unreadable(arguments: Any) -> None:
    if not isinstance(arguments, dict):
        raise ConnectorError("arguments is a JSON object: the tool's own arguments by name")
    try:
        if not _flat(arguments, NESTED):
            raise ValueError
        size = len(_plain(arguments).encode())
    except ValueError:  # NaN, or half a character, are no JSON a service can read; nobody reads what is nested without end
        raise ConnectorError("The arguments hold something that is no plain text, number, list or object") from None
    if size > ARGUMENT_BYTES:
        raise ConnectorError(f"The arguments are too long for the person to read ({size:,} bytes of at most {ARGUMENT_BYTES:,}). Ask for less at once")


def _flat(value: Any, levels: int) -> bool:
    inside = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return levels > 0 and all(_flat(item, levels - 1) for item in inside)


def _check(schema: Any, arguments: dict) -> list[list]:
    """What the tool takes that was left out, each with the default the server
    names, since the service then decides. An argument it does not know is
    refused: a server may ignore one, and the person would approve something else."""
    schema = schema if isinstance(schema, dict) else {}
    known = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    required = schema.get("required") if isinstance(schema.get("required"), list) else []
    if lacking := [name for name in required if isinstance(name, str) and name not in arguments]:
        raise ConnectorError(f"The tool needs {', '.join(lacking[:10])} too")
    if known and not schema.get("additionalProperties") and (unknown := [name for name in arguments if name not in known]):
        raise ConnectorError(f"The tool has no argument named {', '.join(unknown[:10])}. It has {', '.join(known)}"[:1000])
    left = [[name, _short(_plain(said["default"])) if isinstance(said, dict) and "default" in said else None]
            for name, said in known.items() if name not in arguments]
    return left if len(left) <= 50 else [*left[:50], [f"… and {len(left) - 50} more", None]]


def _short(text: str) -> str:
    return text if len(text) <= 200 else text[:199] + "…"


def get(id: str, workspace: str | None = None) -> dict:
    """One change as it stands. With ``workspace``, only that workspace's."""
    if not isinstance(id, str) or not _ID.fullmatch(id) or not _path().exists():
        raise LookupError(f"There is no change {str(id)[:40]} here")
    with _db() as conn:
        _settle(conn)
        row = conn.execute("SELECT * FROM changes WHERE id=?", (id,)).fetchone()
    if row is None or workspace not in (None, row["workspace"]):
        raise LookupError(f"There is no change {id} here")
    return dict(row)


# ── For the person ───────────────────────────────────────────

def waiting() -> list[dict]:
    """The changes that wait for the person, oldest first."""
    if not _path().exists():
        return []
    with _db() as conn:
        _settle(conn)
        return [dict(row) for row in conn.execute("SELECT * FROM changes WHERE state=? ORDER BY asked_at", (WAITING,))]


async def run() -> None:
    """In the dashboard's server: end and forget what is over, now and every
    ten minutes, also while nobody looks."""
    while True:
        try:
            await asyncio.to_thread(waiting)
        except Exception as error:  # noqa: BLE001 — a busy or broken store is tried again
            log.warning("changes in connectors could not be tidied: %s", type(error).__name__)
        await asyncio.sleep(TIDY_SECONDS)


def forget_workspace(workspace: str) -> None:
    """Drop the changes asked for from a workspace that is being deleted."""
    if _path().exists():
        with _db() as conn:
            conn.execute("DELETE FROM changes WHERE workspace=?", (workspace,))


def seal(row: dict) -> str:
    """Names one change with everything it would do and where, so that an
    approval counts for nothing else."""
    return sha256(_plain([row["id"], row["workspace"], row["connector"], row["tool"], row["held"]]).encode()).hexdigest()


def public(row: dict) -> dict:
    """A change as the person sees it. What it would do is there only while it
    waits, and the service's answer never is: that is for the agent."""
    told = {key: row[key] for key in ("id", "state", "workspace", "tool", "client", "asked_at", "changed_at")}
    if row["state"] != WAITING:
        return {**told, "why": row["answer"] if row["state"] in (NOT_DONE, ENDED) else ""}
    held = json.loads(row["held"])
    service = catalog.SERVICES[held["kind"]]
    return {**told, "seal": seal(row), "until": row["asked_at"] + WAIT_SECONDS, "connector": held["connector"], "service": service.title,
            "account": held["account"], "address": "" if service.url else held["sign_in"][0], "host": urlsplit(held["sign_in"][0]).hostname or "",
            "says": held["says"], "destructive": held["destructive"], "note": service.notes.get(row["tool"], ""),
            "arguments": [[name, _shown(value)] for name, value in held["arguments"].items()], "left_out": held["left_out"],
            "before": held["before"]}


def _shown(value: Any) -> dict:
    """An argument for a page to show without changing it: a browser rounds
    long numbers, so those are text already, set apart from real text."""
    if isinstance(value, str):
        return {"text": value}
    if isinstance(value, list):
        return {"list": [_shown(item) for item in value]}
    if isinstance(value, dict):
        return {"fields": [[name, _shown(item)] for name, item in value.items()]}
    return {"value": _plain(value)}


def approve(id: str, shown: Any, *, device: str = "") -> dict:
    """The person approves the change they were ``shown``. It is made at once,
    here, and counts once: a second approval finds nothing waiting. Returns
    the change as it stands after a few seconds; the call may take longer."""
    from ..dispatch import stopgaps
    stopgaps.refuse_dispatched("approving a change in a connector")
    get(id)  # ends it first if it is over, and keeps that
    with _db() as conn:
        row = _waiting(conn, id)
        if not isinstance(shown, str) or not hmac.compare_digest(shown.encode(), seal(row).encode()):
            raise Changed("This is not the change you were shown. Look at it again")
        conn.execute("UPDATE changes SET state=?, held='', decided_on=?, changed_at=? WHERE id=?", (DOING, device, time.time(), id))
    making = threading.Thread(target=_make, args=(row,), daemon=True, name="connector-change")
    making.start()
    making.join(SETTLE_SECONDS)
    return get(id)


def decline(id: str, *, device: str = "") -> dict:
    from ..dispatch import stopgaps
    stopgaps.refuse_dispatched("declining a change in a connector")
    get(id)
    with _db() as conn:
        _waiting(conn, id)
        _end(conn, id, DECLINED, device=device)
    return get(id)


def _waiting(conn, id: str) -> dict:
    row = conn.execute("SELECT * FROM changes WHERE id=?", (id,)).fetchone()
    if row is None or row["state"] != WAITING:
        raise LookupError("This change no longer waits for you" + (f": {row['answer']}" if row is not None and row["state"] == ENDED else ""))
    return dict(row)


def _make(row: dict) -> None:
    """Make an approved change, and write down how it went."""
    held = json.loads(row["held"])
    try:
        found = store.of(row["workspace"], row["connector"])
        if found is None or [found.url, found.signed_in_at] != held["sign_in"]:
            raise calls.NotDone("The connector was changed meanwhile")
        state, answer = DONE, calls.change(found, row["tool"], held["arguments"])
    except calls.NotDone as error:
        state, answer = NOT_DONE, str(error)
    except calls.ToolFailed as error:
        state, answer = FAILED, error.text
    except calls.AnswerLost as error:
        log.warning("the answer to a change in the connector %s was lost: %s", row["connector"], error)
        state, answer = LOST, ""
    except Exception as error:  # noqa: BLE001 — whatever it was, it may have happened after the call left
        log.error("a change in the connector %s ended with %s", row["connector"], type(error).__name__)
        state, answer = LOST, ""
    with _db() as conn:
        conn.execute("UPDATE changes SET state=?, answer=?, changed_at=? WHERE id=? AND state IN (?,?)", (state, answer, time.time(), row["id"], DOING, LOST))


def _tell_phones(id: str) -> None:
    from ..tasks import push
    push.change_waiting(id)
