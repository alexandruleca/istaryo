"""The ``connectors`` MCP tool: what agents see of the person's connectors."""
from __future__ import annotations

import json
import re

from .connectors import calls, outside, store
from .dispatch import stopgaps

_NONE = f"There are no connectors. The person adds them {store.WHERE}: Gmail, Google Calendar, or an MCP server by its address."


def answer(action: str, connector: str = "", tool: str = "", arguments: dict | None = None) -> str:
    """Raises ValueError, KeyError and PermissionError with a message for the agent."""
    stopgaps.refuse_dispatched("using a connector")
    if action == "list":
        return "\n".join(_line(found) for found in store.every()) or _NONE
    if not connector:
        raise ValueError("Name the connector. action=\"list\" shows them")
    if action == "call":
        if not tool:
            raise ValueError(f"Name the tool. action=\"tools\", connector=\"{connector}\" lists them")
        return outside.wrap(store.get(connector).name, calls.call(connector, tool, arguments))
    listed = calls.tools(connector)
    name = store.get(connector).name
    if tool:
        found = next((row for row in listed if row["name"] == tool), None)
        if found is None:
            raise ValueError(f"{name} has no reading tool named {tool}")
        return outside.wrap(name, f"{found['name']}: {found['description']}\nArguments: {json.dumps(found['input'], ensure_ascii=False)}")
    if not listed:
        return f"{name} marks none of its tools as reading, so there is nothing to call. Connectors only read."
    lines = "\n".join(f"- {row['name']}({', '.join(row['input'].get('properties') or {})}): {_first(row['description'])}" for row in listed)
    return outside.wrap(name, lines) + f"\nFor one tool's arguments in full: action=\"tools\", connector=\"{connector}\", tool=\"…\"."


def _line(found: store.Connector) -> str:
    state = "ready" if found.ready else f"{found.problem or 'not signed in'}: the person signs in {store.WHERE}"
    return f"- {found.id}: {found.name}, {state}"


def _first(text: str) -> str:
    line = " ".join(text.split())
    end = re.search(r"[.!?](?=\s|$)", line)
    line = line[:end.end()] if end else line
    return line if len(line) <= 200 else line[:199] + "…"
