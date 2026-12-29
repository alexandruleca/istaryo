"""Listing and calling a connector's tools.

``tools`` and ``call`` are for agents and only read. Which tools those are is
the server's word: while the sign-in to a service in ``catalog`` allows
nothing but reading, a wrong mark could not change anything there, and once
it allows more, only the tools ``catalog`` knows to read count as reading.

Everything else counts as changing something, whatever the server says of it
or leaves out. ``change`` runs one of those, once, and only for a change that
the person approved (``changes``, ADR 0697).
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

from . import catalog, oauth, outside, store
from .oauth import ConnectorError, SignInEnded

CALL_SECONDS = 90.0
CONNECT_SECONDS = 10.0
TOOLS_SECONDS = 600.0  # how long a list of tools is good for
ANSWER_CHARS = 60_000
MAX_BYTES = 8 * 1024 * 1024
ERROR_CHARS = 2000


class ToolFailed(ConnectorError):
    """A tool answered with an error. ``text`` is in the server's own words,
    so the message marks it as outside data like any other answer."""

    def __init__(self, name: str, text: str):
        super().__init__(f"{name} answered with an error" + (f":\n{outside.wrap(name, text)}" if text else ""))
        self.text = text


class NotDone(ConnectorError):
    """A change that certainly did not happen."""


class AnswerLost(ConnectorError):
    """A change that was sent and may have happened: its answer never came,
    or could not be read. It must not be repeated without looking first."""


class _Refused(Exception):
    """The server turned down the request itself, before any MCP answer."""

    def __init__(self, status: int):
        super().__init__(status)
        self.status = status


class _Once:
    """Lets one tool call leave this computer, and remembers whether it may
    have been carried out."""

    def __init__(self) -> None:
        self.left = False
        self.may_be_done = False

    def leaves(self) -> None:
        if self.left:
            raise ConnectorError("A change is never sent twice")
        self.left = self.may_be_done = True


class _Watch:
    """Makes the MCP client's requests and notices the ones that fail.

    The client library reports a refused token as "an error response", and
    waits out its whole time for a server that is not there.
    """

    def __init__(self, url: str, once: _Once | None = None) -> None:
        self.once = once
        self.failed: asyncio.Future = asyncio.get_running_loop().create_future()
        self.proxied = not oauth.on_this_computer(url)
        self.left = MAX_BYTES

    def fail(self, error: Exception) -> None:
        if not self.failed.done():
            self.failed.set_exception(error)

    def client(self, headers=None, auth=None, **_):
        import httpx2
        watch = self

        class Counted(httpx2.AsyncByteStream):
            """An answer as it arrives. Most do not say how long they are."""

            def __init__(self, stream):
                self.stream = stream

            async def __aiter__(self):
                async for part in self.stream:
                    watch.left -= len(part)
                    if watch.left < 0:
                        watch.fail(ConnectorError("The answer is too long. Ask for less"))
                        raise httpx2.ReadError("too long")
                    yield part

            async def aclose(self):
                await self.stream.aclose()

        class Client(httpx2.AsyncClient):
            async def send(self, request, **options):
                change = watch.once if watch.once is not None and _is_tool_call(request) else None
                try:
                    if change is not None:
                        change.leaves()
                    response = await super().send(request, **options)
                except ConnectorError as error:
                    watch.fail(error)
                    raise httpx2.RequestError(str(error)) from error
                except httpx2.TransportError as error:
                    if change is not None and isinstance(error, (httpx2.ConnectError, httpx2.ConnectTimeout)):
                        change.may_be_done = False  # there was no connection to send it over
                    watch.fail(error)
                    raise
                if change is not None and 400 <= response.status_code < 500 and response.status_code != 408:
                    change.may_be_done = False  # turned down at the door
                if request.method == "POST" and (response.status_code in (401, 403, 429) or response.status_code >= 500):
                    watch.fail(_Refused(response.status_code))
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    watch.fail(ConnectorError("The server sent a compressed answer, which was not asked for"))
                response.stream = Counted(response.stream)
                return response

        # The MCP library follows a redirect only within the server's own origin, so none takes the token elsewhere.
        # What is counted is what is kept only without compression, so an answer that comes compressed all the same is refused.
        return Client(headers={**dict(headers or {}), "accept-encoding": "identity"}, auth=auth, follow_redirects=False,
                      trust_env=self.proxied, timeout=httpx2.Timeout(CALL_SECONDS, connect=CONNECT_SECONDS))


def _is_tool_call(request: Any) -> bool:
    if request.method != "POST":
        return False
    try:
        return json.loads(request.content).get("method") == "tools/call"
    except (AttributeError, ValueError):
        return False


async def _session(found: store.Connector, token: str, act: Callable[[Any], Awaitable[Any]], once: _Once | None = None) -> Any:
    from fastmcp import Client
    from fastmcp.client.transports.http import StreamableHttpTransport
    watch = _Watch(found.url, once)

    async def work():
        transport = StreamableHttpTransport(found.url, auth=token or None, httpx_client_factory=watch.client)
        async with Client(transport, name="istaryo", timeout=CALL_SECONDS) as client:
            return await act(client)

    task = asyncio.create_task(work())
    try:
        done, _ = await asyncio.wait({task, watch.failed}, timeout=CALL_SECONDS, return_when=asyncio.FIRST_COMPLETED)
        if watch.failed in done:
            watch.failed.result()  # raises
        if not done:
            raise TimeoutError
        return task.result()
    finally:
        watch.failed.cancel()
        if not task.done():
            task.cancel()
        await asyncio.wait({task}, timeout=2)
        if task.done() and not task.cancelled():
            task.exception()  # seen


def _run(found: store.Connector, act: Callable[[Any], Awaitable[Any]], once: _Once | None = None) -> Any:
    """One exchange with the connector's server. A token it turns down is
    renewed once and the exchange repeated, which is safe while it only
    reads: with ``once``, for a change, only until its call has left."""
    host = urlsplit(found.url).hostname
    token = store.access_token(found.id)
    for last in (False, True):
        try:
            return asyncio.run(_session(found, token, act, once))
        except _Refused as error:
            if error.status == 401 and not last and not found.open and not (once and once.left):
                token = store.access_token(found.id, refused=token)
                continue
            if error.status == 401:
                raise SignInEnded(f"{found.name} does not accept its sign-in. Ask the person to sign in again {store.WHERE}") from None
            if error.status == 403:
                raise ConnectorError(f"{found.name} did not allow this: the sign-in may not cover it, or the service is not switched on "
                                     "for the person's account or project") from None
            raise ConnectorError(f"{found.name} takes no more requests for now. Try again later" if error.status == 429 else
                                 f"{found.name} has a problem of its own ({error.status}). Try again later") from None
        except (ConnectorError, KeyError):
            raise
        except TimeoutError:
            raise ConnectorError(f"{found.name} did not answer in time") from None
        except Exception as error:  # noqa: BLE001 — the client library raises many kinds; none may carry a token to an agent
            import httpx2
            if isinstance(error, httpx2.TransportError):
                raise ConnectorError(f"{host} cannot be reached from this computer. It may need a VPN, or not be running") from None
            raise ConnectorError(f"{found.name} did not answer as an MCP server does ({type(error).__name__})") from None
    raise AssertionError("unreachable")


# ── Tools ────────────────────────────────────────────────────

_tools: dict[tuple[str, str, float], tuple[float, list[dict]]] = {}


def _listed(tool: Any) -> dict:
    marks = tool.annotations
    return {"name": tool.name, "description": (tool.description or tool.title or "").strip(), "input": tool.input_schema,
            "marked": getattr(marks, "read_only_hint", None) is True, "destructive": getattr(marks, "destructive_hint", None)}


def _reads(found: store.Connector, row: dict) -> bool:
    known = catalog.SERVICES[found.kind].reading
    return row["marked"] and (not known or row["name"] in known or not store.wider(found))


def _every(found: store.Connector) -> list[dict]:
    known = found.id, found.url, found.signed_in_at
    kept = _tools.get(known)
    if kept is not None and found.ready and time.monotonic() - kept[0] < TOOLS_SECONDS:
        return kept[1]
    listed = [_listed(tool) for tool in _run(found, lambda client: client.list_tools())]
    _tools[known] = time.monotonic(), listed
    return listed


def tools(id: str) -> list[dict]:
    """The connector's reading tools: ``name``, ``description`` and ``input``, the schema of its arguments."""
    found = store.get(id)
    return [{key: row[key] for key in ("name", "description", "input")} for row in _every(found) if _reads(found, row)]


def changing(id: str) -> list[dict]:
    """The tools that change something, or may: all that are not known to
    read. None while the person does not let agents change things. Besides
    what ``tools`` gives, ``destructive`` is whether the server says one may
    delete or overwrite, None when it says nothing."""
    found = store.get(id)
    if not found.writes:
        return []
    withheld = catalog.SERVICES[found.kind].withheld
    return [{key: row[key] for key in ("name", "description", "input", "destructive")} for row in _every(found)
            if not _reads(found, row) and row["name"] not in withheld]


def first_line(text: str) -> str:
    """A tool's description as a list shows it: its first sentence."""
    line = " ".join(text.split())
    end = re.search(r"[.!?](?=\s|$)", line)
    line = line[:end.end()] if end else line
    return line if len(line) <= 200 else line[:199] + "…"


def call(id: str, tool: str, arguments: dict | None = None) -> str:
    """What a reading tool answers, as text."""
    found = store.get(id)
    if not any(row["name"] == tool for row in tools(id)):
        raise ConnectorError(f'{found.name} has no reading tool named {tool}. action="tools" lists what it has')
    answer = _run(found, lambda client: client.call_tool(tool, arguments or {}, raise_on_error=False))
    text = _text(answer)
    if answer.is_error:
        raise ToolFailed(found.name, text[:ERROR_CHARS])
    if len(text) > ANSWER_CHARS:
        text = f"{text[:ANSWER_CHARS]}\n[Cut at {ANSWER_CHARS:,} of {len(text):,} characters. Ask for fewer results or one item to see the rest.]"
    return text or "(an empty answer)"


# What a server answers to a call it did not even begin: no such tool, wrong
# arguments, or a way of asking the person that this client did not offer.
_NOT_BEGUN = (-32700, -32600, -32601, -32602, -32021)


def change(approved: store.Connector, tool: str, arguments: dict) -> str:
    """Run a changing tool once, for the person who approved exactly this with
    the sign-in ``approved``. Raises NotDone when nothing was changed,
    AnswerLost when nobody can tell, and ToolFailed with the tool's own error.
    Only ``changes`` may call it."""
    from mcp.shared.exceptions import MCPError
    from mcp.types import InputRequiredResult
    once = _Once()

    async def act(client: Any) -> Any:
        row = next((row for row in map(_listed, await client.list_tools()) if row["name"] == tool), None)
        now = store.get(approved.id)
        if (now.url, now.signed_in_at, now.writes) != (approved.url, approved.signed_in_at, True):
            raise NotDone(f"{approved.name} was signed in to anew or switched back to reading meanwhile")
        if row is None or tool in catalog.SERVICES[now.kind].withheld:
            raise NotDone(f"{approved.name} no longer has a tool named {tool}")
        try:
            # The session's own call: the client's would ask again by itself after an answer that wants more input.
            return await client.session.call_tool(tool, arguments, allow_input_required=True)
        except MCPError as error:
            if error.code in _NOT_BEGUN:
                raise NotDone(f"{approved.name} did not take the call. It may want other arguments") from None
            raise

    try:
        answer = _run(approved, act, once)
    except NotDone:
        raise
    except (ConnectorError, KeyError) as error:
        why = str(error.args[0])
        raise (AnswerLost if once.may_be_done else NotDone)(why) from error
    if isinstance(answer, InputRequiredResult):
        raise NotDone(f"{approved.name} wants to ask the person something itself first, which Istaryo cannot pass on")
    text = _text(answer)
    if answer.is_error:
        raise ToolFailed(approved.name, text[:ERROR_CHARS])
    return text if len(text) <= ANSWER_CHARS else f"{text[:ANSWER_CHARS]}\n[Cut at {ANSWER_CHARS:,} of {len(text):,} characters]"


def _text(answer: Any) -> str:
    parts = []
    for block in answer.content or []:
        if block.type == "text":
            parts.append(block.text)
        elif block.type == "resource" and isinstance(getattr(block.resource, "text", None), str):
            parts.append(block.resource.text)
        elif block.type == "resource_link":
            parts.append(f"[{block.name}: {block.uri}]")
        else:
            parts.append(f"[{block.type} left out]")
    if not parts and answer.structured_content is not None:
        parts.append(json.dumps(answer.structured_content, ensure_ascii=False))
    return "\n".join(parts)
