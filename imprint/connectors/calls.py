"""Listing and calling a connector's tools, for agents.

Only a tool its server marks as reading is offered or called. The mark is the
server's word; for the services in ``catalog`` the sign-in itself allows
nothing but reading, so a wrong mark could not change anything there.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

from . import oauth, outside, store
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


class _Refused(Exception):
    """The server turned down the request itself, before any MCP answer."""

    def __init__(self, status: int):
        super().__init__(status)
        self.status = status


class _Watch:
    """Makes the MCP client's requests and notices the ones that fail.

    The client library reports a refused token as "an error response", and
    waits out its whole time for a server that is not there.
    """

    def __init__(self, url: str) -> None:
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
                try:
                    response = await super().send(request, **options)
                except httpx2.TransportError as error:
                    watch.fail(error)
                    raise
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


async def _session(found: store.Connector, token: str, act: Callable[[Any], Awaitable[Any]]) -> Any:
    from fastmcp import Client
    from fastmcp.client.transports.http import StreamableHttpTransport
    watch = _Watch(found.url)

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


def _run(found: store.Connector, act: Callable[[Any], Awaitable[Any]]) -> Any:
    """One exchange with the connector's server. A token it turns down is
    renewed once and the exchange repeated, which is safe since it only reads."""
    host = urlsplit(found.url).hostname
    token = store.access_token(found.id)
    for last in (False, True):
        try:
            return asyncio.run(_session(found, token, act))
        except _Refused as error:
            if error.status == 401 and not last and not found.open:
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


def _reads(tool: Any) -> bool:
    return getattr(tool.annotations, "read_only_hint", None) is True


def tools(id: str) -> list[dict]:
    """The connector's reading tools: ``name``, ``description`` and ``input``, the schema of its arguments."""
    found = store.get(id)
    known = found.id, found.url, found.signed_in_at
    kept = _tools.get(known)
    if kept is not None and found.ready and time.monotonic() - kept[0] < TOOLS_SECONDS:
        return kept[1]
    listed = [{"name": tool.name, "description": (tool.description or tool.title or "").strip(), "input": tool.input_schema}
              for tool in _run(found, lambda client: client.list_tools()) if _reads(tool)]
    _tools[known] = time.monotonic(), listed
    return listed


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
        raise ConnectorError(f'{found.name} has no reading tool named {tool}. Connectors only read. action="tools" lists what it has')
    answer = _run(found, lambda client: client.call_tool(tool, arguments or {}, raise_on_error=False))
    text = _text(answer)
    if answer.is_error:
        raise ToolFailed(found.name, text[:ERROR_CHARS])
    if len(text) > ANSWER_CHARS:
        text = f"{text[:ANSWER_CHARS]}\n[Cut at {ANSWER_CHARS:,} of {len(text):,} characters. Ask for fewer results or one item to see the rest.]"
    return text or "(an empty answer)"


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
