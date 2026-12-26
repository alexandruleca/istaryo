"""The dashboard's routes for connectors (connectors/).

Every write acts for the person and needs the dashboard's per-launch secret
(dashboard_auth). No answer holds what signs in.
"""
from __future__ import annotations

from fastapi import APIRouter, Request

from .connections_api import _answer
from .connectors import catalog, sign_in, store

router = APIRouter(prefix="/api/connectors")


def _listed(**more) -> dict:
    client_id, secret_in = store.google_client()
    return {**more, "connectors": [{**store.public(found), **sign_in.state(found.id)} for found in store.every()],
            "services": [{"id": id, "title": service.title, "reads": service.reads} for id, service in catalog.SERVICES.items()],
            "google": {"client_id": client_id, "ready": bool(client_id and secret_in)}}


@router.get("")
async def listed():
    return await _answer(None, lambda _: _listed())


@router.post("")
async def add(request: Request):
    return await _answer(request, lambda fields: _listed(id=store.add(fields.get("kind"), fields.get("name"), fields.get("url")).id))


# Before the routes with an id. No connector is called "google": a server's name could give that id, but not this method.
@router.put("/google")
async def google(request: Request):
    def save(fields: dict) -> dict:
        store.save_google_client(fields.get("client_id"), fields.get("client_secret"))
        return _listed()
    return await _answer(request, save)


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
