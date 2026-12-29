"""The dashboard's routes for connectors (connectors/).

Every write acts for the person and needs the dashboard's per-launch secret
(dashboard_auth). No answer holds what signs in. One route is not the
person's: Istaryo's MCP servers on this device read through a paired one with
it, and show a key of their own.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import config
from .connections_api import _answer
from .connectors import catalog, changes, paired, sign_in, store
from .worker_json import WorkerJSONRoute

router = APIRouter(prefix="/api/connectors", route_class=WorkerJSONRoute)
link_router = APIRouter()


def _listed(**more) -> dict:
    """The open workspace's connectors and the shared ones; of the others only
    whose they are, since their names are taken too."""
    workspace, known = config.get_active_workspace(), config.get_known_workspaces()
    waits = {found.id: sign_in.state(found.id) for found in store.every()}  # first, so that what a sign-in that ended did is in the list
    everything = store.every()
    return {**more, "workspace": workspace, "workspaces": len(known),
            "connectors": [{**store.public(found), **(waits.get(found.id) or sign_in.state(found.id))} for found in everything if found.workspace in ("", workspace)],
            "elsewhere": [{"name": found.name, "workspace": found.workspace} for found in everything if found.workspace not in ("", workspace)],
            "paired": _paired(workspace), "lent_to": _lent_to(workspace),
            "services": [{"id": id, "title": service.title, "reads": service.reads} for id, service in catalog.SERVICES.items()],
            "google_clients": [{"id": id, "used_by": [found.name for found in everything if found.client_id == id]} for id in store.google_clients()]}


def _paired(workspace: str) -> list[dict]:
    """What the open workspace's agents read through other devices, and whether each could answer now."""
    from . import live_link
    online = {peer["fingerprint"] for peer in live_link.peers() if peer["online"]}
    return [{"id": found.id, "name": found.name, "kind": found.kind, "ready": found.ready, "device": found.device,
             "online": found.fingerprint in online} for found in paired.visible(workspace)]


def _lent_to(workspace: str) -> list[str]:
    """The paired devices whose agents may read the open workspace's connectors through this one."""
    from . import sync_pairs
    return sorted({pair["peer"].get("hostname") or pair["peer"]["fingerprint"] for pair in sync_pairs.pairs(public=True)
                   if pair["workspace"] == workspace and paired.lends(pair)})


@router.get("")
async def listed():
    return await _answer(None, lambda _: _listed())


@router.post("")
async def add(request: Request):
    return await _answer(request, lambda fields: _listed(id=store.add(
        fields.get("kind"), fields.get("name"), fields.get("url"), fields.get("workspace"), fields.get("google")).id))


@router.put("/{id}/shared")
async def share(id: str, request: Request):  # this and the next before the one after, for a connector named Google
    def change(fields: dict) -> dict:
        store.share(id, fields.get("shared"), fields.get("workspace"))
        return _listed()
    return await _answer(request, change)


@router.put("/{id}/changes")
async def let_change(id: str, request: Request):
    """Whether agents may ask to change things in it. Turning it on answers
    with the page of the sign-in that takes, "" when none is needed (ADR 0702)."""
    def change(fields: dict) -> dict:
        url = sign_in.let_change(id, fields.get("on"), fields.get("scopes"))
        return _listed(url=url)
    return await _answer(request, change)


@router.put("/google/{client_id}")
async def google(client_id: str, request: Request):
    def change(fields: dict) -> dict:
        store.change_google_client(client_id, fields.get("client_id"), fields.get("client_secret"))
        return _listed()
    return await _answer(request, change)


@router.get("/changes/{change}")
async def asked_change(change: str):
    """One change an agent asked for, as the person decides on it, and how it went."""
    return await _answer(None, lambda _: changes.public(changes.get(change)))


@router.post("/changes/{change}/{decision}")
async def decide(change: str, decision: str, request: Request):
    """The person's answer. ``approve`` makes the change that ``seal`` names,
    once: 409 when it is not the one they were shown, 404 when it no longer waits."""
    def answer(fields: dict) -> dict:
        if decision not in ("approve", "decline"):
            raise KeyError("decision must be approve or decline")
        return changes.public(changes.approve(change, fields.get("seal")) if decision == "approve" else changes.decline(change))
    try:
        return await _answer(request, answer, keep=(changes.Changed,))
    except changes.Changed as error:
        return JSONResponse({"error": str(error)}, status_code=409)


@router.post("/{id}/sign-in")
async def begin(id: str, request: Request):
    return await _answer(request, lambda fields: {"url": sign_in.start(id, fields.get("scopes"))})


@router.delete("/{id}/sign-in")
async def stop_waiting(id: str):
    def cancel(_: dict) -> dict:
        sign_in.cancel(id)
        return _listed()
    return await _answer(None, cancel)


@router.post("/{id}/sign-out")
async def sign_out(id: str):
    return await _answer(None, lambda _: _ended(id, store.sign_out(id)[1]))


@router.delete("/{id}")
async def remove(id: str):
    return await _answer(None, lambda _: _ended(id, store.remove(id)))


def _ended(id: str, confirmed: bool) -> dict:
    sign_in.cancel(id)
    return _listed(confirmed=confirmed)


@link_router.post(paired.ROUTE)
async def read_elsewhere(request: Request):
    """Read through a connector that is signed in to on a paired device, over
    this server's live link, for an MCP server of this device (ADR 0685)."""
    if not await asyncio.to_thread(paired.knows, request.headers.get(paired.HEADER)):
        return JSONResponse({"error": "Only Istaryo's own MCP server may ask for this"}, status_code=403)
    if len(await request.body()) > paired.REQUEST_BYTES:
        return {"error": "The arguments are too long"}
    try:
        fields = await request.json()
    except ValueError:
        fields = None
    if not isinstance(fields, dict):
        return JSONResponse({"error": "expected a JSON object"}, status_code=400)
    try:
        return {"answer": await paired.ask(fields)}
    except (KeyError, ValueError) as error:
        return {"error": str(error.args[0])}
