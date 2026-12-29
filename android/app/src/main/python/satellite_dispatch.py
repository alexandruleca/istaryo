"""The paired laptops' Dispatchers, shown and changed from the phone (ADR 0701).

What the laptops let this phone do, the questions and the changes are the
dashboard's own (``remote_dispatch``, ADR 0681). The phone lists each of a
laptop's workspaces by itself, since they all share one workspace here, and
takes the person's PIN for a change that turns something on or raises a limit.
"""
from __future__ import annotations

import json

from imprint import live_link, remote_dispatch

WORKSPACE = 'default'  # the phone's own, which every pairing shares


def listed() -> list[dict]:
    """Each laptop's Dispatchers and whether they can be asked now; no laptop is asked."""
    return remote_dispatch.devices(WORKSPACE, apart=True)


def _named(body: dict) -> tuple[str, str]:
    fingerprint, pair = body.get('fingerprint'), body.get('pair')
    if not isinstance(fingerprint, str) or not isinstance(pair, str) or not fingerprint or not pair:
        raise ValueError('Name the device and the pairing')
    return fingerprint, pair


def view(body: dict) -> dict:
    """What the laptop of ``{fingerprint, pair}`` says its Dispatcher is now."""
    fingerprint, pair = _named(body)
    try:
        return remote_dispatch.ask(fingerprint, WORKSPACE, pair=pair)
    except (remote_dispatch.NotNow, live_link.LinkError) as error:
        raise ValueError(str(error)) from None


def change(payload: str, confirmed: bool) -> str:
    """Native-only: the change ``{fingerprint, body: {pair, change}}`` of the
    page, and what that Dispatcher is after it, as JSON. Without the PIN
    (``confirmed``) the laptop first says what its Dispatcher is now, whatever
    the page showed. A change that turns something on there or raises a limit
    is then not sent: ``{ask}`` says in words what the PIN is for. ``{error}``
    says why nothing was changed, with ``unanswered`` when nobody knows."""
    try:
        request = json.loads(payload)
        fingerprint, pair = _named({'fingerprint': request['fingerprint'], 'pair': request['body']['pair']})
        wanted = request['body']['change']
        if not confirmed:
            now = remote_dispatch.ask(fingerprint, WORKSPACE, pair=pair)
            if more := remote_dispatch.adds(now, wanted):
                name = next((d['name'] for d in listed() if d['fingerprint'] == fingerprint), 'that device')
                words = f"{', '.join(more)} on {name}?"
                return json.dumps({'ask': words[0].upper() + words[1:]})
    except (KeyError, TypeError):
        return json.dumps({'error': 'Malformed Dispatcher change'})
    except (remote_dispatch.NotNow, live_link.LinkError, LookupError, ValueError) as error:
        return json.dumps({'error': str(error)})
    try:
        return json.dumps(remote_dispatch.ask(fingerprint, WORKSPACE, wanted, pair=pair))
    except (remote_dispatch.NotNow, live_link.Refused, LookupError, ValueError) as error:
        return json.dumps({'error': str(error)})
    except live_link.LinkError as error:
        return json.dumps({'error': str(error), 'unanswered': True})
