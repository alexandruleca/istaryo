"""A controller's requests for sessions on the person's other devices (ADR 0535).

A controller pairs with one device (ADR 0528). Through it, it reaches the
switched-on sessions (ADR 0527) of each device that device keeps a live link
with (ADR 0251), when that device lets it answer its agents (ADR 0252) in
the workspace. The controller names the other device in its request's
``device``; its own device checks the controller as for its own sessions
(its record, the op's permission, the passkey of an Allow) and forwards the
request over the live link as op ``forward``::

    {"controller": {"id": …, "name": …}, "workspaces": [the controller's scope, as its device names them],
     "op": <the controller's op>, "body": {…}}

Every op a controller may send (``remote_host.OPS``) rides this one path
but ``LOCAL_OPS``: ``watch``, ``push`` and ``typing`` concern the controller's
own device, its frames and its notifications (ADR 0532). The other device checks each request as it checks its paired
device's own: the pair is live on both devices, its grant is on, and the
session is in a workspace that pair shares. It adds what a controller needs:
the session's switch is on, and the pair brings that workspace into the
controller's scope. Then it acts through the same code, naming
"<controller> via <device>". Nothing is kept on either device: the pair
records and the controller's record are read again for every request, so a
revoked controller or a withdrawn grant stops the next one.

A paired device's own ``start_options`` and ``start`` (ADR 0542), which the
Android app and that device's dashboard (ADR 0698) send with no controller,
take the same start path here: the grant "Let <device> start sessions here"
is checked for that device alone, with no controller's scope to narrow it,
and the session names that device.
"""
from __future__ import annotations

import asyncio
from functools import partial

from . import live_link, remote_controllers, sync_ws
from .device import device_name
from .live_link import LinkError

# Ops the controller's own device answers itself, never forwarded.
LOCAL_OPS = frozenset({'watch', 'push', 'typing'})

VIEW_WAIT = 2.5  # how long one device's sessions may take to come, in a list or a push
WORKSPACES_LIMIT = 256


# ── On the controller's device ───────────────────────────────────

def linked(workspaces) -> list[dict]:
    """The devices this one keeps a live link with that share a workspace of
    the controller's scope with it, offline ones too: each with whether it
    advertises the grant for one of those workspaces now (ADR 0252). The
    other device checks the grant again for every request."""
    from . import sync_pairs
    here = {record['id']: record.get('workspace') for record in sync_pairs.pairs()}
    scope = frozenset(workspaces)
    found = []
    for link in list(live_link._links.values()):
        pairs = {pair for pair, _ in link.scope.receives if here.get(pair) in scope}
        if not pairs:
            continue
        theirs = link.theirs if link.online else None
        found.append({'fingerprint': link.plan.fingerprint, 'name': link.name, 'online': bool(theirs),
                      'granted': bool(theirs and pairs & theirs['answers'] & theirs['sends']),
                      'starts': bool(theirs and pairs & theirs.get('starts', frozenset()) & theirs['sends']),
                      'seen_at': link.seen_at})
    return sorted(found, key=lambda device: (device['name'].lower(), device['fingerprint']))


async def forward(controller: dict, device, op: str, body: dict, *, timeout: float = live_link.REQUEST_TIMEOUT):
    """Ask ``device`` to carry out a controller's request; its answer, or
    LinkError with why not. The controller was checked here already."""
    if not isinstance(device, str) or not 0 < len(device) <= 128:
        raise LinkError('Malformed device')
    return await live_link.request(device, 'forward', {
        'controller': {'id': controller['id'], 'name': controller['name']},
        'workspaces': list(controller['workspaces']), 'op': op, 'body': body}, timeout)


async def views(controller: dict) -> list[dict]:
    """What the controller sees of each linked device: its switched-on
    sessions when it is online and lets this device answer for it, else none,
    with why in ``online``, ``granted`` and ``error``."""
    devices = await asyncio.to_thread(linked, controller['workspaces'])

    async def view(device: dict) -> dict:
        shown = {**device, 'agents': [], 'counts': live_link._counts([])}
        if not device['granted']:
            return shown
        try:
            seen = await forward(controller, device['fingerprint'], 'live', {}, timeout=VIEW_WAIT)
        except live_link.Refused as error:
            if str(error).endswith(UNGRANTED):
                # The target checked its grant more recently than its advertisement.
                return {**shown, 'granted': False}
            return {**shown, 'error': sync_ws._printable(error, 240)}
        except LinkError as error:
            return {**shown, 'error': sync_ws._printable(error, 240)}
        seen = seen if isinstance(seen, dict) else {}
        agents = [agent for agent in seen.get('agents') or [] if isinstance(agent, dict)]
        return {**shown, 'agents': agents, 'counts': live_link._counts(agents),
                **({'truncated': seen['truncated']} if seen.get('truncated') else {})}

    return list(await asyncio.gather(*(view(device) for device in devices)))


def fitted(own: dict, devices: list[dict], room: int) -> dict:
    """``own`` (this device's view, fitted already) with ``devices`` beside it
    in one frame of ``room``: each keeps the sessions that still fit, in
    order, and counts the rest in ``truncated``."""
    left = room - len(live_link._compact({**own, 'devices': [{**d, 'agents': [], 'truncated': 0} for d in devices]}))
    out = []
    for device in devices:
        kept = []
        for agent in device['agents']:
            left -= len(live_link._compact(agent)) + 1
            if left < 0:
                break
            kept.append(agent)
        dropped = len(device['agents']) - len(kept) + (device.get('truncated') or 0)
        out.append({**device, 'agents': kept, **({'truncated': dropped} if dropped else {})})
    return {**own, 'devices': out}


# ── On the device that runs the sessions ─────────────────────────

def granted(link: 'live_link.Link', channel, workspaces: frozenset | None, *, grant: str = 'answers') -> frozenset:
    """This device's workspaces whose sessions ``link``'s device may reach
    for a controller of ``workspaces`` (that device's names): those of pairs
    on in both directions on both devices, that let it answer (ADR 0252) and
    that bring the workspace into one of ``workspaces``. ``None`` is that
    device's own request (ADR 0542), which no controller's scope narrows.
    Read from the pair records now, as a paired device's own action is
    (``live_link._act``)."""
    from . import sync_pairs
    records = sync_pairs.pairs()
    current = live_link.plans(records, link.identity['fingerprint']).get(link.plan.fingerprint)
    theirs = link.theirs
    if not link.online or link._channel is not channel or theirs is None or current is None or current[0] != link.plan:
        raise LinkError('That pairing is no longer active')
    there = {record['id']: record.get('remote_workspace') for record in records}
    scope = current[1]
    given = scope.starts if grant == 'starts' else scope.answers
    return frozenset(here for pair, here in scope.sends if pair in theirs['receives'] and pair in given
                     and (workspaces is None or there.get(pair) in workspaces))


# How the reason ends when a device no longer lets the controller's device
# answer for it: views() tells that refusal from the device's other errors.
UNGRANTED = "answer its agents in this controller's workspaces"


def _refused(link: 'live_link.Link') -> LinkError:
    return LinkError(f"{device_name()} doesn't let {link.plan.hostname} {UNGRANTED}")


def _request(body: dict) -> tuple[str, frozenset, str, dict]:
    controller, workspaces, op, asked = body.get('controller'), body.get('workspaces'), body.get('op'), body.get('body', {})
    name = controller.get('name') if isinstance(controller, dict) else None
    if (not isinstance(name, str) or not name.strip() or not isinstance(op, str) or not isinstance(asked, dict)
            or not isinstance(workspaces, list) or len(workspaces) > WORKSPACES_LIMIT
            or not all(isinstance(w, str) and 0 < len(w) <= 200 for w in workspaces)):
        raise LinkError('Malformed forwarded request')
    name = sync_ws._printable(' '.join(name.split()), remote_controllers.NAME_CHARS)
    return name, frozenset(workspaces), op, asked


def _page(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise LinkError('Malformed trail request')
    return value


async def serve(link: 'live_link.Link', body: dict):
    """A controller's request that ``link``'s device forwards: checked here as
    that device's own would be, for switched-on sessions alone, and done in
    the name of "<controller> via <that device>"."""
    from . import remote_host
    channel = link._channel
    name, workspaces, op, asked = _request(body)
    if op in LOCAL_OPS or op not in remote_host.OPS:
        raise LinkError(f'This device does not serve {sync_ws._printable(op, 40)!r} to a controller')
    if op in remote_host.STARTING:
        source = f"{remote_controllers.label({'name': name})} via {link.plan.hostname}"
        return await asyncio.to_thread(_start, link, channel, workspaces, op, asked, source=source, refused=_not_starting)
    report = await link._read_report()
    allowed = await asyncio.to_thread(granted, link, channel, workspaces)
    if not allowed:
        raise _refused(link)
    view = remote_host.visible(report, allowed)
    if op == 'live':
        return view
    agent_id = asked.get('agent')
    agent = next((a for a in view['agents'] if isinstance(agent_id, str) and a.get('id') == agent_id), None)
    if agent is None:
        raise LinkError("That session is not open to remote control, or not in this controller's workspaces")
    if op == 'trail':
        page = await live_link.read_trail(agent, _page(asked.get('after')), _page(asked.get('before')),
                                          room=remote_host.REPLY_ROOM)
        # Withdrawn while the page was read: it does not go out.
        if agent['workspace'] not in await asyncio.to_thread(granted, link, channel, workspaces):
            raise _refused(link)
        return page
    source = f"{remote_controllers.label({'name': name})} via {link.plan.hostname}"
    acted = {key: value for key, value in asked.items() if key not in ('passkey', 'device')}
    return await asyncio.to_thread(_act, link, channel, agent, op, acted, workspaces, source)


def _act(link, channel, agent: dict, op: str, body: dict, workspaces: frozenset, source: str):
    if agent['workspace'] not in granted(link, channel, workspaces):
        raise _refused(link)
    try:
        return live_link.act(agent, op, body, source)
    except (LookupError, ValueError) as error:
        raise LinkError(str(error)) from error


def _not_starting(link: 'live_link.Link') -> LinkError:
    return LinkError(f"{device_name()} doesn't let {link.plan.hostname} start sessions "
                     "in this controller's workspaces")


# How the reason ends when a device lets another start no session on it: ``remote_start.ask``
# tells that refusal from the device's other ones.
UNGRANTED_START = 'start sessions here'


def _not_starting_here(link: 'live_link.Link') -> LinkError:
    return LinkError(f"{device_name()} doesn't let {link.plan.hostname} {UNGRANTED_START}")


async def own_start(link: 'live_link.Link', op: str, body: dict):
    """``link``'s device's own ``start_options`` or ``start`` (ADR 0542),
    which the Android app and another device's dashboard (ADR 0698) send with
    no controller: checked against this device's grant "Let <that device>
    start sessions here" alone, and started in that device's name, as its
    answer or message is (ADR 0252).

    A start may carry a ``key``. The same one again starts nothing: it gets
    the first one's answer, once there is one, since that device asks again
    only when that answer was lost."""
    from . import satellite
    if await asyncio.to_thread(satellite.enabled):  # a satellite runs no sessions (ADR 0511)
        raise LinkError('A satellite starts no sessions')
    asked = partial(_start, link, link._channel, None, op, body, source=link.plan.hostname, refused=_not_starting_here)
    if op == 'start' and live_link._an_id(body.get('key')):
        return await asyncio.to_thread(live_link._once.do, (link.plan.fingerprint, 'start', body['key']), asked)
    return await asyncio.to_thread(asked)


def _start(link: 'live_link.Link', channel, workspaces: frozenset | None, op: str, asked: dict, *,
           source: str, refused):
    """A start ``link``'s device asks for: a controller's that it checked
    (its permission, nonce and passkey) and forwards, with that controller's
    ``workspaces``, or its own, with None. This device checks its own grant
    "Let <that device> start sessions here" (ADR 0531), read now, and starts
    the session in its own name for ``source``; ``refused`` says why not.
    From a worker thread."""
    from . import remote_start
    allowed = granted(link, channel, workspaces, grant='starts')
    if not allowed:
        raise refused(link)
    if op == 'start_options':
        return remote_start.options(allowed)

    def still_allowed(workspace: str) -> frozenset:
        """The grant read again right before anything is made: withdrawn
        for this workspace while the request was checked, nothing starts,
        even while another workspace keeps it."""
        now = granted(link, channel, workspaces, grant='starts')
        if workspace not in now:
            raise refused(link)
        return now

    try:
        session = remote_start.start(asked.get('request'), workspaces=allowed, source=source, still_allowed=still_allowed)
    except (remote_start.Refused, LookupError, ValueError) as error:
        raise LinkError(str(error)) from error
    return {'session': session}
