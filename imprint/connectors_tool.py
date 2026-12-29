"""The ``connectors`` MCP tool: what agents see of the person's connectors."""
from __future__ import annotations

import json

from .connectors import calls, outside, paired, store
from .dispatch import stopgaps

_NONE = f"This workspace has no connectors. The person adds them {store.WHERE}: Gmail, Google Calendar, or an MCP server by its address."


def answer(action: str, connector: str = "", tool: str = "", arguments: dict | None = None, *, workspace: str) -> str:
    """For an agent of ``workspace``, which hears nothing of another one's
    connectors. Raises ValueError, KeyError and PermissionError with a message for the agent."""
    stopgaps.refuse_dispatched("using a connector")
    if action == "list":
        return "\n".join([*map(_line, store.visible(workspace)), *map(_line_elsewhere, paired.visible(workspace))]) or _NONE
    if not connector:
        raise ValueError("Name the connector. action=\"list\" shows them")
    chosen = _find(connector, workspace)
    elsewhere = isinstance(chosen, paired.Paired)
    if action == "call":
        if not tool:
            raise ValueError(f"Name the tool. action=\"tools\", connector=\"{connector}\" lists them")
        said = paired.call(chosen, tool, arguments) if elsewhere else calls.call(connector, tool, arguments)
        return outside.wrap(chosen.name, said)
    listed = paired.tools(chosen, tool) if elsewhere else calls.tools(connector)
    name = chosen.name
    if tool:
        found = next((row for row in listed if row["name"] == tool), None)
        if found is None:
            raise ValueError(f"{name} has no reading tool named {tool}")
        return outside.wrap(name, f"{found['name']}: {found['description']}\nArguments: {json.dumps(found['input'], ensure_ascii=False)}")
    if not listed:
        return f"{name} marks none of its tools as reading, so there is nothing to call. Connectors only read."
    lines = "\n".join(f"- {row['name']}({', '.join(row['input'].get('properties') or {})}): {calls.first_line(row['description'])}" for row in listed)
    return outside.wrap(name, lines) + f"\nFor one tool's arguments in full: action=\"tools\", connector=\"{connector}\", tool=\"…\"."


def _find(connector: str, workspace: str) -> store.Connector | paired.Paired:
    found = store.of(workspace, connector) or paired.of(workspace, connector)
    if found is None:
        raise KeyError(f"There is no connector named {connector}")
    return found


def _line(found: store.Connector) -> str:
    state = "ready" if found.ready else f"{found.problem or 'not signed in'}: the person signs in {store.WHERE}"
    return f"- {found.id}: {found.name}, {state}"


def _line_elsewhere(found: paired.Paired) -> str:
    state = (f"signed in on {found.device}, which must be on to answer" if found.ready else
             f"not signed in: the person signs in {store.WHERE}, on {found.device}")
    return f"- {found.id}: {found.name}, {state}"
