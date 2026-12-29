"""The ``connectors`` and ``connector_change`` MCP tools: what agents see of
the person's connectors, and how they ask to change something in one."""
from __future__ import annotations

import json
import os
import time

from .connectors import calls, changes, outside, paired, store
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
        if not elsewhere and any(row["name"] == tool for row in calls.changing(connector)):
            raise ValueError(f"{tool} changes something in {chosen.name}, so the person decides on it: ask with connector_change")
        said = paired.call(chosen, tool, arguments) if elsewhere else calls.call(connector, tool, arguments)
        return outside.wrap(chosen.name, said)
    listed = paired.tools(chosen, tool) if elsewhere else calls.tools(connector)
    changing = [] if elsewhere else calls.changing(connector)
    name = chosen.name
    if tool:
        found = next((row for row in [*listed, *changing] if row["name"] == tool), None)
        if found is None:
            raise ValueError(f"{name} has no reading tool named {tool}")
        how = f"{_ASK}\n" if found in changing else ""
        return how + outside.wrap(name, f"{found['name']}: {found['description']}\nArguments: {json.dumps(found['input'], ensure_ascii=False)}")
    if not listed and not changing:
        return f"{name} marks none of its tools as reading, so there is nothing to call."
    return "\n".join([*([outside.wrap(name, _lines(listed))] if listed else []),
                      *([_ASK, outside.wrap(name, _lines(changing))] if changing else []),
                      f"For one tool's arguments in full: action=\"tools\", connector=\"{connector}\", tool=\"…\"."])


_ASK = "These change something, or may. Never call them here: connector_change asks the person, who decides on each one."


def _lines(rows: list[dict]) -> str:
    return "\n".join(f"- {row['name']}({', '.join(row['input'].get('properties') or {})}): {calls.first_line(row['description'])}" for row in rows)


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


# ── Asking to change something ───────────────────────────────

ANSWER_WAIT = 40.0  # less than the minute after which some clients give a tool up


def change(action: str, connector: str = "", tool: str = "", arguments: dict | None = None, id: str = "", *, workspace: str,
           client: str = "", wait: float = ANSWER_WAIT) -> str:
    """For an agent of ``workspace``: ask the person for a change, or hear
    how it went. Waits up to ``wait`` seconds for them. Raises ValueError,
    LookupError and PermissionError with a message for the agent."""
    if os.environ.get("IMPRINT_DISPATCH_RUN"):
        raise PermissionError("A Dispatched session changes nothing in a connector: nobody is there to approve it. "
                              "Say in your Handoff what the person should do there")
    if action == "ask":
        if not connector or not tool:
            raise ValueError("Name the connector and the tool. connectors(action=\"tools\") lists them")
        chosen = _find(connector, workspace)
        if isinstance(chosen, paired.Paired):
            raise ValueError(f"{chosen.name} is signed in on {chosen.device}, and another device only reads through it. "
                             f"Ask the person to make the change on {chosen.device}, or an agent there")
        id = changes.ask(chosen, tool, arguments, workspace=workspace, client=client)["id"]
    elif action != "result":
        raise ValueError("action is ask or result")
    elif not id:
        raise ValueError("Name the change: id=\"X-…\", as action=\"ask\" returned it")
    until = time.monotonic() + wait
    while (asked := changes.get(id, workspace))["state"] in (changes.WAITING, changes.DOING) and time.monotonic() < until:
        time.sleep(0.5)
    return _outcome(asked)


def _outcome(asked: dict) -> str:
    found = store.of(asked["workspace"], asked["connector"])
    id, state, name = asked["id"], asked["state"], found.name if found else asked["connector"]
    what = f"{id} ({asked['tool']} in {name})"
    if state == changes.WAITING:
        return (f"{what} waits for the person: they approve or decline it in Istaryo, in Needs you on the dashboard or in Ranyar on their phone. "
                "Nothing has changed yet, and their yes in this conversation does not count. Tell them what you asked for. "
                f"action=\"result\", id=\"{id}\" waits for them again: once more while they are here, else when they come back to it. "
                "Unanswered, it is refused an hour after you asked.")
    if state == changes.DOING:
        return f"The person approved {what}, and it is being made. action=\"result\", id=\"{id}\" says how it went. Do not ask for it again."
    if state == changes.DONE:
        said = f"The person approved {what}, and it is done."
        return f"{said} {name} answered:\n{outside.wrap(name, asked['answer'])}" if asked["answer"] else said
    if state == changes.DECLINED:
        return f"The person declined {what}. Nothing was changed. Ask them what they want instead; do not ask for the same again."
    if state == changes.FAILED:
        said = f"The person approved {what}, and {name} answered with an error. Look at what is there now before you ask for anything again."
        return f"{said}\n{outside.wrap(name, asked['answer'])}" if asked["answer"] else said
    if state == changes.LOST:
        return (f"The person approved {what} and it was sent, but no answer from {name} came back, so it may have been made or not. "
                "Do not ask for it again on your own: look in the connector whether it is there, and tell the person what you found.")
    if state == changes.NOT_DONE:
        return f"The person approved {what}, but it was not made, and nothing was changed: {asked['answer']}."
    return f"{what} was refused: {asked['answer']}. Nothing was changed."
