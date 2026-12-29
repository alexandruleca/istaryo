"""Reading through a connector the person signed in to on another device (ADR 0685).

A sign-in never leaves the device that made it. With "Let <device> use my
connectors" on for a pair, that device tells the other one which connectors
the pair's workspace has, in the paired exchange (``told`` and ``heard``), and
answers its calls over the live link (``serve``).

Agents of the other device find them beside its own (``visible``). Their MCP
server holds no live link, so it hands a call to this device's dashboard
server on a loopback route (``tools`` and ``call``), which asks the device
that signed in (``ask``). What comes back is someone else's text, so it is
marked as outside data here, whatever the other device says of it.
"""
from __future__ import annotations

import asyncio
import hmac
import logging
import re
import secrets
import sqlite3
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .. import config
from ..credential_store import read_json, write_json
from . import calls, catalog, store
from .oauth import ConnectorError

log = logging.getLogger("imprint.connectors")

OP = "connector"  # the live link's
ROUTE = "/api/live-link/connectors"
HEADER = "X-Istaryo-Connector-Key"
MOST = 100  # connectors one device may name to another
ASK_SECONDS = calls.CALL_SECONDS + 10  # for the other device to read and answer
REQUEST_BYTES = 256 * 1024  # what a call may send along


# ── On the device that signed in ─────────────────────────────

def lends(pair: dict) -> bool:
    """Whether the person lets the pair's other device use the connectors
    here. A phone or tablet running Ranyar has no agents, so it gets none."""
    from .. import satellite
    return (pair.get("lets_peer_connectors") is True and pair.get("state") == "active" and pair.get("enabled") is True
            and pair.get("direction") in ("both", "send") and not satellite.paired_with(pair))


def told(pair: dict) -> list[dict] | None:
    """What the pair's other device hears of the connectors here: a name and
    whether it is signed in, never an address, an account or a permission.
    None while the person does not lend them. Never fails the sync."""
    if not lends(pair):
        return None
    try:
        return [{"id": found.id, "name": found.name, "kind": found.kind, "ready": found.ready}
                for found in store.visible(pair["workspace"])[:MOST]]
    except (OSError, ValueError) as error:
        log.warning("the connectors could not be told to a paired device: %s", error)
        return None


def serve(body: dict, lending: Callable[[], str], device: str) -> dict:
    """Read for the paired ``device``. ``lending`` gives the workspace it may
    read in, or raises: it is asked before and after, since the person may
    take the permission back while a service takes its time."""
    from .. import live_home
    from ..live_link import LinkError
    id, action, tool, arguments = body.get("connector"), body.get("action"), body.get("tool", ""), body.get("arguments") or {}
    if (not isinstance(id, str) or action not in ("tools", "call") or not isinstance(tool, str) or not isinstance(arguments, dict)
            or (action == "call" and not tool)):
        raise LinkError("Malformed connector request")
    try:
        workspace = lending()
        found = _own(workspace, id)
        live_home.record(OP, workspace, device)
        try:
            answer = _read(found, action, tool, arguments)
        except calls.ToolFailed as error:
            answer = {"failed": error.text}
        if lending() != workspace or not _own(workspace, id).ready:
            raise ConnectorError(f"{found.name} was signed out of meanwhile")
        return answer
    except (KeyError, ValueError) as error:
        raise LinkError(str(error.args[0])) from error


def _own(workspace: str, id: str) -> store.Connector:
    found = store.of(workspace, id)
    if found is None:  # the same for one of another workspace, which is not the other device's to know of
        raise KeyError("That connector is no longer there for this workspace")
    return found


def _read(found: store.Connector, action: str, tool: str, arguments: dict) -> dict:
    if action == "call":
        if any(row["name"] == tool for row in calls.changing(found.id)):
            raise ConnectorError(f"{tool} changes something in {found.name}, and another device only reads through it. "
                                 "Ask the person to make the change here, or an agent on this device")
        return {"text": calls.call(found.id, tool, arguments)}
    rows = calls.tools(found.id)
    if tool:
        return {"tools": [row for row in rows if row["name"] == tool]}
    # A list needs one line for each tool; whole descriptions could outgrow a frame of the link.
    return {"tools": [{"name": row["name"], "description": calls.first_line(row["description"]),
                       "input": {"properties": dict.fromkeys(row["input"].get("properties") or {}, {})}} for row in rows]}


# ── On the device that asks ──────────────────────────────────

@dataclass(frozen=True)
class Paired:
    """A connector that is signed in to on another device."""

    id: str  # what agents here call it: its id there, @, the device
    name: str
    kind: str
    ready: bool
    connector: str  # its id there
    pair: str
    device: str  # what this device calls the other one
    fingerprint: str
    workspace: str  # this device's, whose agents may use it


def heard(value: Any) -> list[dict]:
    """What a paired device said it lends, as this one keeps it with the pair.
    An earlier release says nothing, and so does a device that lends nothing."""
    from ..sync_ws import _printable
    kept: dict[str, dict] = {}
    for row in value[:MOST] if isinstance(value, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            continue
        id, name = row.get("id"), " ".join(_printable(row["name"], store.NAME_CHARS).split())
        if name and isinstance(id, str) and re.fullmatch(r"[a-z0-9-]{1,200}", id):
            kind = row.get("kind")
            kept[id] = {"id": id, "name": name, "ready": row.get("ready") is True,
                        "kind": kind if isinstance(kind, str) and kind in catalog.SERVICES else "server"}
    return list(kept.values())


def visible(workspace: str) -> list[Paired]:
    """The connectors of paired devices that the agents of a workspace here may use."""
    from .. import sync_pairs
    try:
        pairs = [pair for pair in sync_pairs.pairs(public=True) if pair.get("state") == "active" and pair.get("enabled") is True]
    except (OSError, ValueError, sqlite3.Error) as error:
        log.warning("the connectors of paired devices could not be read: %s", error)
        return []
    ways: dict[str, set] = {}  # a live link needs pairs in both directions
    for pair in pairs:
        ways.setdefault(pair["peer"]["fingerprint"], set()).update(("send", "receive") if pair["direction"] == "both" else (pair["direction"],))
    lending = [pair for pair in pairs if pair.get("peer_connectors") and pair["direction"] in ("both", "receive")
               and not pair.get("peer_paused") and len(ways[pair["peer"]["fingerprint"]]) == 2]
    names = {pair["peer"]["fingerprint"]: store.id_of(pair["peer"].get("hostname") or "") or pair["peer"]["fingerprint"][:8]
             for pair in lending}
    alike = Counter(names.values())
    found: dict[tuple[str, str], Paired] = {}
    for pair in lending:
        fingerprint = pair["peer"]["fingerprint"]
        name = names[fingerprint] if alike[names[fingerprint]] == 1 else f"{names[fingerprint]}-{fingerprint[:4]}"
        for row in pair["peer_connectors"] if pair["workspace"] == workspace else []:
            found.setdefault((fingerprint, row["id"]), Paired(
                f"{row['id']}@{name}", row["name"], row["kind"], row["ready"], row["id"], pair["id"],
                pair["peer"].get("hostname") or fingerprint, fingerprint, workspace))
    return list(found.values())


def of(workspace: str, id: str) -> Paired | None:
    return next((found for found in visible(workspace) if found.id == id), None)


def tools(found: Paired, tool: str = "") -> list[dict]:
    """As ``calls.tools``: every reading tool in one line, or ``tool`` alone, whole."""
    rows = _fetch(found, "tools", tool, {}).get("tools")
    if not isinstance(rows, list) or not all(isinstance(row, dict) and isinstance(row.get("name"), str)
                                             and isinstance(row.get("description"), str) and isinstance(row.get("input"), dict)
                                             and isinstance(row["input"].get("properties") or {}, dict) for row in rows):
        raise _unreadable(found)
    return rows


def call(found: Paired, tool: str, arguments: dict | None = None) -> str:
    """As ``calls.call``."""
    answer = _fetch(found, "call", tool, arguments or {})
    if isinstance(answer.get("failed"), str):
        raise calls.ToolFailed(found.name, answer["failed"][:calls.ERROR_CHARS])
    if not isinstance(answer.get("text"), str):
        raise _unreadable(found)
    return answer["text"][:calls.ANSWER_CHARS + 200]  # with the line that says it was cut


def _unreadable(found: Paired) -> ConnectorError:
    return ConnectorError(f"{found.device} answered in a way this Istaryo cannot read. Ask the person to update Istaryo on both devices")


def _fetch(found: Paired, action: str, tool: str, arguments: dict) -> dict:
    """Through this device's dashboard server, which holds the live links."""
    from ..cli_rc import _request
    try:
        said = _request("POST", ROUTE, {"workspace": found.workspace, "connector": found.id, "action": action, "tool": tool,
                                        "arguments": arguments}, headers={HEADER: key()}, timeout=ASK_SECONDS + 10)
    except LookupError:
        raise ConnectorError(f"{found.name} is signed in on {found.device}, and only Istaryo's dashboard can ask it, which is not running "
                             "on this computer. Ask the person to open Istaryo here, then try again") from None
    except TimeoutError:
        raise _late(found) from None
    except (OSError, RuntimeError, ValueError) as error:
        raise ConnectorError(f"Istaryo's dashboard on this computer did not pass the call on to {found.device} ({error}). "
                             "Ask the person to restart Istaryo here, then try again") from None
    if isinstance(said.get("error"), str):
        raise ConnectorError(said["error"])
    if not isinstance(said.get("answer"), dict):
        raise _unreadable(found)
    return said["answer"]


def _late(found: Paired) -> ConnectorError:
    return ConnectorError(f"{found.device}, where {found.name} is signed in, did not answer in time. Try again, or ask for less")


def key() -> str:
    """What this device's MCP servers show its dashboard server, since a call
    brings back the person's mail. It is as well kept as the sign-ins are in
    their file, and made on first use."""
    path = config.get_data_dir() / "connector-calls.json"
    kept = read_json(path).get("key")
    if not kept:
        with store._locked():
            kept = read_json(path).get("key")
            if not kept:
                kept = secrets.token_urlsafe(32)
                write_json(path, {"key": kept})
    return str(kept)


def knows(given: str | None) -> bool:
    return bool(given) and hmac.compare_digest(given.encode(), key().encode())


async def ask(fields: dict) -> dict:
    """In the dashboard server: ask the device that signed in, over the live
    link. Raises ConnectorError and KeyError with a sentence for the agent."""
    from .. import live_link, offline
    workspace, id = fields.get("workspace"), fields.get("connector")
    found = await asyncio.to_thread(of, workspace, id)
    if found is None:
        raise KeyError(f"There is no connector named {id}")
    body = {"pair": found.pair, "connector": found.connector, **{name: fields.get(name) for name in ("action", "tool", "arguments")}}
    try:
        async with asyncio.timeout(ASK_SECONDS):
            return await live_link.request(found.fingerprint, OP, body, ASK_SECONDS + 5)
    except TimeoutError:
        raise _late(found) from None
    except live_link.Refused as error:
        raise ConnectorError(_refusal(found, str(error))) from error
    except live_link.LinkError as error:
        if offline.active():
            raise ConnectorError(f"Istaryo is offline on this computer (network.offline), so it cannot ask {found.device}, where "
                                 f"{found.name} is signed in") from error
        raise ConnectorError(f"{found.device} cannot be reached now, and {found.name} is signed in only there. Ask the person to wake "
                             f"{found.device} and check that Istaryo runs on it, then try again") from error


def _refusal(found: Paired, said: str) -> str:
    """The other device's refusal in words that say which device to turn to."""
    if said.startswith("unknown op"):
        return (f"{found.device} runs an earlier Istaryo, which cannot read a connector for another device. "
                f"Ask the person to update Istaryo on {found.device}")
    if said == "busy":
        return f"{found.device} is busy with other calls from this device. Try again in a moment"
    if said == "the answer is too large for a frame":
        return f"The answer from {found.device} is too long. Ask for less"
    said = said.replace(store.WHERE, f"{store.WHERE}, on {found.device}")
    return said if found.device in said else f"On {found.device}: {said}"
