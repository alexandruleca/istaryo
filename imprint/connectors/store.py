"""The person's connectors and their sign-ins.

The list is ``connectors.json`` in the data directory. Each connector belongs
to one workspace or is shared with all of them, and its name is its own on
this computer, so that sharing one never makes two alike. What signs in, a
refresh token or a program's secret, is kept apart from it
(``credential_store``) and is never in what ``public`` returns. Access tokens
stay in the memory of the process that asked for them.

Several processes use one sign-in at once: the dashboard, and one MCP server
for each client. Whoever changes the list or renews a sign-in holds a lock
file, because a service may give a new refresh token with each renewal and
take the use of an old one for a theft.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import sys
import threading
import time
import unicodedata
from collections.abc import Iterator
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any

from .. import config
from ..credential_store import KEYCHAIN, CredentialStore, read_json, system_keychain, write_json
from . import catalog, oauth
from .oauth import Client, ConnectorError, SignInEnded, Tokens

log = logging.getLogger("imprint.connectors")

SERVICE = "Istaryo connector"
NAME_CHARS = 60
LOCK_SECONDS = 45.0  # a renewal holds the lock for one request
EARLY = 60.0  # renew an access token this long before it ends
WHERE = "in the dashboard, under Connectors"


@dataclass(frozen=True)
class Connector:
    id: str  # what agents call it
    name: str
    kind: str
    url: str
    workspace: str = ""  # whose agents may use it, "" for those of every workspace
    scopes: tuple[str, ...] = ()  # what a sign-in asks for
    offered: tuple[str, ...] = ()  # what the server says there is to ask for
    open: bool = False  # the server needs no sign-in
    # The last sign-in: where its tokens come from, and as whom Istaryo asks for them.
    granted: tuple[str, ...] = ()
    resource: str = ""
    token_endpoint: str = ""
    revocation_endpoint: str = ""
    client_id: str = ""
    client_method: str = "none"
    port: int = 0  # the registered client's place for the browser to come back to
    secret_in: str = ""  # where a registered client's own secret is
    kept_in: str = ""  # where the sign-in is, "" without one
    signed_in_at: float = 0.0
    account: str = ""  # whose it is, where the service said so
    problem: str = ""  # why it must be signed in to again
    writes: bool = False  # the person lets agents ask to change things in it (ADR 0697)

    @property
    def ready(self) -> bool:
        return self.open or bool(self.kept_in)


# ── The list ─────────────────────────────────────────────────

_threads = threading.Lock()


def _path() -> Path:
    return config.get_data_dir() / "connectors.json"


def _secrets_path() -> Path:
    return config.get_data_dir() / "connector-secrets.json"


# A name of its own, so that a test never reaches the machine's real keychain.
_keychain = system_keychain
_secrets = CredentialStore(SERVICE, _secrets_path, "sign-in", lambda: _keychain())


@contextlib.contextmanager
def _locked() -> Iterator[None]:
    """One change at a time, across every process that uses this data directory."""
    from ..queue_lock import try_lock
    deadline = time.monotonic() + LOCK_SECONDS
    busy = ConnectorError("Another Istaryo process is busy with the connectors. Try again")
    if not _threads.acquire(timeout=LOCK_SECONDS):
        raise busy
    try:
        while (file := try_lock(config.get_data_dir() / "connectors.lock")) is None:
            if time.monotonic() > deadline:
                raise busy
            time.sleep(0.05)
        try:
            yield
        finally:
            os.close(file)  # which releases the lock
    finally:
        _threads.release()


def _parse(row: Any) -> Connector | None:
    if not isinstance(row, dict) or row.get("kind") not in catalog.SERVICES:
        return None
    known = {field.name for field in fields(Connector)}
    try:
        return Connector(**{name: tuple(value) if isinstance(value, list) else value for name, value in row.items() if name in known})
    except TypeError:
        return None


def every() -> list[Connector]:
    """The connectors, in the order they were added."""
    rows = read_json(_path()).get("connectors", [])
    return [found for row in rows if (found := _parse(row))] if isinstance(rows, list) else []


def get(id: str) -> Connector:
    found = next((found for found in every() if found.id == id), None)
    if found is None:
        raise KeyError(f"There is no connector named {id}")
    return found


def visible(workspace: str) -> list[Connector]:
    """What the agents of a workspace may use: its own connectors and the shared ones."""
    return [found for found in every() if found.workspace in ("", workspace)]


def of(workspace: str, id: str) -> Connector | None:
    """The connector with that id among those the agents of a workspace may use."""
    return next((found for found in visible(workspace) if found.id == id), None)


def _known(workspace: Any) -> str:
    """The workspace a change names, or else the one open in the dashboard."""
    workspace = str(workspace or "") or config.get_active_workspace()
    if workspace not in config.get_known_workspaces():
        raise ConnectorError(f"There is no workspace named {workspace} any more. Reload the page")
    return workspace


def _put(found: Connector) -> None:
    known = every()
    rows = [found if other.id == found.id else other for other in known]
    _write(rows if any(other.id == found.id for other in known) else [*known, found])


def _write(connectors: list[Connector]) -> None:
    write_json(_path(), {**read_json(_path()), "connectors": [asdict(found) for found in connectors]})


# ── Credentials ──────────────────────────────────────────────

def _sign_in_name(found: Connector) -> str:
    """What a sign-in is kept under: its connector, the server it is for and
    the one that renews it. Should either address change, the sign-in is no
    longer found, rather than sent to the new one."""
    bound = hashlib.sha256(f"{found.url}\n{found.token_endpoint}".encode()).hexdigest()[:16]
    return f"{found.id} {bound}"


def _secret_name(found: Connector) -> str:
    return f"{_sign_in_name(found)} client"


_GOOGLE_ID = re.compile(r"[\w-]{1,200}\.apps\.googleusercontent\.com", re.A)


def google_clients() -> dict[str, str]:
    """The IDs of the person's own Google clients, and where the secret of
    each is. A client for personal use signs in only the Google account that
    made it, so there is one for each account."""
    kept = read_json(_path()).get("google")
    return {id: str(secret_in) for id, secret_in in kept.items() if _GOOGLE_ID.fullmatch(id)} if isinstance(kept, dict) else {}


def _google_secret_name(client_id: str) -> str:
    return f"google client {client_id}"


def _typed_google_client(client_id: Any, secret: Any) -> tuple[str, str]:
    client_id, secret = str(client_id or "").strip(), str(secret or "").strip()
    if not _GOOGLE_ID.fullmatch(client_id):
        raise ConnectorError("A Google client ID ends in .apps.googleusercontent.com. Copy it from the client you made in Google Cloud")
    if not re.fullmatch(r"[\x21-\x7e]{1,500}", secret):
        raise ConnectorError("Paste the client secret as Google shows it")
    return client_id, secret


def _keep_google_client(client_id: str, secret: str) -> None:
    clients = google_clients()
    clients[client_id] = _secrets.save(_google_secret_name(client_id), secret, clients.get(client_id, ""))
    write_json(_path(), {**read_json(_path()), "google": clients})


def _drop_google_client(client_id: str) -> None:
    clients = google_clients()
    _secrets.delete(_google_secret_name(client_id), clients.pop(client_id, ""))
    write_json(_path(), {**read_json(_path()), "google": clients})


def change_google_client(client_id: Any, new_id: Any, secret: Any) -> None:
    """Replace a Google client, or only its secret, for every connector that
    uses it. A sign-in belongs to the client that made it, so another client
    ends them."""
    from ..dispatch import stopgaps
    stopgaps.refuse_dispatched("changing a connector")
    new_id, secret = _typed_google_client(new_id, secret)
    with _locked():
        if client_id not in google_clients():
            raise KeyError("That Google client is no longer here. Reload the page")
        _keep_google_client(new_id, secret)
        if new_id == client_id:
            return
        for found in every():
            if catalog.is_google(found.kind) and found.client_id == client_id:
                _put(replace(_forget(found, "The Google client changed") if found.kept_in else found, client_id=new_id))
        _drop_google_client(client_id)


def client_of(found: Connector) -> Client:
    """As whom Istaryo renews this connector's sign-in."""
    if catalog.is_google(found.kind):
        secret = _secrets.read(_google_secret_name(found.client_id), google_clients().get(found.client_id, ""))
        if not secret:
            raise ConnectorError(f"The Google client of {found.name} is not on this computer. Ask the person to remove {found.name} "
                                 f"and add it again {WHERE}")
        return Client(found.client_id, secret, "client_secret_post")
    return Client(found.client_id, _secrets.read(_secret_name(found), found.secret_in), found.client_method)


# ── Changes, for the person ──────────────────────────────────

def _clean_name(raw: Any) -> str:
    name = " ".join(str(raw or "").split())
    if not name or not name.isprintable():
        raise ConnectorError("Give the connector a name")
    if len(name) > NAME_CHARS:
        raise ConnectorError(f"Keep the name under {NAME_CHARS + 1} characters")
    return name


def id_of(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


_CHANGES = re.compile(r"(?<![a-z])(write|edit|modify|update|create|delete|send|manage|admin|full)(?![a-z])", re.I)


def _to_ask(said: oauth.Found) -> tuple[str, ...]:
    """What a sign-in asks for until the person chooses: what the server says
    it needs, else what it offers, without the names that sound like changing
    things, since agents only read. A name is a hint; the person decides."""
    named = said.needed or said.offered
    return tuple(scope for scope in named if not _CHANGES.search(scope)) or named


def add(kind: Any, name: Any = "", url: Any = "", workspace: Any = "", google: Any = None) -> Connector:
    """Add a connector to a workspace. A server is asked how to sign in to it
    first. ``google`` names the client a Google service signs in with: its
    ``client_id``, and its ``client_secret`` unless Istaryo has it."""
    from ..dispatch import stopgaps
    stopgaps.refuse_dispatched("adding a connector")
    service = catalog.SERVICES.get(str(kind))
    if service is None:
        raise ConnectorError("Unknown kind of connector")
    workspace, secret = _known(workspace), ""
    name = _clean_name(name or ("" if kind == "server" else service.title))
    if not id_of(name):
        raise ConnectorError("Use at least one letter or number in the name")
    _refuse_taken(id_of(name), workspace)
    if service.url:
        google = google if isinstance(google, dict) else {}
        client_id = str(google.get("client_id") or "").strip()
        if google.get("client_secret") or client_id not in google_clients():
            client_id, secret = _typed_google_client(client_id, google.get("client_secret"))
        found = Connector(id_of(name), name, str(kind), service.url, workspace, scopes=service.scopes, client_id=client_id)
    else:
        url = oauth.clean_url(url)
        said = oauth.discover(url)
        found = Connector(id_of(name), name, str(kind), url, workspace, scopes=_to_ask(said),
                          offered=tuple(dict.fromkeys((*said.needed, *said.offered))), open=said.authority is None)
    with _locked():
        _refuse_taken(found.id, workspace)
        if secret:
            _keep_google_client(found.client_id, secret)
        _put(found)
    return found


def _refuse_taken(id: str, workspace: str) -> None:
    other = next((other for other in every() if other.id == id), None)
    if other is not None:
        where = f" in the workspace {other.workspace}" if other.workspace not in ("", workspace) else ""
        raise ConnectorError(f"There is already a connector named {other.name}{where}. Choose another name")


def share(id: str, shared: Any, workspace: Any = "") -> Connector:
    """Let the agents of every workspace use a connector, or only those of one."""
    from ..dispatch import stopgaps
    stopgaps.refuse_dispatched("sharing a connector")
    if not isinstance(shared, bool):
        raise ConnectorError("Say whether the connector is shared")
    with _locked():
        found = replace(get(id), workspace="" if shared else _known(workspace))
        _put(found)
        return found


def choose_scopes(id: str, scopes: Any) -> Connector:
    """What the next sign-in to a server asks for, out of what it offers."""
    with _locked():
        found = get(id)
        if not found.offered:
            return found
        found = replace(found, scopes=_offered(found, scopes))
        _put(found)
        return found


def _offered(found: Connector, chosen: Any) -> tuple[str, ...]:
    """The permissions the person chose, in the server's order."""
    if not isinstance(chosen, list) or not all(isinstance(scope, str) and scope in found.offered for scope in chosen):
        raise ConnectorError("The server does not offer that permission")
    if not chosen:
        raise ConnectorError("Choose at least one permission")
    return tuple(scope for scope in found.offered if scope in chosen)


def to_change(found: Connector, chosen: Any = None) -> tuple[str, ...]:
    """What the sign-in asks for that lets agents change things, () when the
    one there is already allows as much as the service has to give. ``chosen``
    are a server's permissions, out of what it offers."""
    if found.open:
        return ()
    if catalog.is_google(found.kind):
        service = catalog.SERVICES[found.kind]
        return () if set(service.adds) <= set(found.granted) else (*service.scopes, *service.adds, *catalog.GOOGLE_ACCOUNT)
    if not found.offered:
        return ()
    asked = _offered(found, chosen)
    return () if set(asked) <= set(found.granted) else asked


def wider(found: Connector) -> list[str]:
    """What the sign-in there is allows beyond reading, whether or not the
    person lets agents use it. For a server, a permission's name is a hint."""
    if catalog.is_google(found.kind):
        return [scope for scope in found.granted if scope in catalog.SERVICES[found.kind].adds]
    return [scope for scope in found.granted if scope != "offline_access" and (scope not in found.scopes or _CHANGES.search(scope))]


def to_add(found: Connector) -> list[str]:
    """What to suggest asking for so that agents can change things; of a server's permissions, those that sound like it."""
    if catalog.is_google(found.kind):
        return list(catalog.SERVICES[found.kind].adds)
    return [scope for scope in found.offered if _CHANGES.search(scope)]


def let_change(id: str, on: bool) -> Connector:
    """Whether agents may ask to change things, with the sign-in there is."""
    with _locked():
        found = get(id)
        if on and not found.ready:
            raise ConnectorError(f"Sign in to {found.name} first")
        found = replace(found, writes=on)
        _put(found)
        return found


def signed_in(id: str, authority: oauth.Authority, client: Client, port: int, resource: str, tokens: Tokens,
              asked: tuple[str, ...] | None = None) -> Connector:
    """Keep a sign-in the person just made, in place of any before it.
    ``asked`` is what one that lets agents change things asked for, None for
    one that only reads, which turns that off."""
    with _locked():
        before = get(id)
        google = catalog.is_google(before.kind)
        if google and before.client_id != client.id:
            raise ConnectorError("The Google client changed during the sign-in. Start again")
        granted = tokens.scopes if tokens.scopes is not None else before.scopes if asked is None else asked
        found = replace(before, granted=granted, resource=resource, writes=asked is not None, account=tokens.account,
                        token_endpoint=authority.token_endpoint, revocation_endpoint=authority.revocation_endpoint,
                        client_id=client.id, client_method="" if google else client.method,
                        port=0 if google else port, signed_in_at=time.time(), problem="")
        moved = _sign_in_name(before) != _sign_in_name(found)
        if moved:
            _drop_credentials(before)
        secret_in = "" if moved else before.secret_in
        if client.secret and not google:
            secret_in = _secrets.save(_secret_name(found), client.secret, secret_in)
        elif secret_in:
            _secrets.delete(_secret_name(found), secret_in)
            secret_in = ""
        found = replace(found, secret_in=secret_in, kept_in=_keep(found, tokens, "" if moved else before.kept_in))
        _put(found)
        _access.pop(id, None)
        if tokens.refresh:
            _access[id] = _sign_in(found), tokens
        return found


def sign_out(id: str) -> tuple[Connector, bool]:
    """Forget a sign-in here and at its service. Also returns whether the
    service confirmed it; False leaves the person to do it there."""
    from ..dispatch import stopgaps
    stopgaps.refuse_dispatched("signing out of a connector")
    with _locked():
        found = get(id)
        confirmed = _revoke(found)
        return _forget(found), confirmed


def remove(id: str) -> bool:
    """Delete a connector and its sign-in, and its Google client with the last
    connector that uses it; whether its service confirmed the sign-out."""
    from ..dispatch import stopgaps
    stopgaps.refuse_dispatched("removing a connector")
    with _locked():
        found = get(id)
        confirmed = _revoke(found)
        _forget(found)
        if catalog.is_google(found.kind) and not _others_of(found):
            _drop_google_client(found.client_id)
        _write([other for other in every() if other.id != id])
        return confirmed


def remove_workspace(workspace: str) -> Iterator[tuple[str, bool]]:
    """Remove the connectors of a workspace that is being deleted, before
    another one can take its name. Shared ones stay. The name of each as it
    goes, and whether its service confirmed the sign-out."""
    if not workspace:
        raise ValueError("Name the workspace")
    for found in every():
        if found.workspace == workspace:
            yield found.name, remove(found.id)


def _others_of(found: Connector) -> list[Connector]:
    """The other connectors that use the same Google client."""
    return [other for other in every() if other.id != found.id and catalog.is_google(other.kind) and other.client_id == found.client_id]


def _revoke(found: Connector) -> bool:
    if not found.kept_in:
        return True
    if catalog.is_google(found.kind) and any(other.kept_in for other in _others_of(found)):
        return False  # Google would end the other connector's sign-in with this one
    if not found.revocation_endpoint:
        return False
    try:
        kept = _kept(found)
        return oauth.revoke(found.revocation_endpoint, client_of(found), kept.get("refresh") or kept.get("access") or "")
    except ValueError:
        return False


def _drop_credentials(found: Connector) -> None:
    if found.kept_in:
        _secrets.delete(_sign_in_name(found), found.kept_in)
    if found.secret_in:
        _secrets.delete(_secret_name(found), found.secret_in)


def _forget(found: Connector, problem: str = "") -> Connector:
    """Delete the sign-in from this computer, keeping the connector."""
    _drop_credentials(found)
    _access.pop(found.id, None)
    found = replace(found, granted=(), kept_in="", secret_in="", client_id=found.client_id if catalog.is_google(found.kind) else "",
                    client_method="none", port=0, signed_in_at=0.0, account="", writes=False, problem=problem)
    _put(found)
    return found


# ── Tokens ───────────────────────────────────────────────────

# This process's access tokens, each with the sign-in it came from.
_access: dict[str, tuple[tuple[str, float], Tokens]] = {}


def _sign_in(found: Connector) -> tuple[str, float]:
    """Which sign-in this is. A later one, perhaps to another account, has the
    same name, and only the process that made it hears of it."""
    return _sign_in_name(found), found.signed_in_at


def _keep(found: Connector, tokens: Tokens, kept_in: str) -> str:
    """Keep what outlives this process: the refresh token or, from a service that gives none, the access token."""
    kept = {"refresh": tokens.refresh} if tokens.refresh else {"access": tokens.access, "expires_at": tokens.expires_at}
    return _secrets.save(_sign_in_name(found), json.dumps(kept), kept_in)


def _kept(found: Connector) -> dict:
    try:
        kept = json.loads(_secrets.read(_sign_in_name(found), found.kept_in) or "{}")
    except json.JSONDecodeError:
        kept = {}
    return kept if isinstance(kept, dict) else {}


def _current(tokens: Tokens) -> bool:
    return not tokens.expires_at or time.time() < tokens.expires_at - EARLY


def _again(name: str) -> SignInEnded:
    return SignInEnded(f"The sign-in to {name} ended. Ask the person to sign in again {WHERE}")


def _in_memory(found: Connector, refused: str) -> str:
    sign_in, tokens = _access.get(found.id, (None, None))
    good = tokens is not None and sign_in == _sign_in(found) and tokens.access != refused and _current(tokens)
    return tokens.access if good else ""


def _ended(found: Connector) -> None:
    log.warning("the sign-in to the connector %s ended", found.id)
    try:
        _forget(found, "The sign-in ended")
    except ValueError:  # a locked keychain keeps a sign-in that is of no use to anyone
        _put(replace(found, writes=False, problem="The sign-in ended"))


def access_token(id: str, refused: str = "") -> str:
    """A token for the connector's server, "" for one that needs none.
    ``refused`` is a token the server just turned down, so another is needed.
    Never opens a browser: a sign-in that ended says so."""
    found = get(id)
    if found.open:
        return ""
    if not found.kept_in:
        raise _again(found.name) if found.problem else SignInEnded(f"{found.name} is not signed in. Ask the person to sign in {WHERE}")
    if token := _in_memory(found, refused):
        return token
    with _locked():
        found = get(id)  # another process may have renewed it, or the person signed out, meanwhile
        if found.kept_in and (token := _in_memory(found, refused)):
            return token  # another call here renewed it while this one waited
        kept = _kept(found) if found.kept_in else {}
        refresh = kept.get("refresh")
        if not refresh:
            tokens = Tokens(str(kept.get("access") or ""), expires_at=float(kept.get("expires_at") or 0))
            if tokens.access and tokens.access != refused and _current(tokens):
                return tokens.access
            _ended(found)
            raise _again(found.name)
        try:
            tokens = oauth.renew(found.token_endpoint, client_of(found), refresh, found.resource)
        except SignInEnded as error:
            if isinstance(error, oauth.ClientRefused) and catalog.is_google(found.kind):
                # The person typed this client in, so a mistake in it can be put right.
                raise ConnectorError(f"Google does not accept the client ID and secret. Ask the person to enter them again {WHERE}") from error
            _ended(found)
            raise _again(found.name) from error
        if tokens.refresh and tokens.refresh != refresh:
            _put(replace(found, kept_in=_keep(found, tokens, found.kept_in)))
        _access[id] = _sign_in(found), tokens
        return tokens.access


# ── What the dashboard shows ─────────────────────────────────

def public(found: Connector) -> dict:
    """A connector as the dashboard shows it; never what signs in."""
    service = catalog.SERVICES[found.kind]
    return {"id": found.id, "name": found.name, "kind": found.kind, "url": found.url, "reads": service.reads,
            "changes": service.changes, "writes": found.writes, "adds": to_add(found), "wider": wider(found), "account": found.account,
            "shared": not found.workspace, "google_client": found.client_id if catalog.is_google(found.kind) else "",
            "scopes": list(found.scopes), "offered": list(found.offered), "granted": list(found.granted), "open": found.open,
            "ready": found.ready, "kept_in": found.kept_in, "signed_in_at": found.signed_in_at or None, "problem": found.problem}


def forget_all() -> Iterator[str]:
    """For uninstall: the name of each entry as it leaves the keychain. The
    owner-only file goes with the data directory."""
    from ..dispatch import stopgaps
    stopgaps.refuse_dispatched("removing connector sign-ins")
    if _keychain() is None:
        return
    entries = [(_sign_in_name(found), found.kept_in) for found in every()] + [(_secret_name(found), found.secret_in) for found in every()]
    for name, kept_in in [*entries, *((_google_secret_name(id), secret_in) for id, secret_in in google_clients().items())]:
        if kept_in != KEYCHAIN:
            continue
        try:
            _secrets.delete(name, kept_in)
        except ValueError:
            continue
        yield name


if __name__ == "__main__" and sys.argv[1:] == ["forget"]:
    for entry in forget_all():
        print(json.dumps(entry), flush=True)
