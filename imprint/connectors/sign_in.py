"""Waiting for the browser to come back from a sign-in.

The service sends the browser to an address on this computer (RFC 8252). It
cannot be one of the dashboard's: its routes refuse requests that come from
another site (ADR 0355, ADR 0367), and this one always does. So each sign-in
listens on a port of its own, on this computer only, for one answer that
carries the sign-in's own ``state``, and for ten minutes at most.
"""
from __future__ import annotations

import hmac
import logging
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import catalog, oauth, store
from .oauth import ConnectorError

log = logging.getLogger("imprint.connectors")

WAIT_SECONDS = 600.0
_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Istaryo</title><style>:root{{color-scheme:light dark}}body{{font:1rem/1.6 system-ui,sans-serif;max-width:32rem;
margin:20vh auto;padding:0 1.5rem}}h1{{font-size:1.4rem}}</style><h1>{title}</h1><p>{text}</p></html>"""


class _Listener(ThreadingHTTPServer):
    daemon_threads = True
    # Another program must not be able to listen on the same port and take the
    # answer. Windows allows that with this option; elsewhere it only means
    # that the port can be used again right after the last sign-in.
    allow_reuse_address = sys.platform != "win32"
    allow_reuse_port = False

    def server_bind(self) -> None:
        if sys.platform == "win32":
            import socket
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address) -> None:
        pass  # a browser that went away; the default prints the request


class SignIn:
    """One sign-in, from opening its page to the answer. ``asked`` is what
    one that lets agents change things asks for; without it, the one that
    only reads asks for the connector's own ``scopes``."""

    def __init__(self, found: store.Connector, asked: tuple[str, ...] = ()):
        self.connector = found
        self.changes = bool(asked)
        self._asked = asked or found.scopes
        self.error = ""
        self.done = threading.Event()
        self._answered = threading.Lock()
        self._state, self._verifier = secrets.token_urlsafe(32), oauth.new_verifier()
        google = catalog.is_google(found.kind)
        if google:
            self._authority, self._resource = catalog.GOOGLE, ""
        else:
            said = oauth.discover(found.url)
            if said.authority is None:
                raise ConnectorError(f"{found.name} no longer asks for a sign-in. Remove it and add it again")
            self._authority, self._resource = said.authority, said.resource
        self._server = self._listen(found.port)
        try:
            self._port = self._server.server_port
            self.redirect_uri = f"http://127.0.0.1:{self._port}/"
            # A client is registered with the permissions it asks for, so one that asks for more is another.
            known = (found.port == self._port and found.client_id and found.token_endpoint == self._authority.token_endpoint
                     and not asked)
            self._client = (store.client_of(found) if google or known else
                            oauth.register(self._authority, self.redirect_uri, self._asked))
            self.url = oauth.authorize_url(self._authority, self._client, self.redirect_uri, self._asked, self._state, self._verifier,
                                           self._resource, catalog.GOOGLE_ASKS if google else {})
        except BaseException:
            self._server.server_close()
            raise
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True, name="connector-sign-in").start()
        threading.Thread(target=self._close_when_done, daemon=True, name="connector-sign-in-end").start()

    def _listen(self, port: int) -> _Listener:
        handler = type("Handler", (_Handler,), {"sign_in": self})
        try:
            return _Listener(("127.0.0.1", port), handler)
        except OSError:
            if not port:
                raise ConnectorError("Istaryo could not open a port on this computer for the sign-in to come back to") from None
            return _Listener(("127.0.0.1", 0), handler)

    def _close_when_done(self) -> None:
        if not self.done.wait(WAIT_SECONDS):
            self.error = "Nobody signed in within ten minutes. Start again"
            self.done.set()
        time.sleep(0.5)  # for the last page to reach the browser
        self._server.shutdown()
        self._server.server_close()

    def cancel(self) -> None:
        self.done.set()

    def answer(self, query: dict[str, list[str]]) -> str | None:
        """Take the browser's answer. None when it is not for this sign-in,
        which then keeps waiting; else "" or what went wrong."""
        if any(len(values) != 1 for values in query.values()):
            return None
        said = {name: values[0] for name, values in query.items()}
        if not hmac.compare_digest(said.get("state", "").encode(), self._state.encode()):
            return None
        with self._answered:
            if self.done.is_set():
                return self.error or None
            try:
                self._finish(said)
            except (ValueError, KeyError) as error:
                self.error = str(error.args[0])
            except Exception as error:  # noqa: BLE001 — the person must hear of it; the text may quote a credential
                log.error("a connector's sign-in failed: %s", type(error).__name__)
                self.error = "Istaryo could not keep the sign-in. Try again"
            self.done.set()
            return self.error

    def _finish(self, said: dict[str, str]) -> None:
        issuer = said.get("iss")
        if (issuer is None and self._authority.names_issuer) or (issuer is not None and issuer != self._authority.issuer):
            raise ConnectorError("The answer came from another sign-in server, so it was not used")
        name = self.connector.name
        if said.get("error"):
            raise ConnectorError(f"{name} was not connected: the sign-in was declined" if said["error"] == "access_denied" else
                                 f"{name} was not connected: its sign-in page reported a problem. Try again")
        if not said.get("code"):
            raise ConnectorError(f"{name} was not connected: its sign-in page sent no answer. Try again")
        tokens = oauth.exchange(self._authority, self._client, said["code"], self._verifier, self.redirect_uri, self._resource)
        asked = self._asked
        if self.changes:
            needed = set(store.to_add(self.connector)) if catalog.is_google(self.connector.kind) else set(asked) - set(self.connector.granted)
            if tokens.scopes is not None and not needed & set(tokens.scopes):
                raise ConnectorError(f"Agents still cannot change anything in {name}: the sign-in page did not allow it. The sign-in you had "
                                     "is still there. To try again, turn the switch on and allow every permission the page asks for")
        elif asked and tokens.scopes is not None and not set(asked) & set(tokens.scopes):
            raise ConnectorError(f"{name} was not connected: reading was not allowed on the sign-in page. Sign in again and tick it")
        if self.done.is_set():
            raise ConnectorError("The sign-in was cancelled")
        store.signed_in(self.connector.id, self._authority, self._client, self._port, self._resource, tokens, asked if self.changes else None)


class _Handler(BaseHTTPRequestHandler):
    sign_in: SignIn
    timeout = 10

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        # A name that a web page has pointed at this computer is not this address.
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}" or parts.path != "/":
            return self._page(404, "Nothing here", "This address only waits for a sign-in to come back.")
        wrong = self.sign_in.answer(parse_qs(parts.query, keep_blank_values=True, max_num_fields=20))
        if wrong is None:
            self._page(400, "This is not the sign-in Istaryo waits for", "Start again from Connectors in the dashboard.")
        elif wrong:
            self._page(400, "Not connected", "Go back to Istaryo: Connectors in the dashboard says what happened.")
        else:
            self._page(200, "Connected", "You can close this tab and go back to Istaryo.")

    def _page(self, status: int, title: str, text: str) -> None:
        body = _PAGE.format(title=title, text=text).encode()
        self.send_response(status)
        for name, value in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                            ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"), ("Connection", "close"),
                            ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args) -> None:
        pass  # the request holds the code


# ── The dashboard's side ─────────────────────────────────────

_lock = threading.Lock()
_started: dict[str, SignIn] = {}


def start(id: str, scopes: list[str] | None = None) -> str:
    """Begin a sign-in that only reads and return its page, for the person's
    browser. An earlier one for the same connector ends."""
    from ..dispatch import stopgaps
    stopgaps.refuse_dispatched("signing in to a connector")
    return _begin(store.get(id) if scopes is None else store.choose_scopes(id, scopes))


def let_change(id: str, on: Any, scopes: Any = None) -> str:
    """Turn on or off that agents may ask to change things in a connector
    (ADR 0702). Returns the page of the sign-in that takes, which turns it on
    once the person allows it there, or "" when it is done. Turning it off
    holds at once, whatever the sign-in there is still allows."""
    from ..dispatch import stopgaps
    stopgaps.refuse_dispatched("letting agents change things in a connector")
    if not isinstance(on, bool):
        raise ConnectorError("Say whether agents may change things")
    if not on:
        cancel(id)
        store.let_change(id, False)
        return ""
    found = store.get(id)
    if not found.ready:
        raise ConnectorError(f"Sign in to {found.name} first")
    if asked := store.to_change(found, scopes):
        return _begin(found, asked)
    cancel(id)
    store.let_change(id, True)
    return ""


def _begin(found: store.Connector, asked: tuple[str, ...] = ()) -> str:
    id = found.id
    if found.open:
        raise ConnectorError(f"{found.name} needs no sign-in")
    cancel(id)
    begun = SignIn(found, asked)
    with _lock:
        other, _started[id] = _started.get(id), begun
    if other is not None:
        other.cancel()
    return begun.url


def cancel(id: str) -> None:
    with _lock:
        begun = _started.pop(id, None)
    if begun is not None:
        begun.cancel()


def state(id: str) -> dict:
    """Whether a sign-in waits for the browser, whether it is one that lets
    agents change things, and what went wrong with the last one."""
    with _lock:
        begun = _started.get(id)
    return {"waiting": begun is not None and not begun.done.is_set(), "asks_changes": begun is not None and begun.changes,
            "error": begun.error if begun is not None else ""}
