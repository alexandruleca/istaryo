"""The dashboard's /api/agents/hosted: agent sessions Istaryo hosts (ADRs 0278, 0477).

Only the person starts one, from the Agents page, through this API; no MCP
tool does. A session belongs to this server, not to the window that started
it: these calls start, read, talk to and stop sessions that run on whether a
window watches or not.
"""
from __future__ import annotations

import asyncio
import json
import secrets
import threading
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from . import chat_attachments, config, hosted
from .hosted import clients, from_task
from .tasks import client_id
from .worker_json import WorkerJSONRoute

router = APIRouter(prefix="/api/agents/hosted", route_class=WorkerJSONRoute)


def _refused(error: Exception) -> JSONResponse:
    status = 409 if isinstance(error, (LookupError, hosted.Full)) else getattr(error, "status", 400)
    return JSONResponse({"error": str(error)}, status_code=status)


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise ValueError("A JSON object is required.")
    return body


@router.get("")
def hosted_sessions():
    """This server's hosted sessions, running first, with the cap
    (``agents.hosted_max``) and how many run."""
    return hosted.listing()


@router.get("/options")
def hosted_options(project: str = ""):
    """What the start form offers first: the projects this device knows a
    folder for and where each session would run, and the cap. With
    ``project`` (a Task's, ADR 0297), that project is among them, unavailable
    with the reason when it cannot run here."""
    from .hosted import sessions
    workspace = config.get_active_workspace()
    try:
        projects = clients.projects(workspace)
    except Exception as error:  # noqa: BLE001 - the form says why it lists none
        return JSONResponse({"error": f"The projects could not be listed: {error}"}, status_code=409)
    if project and not any(p["project"] == project for p in projects):
        try:
            place = clients.place(project, workspace)
            reason = clients.unsupported(place["distro"])
            projects.insert(0, {**place, "available": not reason, "reason": reason})
        except LookupError as error:
            projects.insert(0, {"project": project, "path": None, "distro": None, "cwd": None, "available": False,
                                "reason": str(error)})
    return {"client": "cursor", "label": clients.CURSOR.label, "workspace": workspace, "projects": projects,
            "modes": list(clients.MODES), "max": sessions.limit(), "running": len(hosted.running()),
            "notice": clients.CURSOR.form_notice()}


@router.get("/clients")
def hosted_clients(project: str):
    """The clients where ``project``'s session would run: ``available`` ones
    can be started there, ``missing`` ones were not found there. Each with
    its modes, what confines it, and the reason it is not available."""
    try:
        place = clients.place(project, config.get_active_workspace())
        return {"clients": clients.found_at(place["distro"])}
    except LookupError as error:
        return _refused(error)


@router.get("/models")
def hosted_models(project: str, client: str = "cursor"):
    """The models ``client`` offers where ``project``'s session would run,
    as its own ``models`` command lists them, asked at most hourly: a GET
    never asks again on request (ADR 0367). ``choice``: none of them is its
    default, so one has to be chosen; ``reason``: why it cannot start there."""
    try:
        place = clients.place(project, config.get_active_workspace())
        return clients.get(client).offer(place["distro"])
    except LookupError as error:
        return _refused(error)


@router.post("")
async def hosted_start(request: Request):
    """Start a hosted session: ``project``, the first message ``text``, and
    optionally ``client`` (cursor by default), ``model``, ``mode`` (agent,
    plan or ask, where the client has it) and ``remote_control: true``
    to start with the switch on (ADR 0527); or, with
    ``task``, a session on that Task in its project, the Task its first
    message and ``text`` an optional note after it (ADR 0297); or, with
    ``continue``, the id of an ended terminal session of Claude Code or
    Codex, that conversation continued as a hosted one, ``text`` its next
    message (ADRs 0530, 0688). 409 when the cap is reached, it cannot start where the project
    lives, or the Task or the conversation cannot be taken up now."""
    try:
        body = await _body(request)
        remote = body.get("remote_control", False)
        if not isinstance(remote, bool):
            raise ValueError("remote_control must be a boolean")
        carried = body.get("continue")
        if carried not in (None, ""):
            if body.get("task") not in (None, ""):
                raise ValueError("Continue a conversation or work on a Task, not both")
            session = await asyncio.to_thread(hosted.carry_on, carried, body.get("text"), remote_control=remote)
        elif body.get("task") not in (None, ""):
            if remote:
                raise ValueError("Start remote control with a project and a first message")
            session = await asyncio.to_thread(from_task.start, body.get("task"), text=body.get("text"),
                                              model=body.get("model"), mode=body.get("mode"),
                                              client=body.get("client") or "cursor")
        else:
            session = await asyncio.to_thread(hosted.start, body.get("project"), body.get("text"),
                                              model=body.get("model"), mode=body.get("mode"),
                                              remote_control=remote,
                                              client=body.get("client") or "cursor")
    except (ValueError, LookupError, hosted.Full) as error:
        return _refused(error)
    except OSError as error:
        return JSONResponse({"error": f"It could not start: {error}"}, status_code=409)
    return {"session": session}


# A start request from `istaryo rc start` (ADR 0530) or `istaryo rc take`
# (ADR 0688). It starts nothing and carries no message: the person's dashboard
# shows New session, or Continue on a conversation, filled in, and only the
# person's Start or Continue, a person action (ADR 0320), starts a session.
# One request waits at a time, in this server's memory, for ten minutes.
REQUEST_SECONDS = 600
REQUEST_FIELDS = ("client", "project", "remote_control")
TAKE_FIELDS = ("continue", "folder", "remote_control")
_request_lock = threading.Lock()
_request: dict | None = None


def waiting_request() -> dict | None:
    """The start request still waiting for the person, or None."""
    with _request_lock:
        if _request and time.time() - _request["at"] < REQUEST_SECONDS:
            return dict(_request)
    return None


@router.get("/request")
def hosted_request():
    """The start request waiting for the person's dashboard, or ``null``."""
    return {"request": waiting_request()}


def _new_asked(body: dict) -> dict:
    """What a request for a new session fills in: its client and project."""
    client, project = body.get("client"), body.get("project")
    if not isinstance(client, str) or not isinstance(project, str) or not project.strip():
        raise ValueError("client and project are required")
    clients.get(client)
    return {"client": client, "project": project, "cwd": clients.place(project, config.get_active_workspace())["cwd"]}


def _take_asked(body: dict) -> dict:
    """The ended terminal conversation a request continues: the one named by
    ``continue``, else the last to end in ``folder``."""
    from .hosted import sessions, take
    named, folder = body.get("continue"), body.get("folder")
    if (named is None) == (folder is None) or not isinstance(named or folder, str) or not (named or folder).strip():
        raise ValueError("Give either continue, a conversation's id, or folder, whose last one is taken")
    row = take.named(named) if named else take.latest(folder)
    return {"client": client_id(row["client"]), "project": sessions.project_of(row["directory"]), "cwd": row["directory"],
            "continue": {key: row.get(key) for key in ("id", "agent_name", "started_at", "ended_at")}}


@router.post("/request")
async def hosted_request_new(request: Request):
    """Ask the person's dashboard to show New session with ``client``,
    ``project`` and ``remote_control`` (true by default) filled in; or, with
    ``continue`` (an agent session's id, or its client's id of the
    conversation) or ``folder`` (its conversation that ended last), Continue
    on that conversation. It starts nothing; a newer request replaces the one
    waiting. 400 for any other field, the first message included, which the
    person writes; 409 when the conversation cannot continue."""
    global _request
    take = False
    try:
        body = await _body(request)
        take = "continue" in body or "folder" in body
        fields = TAKE_FIELDS if take else REQUEST_FIELDS
        others = sorted(set(body) - set(fields))
        if others:
            raise ValueError(f"A start request takes only {', '.join(fields[:-1])} and {fields[-1]}, not {', '.join(others)}: "
                             f"the person writes the {'next' if take else 'first'} message")
        remote = body.get("remote_control", True)
        if not isinstance(remote, bool):
            raise ValueError("remote_control must be a boolean")
        asked = await asyncio.to_thread(_take_asked if take else _new_asked, body)
    except LookupError as error:
        return JSONResponse({"error": str(error)}, status_code=409 if take else 400)
    except ValueError as error:
        return _refused(error)
    entry = {"id": secrets.token_hex(8), **asked, "remote_control": remote, "at": time.time()}
    with _request_lock:
        _request = entry
    return {"request": dict(entry)}


@router.delete("/request/{request_id}")
def hosted_request_done(request_id: str):
    """The person started the session or closed the form: the request no longer waits."""
    global _request
    with _request_lock:
        if _request and _request["id"] == request_id:
            _request = None
    return {"request": None}


@router.get("/{session_id}/conversation")
def hosted_conversation(session_id: str, after: int = 0):
    """The session and the entries of its record changed after version
    ``after``: the whole record at first, then what changed."""
    try:
        return hosted.conversation(session_id, after)
    except LookupError as error:
        return JSONResponse({"error": str(error)}, status_code=404)


@router.post("/{session_id}/messages")
async def hosted_message(session_id: str, request: Request):
    """The person's message: sent now when no turn runs, else when the turn
    ends; with ``now``, the running turn is cancelled and it goes next.
    ``attachments`` are files as Chat takes them, with or without a text
    (ADR 0596): 400 or 413 says which one is refused, and nothing is sent."""
    try:
        data = await chat_attachments.read_body(request)
        message = await asyncio.to_thread(_send, session_id, data)
    except (ValueError, LookupError) as error:
        return _refused(error)
    except OSError as error:
        return JSONResponse({"error": f"The files could not be saved: {error.strerror or error}"}, status_code=409)
    return {"message": message}


def _send(session_id: str, data: bytearray) -> dict:
    """Decode and read the files off the event loop."""
    try:
        body = json.loads(data)
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        raise ValueError("A JSON object is required.")
    now = body.get("now", False)
    if not isinstance(now, bool):
        raise ValueError("now is true or false")
    return hosted.get(session_id).send(body.get("text"), now=now, files=body.get("attachments"))


@router.get("/{session_id}/attachments/{attachment_id}")
def hosted_attachment(session_id: str, attachment_id: str):
    """A file sent to this session: an image inline, any other as a download.
    404 for another session's, or once its files are no longer kept."""
    try:
        data, headers = hosted.attachment(session_id, attachment_id)
    except OSError:
        return JSONResponse({"error": "Attachment not found."}, status_code=404)
    return Response(data, headers=headers)


@router.post("/{session_id}/cancel")
def hosted_cancel(session_id: str):
    """Cancel the running turn; waiting messages then go as usual."""
    try:
        session = hosted.get(session_id)
        session.cancel()
        return {"session": session.view()}
    except LookupError as error:
        return _refused(error)


# A session's permission requests and questions are answered through
# /api/agents/prompts/{id}/answer, as Claude Code's are (ADR 0281).


@router.post("/{session_id}/stop")
async def hosted_stop(session_id: str):
    """Stop the session and end its whole process group."""
    try:
        return {"session": await asyncio.to_thread(hosted.stop, session_id)}
    except LookupError as error:
        return _refused(error)


@router.post("/{session_id}/reopen")
async def hosted_reopen(session_id: str):
    """Reopen an ended hosted session: a new process loads its client's ACP
    session so the conversation continues in the dashboard (ADR 0283)."""
    try:
        return {"session": await asyncio.to_thread(hosted.reopen, session_id)}
    except (ValueError, LookupError, hosted.Full) as error:
        return _refused(error)
    except OSError as error:
        return JSONResponse({"error": f"It could not reopen: {error}"}, status_code=409)
