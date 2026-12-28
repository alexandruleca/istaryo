"""The dashboard's routes for connectors (connectors/).

Every write acts for the person and needs the dashboard's per-launch secret
(dashboard_auth). No answer holds what signs in.
"""
from __future__ import annotations

from fastapi import APIRouter, Request

from . import config
from .connections_api import _answer
from .connectors import catalog, sign_in, store
from .worker_json import WorkerJSONRoute

router = APIRouter(prefix="/api/connectors", route_class=WorkerJSONRoute)


def _listed(**more) -> dict:
    """The open workspace's connectors and the shared ones; of the others only
    whose they are, since their names are taken too."""
    workspace, known = config.get_active_workspace(), config.get_known_workspaces()
    everything = store.every()
    return {**more, "workspace": workspace, "workspaces": len(known),
            "connectors": [{**store.public(found), **sign_in.state(found.id)} for found in everything if found.workspace in ("", workspace)],
            "elsewhere": [{"name": found.name, "workspace": found.workspace} for found in everything if found.workspace not in ("", workspace)],
            "services": [{"id": id, "title": service.title, "reads": service.reads} for id, service in catalog.SERVICES.items()],
            "google_clients": [{"id": id, "used_by": [found.name for found in everything if found.client_id == id]} for id in store.google_clients()]}


@router.get("")
async def listed():
    return await _answer(None, lambda _: _listed())


@router.post("")
async def add(request: Request):
    return await _answer(request, lambda fields: _listed(id=store.add(
        fields.get("kind"), fields.get("name"), fields.get("url"), fields.get("workspace"), fields.get("google")).id))


@router.put("/{id}/shared")
async def share(id: str, request: Request):  # before the next route, for a connector named Google
    def change(fields: dict) -> dict:
        store.share(id, fields.get("shared"), fields.get("workspace"))
        return _listed()
    return await _answer(request, change)


@router.put("/google/{client_id}")
async def google(client_id: str, request: Request):
    def change(fields: dict) -> dict:
        store.change_google_client(client_id, fields.get("client_id"), fields.get("client_secret"))
        return _listed()
    return await _answer(request, change)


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
