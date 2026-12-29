"""Signing in to an MCP server: OAuth 2.1 for a program on the person's computer.

Finding the server's authorization server (RFC 9728, RFC 8414), registering
Istaryo with it (RFC 7591), and exchanging, renewing and revoking tokens.

The MCP SDK has an OAuth client of its own, which is not used: it asks for
every scope a server advertises instead of the ones the person chose, renews
at the MCP server's host once its memory of the authorization server is gone,
and opens a browser from a background call when a renewal is refused.

No error here repeats what a server wrote, since it may quote a credential.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode, urlsplit

from ..loopback import on_this_computer

TIMEOUT = 20.0
MAX_ANSWER = 256 * 1024


class ConnectorError(ValueError):
    """Why a connector cannot do something, in words for the person."""


class SignInEnded(ConnectorError):
    """The service no longer accepts the sign-in: only a new one helps."""


class ClientRefused(SignInEnded):
    """The service no longer accepts Istaryo's registration, or the person's own client."""


@dataclass(frozen=True)
class Authority:
    """An authorization server: where a sign-in starts, and where its tokens come from."""
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str = ""
    revocation_endpoint: str = ""
    names_issuer: bool = False  # its answers carry ``iss`` (RFC 9207)
    offline: bool = False  # it gives refresh tokens for ``offline_access``


@dataclass(frozen=True)
class Client:
    """Istaryo as an authorization server knows it."""
    id: str
    secret: str = field(default="", repr=False)
    method: str = "none"


@dataclass(frozen=True)
class Tokens:
    access: str = field(repr=False)
    refresh: str = field(default="", repr=False)
    expires_at: float = 0.0  # 0: the server did not say
    scopes: tuple[str, ...] | None = None  # None: as asked
    account: str = ""  # the email address in the ID token, when one was asked for


@dataclass(frozen=True)
class Found:
    """What an MCP server says about signing in. ``authority`` is None when it needs none."""
    authority: Authority | None = None
    resource: str = ""
    offered: tuple[str, ...] = ()
    needed: tuple[str, ...] = ()


# ── Addresses ────────────────────────────────────────────────

def clean_url(raw: Any) -> str:
    """The address of an MCP server as the person entered it."""
    url = str(raw or "").strip()
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 — raises on a port that is no number
    except ValueError:
        raise ConnectorError("That address is not valid") from None
    if not url or parts.scheme not in ("http", "https") or not parts.hostname or not url.isprintable() or " " in url:
        raise ConnectorError("Enter the server's address, such as https://example.org/mcp")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ConnectorError("Leave names, passwords and anything after ? or # out of the address")
    if parts.scheme == "http" and not on_this_computer(url):
        raise ConnectorError("The address must start with https://, unless the server runs on this computer")
    return url


def _origin(url: str) -> tuple:
    parts = urlsplit(url)
    return parts.scheme, (parts.hostname or "").lower(), parts.port or {"https": 443, "http": 80}.get(parts.scheme)


def _trusted(url: Any, server: str) -> str:
    """An address the server named. It must be encrypted, and may be on this
    computer only when the server is: a remote server has no say in what
    Istaryo asks of the programs here."""
    if not isinstance(url, str) or not url.isprintable():
        raise ConnectorError("The server gave an address for signing in that is not valid")
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018
    except ValueError:
        parts = None
    if parts is None or not parts.hostname or parts.username or parts.password or parts.fragment \
            or parts.scheme not in ("http", "https"):
        raise ConnectorError("The server gave an address for signing in that is not valid")
    if on_this_computer(url) and not on_this_computer(server):
        raise ConnectorError("The server wants the sign-in to go to this computer, which only a server on it may ask")
    if parts.scheme == "http" and not on_this_computer(url):
        raise ConnectorError("The server wants the sign-in to go to an address that is not encrypted")
    return url


# ── Requests ─────────────────────────────────────────────────

def _ask(method: str, url: str, **request) -> tuple[int, Any, dict[str, str]]:
    """The status, the JSON object (None when it is none) and the headers of
    one answer. A redirect is an answer, not followed: it could carry a
    credential to another server."""
    import httpx
    host = urlsplit(url).hostname
    try:
        # A proxy is for other computers; one asked for this computer would get what signs in there.
        with httpx.Client(timeout=TIMEOUT, follow_redirects=False, trust_env=not on_this_computer(url)) as client, \
                client.stream(method, url, **request) as response:
            body = b""
            for part in response.iter_bytes():
                body += part
                if len(body) > MAX_ANSWER:
                    raise ConnectorError(f"{host} sent an answer that is too long")
    except httpx.TimeoutException as error:
        raise ConnectorError(f"{host} did not answer in time") from error
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        raise ConnectorError(f"{host} cannot be reached from this computer") from error
    try:
        found = json.loads(body)
    except ValueError:
        found = None
    return response.status_code, found if isinstance(found, dict) else None, dict(response.headers)


def _words(raw: Any) -> tuple[str, ...]:
    """Scopes, from a list or a string with spaces."""
    parts = raw.split() if isinstance(raw, str) else raw if isinstance(raw, list) else []
    return tuple(dict.fromkeys(part for part in parts[:200]
                               if isinstance(part, str) and re.fullmatch(r"[\x21\x23-\x5b\x5d-\x7e]{1,300}", part)))


def _code(answer: dict | None) -> str:
    """The error's code, such as ``invalid_grant``; the description is the server's own text and is left out."""
    code = (answer or {}).get("error")
    return code if isinstance(code, str) and re.fullmatch(r"[a-z0-9_]{1,60}", code) else ""


# ── Finding where to sign in ─────────────────────────────────

_HELLO = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "istaryo", "version": "1"}}}


def _challenge(headers: dict[str, str]) -> dict[str, str]:
    found = re.search(r"\bBearer\b(.*)", headers.get("www-authenticate", ""), re.I | re.S)
    return {name.lower(): value for name, value in re.findall(r'(\w+)="([^"]*)"', found.group(1))} if found else {}


def _well_known(name: str, url: str) -> str:
    scheme, _, rest = url.partition("://")
    host, slash, path = rest.partition("/")
    return f"{scheme}://{host}/.well-known/{name}{(slash + path).rstrip('/')}"


def _covers(resource: str, url: str) -> bool:
    """Whether ``resource`` is the MCP server at ``url`` or an address above it."""
    above = urlsplit(resource).path.rstrip("/") + "/"
    return _origin(resource) == _origin(url) and (urlsplit(url).path.rstrip("/") + "/").startswith(above)


def _authority(issuer: str, server: str) -> Authority | None:
    _trusted(issuer, server)
    places = [_well_known("oauth-authorization-server", issuer), _well_known("openid-configuration", issuer)]
    if urlsplit(issuer).path.strip("/"):
        places.append(issuer.rstrip("/") + "/.well-known/openid-configuration")
    for place in places:
        status, answer, _ = _ask("GET", place, headers={"Accept": "application/json"})
        if status != 200 or answer is None:
            continue
        # Whoever publishes the document speaks for the issuer it names, and no other (RFC 8414, 3.3).
        if answer.get("issuer") != issuer:
            raise ConnectorError("The sign-in server's description names another server")
        if "S256" not in (answer.get("code_challenge_methods_supported") or []):
            raise ConnectorError("The sign-in server does not support PKCE, which protects the sign-in")
        optional = {name: _trusted(answer[name], server) if answer.get(name) else ""
                    for name in ("registration_endpoint", "revocation_endpoint")}
        return Authority(issuer, _trusted(answer.get("authorization_endpoint"), server), _trusted(answer.get("token_endpoint"), server),
                         names_issuer=answer.get("authorization_response_iss_parameter_supported") is True,
                         offline="offline_access" in _words(answer.get("scopes_supported")), **optional)
    return None


def discover(url: str) -> Found:
    """How to sign in to the MCP server at ``url``. Some, Google's among
    them, greet anyone and ask for the sign-in at the first tool, so a server
    needs none only when it does not describe one either."""
    status, _, headers = _ask("POST", url, json=_HELLO, headers={"Accept": "application/json, text/event-stream"})
    greeted = status == 200
    if not greeted and status != 401:
        raise ConnectorError(f"There is no MCP server at that address: it answered with {status}" if status != 403 else
                             "The server refuses this computer. Check that it may be reached from here, over a VPN if it needs one")
    said = {} if greeted else _challenge(headers)
    parts = urlsplit(url)
    server = f"{parts.scheme}://{parts.netloc}"
    places = [_well_known("oauth-protected-resource", url), _well_known("oauth-protected-resource", server)]
    if said.get("resource_metadata"):
        if _origin(said["resource_metadata"]) != _origin(url):
            raise ConnectorError("The server's description of its sign-in is on another server")
        places.insert(0, said["resource_metadata"])
    described: dict = {}
    for place in dict.fromkeys(places):
        status, answer, _ = _ask("GET", place, headers={"Accept": "application/json"})
        if status == 200 and answer is not None:
            described = answer
            break
    if greeted and not described.get("authorization_servers"):
        return Found()
    resource = described.get("resource") or url
    if not isinstance(resource, str) or not _covers(resource, url):
        raise ConnectorError("The server's description of its sign-in is for another address")
    issuers = described.get("authorization_servers") or [server]
    authority = _authority(issuers[0], url) if isinstance(issuers, list) and isinstance(issuers[0], str) else None
    if authority is None:
        raise ConnectorError("The server asks for a sign-in but does not say where. It may only accept a key, which connectors cannot use yet")
    offered = tuple(scope for scope in _words(described.get("scopes_supported")) if scope != "offline_access")
    return Found(authority, resource, offered, _words(said.get("scope")))


# ── Signing in ───────────────────────────────────────────────

def register(authority: Authority, redirect_uri: str, scopes: Iterable[str]) -> Client:
    """Have the authorization server know Istaryo as a program on this computer."""
    if not authority.registration_endpoint:
        raise ConnectorError("The sign-in server does not let new programs register themselves, which connectors need")
    asked = {"client_name": "Istaryo", "redirect_uris": [redirect_uri], "grant_types": ["authorization_code", "refresh_token"],
             "response_types": ["code"], "token_endpoint_auth_method": "none", "application_type": "native"}
    if scope := " ".join(_with_offline(authority, scopes)):
        asked["scope"] = scope
    status, answer, _ = _ask("POST", authority.registration_endpoint, json=asked)
    client = (answer or {}).get("client_id")
    if status not in (200, 201) or not isinstance(client, str) or not client:
        raise ConnectorError(f"The sign-in server did not register Istaryo ({_code(answer) or status})")
    secret = answer.get("client_secret")
    secret = secret if isinstance(secret, str) else ""
    method = answer.get("token_endpoint_auth_method") or ("client_secret_basic" if secret else "none")
    if method not in ("none", "client_secret_post", "client_secret_basic"):
        raise ConnectorError("The sign-in server wants a kind of proof from programs that Istaryo cannot give")
    return Client(client, secret, method)


def _with_offline(authority: Authority, scopes: Iterable[str]) -> list[str]:
    return [*scopes, *(["offline_access"] if authority.offline else [])]


def new_verifier() -> str:
    return secrets.token_urlsafe(48)


def authorize_url(authority: Authority, client: Client, redirect_uri: str, scopes: Iterable[str], state: str,
                  verifier: str, resource: str, extra: dict[str, str]) -> str:
    """The page the person signs in on."""
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    asked = {"response_type": "code", "client_id": client.id, "redirect_uri": redirect_uri, "state": state,
             "code_challenge": challenge, "code_challenge_method": "S256", **extra}
    if scope := " ".join(_with_offline(authority, scopes)):
        asked["scope"] = scope
    if resource:
        asked["resource"] = resource
    joint = "&" if urlsplit(authority.authorization_endpoint).query else "?"
    return authority.authorization_endpoint + joint + urlencode(asked)


def _token_request(endpoint: str, client: Client, form: dict[str, str]) -> tuple[int, dict | None]:
    auth = None
    form = {"client_id": client.id, **form}
    if client.method == "client_secret_post":
        form["client_secret"] = client.secret
    elif client.method == "client_secret_basic":
        from urllib.parse import quote_plus
        auth = quote_plus(client.id), quote_plus(client.secret)
        del form["client_id"]
    status, answer, _ = _ask("POST", endpoint, data=form, auth=auth, headers={"Accept": "application/json"})
    return status, answer


def _tokens(answer: dict) -> Tokens:
    access, refresh, seconds = answer.get("access_token"), answer.get("refresh_token"), answer.get("expires_in")
    if not isinstance(access, str) or not access.isascii() or not access.isprintable() or not access \
            or str(answer.get("token_type", "bearer")).lower() != "bearer":
        raise ConnectorError("The sign-in server did not give a token Istaryo can use")
    seconds = float(seconds) if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) and seconds > 0 else 0.0
    return Tokens(access, refresh if isinstance(refresh, str) else "", time.time() + seconds if seconds else 0.0,
                  _words(answer["scope"]) if isinstance(answer.get("scope"), str) else None, _account(answer.get("id_token")))


def _account(id_token: Any) -> str:
    """Whose sign-in it is, to show the person. The token comes straight from
    the server that gives the credentials, over TLS, so its signature adds
    nothing (OpenID Connect Core, 3.1.3.7); nothing is allowed by it."""
    try:
        body = id_token.split(".")[1]
        email = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))).get("email")
    except (AttributeError, IndexError, ValueError):
        return ""
    return email if isinstance(email, str) and email.isprintable() and len(email) <= 254 else ""


def exchange(authority: Authority, client: Client, code: str, verifier: str, redirect_uri: str, resource: str) -> Tokens:
    form = {"grant_type": "authorization_code", "code": code, "code_verifier": verifier, "redirect_uri": redirect_uri}
    status, answer = _token_request(authority.token_endpoint, client, {**form, **({"resource": resource} if resource else {})})
    if status != 200 or answer is None:
        reason = _code(answer) or str(status)
        raise ConnectorError(f"The sign-in was not completed ({reason}). " + (
            "Check the client ID and secret" if reason in ("invalid_client", "unauthorized_client") else "Try again"))
    return _tokens(answer)


def renew(token_endpoint: str, client: Client, refresh: str, resource: str) -> Tokens:
    """New tokens for a sign-in. ``token_endpoint`` is the one it came from."""
    form = {"grant_type": "refresh_token", "refresh_token": refresh, **({"resource": resource} if resource else {})}
    status, answer = _token_request(token_endpoint, client, form)
    if status == 200 and answer is not None:
        return _tokens(answer)
    code = _code(answer)
    if code == "invalid_grant":
        raise SignInEnded("The sign-in ended")
    if code in ("invalid_client", "unauthorized_client"):
        raise ClientRefused("The service does not accept the client")
    raise ConnectorError(f"{urlsplit(token_endpoint).hostname} could not renew the sign-in just now ({code or status}). Try again later")


def revoke(endpoint: str, client: Client, token: str) -> bool:
    """Have the service forget a sign-in; whether it said so."""
    try:
        status, _ = _token_request(endpoint, client, {"token": token})
    except ConnectorError:
        return False
    return status == 200
