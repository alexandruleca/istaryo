"""A live link between paired devices (ADR 0251).

The dashboard server keeps one encrypted relay room open with each paired
device it both sends to and receives from. Over it a device pushes its Live
report every 3 seconds while the other one watches, and answers requests
(``live``, ``watch``, ``trail`` for an agent's conversation, ``claim`` for a
Dispatched session's claim, and the work of a satellite in ADRs 0512 and 0711).
Nothing of a report is stored: links, reports and their state live in this process.

Under the person's grant (ADR 0252) a device also answers ``answer``,
``message`` and ``stop`` for its agents, and ``prompt`` and ``cancel`` for
its hosted sessions (ADR 0530); a ``prompt``, or a ``message`` to a hosted
session, may carry files (ADR 0596). A phone asks for a ``mark`` before a
message its PIN confirms, which counts only just after it (ADR 0629). A message
that waited on the phone names itself with a ``key``, so that sending it again
after a lost answer does nothing twice, and how long it ``waited`` (ADR 0669). Under its grant "Let <device> start sessions
here" it answers ``start_options`` and ``start`` (ADRs 0531, 0542), which may
carry such a ``key`` too (ADR 0698), and
under "Let <device> use my connectors" ``connector`` (ADR 0685). It
refuses an op it does not know, and the link stays.

The room and the key come from the pair: the room id is an HMAC of the
pair's room keyed by its secret, and the sync handshake (``sync_ws._accept``
and ``_join``) runs on the secret as its PIN, the lower fingerprint
providing. After it, sealed JSON frames::

    provider → {"live": V, "min": M, "name": …, "pairs": P, "claims": true, "device": {fingerprint, …}}
    consumer → {"live": V, "min": M, "name": …, "pairs": P, "claims": true}
               or  {"refused": "version", "live": V, "min": M}
    either   → {"id": …, "op": …, "body": {…}}                  a request
             → {"id": …, "ok": true, "body": …}                 its answer
             → {"id": …, "ok": true, "more": true, "body": …}   one part of a Chat reply
             → {"cancel": …}                                    stop writing that reply
             → {"id": …, "ok": false, "error": "…"}             its refusal
             → {"push": "live", "body": report, "at": t}        while watched
             → {"pairs": P}                                     its pairs changed
             → {"refused": "…"}                                 a frame it would not read

``claims`` says the device answers ``claim``; an older release leaves it out.
``attachments`` says it takes files with a message to its hosted sessions; to
one that leaves it out, this device sends none. ``waiting`` says it reads the
``key`` and ``waited`` of a message, ``start_keys`` the ``key`` of a start.
A satellite adds ``satellite: true``; a home device names its ops in ``serves``.

``P`` is ``{"sends": [pair id, …], "receives": [pair id, …]}``: the active,
enabled pairs with the other device that send from this one and that bring
to it. A device shows the agents of a workspace only through a pair it
sends by that the other one receives by, and keeps only those of a
workspace it receives by a pair the other one sends by, so a pause on
either device hides that pair's workspace on both (ADR 0251).

A frame over ``FRAME_LIMIT`` is opened (each direction counts its frames)
and refused unless it is a satellite's Chat upload (ADR 0570) or a message
with files to an agent (ADR 0596). The link stays. One over ``SOCKET_LIMIT`` closes it. A frame
this device cannot read is refused too and the link stays: not a JSON
object, a request or answer without an id of 1 to 64 characters, an answer
whose ``ok`` is not a boolean, malformed pairs, an unknown kind. A frame
that fails to open (altered, dropped or replayed) ends the link.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import hashlib
import hmac
import json
import random
import secrets
import sqlite3
import sys
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Awaitable, Callable

import websockets
from websockets.asyncio.client import connect as ws_connect

from . import chat_replies, person_words, satellite, sync_ws
from .chat_attachments import MAX_REQUEST, TOO_LARGE
from .device import device_name
from .message_paths import hidden_in
from .sync_crypto import FrameError

VERSION = 1              # the live protocol this release speaks
MIN_VERSION = 1          # the oldest one it still speaks
PUSH_EVERY = 3.0         # seconds between Live reports while the other device watches
SLOW_PUSH_EVERY = 15.0   # between them while only its Needs you list watches (ADR 0566)
FRAME_LIMIT = 4 << 20    # what one frame may carry; a larger one is refused and the link stays
UPLOAD_FRAME_LIMIT = MAX_REQUEST + 1024  # room for the live-link request id and op
SOCKET_LIMIT = UPLOAD_FRAME_LIMIT + 16   # the sealed frame also carries its authentication tag
REQUEST_TIMEOUT = 10.0
UPLOAD_TIMEOUT = 60.0    # for a message with files: megabytes to send, and their text to read there
UPLOAD_RATE = 128 << 10  # what a phone counts on sending a second at least, about 1 Mbit/s
FILE_OPS = ('prompt', 'message')  # what may carry files to an agent, and a phone's confirmation (ADR 0629)
HELLO_WAIT = 30.0        # for the other device's live hello, once the key exchange is done
AT_ONCE = 8              # requests from one device handled at the same time
CONNECTOR_READS = 3      # of them, through a connector: each may take a minute and a half (ADR 0685)
STREAMS = 2              # Chat replies have their own slots
HOME_OPS = ('search', 'recall', 'chat', 'ingest', 'notes_assist', 'chats', 'chat_open', 'summary', 'memory',
            'artifact_share')
BACKOFF = (1, 2, 5, 10, 30, 60)
OUTDATED_WAIT = 600.0    # before trying a device that speaks no common version again
TICK = 2.0               # how often the pairs are read again
LOST_AFTER = 300.0       # a link down this long gets a line in the log
LOST_AGAIN = 3600.0      # and a line for another reason at most this often
PAIRS_LIMIT = 256        # pair ids one side may name in a hello or a pairs frame
WATCH_LEASE = 15.0       # how long one want() keeps the other devices watched
NOT_SHARED = 'That agent is not shared with this device'
_STATES = ('needs_answer', 'waiting', 'working', 'idle')


class LinkError(Exception):
    """A request that got no answer, or the other device's refusal, in words."""


class Unsent(LinkError):
    """The request never left: the other device was out of reach."""


class Outdated(sync_ws.HandshakeError):
    """The two devices speak no common live protocol version."""


class FrameTooLarge(LinkError):
    pass


class Refused(LinkError):
    """The other device answered, refusing or failing what was asked, or said
    in its hello that it would: the reason, not a link that is down."""


# ── Which devices get a link ─────────────────────────────────────

@dataclass(frozen=True)
class Plan:
    """Where and how to meet one paired device. A change restarts its link,
    but for a change of its names, which the open link takes (ADR 0624)."""

    fingerprint: str
    room: str
    secret: str
    relay: str
    provider: bool
    hostname: str = field(compare=False)  # what it calls itself: what it is told, and what records of its actions say
    given: str = field(default='', compare=False)  # the person's name for it on this device


@dataclass(frozen=True)
class Scope:
    """This device's active, enabled pairs with one device: by pair id, the
    workspace each sends from here and the one each brings from there. A
    change is told to the other device; the link stays."""

    sends: tuple[tuple[str, str], ...] = ()     # (pair id, this device's workspace)
    receives: tuple[tuple[str, str], ...] = ()  # (pair id, the other device's workspace)
    answers: frozenset[str] = frozenset()      # local grants on sending pairs
    receive_only: tuple[tuple[str, str], ...] = ()  # local names absent from sends, never advertised
    starts: frozenset[str] = frozenset()       # "Let <device> start sessions here" on sending pairs (ADR 0531)
    autos: frozenset[str] = frozenset()        # "Let <device> turn on automode" beside answers, on sending pairs (ADR 0554)
    dispatches: frozenset[str] = frozenset()   # "Let <device> control this Dispatcher" on sending pairs (ADR 0610)
    words: frozenset[str] = frozenset()        # "Take what I confirm on <device> as my own words" beside answers (ADR 0629)
    changes: frozenset[str] = frozenset()      # where a phone with answers also decides on changes in connectors (ADR 0702)

    def told(self) -> dict:
        """What the other device hears of it: the ids only."""
        return {'sends': sorted(pair for pair, _ in self.sends), 'receives': sorted(pair for pair, _ in self.receives),
                'answers': sorted(self.answers), 'starts': sorted(self.starts), 'autos': sorted(self.autos),
                'dispatches': sorted(self.dispatches), 'words': sorted(self.words)}


def _their_pairs(value) -> dict | None:
    """The other device's ``P``, or None when it is malformed."""
    if not isinstance(value, dict):
        return None
    out = {}
    grants = ('answers', 'starts', 'autos', 'dispatches', 'words')
    for key in ('sends', 'receives', *grants):
        ids = value.get(key, [] if key in grants else None)  # an older release sends no grants
        if (not isinstance(ids, list) or len(ids) > PAIRS_LIMIT
                or not all(isinstance(pair, str) and 0 < len(pair) <= 64 for pair in ids)):
            return None
        out[key] = frozenset(ids)
    return out


def room_for(pair: dict) -> str:
    """The live room of a pair: unrelated to its sync room for the relay."""
    digest = hmac.new(pair['secret'].encode(), b'imprint-live/1 ' + pair['room'].encode(), hashlib.sha256)
    return 'live_' + digest.hexdigest()[:32]


def plans(records: list[dict], me: str) -> dict[str, tuple[Plan, Scope]]:
    """The links this device keeps, by the peer's fingerprint, each with its
    active, enabled pairs with that device.

    The room is the lowest-id active pair's with that device, so both devices
    pick the same one whatever either paused. A link needs this device to
    send to that device and receive from it through active, enabled pairs:
    the other device then wants one too. A device paired only one way, paused
    or forgotten gets none. What crosses it is narrowed further to the pairs
    the other device has on as well (``Link.workspaces``).
    """
    from . import sync_pairs
    by_peer: dict[str, list[dict]] = {}
    for record in records:
        by_peer.setdefault(record['peer']['fingerprint'], []).append(record)
    found = {}
    for fingerprint, records_ in by_peer.items():
        if fingerprint == me:
            continue
        active = sorted((r for r in records_ if r.get('state') == 'active'), key=lambda r: r['id'])
        enabled = [(r, sync_ws.SyncPolicy.parse(r['direction'])) for r in active if r.get('enabled') is True]
        scope = Scope(tuple((r['id'], r['workspace']) for r, policy in enabled if policy.send),
                      tuple((r['id'], r['remote_workspace']) for r, policy in enabled if policy.receive),
                      frozenset(r['id'] for r, policy in enabled if policy.send and r.get('lets_peer_answer') is True),
                      starts=frozenset(r['id'] for r, policy in enabled
                                       if policy.send and r.get('lets_peer_start') is True),
                      autos=frozenset(r['id'] for r, policy in enabled if policy.send and r.get('lets_peer_answer') is True
                                      and r.get('lets_peer_automode') is True),
                      dispatches=frozenset(r['id'] for r, policy in enabled
                                           if policy.send and r.get('lets_peer_dispatch') is True),
                      # Only a phone's app asks for the PIN that confirms: any other device's claim counts for nothing.
                      words=frozenset(r['id'] for r, policy in enabled if policy.send and r.get('lets_peer_answer') is True
                                      and r.get('takes_peer_words') is True and satellite.paired_with(r)),
                      # A computer runs agents, and one of them could answer there: only a phone's PIN stands for the person.
                      changes=frozenset(r['id'] for r, policy in enabled if policy.send and r.get('lets_peer_answer') is True
                                        and satellite.paired_with(r)),
                      receive_only=tuple((r['id'], r['workspace']) for r, policy in enabled
                                         if policy.receive and not policy.send))
        if not scope.sends or not scope.receives:
            continue
        first = active[0]
        peer = first['peer']
        found[fingerprint] = (Plan(fingerprint, room_for(first), first['secret'], first['relay'], me < fingerprint,
                                   sync_ws._printable(sync_pairs.own_name(peer) or fingerprint, 128),
                                   given=peer['hostname'] if 'own_name' in peer else ''), scope)
    return found


def shared(report: dict, workspaces: frozenset, changes: frozenset = frozenset()) -> dict:
    """What this device's Live report shows a paired device: its Needs-you
    rows and agents in the shared workspaces, counted again. Never the Board holders
    of other devices, prompts of sessions Live does not show, or today's
    totals, which count every workspace, nor a change in a connector, which
    quotes the person's mail, but where that device may decide on it (``changes``)."""
    # The switch belongs only to the host. Pairing shares the same agents
    # and actions regardless of their switch (ADR 0527).
    agents = [{key: value for key, value in agent.items() if key != 'remote_control'}
              for agent in _within(report.get('agents'), workspaces)]
    out = {'now': report.get('now'), 'device': report.get('device'), 'agents': agents, 'counts': _counts(agents)}
    # Hundreds of agents may outgrow a frame: show the first ones and say how many more.
    if len(_compact(out)) > FRAME_LIMIT - 1024:
        room = FRAME_LIMIT - 1024 - len(_compact({**out, 'agents': [], 'truncated': len(agents)}))
        kept = []
        for one in agents:
            room -= len(_compact(one)) + 1
            if room < 0:
                break
            kept.append(one)
        out['agents'], out['truncated'] = kept, len(agents) - len(kept)
    if 'needs_you' in report:
        # A long digest must never crowd an agent or its prompt out of the frame.
        from .needs_you import LINK_ROWS
        out['needs_you'] = []
        room = FRAME_LIMIT - 1024 - len(_compact(out))
        for row in _within(report['needs_you'], workspaces)[:LINK_ROWS]:
            if row.get('kind') == 'change' and row['workspace'] not in changes:
                continue
            size = len(_compact(row)) + 1
            if size <= room:
                out['needs_you'].append(row)
                room -= size
    if 'tokens' in report and workspaces:
        # A sum cannot be narrowed by removing keys. Rebuild it from the
        # scoped snapshot if a pair was paused while waiting for the lock.
        from . import token_days
        original = frozenset(report.get('token_workspaces', ()))
        scope = original & workspaces
        tokens = report['tokens'] if original == scope else None
        if scope and tokens is None and '_token_rows' in report:
            tokens = token_days.report(report['_token_rows'], report['now'], scope)
        if scope and tokens is not None:
            fields = {'token_workspaces': sorted(scope), 'tokens': token_days.validated(tokens, report['now'])}
            if len(_compact(out)) + len(_compact(fields)) <= FRAME_LIMIT - 1024:
                out.update(fields)
    return out


def _within(agents, workspaces: frozenset) -> list:
    return [a for a in agents or [] if isinstance(a, dict) and isinstance(a.get('workspace'), str)
            and a['workspace'] in workspaces]


def _an_id(value) -> bool:
    """A request's or an answer's id as the other device may send it."""
    return isinstance(value, str) and 0 < len(value) <= 64


def _counts(agents: list) -> dict:
    return {state: sum(1 for a in agents if a.get('state') == state) for state in _STATES}


def _compact(value) -> str:
    return json.dumps(value, separators=(',', ':'))


def action_timeout(body: dict) -> float:
    """How long to wait for the answer to an action on an agent."""
    return UPLOAD_TIMEOUT if body.get('attachments') else REQUEST_TIMEOUT


def action_wait(body: dict) -> float:
    """How long a phone waits for the answer to an action confirmed on it: with
    files, the laptop's own allowance and their upload at UPLOAD_RATE."""
    files = body.get('attachments')
    sizes = [len(item['data']) for item in files if isinstance(item, dict) and isinstance(item.get('data'), str)] \
        if isinstance(files, list) else []
    return action_timeout(body) + sum(sizes) / UPLOAD_RATE


def _upload(message: dict, size: int) -> bool:
    """Only Chat requests and messages to an agent, with files, get the larger allowance, in either direction."""
    body = message.get('body')
    return (size <= UPLOAD_FRAME_LIMIT and message.get('op') in ('chat', *FILE_OPS) and isinstance(body, dict)
            and isinstance(body.get('attachments'), list) and bool(body['attachments'])
            and (size < MAX_REQUEST or len(_compact(body)) < MAX_REQUEST))


def _report(workspaces: frozenset | None = None, changes: frozenset = frozenset()) -> dict:
    """Only a live push or answer needs this device's Needs-you rows and token use.
    Trail, action and controller checks read just the agents. ``changes``: the
    workspaces whose changes in connectors the person may decide on that device."""
    from . import agents_live, shared_reads, token_days
    def shared(report: dict) -> dict:   # a permission prompt may quote where a message's file is (ADR 0601)
        return {**report, 'agents': hidden_in(report.get('agents') or [])}
    if workspaces is None:
        return shared(agents_live.live())
    report = shared(shared_reads.shared('live', agents_live.live))
    from . import needs_you
    try:
        rows = needs_you.device_rows(workspaces, changes)
    except Exception as error:  # Keep Live and prompt answers available if the Dispatcher cannot be read.
        print(f'[imprint] live link could not read Needs you: {error}', file=sys.stderr, flush=True)
        rows = []
    report = {**report, 'needs_you': rows}
    if workspaces:
        try:
            snapshot = token_days.read(report['now'], workspaces)
            report.update(tokens=token_days.report(snapshot, report['now'], workspaces),
                          token_workspaces=sorted(workspaces), _token_rows=snapshot)
        except (OSError, sqlite3.Error) as error:
            print(f'[imprint] live link could not read token use: {type(error).__name__}', file=sys.stderr)
    return report


# ── Requests ─────────────────────────────────────────────────────

Handler = Callable[['Link', dict], Awaitable[object]]
HANDLERS: dict[str, Handler] = {}


def handler(op: str):
    """Register what this device answers to ``op`` from a linked device."""
    def register(fn: Handler) -> Handler:
        HANDLERS[op] = fn
        return fn
    return register


@handler('watch')
async def _watch(link: 'Link', body: dict):
    """``{on, every?}``: push this device's report every ``every`` seconds,
    PUSH_EVERY to SLOW_PUSH_EVERY (PUSH_EVERY when absent), or stop. An older
    release ignores ``every`` and pushes every PUSH_EVERY."""
    every = body.get('every', PUSH_EVERY)
    if type(every) not in (int, float) or every != every:  # NaN too
        every = PUSH_EVERY
    every = min(max(every, PUSH_EVERY), SLOW_PUSH_EVERY)
    link.watched_on(body.get('on') is True, every)
    return {'watching': link.watched, 'every': link.push_every}


@handler('live')
async def _live(link: 'Link', body: dict):
    """This device's report now, as a push would carry it."""
    return await link._read_report(for_peer=True)


@handler('claim')
async def _claim(link: 'Link', body: dict):
    """``{pair, task, records}``: the other device claimed a Task for a
    Dispatched session. Store its records of that Task, then answer with this
    device's: a claim made here before is among them, and one made here
    afterwards finds the other device's. With them come those of its Blockers."""
    return await asyncio.to_thread(_take_claim, link, body)


def _remember_device(fingerprint: str, is_satellite: bool, name='',
                     peer_pairs: frozenset[str] = frozenset()) -> str:
    """Write what a live hello said, its name and satellite or not, into this
    device's records of every pair with that device, as a paired handshake
    would, so the Dispatcher in any process leaves a satellite out before its
    first sync completes (ADR 0511). Ask for an exchange on the two-way pairs
    the satellite has open too. Return the name, "" when it says nothing."""
    from . import sync_pairs
    heard = ''
    try:
        for record in sync_pairs.pairs():
            if record['peer']['fingerprint'] == fingerprint and record.get('peer_satellite', False) is not is_satellite:
                sync_pairs.update(record['id'], peer_satellite=is_satellite)
        heard = sync_pairs.heard_name(fingerprint, name)
        if is_satellite and peer_pairs and not satellite.enabled():
            sync_pairs.request_exchange(peer_pairs, satellite_hello=fingerprint)
    except (sqlite3.Error, OSError, ValueError) as error:  # the link still knows; the next hello or sync writes it
        print(f'[imprint] live link could not keep what {fingerprint[:8]} said of itself: {error}',
              file=sys.stderr, flush=True)
    return heard


def _take_claim(link: 'Link', body: dict) -> dict:
    from . import config
    from .tasks import travel
    if satellite.enabled():  # it runs no agents, so it holds no claim to weigh (ADR 0511)
        raise LinkError('A satellite takes no claims')
    record = _claim_pair(link, body.get('pair'))
    if record is None:
        raise LinkError('That pairing is no longer active')
    workspace, task = record['workspace'], body.get('task')
    if workspace not in config.get_known_workspaces():
        raise LinkError('That workspace no longer exists')
    try:
        travel.store(task, body.get('records'), workspace)
    except ValueError as error:
        raise LinkError(str(error)) from error
    records = travel.records(task, workspace, blockers=True)
    if _claim_pair(link, body.get('pair')) is None:  # paused while this was stored and read
        raise LinkError('That pairing is no longer active')
    return {'records': records}


def _claim_pair(link: 'Link', pair_id) -> dict | None:
    """This device's record of a pair that carries claims on ``link`` now:
    active, enabled and both ways on both devices. Read again at the point of
    use: a pause here counts before the link has told the other device."""
    from . import sync_pairs
    theirs = link.theirs
    if theirs is None or not isinstance(pair_id, str) or pair_id not in theirs['sends'] & theirs['receives']:
        return None
    try:
        record = sync_pairs.get(pair_id)
    except ValueError:
        return None
    policy = sync_ws.SyncPolicy.parse(record['direction'])
    if (record['state'] == 'active' and record.get('enabled') is True and policy.send and policy.receive
            and record['peer']['fingerprint'] == link.plan.fingerprint):
        return record
    return None


def _trail_page(value) -> int | None:
    """A conversation page offset from a trail request, or None when absent."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise LinkError('malformed trail request')
    return value


# Carried on a trail's or a connector's answer until ``_send_scoped`` checks it
# under the send lock, then stripped before the frame is written (never on the wire).
_CHECKED_WORKSPACE = '_workspace'


@handler('trail')
async def _trail(link: 'Link', body: dict):
    """``{agent, after?, before?}``: one page of an agent's conversation on this
    device, as its own panel reads it (ADR 0244), only when the agent is shared
    with the other device (ADR 0251). A hosted session uses this device's
    hosted record reader (ADR 0278), not a terminal transcript."""
    agent_id = body.get('agent')
    if not isinstance(agent_id, str) or not agent_id or len(agent_id) > 200:
        raise LinkError('malformed trail request')
    after, before = _trail_page(body.get('after')), _trail_page(body.get('before'))
    report = await link._read_report()
    agents = report.get('agents') if isinstance(report, dict) else None
    agent = next((a for a in agents or [] if isinstance(a, dict) and a.get('id') == agent_id), None)
    if agent is None or not link.shares(agent):
        raise LinkError(NOT_SHARED)
    return {_CHECKED_WORKSPACE: agent.get('workspace'), **await read_trail(agent, after, before)}


async def read_trail(agent: dict, after: int | None, before: int | None, *, room: int | None = None) -> dict:
    """One page of a shared agent's conversation, fitted to ``room`` of a
    frame: what a paired device's ``trail`` and a controller's read (ADR 0528)."""
    from . import agent_activity, agents_live
    agent_id = agent['id']
    try:
        if agent_activity.is_hosted(agent):
            return await asyncio.to_thread(_hosted_trail, agent_id, after, before, room)
        page = await asyncio.to_thread(agents_live.shared_conversation, agent, after=after, before=before)
        return _fitted(page, polling=after is not None, room=room)
    except OSError as error:
        raise LinkError(f'Its transcript could not be read: {error}') from error
    except LookupError as error:
        raise LinkError(NOT_SHARED) from error


@handler('search')
async def _search(link: 'Link', body: dict):
    from . import live_home
    return await asyncio.to_thread(live_home.search, body)


@handler('memory')
async def _memory(link: 'Link', body: dict):
    from . import live_home
    return await asyncio.to_thread(live_home.memory, body)


@handler('recall')
async def _recall(link: 'Link', body: dict):
    from . import live_home
    return await asyncio.to_thread(live_home.recall, body)


@handler('notes_assist')
async def _notes_assist(link: 'Link', body: dict):
    from . import live_home
    return await asyncio.to_thread(live_home.notes_assist, body)


@handler('chats')
async def _chats(link: 'Link', body: dict):
    from . import live_home
    return await asyncio.to_thread(live_home.chats, body)


@handler('chat_open')
async def _chat_open(link: 'Link', body: dict):
    from . import live_home
    return await asyncio.to_thread(live_home.chat_open, body)


@handler('summary')
async def _summary(link: 'Link', body: dict):
    from . import live_home
    return await asyncio.to_thread(live_home.summary, body)


def _two_way(link: 'Link', workspace: str, what: str) -> Callable[[], str]:
    """A check for a request that writes here: the id of a pair of ``link`` for
    ``workspace`` that is active both ways, as a claim needs one, or LinkError
    once there is none."""
    channel = link._channel

    def check():
        # A link can send and receive through two different one-way pairs.
        for pair, here in link.scope.sends:
            if here == workspace and any(p == pair for p, _ in link.scope.receives):
                record = _claim_pair(link, pair)
                if record and record['workspace'] == workspace and link.online and link._channel is channel:
                    return pair
        raise LinkError(f'{what} needs an active two-way pair for this workspace')
    return check


@handler('ingest')
async def _ingest(link: 'Link', body: dict):
    from . import live_home
    return await asyncio.to_thread(live_home.ingest, body, _two_way(link, body['workspace'], 'Ingest'))


@handler('artifact_share')
async def _artifact_share(link: 'Link', body: dict):
    from . import live_home
    return await asyncio.to_thread(live_home.artifact_share, body, _two_way(link, body['workspace'], 'A Public link'),
                                   link.plan.hostname)


@handler('chat')
async def _chat(link: 'Link', body: dict):
    from . import live_home
    return live_home.chat(body)


def _chat_parts(part: dict):
    """Bound even a single large model delta after JSON escapes non-ASCII text."""
    text = part.get('text')
    # One Unicode character can take two six-byte escapes. Leave room for
    # the envelope and keep long writes short enough for interleaved Live.
    size = min(65536, max(1, (FRAME_LIMIT - 1024) // 12))
    if not text or len(text) <= size:
        yield part
    else:
        for start in range(0, len(text), size):
            yield {**part, 'text': text[start:start + size]}


def _scope_now(link: 'Link', channel) -> tuple[dict, 'Scope']:
    """What the other device takes, and this one's own consent read again at
    the point of use: scope is advertised asynchronously, and an in-flight
    request must not rely on a stale one."""
    from . import sync_pairs
    current = plans(sync_pairs.pairs(), link.identity['fingerprint']).get(link.plan.fingerprint)
    theirs = link.theirs
    if not link.online or link._channel is not channel or theirs is None or current is None or current[0] != link.plan:
        raise LinkError('That pairing is no longer active')
    return theirs, current[1]


def _act(link: 'Link', channel, agent: dict, op: str, body: dict) -> dict:
    theirs, scope = _scope_now(link, channel)
    workspace = agent['workspace']
    if not any(pair in theirs['receives'] and pair in scope.answers and here == workspace for pair, here in scope.sends):
        said = f"{device_name()} doesn't let {link.plan.hostname} answer its agents in this workspace"
        if op == 'stop' and body.get('run') and body['run'] == (agent.get('dispatched') or {}).get('run'):
            from . import session_stops
            session_stops.refused(body['run'], link.plan.hostname, said)
        raise LinkError(said)
    # The one place that takes a message as confirmed by the person (ADR 0629): never by what the message says alone.
    trusted = any(pair in theirs['receives'] and pair in scope.words and here == workspace for pair, here in scope.sends)
    claim, words, waited = body.get('confirmed'), None, person_words.waited(body)
    if trusted and op in FILE_OPS and isinstance(claim, dict):
        # The phone has given up on one that comes later, and told the person so.
        sent_at = link.marks.take(claim.get('mark'), action_wait(body))
        if sent_at is None:
            raise LinkError(person_words.LATE)
        words = person_words.confirmed(claim, link.plan.hostname, sent_at,
                                       lambda: _takes_words(link.identity['fingerprint'], link.plan.fingerprint, workspace),
                                       waited)
    if words is None and op in FILE_OPS and waited > person_words.NOTICED and isinstance(body.get('text'), str):
        # It must not read as an answer to what the agent asked since (ADR 0669).
        body = {**body, 'text': person_words.late(link.plan.hostname, body['text'], waited, time.time())}
    return act(agent, op, body, link.plan.hostname, files=True, words=words)


def _takes_words(me: str, fingerprint: str, workspace: str) -> bool:
    """Whether this device takes that phone's messages in ``workspace`` as the person's own words now."""
    from . import sync_pairs
    found = plans(sync_pairs.pairs(), me).get(fingerprint)
    return found is not None and any(pair in found[1].words and here == workspace for pair, here in found[1].sends)


@handler('mark')
async def _mark(link: 'Link', body: dict):
    """What a phone names in the message it sends next, so that one held back on the way does not count (ADR 0629)."""
    return {'mark': link.marks.give()}


# Why an attached session (started in a terminal) takes neither, and what to do instead (ADR 0530).
_ATTACHED = {
    'prompt': 'That session was started in a terminal, so it takes no prompt from elsewhere: send it a message',
    'cancel': "That session was started in a terminal, and Istaryo cannot stop its turn from elsewhere: stop it there",
}


def _hosted_session(agent: dict, op: str):
    """The hosted session behind a shared agent's card, for ``op``."""
    if not agent.get('hosted'):
        raise LinkError(_ATTACHED.get(op, 'That session was started in a terminal'))
    from . import hosted
    session = hosted.get(agent['id'])
    if session.workspace != agent['workspace']:
        raise LinkError(NOT_SHARED)
    return session


def act(agent: dict, op: str, body: dict, source: str, *, files: bool = False, words=None) -> dict:
    """Answer a prompt of, write to, or stop an agent of this device for
    ``source``, which the conversation, the Task copy and the prompt's
    record name: a paired device once its grant was checked (ADR 0252), or a
    controller once the remote host checked it (ADR 0528).
    ``prompt`` and ``cancel`` reach only a hosted session (ADR 0530).
    ``files``: whether ``source`` may send some with a message, as a paired
    device may (ADR 0596). Those of any other are refused, never dropped.
    ``words``: that the person confirmed a message or prompt on their phone
    (ADR 0629), which only ``_act`` says; a ``confirmed`` in ``body`` counts for nothing here."""
    from . import agent_messages, config, permission_prompts
    workspace = agent['workspace']
    agent_id = agent['id']
    attached = body.get('attachments')
    if attached and not files:
        raise LinkError('Files cannot be sent from here: send the message without them')
    if op == 'answer':
        prompt = body.get('prompt')
        if not isinstance(prompt, str) or not any(p['id'] == prompt for p in agent.get('prompts', [])):
            raise LinkError('That prompt is no longer pending for this shared agent')
        return permission_prompts.answer(config.get_data_dir(), prompt, body.get('answer'),
                                         remote_device=source, remote_agent=agent_id)
    if op == 'prompt':
        # The person's next turn: it starts one when none runs, and waits for the one that does (ADR 0278).
        text = body.get('text')
        if not isinstance(text, str) and not attached:
            raise LinkError('Write a prompt first')
        return {'prompt': _hosted_session(agent, op).send(text, remote_device=source, files=attached, words=words)}
    if op == 'cancel':
        # As Stop and send now cancels: the requests it waits on are answered cancelled.
        return {'cancelled': _hosted_session(agent, op).cancel(remote_device=source)}
    if op == 'message':
        text = body.get('text')
        if not isinstance(text, str) and not attached:
            raise LinkError('Write a message first')
        if agent.get('hosted'):
            from . import hosted
            from .hosted import attachments
            from .tasks.validation import TEXT_CHARS
            session = hosted.get(agent_id)
            if session.workspace != workspace:
                raise LinkError(NOT_SHARED)
            message = session.send(text, remote_device=source, files=attached, words=words)
            said = message['text']
            if words is not None:   # the first line is for the agent it was sent to
                said = f'From {source}: ' + said.removeprefix(words.line()).lstrip('\n')
            copy = attachments.task_copy(said, message.get('attachments', []), TEXT_CHARS)
            task = agent_messages.copy_to_task(agent['board_session'], workspace, copy)
            return {'message': {**message, 'state': 'waiting' if message['state'] == 'waiting' else 'delivered',
                                'via': None, 'delivered_at': None, 'note': None, 'task': task}}
        board_session = agent_messages.board_session_of(agent_id)
        if board_session is None:
            raise LinkError("That agent's session has ended on this device")
        return {'message': agent_messages.send(board_session, text, remote_device=source, expected_workspace=workspace,
                                                files=attached, card=agent_id, words=words)}
    if op != 'stop':
        raise LinkError(f'This device does not do {sync_ws._printable(op, 40)!r} for an agent')

    from . import session_stops
    from .dispatch import store
    run_id = (agent.get('dispatched') or {}).get('run')
    if not run_id or body.get('run') != run_id:
        raise LinkError('That Dispatched run does not belong to this shared agent')
    run = store.get(run_id)
    if run is None or run['workspace'] != workspace:
        raise LinkError('That Dispatched run is not shared with this device')
    result = session_stops.stop(run_id, source=source)
    if result['outcome'] in (session_stops.REFUSED, session_stops.FAILED):
        raise LinkError(result['detail'])
    return {'stopped': result['outcome'] == session_stops.STOPPED, 'outcome': result['outcome'], 'detail': result['detail']}


@handler('answer')
async def _answer(link: 'Link', body: dict):
    return await _remote_action(link, 'answer', body)


@handler('copy')
async def _copy(link: 'Link', body: dict):
    """The person approves or declines, on their phone, a copy to another
    workspace that an agent here prepared (ADR 0678): only where this device
    lets that one answer its agents, and only a list it was shown."""
    try:
        return await asyncio.to_thread(_decide_copy, link, link._channel, body)
    except (LookupError, ValueError) as error:
        raise LinkError(str(error)) from error


def _decide_copy(link: 'Link', channel, body: dict) -> dict:
    from . import config, workspace_copies
    if type(body.get('approve')) is not bool:
        raise LinkError('Malformed decision on a copy')
    theirs, scope = _scope_now(link, channel)
    held = workspace_copies.get(body.get('copy'))
    shared = {here for pair, here in scope.sends if pair in theirs['receives']}
    if held['origin'] not in shared:
        raise LookupError('This copy no longer waits: it was approved, declined or changed already.')
    if not any(pair in theirs['receives'] and pair in scope.answers and here == held['origin'] for pair, here in scope.sends):
        raise LinkError(f"{device_name()} doesn't let {link.plan.hostname} answer its agents in this workspace")
    if held['target'] not in shared and held['target'] in config.get_known_workspaces():
        raise LinkError(f'Decide on this copy on {device_name()}: it goes to a workspace that is not shared with {link.plan.hostname}')
    device = link.plan.hostname
    now = (workspace_copies.approve(held['id'], body.get('seal'), body.get('leave_out'), device=device) if body['approve']
           else workspace_copies.decline(held['id'], device=device))
    return {'state': now['state']}


def _decides(link: 'Link', scope: Scope, theirs: dict | None) -> frozenset:
    if not link.peer_satellite or theirs is None:  # as it says of itself now, besides what its pair remembers
        return frozenset()
    return frozenset(here for pair, here in scope.sends if pair in scope.changes and pair in theirs['receives'])


@handler('connector_change')
async def _connector_change(link: 'Link', body: dict):
    """The person approves or declines, on their phone, a change an agent
    here asks to make in a connector (ADR 0702): only where this device lets
    that phone answer its agents, and only the change it was shown."""
    try:
        return await asyncio.to_thread(_decide_change, link, link._channel, body)
    except (LookupError, ValueError) as error:
        raise LinkError(str(error)) from error


def _decide_change(link: 'Link', channel, body: dict) -> dict:
    from .connectors import changes
    if type(body.get('approve')) is not bool:
        raise LinkError('Malformed decision on a change')
    theirs, scope = _scope_now(link, channel)
    asked = changes.get(body.get('change'))
    if asked['workspace'] not in _decides(link, scope, theirs):
        raise LinkError(f"{device_name()} doesn't let {link.plan.hostname} decide on this change")
    device = link.plan.hostname
    now = changes.approve(asked['id'], body.get('seal'), device=device) if body['approve'] else changes.decline(asked['id'], device=device)
    return changes.public(now)


@handler('message')
async def _message(link: 'Link', body: dict):
    return await _remote_action(link, 'message', body)


@handler('stop')
async def _stop(link: 'Link', body: dict):
    return await _remote_action(link, 'stop', body)


@handler('prompt')
async def _prompt(link: 'Link', body: dict):
    return await _remote_action(link, 'prompt', body)


@handler('cancel')
async def _cancel(link: 'Link', body: dict):
    return await _remote_action(link, 'cancel', body)


@handler('automode')
async def _automode(link: 'Link', body: dict):
    """Turn automode on for 1, 8 or 24 hours, extend it or stop it (ADRs
    0554, 0565). Turning it on or extending it needs both of this device's
    switches for the other device. Turning it off needs none."""
    on, extend = body.get('on'), body.get('extend', False)
    if type(on) is not bool or type(extend) is not bool or (extend and not on):
        raise LinkError('Malformed automode request')
    return await asyncio.to_thread(_set_automode, link, link._channel, on, body.get('hours'), extend=extend)


def _set_automode(link: 'Link', channel, on: bool, hours, *, extend: bool = False) -> dict:
    from . import automode, sync_pairs
    if not on:
        automode.turn_off(link.plan.fingerprint)
        return automode.view(link.plan.fingerprint)
    # As for an answer: the local records at the point of use, not the advertised scope.
    current = plans(sync_pairs.pairs(), link.identity['fingerprint']).get(link.plan.fingerprint)
    theirs = link.theirs
    if not link.online or link._channel is not channel or theirs is None or current is None or current[0] != link.plan:
        raise LinkError('That pairing is no longer active')
    scope = current[1]
    if not any(pair in theirs['receives'] and pair in scope.autos for pair, _ in scope.sends):
        raise LinkError(f"{device_name()} doesn't let {link.plan.hostname} turn on automode: "
                        f"switch it on in {device_name()}'s Devices page")
    try:
        return automode.turn_on(link.plan.fingerprint, link.plan.hostname, hours, extend=extend)
    except ValueError as error:
        raise LinkError(str(error)) from error


@handler('dispatcher')
async def _dispatcher(link: 'Link', body: dict):
    """``{pair, change?}``: this device's Dispatcher in the pair's workspace,
    after ``change`` when given (ADR 0610). Reading needs the switch too."""
    pair, change = body.get('pair'), body.get('change')
    if not _an_id(pair) or (change is not None and not isinstance(change, dict)):
        raise LinkError('Malformed Dispatcher request')
    until = time.monotonic() + REQUEST_TIMEOUT
    return await asyncio.get_running_loop().run_in_executor(
        _dispatcher_requests, _do_dispatcher, link, link._channel, pair, change, until)


# One worker: what paired devices ask of this Dispatcher is done one at a time, in the order it came.
_dispatcher_requests = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix='imprint-remote-dispatcher')


def _do_dispatcher(link: 'Link', channel, pair: str, change: dict | None, until: float) -> dict:
    from . import remote_dispatch, sync_pairs
    # As for an answer: the local records at the point of use, not the advertised scope.
    current = plans(sync_pairs.pairs(), link.identity['fingerprint']).get(link.plan.fingerprint)
    theirs = link.theirs
    if not link.online or link._channel is not channel or theirs is None or current is None or current[0] != link.plan:
        raise LinkError('That pairing is no longer active')
    scope = current[1]
    workspace = dict(scope.sends).get(pair)
    if workspace is None or pair not in theirs['receives'] or pair not in scope.dispatches:
        raise LinkError(f"{device_name()} doesn't let {link.plan.hostname} control its Dispatcher: "
                        f"switch it on in {device_name()}'s Devices page")
    try:
        return remote_dispatch.view(workspace) if change is None else remote_dispatch.change(
            workspace, change, link.plan.hostname, until=until)
    except (sqlite3.Error, OSError) as error:  # a change that fails so says it as a ValueError
        raise LinkError(f"{device_name()}'s Dispatcher could not be read: {error}") from error
    except (LookupError, ValueError) as error:
        raise LinkError(str(error)) from error


@handler('connector')
async def _connector(link: 'Link', body: dict):
    """``{pair, connector, action, tool?, arguments?}``: read through a
    connector the person signed in to here, for an agent of the other device
    (ADR 0685)."""
    from .connectors import paired
    channel = link._channel
    if link.connector_reads >= CONNECTOR_READS:
        raise LinkError('busy')
    link.connector_reads += 1
    try:
        answer = await asyncio.to_thread(paired.serve, body, lambda: _lending(link, channel, body.get('pair')),
                                         link.plan.hostname)
    finally:
        link.connector_reads -= 1
    return {_CHECKED_WORKSPACE: dict(link.scope.sends).get(body['pair']), **answer}


def _lending(link: 'Link', channel, pair) -> str:
    """The workspace whose connectors the other device may read through ``pair`` now."""
    from . import sync_pairs
    from .connectors import paired
    theirs, scope = _scope_now(link, channel)
    workspace = dict(scope.sends).get(pair) if _an_id(pair) else None
    if workspace is None or pair not in theirs['receives'] or link.peer_satellite or not paired.lends(sync_pairs.get(pair)):
        raise LinkError(f"{device_name()} doesn't let {link.plan.hostname} use its connectors: "
                        f"switch it on in {device_name()}'s Devices page")
    return workspace


def _automode_of(fingerprint: str) -> dict | None:
    """What a paired device's report says of its own automode here."""
    from . import automode
    try:
        return automode.view(fingerprint)
    except (OSError, ValueError, sqlite3.Error):  # the pairings unreadable a moment: the report goes without it
        return None


class _Once:
    """What this device answered to each message a phone may send again (ADR
    0669), and to each start of a session another device may (ADR 0698).

    A link that drops as one goes leaves the other device not knowing whether it
    arrived. It sends it again under the same key, and gets the first answer.
    In memory only: a restart in between those two moments forgets it."""

    AT_ONCE = 1000

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._kept: dict[tuple, tuple[float, concurrent.futures.Future]] = {}

    def answered(self, key: tuple) -> bool:
        with self._lock:
            return key in self._kept

    def do(self, key: tuple, action: Callable[[], dict]) -> dict:
        """The first call's answer. One that was refused is not kept: nothing was done, and it may be tried again."""
        now = time.monotonic()
        with self._lock:
            for old in [k for k, (at, _) in self._kept.items() if now - at > person_words.WAIT_SECONDS]:
                del self._kept[old]
            while len(self._kept) >= self.AT_ONCE:
                del self._kept[next(iter(self._kept))]
            first = self._kept.get(key)
            if first is None:
                mine = concurrent.futures.Future()
                self._kept[key] = now, mine
        if first is not None:
            return first[1].result()
        try:
            answer = action()
        except BaseException as error:
            with self._lock:
                self._kept.pop(key, None)
            mine.set_exception(error)
            raise
        mine.set_result(answer)
        return answer


_once = _Once()


async def _remote_action(link: 'Link', op: str, body: dict):
    channel = link._channel
    agent_id = body.get('agent')
    if not isinstance(agent_id, str) or not agent_id or len(agent_id) > 200:
        raise LinkError('Malformed agent action')
    key = (link.plan.fingerprint, agent_id, body['key']) if op in FILE_OPS and _an_id(body.get('key')) else None
    if key and _once.answered(key):   # also when the agent ended since
        return await asyncio.to_thread(_once.do, key, lambda: {})
    report = await link._read_report()
    agent = next((a for a in report.get('agents') or [] if a.get('id') == agent_id), None)
    if agent is None or not link.shares(agent):
        raise LinkError(NOT_SHARED)
    try:
        if key:
            return await asyncio.to_thread(_once.do, key, lambda: _act(link, channel, agent, op, body))
        return await asyncio.to_thread(_act, link, channel, agent, op, body)
    except (LookupError, ValueError) as error:
        raise LinkError(str(error)) from error


def _hosted_trail(agent_id: str, after: int | None, before: int | None, room: int | None = None) -> dict:
    """One page of a hosted session's record in the trail panel's shape."""
    from . import hosted
    if before is not None:
        # Hosted records have no earlier-page walk; the panel only polls forward.
        return {'client': 'cursor', 'entries': [], 'start': before, 'next': before,
                'size': before, 'more_before': False, 'messages': [], 'transcript': True}
    part = hosted.conversation(agent_id, after=after or 0)
    version = int(part.get('version') or 0)
    page = {'client': 'cursor', 'entries': list(part.get('entries') or []),
            'start': after or 0, 'next': version, 'size': version, 'more_before': False,
            'messages': [], 'transcript': True}
    return _fitted(page, polling=True, versions=True, room=room)


@handler('start_options')
async def _start_options(link: 'Link', body: dict):
    """What the other device may start here (ADR 0542): the workspaces this
    device lets it start sessions in, their projects, the clients, the modes
    and the cap, as a controller's ``start_options`` gives them."""
    from . import remote_forward
    return await remote_forward.own_start(link, 'start_options', body)


@handler('start')
async def _start_session(link: 'Link', body: dict):
    """``{request, key?}``: start a hosted session here for the other device,
    which this device lets start sessions in the request's workspace,
    checked now and again right before it starts (ADRs 0531, 0542). The same
    ``key`` again gets the first answer (ADR 0698)."""
    from . import remote_forward
    return await remote_forward.own_start(link, 'start', body)


@handler('forward')
async def _forward(link: 'Link', body: dict):
    """``{controller, workspaces, op, body}``: a request of a browser
    controller paired with the other device, which that device checked and
    forwards (ADR 0535). This device checks it as the other device's own
    request, for sessions whose remote-control switch is on, and acts in the
    controller's name via that device."""
    from . import remote_forward
    return await remote_forward.serve(link, body)


TRAIL_ROOM = FRAME_LIMIT - 64 * 1024  # what one trail page may take of its answer's frame


def _trail_mark(entry: dict) -> int:
    """Where a trail entry sits for paging: a transcript line's byte offset, or
    a hosted entry's version (then its order ``n``)."""
    entry_id = entry.get('id') if isinstance(entry, dict) else None
    if isinstance(entry_id, str) and ':' in entry_id:
        try:
            return int(entry_id.split(':', 1)[0])
        except ValueError:
            pass
    for key in ('v', 'n'):
        value = entry.get(key) if isinstance(entry, dict) else None
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return 0


def _fitted(page: dict, *, polling: bool, room: int | None = None, versions: bool = False) -> dict:
    """A trail page that fits one frame. The reader takes up to 4 MiB of
    transcript and a frame escapes what is not ASCII, so a page of long
    non-ASCII prose can outgrow it. A poll then keeps its first lines and
    ``next`` points at the rest, which the next poll reads; the tail or an
    earlier part keeps its last lines and ``start`` points before them, so
    loading earlier reaches the rest. A line's entries stay together.

    ``versions``: a hosted record's page (ADR 0278), polled for what changed
    after a version. Its entries come in conversation order, but an entry
    rewritten in place (a reply being written, a tool call that ends) keeps
    its place and takes a new version, so versions do not follow that order.
    The page keeps its lowest versions that fit and ``next`` is the last
    version kept: the next poll gets every version after it.

    The person's messages to the agent come first, held to a quarter of the
    room (``_messages_fitted``), so the entries always have the rest."""
    room = TRAIL_ROOM if room is None else room
    page = _messages_fitted(page, room // MESSAGES_SHARE)
    entries = page.get('entries') or []
    sizes = [len(_compact(entry)) + 1 for entry in entries]
    used = len(_compact({**page, 'entries': []}))
    if used + sum(sizes) <= room or not entries:
        return page
    if versions:
        for over in sorted(range(len(entries)), key=lambda i: _trail_mark(entries[i])):
            used += sizes[over]
            if used > room:
                break
        cut = _trail_mark(entries[over])  # the lowest version left out
        kept = [entry for entry in entries if _trail_mark(entry) < cut]
        if kept:
            return {**page, 'entries': kept, 'next': cut - 1}
        # One entry alone outgrows the frame: it comes shortened, and the next poll goes on after it.
        return {**page, 'entries': _shortened(page, [entries[over]], room), 'next': cut}
    for over in range(len(entries)) if polling else range(len(entries) - 1, -1, -1):
        used += sizes[over]
        if used > room:
            break
    cut = _trail_mark(entries[over])  # the first line left out
    line = [entry for entry in entries if _trail_mark(entry) == cut]
    if polling:
        if cut > page['start']:
            return {**page, 'entries': [entry for entry in entries if _trail_mark(entry) < cut], 'next': cut}
        # The first line alone outgrows the frame: it comes shortened, and the next poll reads from the line after it.
        after = min((mark for mark in map(_trail_mark, entries) if mark > cut), default=page['next'])
        return {**page, 'entries': _shortened(page, line, room), 'next': after}
    kept = [entry for entry in entries if _trail_mark(entry) > cut]
    if kept:
        return {**page, 'entries': kept, 'start': _trail_mark(kept[0]), 'more_before': True}
    # The newest line alone outgrows the frame: it comes shortened, and loading earlier ends where it begins.
    return {**page, 'entries': _shortened(page, line, room), 'start': cut,
            'more_before': bool(page.get('more_before')) or len(line) < len(entries)}


MESSAGES_SHARE = 4  # the person's messages take at most a quarter of a trail page's room


def _messages_fitted(page: dict, room: int) -> dict:
    """``page`` with the person's newest messages to the agent that fit
    ``room``, and how many older ones were left out in ``messages_left_out``.
    Its device keeps up to 200 messages of up to 4,000 characters each, which
    can outgrow a frame on their own once escaped; ordinary ones (about 4 KB
    each) all fit. The same messages are left out on every poll, so the panel
    shows a steady list, and its own device's panel shows them all."""
    sent = page.get('messages') or []
    used, kept = 0, 0
    for message in reversed(sent):
        used += len(_compact(message)) + 1
        if used > room:
            break
        kept += 1
    if kept == len(sent):
        return page
    return {**page, 'messages': sent[len(sent) - kept:], 'messages_left_out': len(sent) - kept}


CUT_NOTE = '\n\n… (cut here: too long to send over the live link)'


def _shortened(page: dict, entries: list[dict], room: int) -> list[dict]:
    """``entries`` (one transcript line's, or one hosted entry) with their
    longest texts cut, each marked where it was cut, until ``page`` holding
    only them fits ``room``. A line too long for one frame on its own is the
    rare case of many long, non-ASCII blocks written at once; cutting it
    keeps the panel's paging moving, where sending it whole would fail on
    every poll. The agent's own device shows it whole."""
    entries = [dict(entry) for entry in entries]
    sizes = [len(_compact(entry)) + 1 for entry in entries]
    used = len(_compact({**page, 'entries': []}))
    while used + sum(sizes) > room:
        longest = max(((len(entry[key]), i, key) for i, entry in enumerate(entries) for key in ('text', 'input')
                       if isinstance(entry.get(key), str)), default=None)
        if longest is None or longest[0] <= 2 * len(CUT_NOTE):
            break  # nothing long is left to cut: the page goes as it is, to fail as too large
        length, i, key = longest
        text = entries[i][key]
        if text.endswith(CUT_NOTE):
            text = text[:-len(CUT_NOTE)]
        entries[i][key] = text[:len(text) // 2] + CUT_NOTE
        sizes[i] = len(_compact(entries[i])) + 1
    return entries


# ── One link ─────────────────────────────────────────────────────

class Link:
    """The live link with one paired device: connects, reconnects with
    backoff and keeps what the other device last reported."""

    speaks = (VERSION, MIN_VERSION)  # tests stand in for an older release

    def __init__(self, plan: Plan, scope: Scope, identity: dict, *, report: Callable[[], dict] | None = None):
        self.plan, self.scope, self.identity, self._report = plan, scope, identity, report
        self.theirs: dict | None = None  # the other device's pairs, from its hello and later frames
        self.marks = person_words.Marks()  # for the messages a phone's PIN confirms (ADR 0629)
        self.online = False
        self.since = self.seen_at = self.report_at = None
        self.report: dict | None = None
        self._last_tokens: dict | None = None
        self.version: int | None = None
        self.claims = False      # the other device answers ``claim``
        self.takes_files = False  # and takes files with a message to its hosted sessions
        self.takes_waiting = False  # and reads the key and the waiting time of a message (ADR 0669)
        self.takes_start_keys = False  # and the key of a start (ADR 0698)
        self.peer_satellite = False
        self.serves: frozenset[str] = frozenset()  # ops the other device offers
        self._offered: tuple[str, ...] = ()
        self.error = ''
        self.refusals = 0        # frames the other device would not read
        self.watched = False     # the other device watches this one
        self.push_every = PUSH_EVERY  # how often it asked for this device's report
        self.connector_reads = 0  # under way for the other device
        self._cadence: asyncio.Event | None = None  # wakes the pusher when that changes
        self.watching: bool | None = False  # acknowledged watch; None after an ambiguous failure
        self._want = False
        self._want_every: float = PUSH_EVERY
        self._watching_every: float | None = None  # acknowledged interval
        self._channel: sync_ws._Channel | None = None
        self._send_lock = asyncio.Lock()
        self._pending: dict[str, asyncio.Future] = {}
        self._tasks: set[asyncio.Task] = set()
        self._handlers: set[asyncio.Task] = set()
        self._streams: dict[str, asyncio.Task] = {}  # replies we are writing
        self._listening: dict[str, asyncio.Queue] = {}  # replies we asked for
        self._pusher: asyncio.Task | None = None
        self._watch_change: asyncio.Task | None = None
        self._told: dict | None = None   # the pairs the other device last heard of
        self._telling: asyncio.Task | None = None
        self._socket = None  # the last connection to the relay, closed once a session ends
        self._lost: tuple[float, float] | None = None    # since when it is down: monotonic and wall clock
        self._logged: tuple[str, float] | None = None    # the reason the log has for that, and when it got it

    @property
    def name(self) -> str:
        """What this device's pages and messages call the other one."""
        return self.plan.given or self.plan.hostname

    def state(self) -> dict:
        # Grants use the sender's workspace names. Read marks belong to the
        # corresponding Board here, which may have a different name.
        local = dict(self.scope.sends + self.scope.receive_only)
        sending = self.theirs['sends'] if self.theirs else ()
        names = {name: local[pair] for pair, name in self.scope.receives
                 if pair in sending and pair in local and name != local[pair]}
        history = self._last_tokens
        report = self.report if self.online else history
        return {'fingerprint': self.plan.fingerprint, 'name': self.name, 'online': self.online,
                'workspace_map': names,
                'since': self.since, 'seen_at': self.seen_at, 'report': report, 'report_at': self.report_at,
                # Between watches a live link has no agent report. A token
                # poll can still show the last days until the first push.
                **({'last_tokens': history['tokens']} if history and report is None else {}),
                'attachments': self.online and self.takes_files,
                'waiting': self.online and self.takes_waiting,
                'start_keys': self.online and self.takes_start_keys,
                'satellite': self.peer_satellite,
                'watched': self.watched, 'version': self.version, 'error': self.error,
                'answer_workspaces': sorted(self.answer_workspaces),
                'start_workspaces': sorted(self.start_workspaces),
                'automode_workspaces': sorted(self._granted('autos')),
                'dispatch_workspaces': sorted(self._granted('dispatches')),
                'words_workspaces': sorted(self._granted('words'))}

    @property
    def answer_workspaces(self) -> frozenset:
        return self._granted('answers')

    @property
    def start_workspaces(self) -> frozenset:
        """The other device's workspaces where it lets this one start sessions
        (ADR 0531), named as this device receives them; none while down."""
        return self._granted('starts')

    def _granted(self, grant: str) -> frozenset:
        theirs = self.theirs
        if not self.online or not theirs:
            return frozenset()
        allowed = theirs.get(grant, frozenset()) & theirs['sends']
        return frozenset(workspace for pair, workspace in self.scope.receives if pair in allowed)

    @property
    def workspaces(self) -> frozenset:
        """What this device shows the other one: the workspaces of its pairs
        that send there and that the other device receives by; none while
        the link is down."""
        theirs = self.theirs['receives'] if self.theirs else frozenset()
        return frozenset(workspace for pair, workspace in self.scope.sends if pair in theirs)

    @property
    def decides(self) -> frozenset:
        """Of those, where the person may decide on that phone about changes in connectors (ADR 0702)."""
        return _decides(self, self.scope, self.theirs)

    @property
    def received(self) -> frozenset:
        """The other device's workspaces this device takes: those of its pairs
        that receive and that the other device sends by."""
        theirs = self.theirs['sends'] if self.theirs else frozenset()
        return frozenset(workspace for pair, workspace in self.scope.receives if pair in theirs)

    def shares(self, agent: dict) -> bool:
        """Whether this device shows ``agent`` (a Live agent) to the other one."""
        return isinstance(agent, dict) and agent.get('workspace') in self.workspaces

    async def _read_report(self, *, for_peer: bool = False) -> dict:
        """Read locally. The wire path checks the scope again at send time."""
        if self._report is not None:  # a satellite supplies its own report
            return await asyncio.to_thread(self._report)
        return await asyncio.to_thread(_report, *(self.workspaces, self.decides) if for_peer else ())

    def set_scope(self, scope: Scope) -> None:
        """This device's pairs with the other one changed (a pause, a resume):
        drop what it no longer takes and tell the other device."""
        if scope != self.scope:
            self.scope = scope
            self._narrow()
            self._announce()

    def _taken(self, report: dict) -> dict:
        """What this device keeps of the other one's report: its agents in
        the workspaces this device receives from it now, counted again. A
        pause on either device hides them here at once, whatever the other
        device sent before it heard of the pause."""
        from . import needs_you, token_days
        received = self.received
        agents = _within(report.get('agents'), received)
        rows = needs_you.link_rows(report.get('needs_you'), received)
        taken = {**report, 'agents': agents, 'counts': _counts(agents), 'needs_you': rows}
        taken.pop('_token_rows', None)
        scope = taken.pop('token_workspaces', None)
        tokens = taken.pop('tokens', None)
        # Reject the whole sum if even one contributing workspace has
        # gone away. The next push will name just the remaining ones.
        if (isinstance(tokens, dict) and isinstance(scope, list) and 0 < len(scope) <= PAIRS_LIMIT
                and all(isinstance(w, str) and w in received for w in scope)):
            taken.update(tokens=token_days.validated(tokens, time.time()), token_workspaces=scope)
        return taken

    def _narrow(self) -> None:
        if self.report is not None:
            self.report = self._taken(self.report)
        if self._last_tokens:
            allowed = self.received if self.theirs else {w for _, w in self.scope.receives}
            if not set(self._last_tokens['token_workspaces']) <= allowed:
                self._last_tokens = None

    async def _peer_scope(self, pairs: dict) -> None:
        """A peer can announce a pause here before the next sync exchange."""
        self.theirs = pairs
        self._narrow()
        withdrawn = {pair for pair, _ in self.scope.receives if pair not in pairs['sends']}
        if withdrawn and satellite.enabled():
            from . import satellite_summary
            await asyncio.to_thread(satellite_summary.discard, withdrawn)

    def _forget_report(self) -> None:
        """Only token history may outlast a watch or connection, in memory."""
        if self.report is not None:
            from .token_days import idle
            self._last_tokens = None
            if 'tokens' in self.report:
                self._last_tokens = {'agents': [], 'token_workspaces': self.report['token_workspaces'],
                                     'tokens': {**self.report['tokens'], 'rate': idle()}}
            self.report = None

    # The connection ────────────────────────────────────────────

    async def run(self) -> None:
        """Until cancelled: meet the other device, keep the link, meet again."""
        failures = 0
        while True:
            wait = None
            try:
                await self._session()
                self.error = ''
            except asyncio.CancelledError:
                raise
            except Outdated as error:
                self.error, wait = str(error), OUTDATED_WAIT
            except Exception as error:
                self.error = _describe(error)
            finally:
                self._down()
            restarted, self._socket = sync_ws.relay_restarted(self._socket), None
            failures = 0 if self.version is not None and wait is None else failures + 1
            self.version = None
            if restarted and wait is None:
                # The relay restarts (ADR 0416): another instance takes the link now.
                delay = sync_ws.restart_delay()
            else:
                delay = wait or BACKOFF[min(failures, len(BACKOFF) - 1)] * random.uniform(0.8, 1.2)
            await asyncio.sleep(delay)

    def _capabilities(self) -> dict:
        if satellite.enabled():
            return {'satellite': True}
        return {'serves': [op for op in HOME_OPS if op in HANDLERS], 'attachments': True, 'waiting': True,
                'start_keys': True}

    async def _session(self) -> None:
        plan = self.plan
        relay = sync_ws.parse_relay(plan.relay)
        role = 'provider' if plan.provider else 'consumer'
        async with ws_connect(relay.url(plan.room, role), max_size=SOCKET_LIMIT, max_queue=4, close_timeout=2) as ws:
            self._socket = ws
            told = self.scope.told()
            hello = {'live': self.speaks[0], 'min': self.speaks[1], 'name': device_name(), 'pairs': told,
                     'claims': not satellite.enabled(), **self._capabilities()}
            if plan.provider:
                channel, peer = await sync_ws._accept(ws, plan.room, plan.secret)
                self._check_identity(peer)
                await channel.send({**hello, 'device': self.identity})
                theirs = await self._hello(channel)
                if theirs.get('refused') == 'version':
                    raise self._outdated(theirs)
            else:
                channel = await sync_ws._join(ws, plan.room, plan.secret, self.identity, wait=None)
                theirs = await self._hello(channel)
                peer = sync_ws._peer_info(theirs.get('device'))
                self._check_identity(peer)
            try:
                version = self._agree(theirs)
            except Outdated:
                await channel.send({'refused': 'version', 'live': self.speaks[0], 'min': self.speaks[1]})
                raise
            pairs = _their_pairs(theirs.get('pairs'))
            if pairs is None:
                raise sync_ws.HandshakeError('The other device sent a malformed live hello')
            if not plan.provider:
                await channel.send(hello)
            self._channel, self.version, self._told = channel, version, told
            await self._peer_scope(pairs)
            self.peer_satellite = theirs.get('satellite') is True
            self.claims = theirs.get('claims') is True and not self.peer_satellite
            self.takes_files = theirs.get('attachments') is True and not self.peer_satellite
            self.takes_waiting = theirs.get('waiting') is True and not self.peer_satellite
            self.takes_start_keys = theirs.get('start_keys') is True and not self.peer_satellite
            heard = await asyncio.to_thread(_remember_device, plan.fingerprint, self.peer_satellite,
                                            peer['hostname'] or theirs.get('name'), pairs['sends'] & pairs['receives'])
            if heard:
                self.plan = replace(self.plan, hostname=heard)  # still equal, so the link stays
            serves = theirs.get('serves')
            self.serves = frozenset(op for op in HOME_OPS if isinstance(serves, list) and op in serves)
            self._offered = tuple(hello.get('serves', ()))
            self.online, self.since, self.seen_at, self.error = True, time.time(), time.time(), ''
            self._sync_watch()
            self._announce()  # the pairs may have changed since the hello
            await self._read(ws, channel)

    @staticmethod
    async def _hello(channel) -> dict:
        try:
            return await channel.recv(timeout=HELLO_WAIT)
        except TimeoutError:
            raise sync_ws.HandshakeError('The other device did not finish the live hello') from None

    def _check_identity(self, peer: dict) -> None:
        if peer['fingerprint'] != self.plan.fingerprint:
            raise sync_ws.HandshakeError('Another device answered in the live room; pair again explicitly')

    def _agree(self, theirs: dict) -> int:
        version, oldest = theirs.get('live'), theirs.get('min', theirs.get('live'))
        if type(version) is not int or type(oldest) is not int:
            raise sync_ws.HandshakeError('The other device sent a malformed live hello')
        agreed = min(self.speaks[0], version)
        if agreed < max(self.speaks[1], oldest):
            raise self._outdated(theirs)
        return agreed

    def _outdated(self, theirs: dict) -> Outdated:
        version = theirs.get('live')
        if type(version) is int and version < self.speaks[1]:
            return Outdated(f'{self.name} runs an older Istaryo; update it to see its agents')
        return Outdated(f'{self.name} runs a newer Istaryo; update this device to see its agents')

    async def _read(self, ws, channel) -> None:
        while True:
            frame = await ws.recv()  # the client's pings notice a relay that went away
            self.seen_at = time.time()
            if isinstance(frame, str):
                raise sync_ws.PeerNotice(sync_ws._notice(frame))
            plain = channel.cipher.open(frame)  # FrameError: altered, dropped or replayed; the link ends
            if len(plain) > FRAME_LIMIT and (len(plain) > UPLOAD_FRAME_LIMIT or satellite.enabled()):
                await self._refuse('frame too large')
                continue
            try:
                message = json.loads(plain)
            except (ValueError, RecursionError):  # not JSON, or nested past what Python reads
                message = None
            if not isinstance(message, dict):
                await self._refuse('malformed frame')
                continue
            if len(plain) > FRAME_LIMIT and not (
                    _upload(message, len(plain)) and (message['op'] != 'chat' or self.peer_satellite)):
                await self._refuse('frame too large')
                continue
            await self._dispatch(message)

    async def _dispatch(self, message: dict) -> None:
        if 'op' in message:
            ask = message.get('id')
            if not _an_id(ask):
                await self._refuse('malformed request')
                return
            op, body = message.get('op'), message.get('body', {})
            fn = HANDLERS.get(op) if isinstance(op, str) else None
            if fn is None or (op in HOME_OPS and op not in self._offered):
                await self._send({'id': ask, 'ok': False, 'error': f'unknown op {sync_ws._printable(op, 40)!r}'})
            elif not isinstance(body, dict):
                await self._send({'id': ask, 'ok': False, 'error': 'malformed request body'})
            elif op in HOME_OPS and not self.peer_satellite:
                await self._send({'id': ask, 'ok': False, 'error': 'Only a satellite may ask for this'})
            elif op == 'chat':
                if ask in self._streams or len(self._streams) >= STREAMS:
                    await self._send({'id': ask, 'ok': False, 'error': 'busy'})
                else:
                    task = self._streams[ask] = self._spawn(self._handle(ask, op, fn, body))
                    task.add_done_callback(lambda _: self._streams.pop(ask, None))
            elif len(self._handlers) >= AT_ONCE:
                await self._send({'id': ask, 'ok': False, 'error': 'busy'})
            else:
                task = self._spawn(self._handle(ask, op, fn, body))
                self._handlers.add(task)
                task.add_done_callback(self._handlers.discard)
        elif 'cancel' in message:
            ask = message['cancel']
            if not _an_id(ask):
                await self._refuse('malformed cancellation')
            elif ask in self._streams:
                self._streams[ask].cancel()
        elif 'ok' in message:
            ask = message.get('id')
            if not _an_id(ask) or not isinstance(message.get('ok'), bool):
                await self._refuse('malformed answer')
                return
            if ask in self._listening:
                self._deliver(ask, message)
                return
            waiting = self._pending.get(ask)  # none when the request ended at its timeout
            if waiting is not None and not waiting.done():
                waiting.set_result(message)
        elif message.get('push') == 'live':
            report = message.get('body')
            if isinstance(report, dict) and isinstance(report.get('agents'), list) and self._want:
                self.report, self.report_at = self._taken(report), time.time()
                self._last_tokens = None
        elif 'pairs' in message:  # frames come in order: what follows is sent knowing of it
            pairs = _their_pairs(message.get('pairs'))
            if pairs is None:
                await self._refuse('malformed pairs')
            else:
                await self._peer_scope(pairs)
        elif 'refused' in message:
            self.refusals += 1
        else:
            await self._refuse('unknown frame')

    async def _handle(self, ask: str, op: str, fn: Handler, body: dict) -> None:
        try:
            if op in HOME_OPS:
                await self._serve_home(ask, op, fn, body)
                return
            reply = {'id': ask, 'ok': True, 'body': await fn(self, body)}
        except FrameTooLarge:
            reply = {'id': ask, 'ok': False, 'error': 'the answer is too large for a frame'}
        except LinkError as error:
            reply = {'id': ask, 'ok': False, 'error': str(error)}
        except Exception as error:  # the other device gets a reason, this link keeps going
            reason = f'{op} failed on this device' if op in HOME_OPS else f'{type(error).__name__}: {error}'[:240]
            reply = {'id': ask, 'ok': False, 'error': reason}
        with contextlib.suppress(LinkError):  # a link that closed meanwhile answers nobody
            try:
                if op == 'live' and reply['ok']:
                    await self._send_report(reply)
                elif op == 'trail' and reply['ok']:
                    workspace = reply['body'].pop(_CHECKED_WORKSPACE, None)
                    await self._send_scoped(reply, workspace, NOT_SHARED)
                elif op == 'connector' and reply['ok']:
                    await self._send_scoped(reply, reply['body'].pop(_CHECKED_WORKSPACE))
                elif op in HOME_OPS and isinstance(body.get('workspace'), str) and body['workspace']:
                    await self._send_scoped(reply, body['workspace'])
                else:
                    await self._send(reply)
            except FrameTooLarge:
                await self._send({'id': ask, 'ok': False, 'error': 'the answer is too large for a frame'})

    async def _serve_home(self, ask: str, op: str, fn: Handler, body: dict) -> None:
        from . import live_home
        workspace = body.get('workspace')
        shared = self.workspaces
        if workspace in (None, '') and len(shared) == 1:
            workspace = next(iter(shared))
        if not isinstance(workspace, str) or not workspace or workspace not in shared:
            raise LinkError('That workspace is not shared with this device')
        body['workspace'] = workspace
        await asyncio.to_thread(live_home.record, op, workspace, self.plan.hostname)
        if workspace not in self.workspaces:
            raise LinkError('That workspace is not shared with this device')
        answer = await fn(self, body)
        if op == 'chat':
            # Closing the iterator stops Chat on a cancel, a pause or a disconnect.
            try:
                async with contextlib.aclosing(answer), asyncio.timeout(REQUEST_TIMEOUT) as budget:
                    async for part in answer:
                        for piece in _chat_parts(part):
                            frame = {'id': ask, 'ok': True, 'more': True, 'body': piece}
                            if not await self._send_scoped(frame, workspace):
                                return
                            budget.reschedule(asyncio.get_running_loop().time() + chat_replies.TURN_TIMEOUT)
                            # A writable socket can send a whole batch without yielding.
                            await asyncio.sleep(0)
            except TimeoutError:
                raise LinkError('Chat did not answer in time') from None
            answer = None
        await self._send_scoped({'id': ask, 'ok': True, 'body': answer}, workspace)

    async def _refuse(self, reason: str) -> None:
        await self._send({'refused': reason})

    async def _send(self, message: dict) -> None:
        data = _compact(message).encode()
        upload = len(data) > FRAME_LIMIT and _upload(message, len(data))
        await self._send_bytes(data, checked=not upload)

    async def _send_report(self, message: dict) -> None:
        async with self._send_lock:
            # A pair may be paused while this report waits behind another frame.
            # Scope, serialize and seal without yielding before the socket write.
            report = {**shared(message['body'], self.workspaces, self.decides), 'automode': _automode_of(self.plan.fingerprint)}
            await self._write_bytes(_compact({**message, 'body': report}).encode())

    async def _send_scoped(self, message: dict, workspace: str,
                           refusal: str = 'That workspace is not shared with this device') -> bool:
        """A pause during a read or behind another write revokes even a queued answer."""
        async with self._send_lock:
            if workspace not in self.workspaces:
                await self._write_bytes(_compact({'id': message['id'], 'ok': False, 'error': refusal}).encode())
                return False
            await self._write_bytes(_compact(message).encode())
            return True

    async def _send_bytes(self, data: bytes, *, checked: bool = True) -> None:
        async with self._send_lock:  # sealing counts frames: seal and send in one order
            await self._write_bytes(data, checked=checked)

    async def _write_bytes(self, data: bytes, *, checked: bool = True) -> None:
        """Write a frame while the caller holds the send lock."""
        if checked and len(data) > FRAME_LIMIT:
            raise FrameTooLarge(f'a frame of {len(data)} bytes is over the limit of {FRAME_LIMIT}')
        channel = self._channel
        if channel is None:
            raise Unsent(f'{self.name} is offline')
        try:
            await channel.ws.send(channel.cipher.seal(data))
        except websockets.exceptions.ConnectionClosed:
            raise LinkError(f'The link with {self.name} closed') from None

    def _spawn(self, coroutine) -> asyncio.Task:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _down(self) -> None:
        self._forget_report()
        self._channel, self.online = None, False
        self.watched = self.watching = False
        self.theirs = self._told = None
        self.claims = self.takes_files = self.takes_waiting = self.takes_start_keys = False
        # peer_satellite stays, as seen_at does: the device is a satellite
        # still while it sleeps, and the Dispatcher must not wait for it when
        # the hello's write to its pairs failed. The next hello replaces it.
        self.serves, self._offered = frozenset(), ()
        for task in list(self._tasks):
            task.cancel()
        self._pusher = self._watch_change = self._telling = None
        for waiting in self._pending.values():
            if not waiting.done():
                waiting.set_exception(LinkError(f'The link with {self.name} closed'))
        for ask in list(self._listening):
            self._deliver(ask, LinkError(f'The link with {self.name} closed'))
        self._listening.clear()

    def news(self, now: float) -> str | None:
        """The line the log gets when this link has been down for a while, when
        the reason changes and when it is back; None when there is nothing new.
        A satellite's link comes and goes as the phone sleeps: no lines for it."""
        if self.online:
            lost, logged, self._lost, self._logged = self._lost, self._logged, None, None
            return logged and f'live link with {self.name} is back after {round((now - lost[0]) / 60)} min'
        if self._lost is None:
            self._lost = now, time.time()
        if self.peer_satellite or now - self._lost[0] < LOST_AFTER:
            return None
        if self._socket is None:
            reason = self.error or 'no connection to the relay yet'
        else:  # what ended the last session says nothing about this one
            reason = 'this device is at the relay, and the other one has not joined'
        if self._logged and (reason == self._logged[0] or now - self._logged[1] < LOST_AGAIN):
            return None
        self._logged = reason, now
        since = time.strftime('%Y-%m-%d %H:%M', time.localtime(self._lost[1]))
        return f'live link with {self.name} is down since {since}: {reason}'

    # Requests and watching ─────────────────────────────────────

    def _deliver(self, ask: str, message: dict | LinkError) -> None:
        """A stalled reader must never hold up this link's other requests."""
        parts = self._listening[ask]
        if parts.full():
            self._listening.pop(ask)
            if self.online:
                self._spawn(self._cancel_chat(ask))
            while not parts.empty():
                parts.get_nowait()
            message = LinkError('Chat reader fell behind')
        parts.put_nowait(message)

    async def _cancel_chat(self, ask: str) -> None:
        """A blocked send must not extend the first-part deadline. Like all
        link tasks, this ends when this particular connection goes down."""
        with contextlib.suppress(LinkError, TimeoutError):
            async with asyncio.timeout(REQUEST_TIMEOUT):
                await self._send({'cancel': ask})

    async def chat(self, body: dict, timeout: float = REQUEST_TIMEOUT):
        """Yield one turn's events. Closing or cancelling the iterator stops generation."""
        if not self.online:
            raise LinkError(f'{self.name} is offline')
        if len(self._listening) >= STREAMS:
            raise LinkError('busy')
        ask = secrets.token_hex(8)
        parts = self._listening[ask] = asyncio.Queue(maxsize=256)
        finished = False
        try:
            async with asyncio.timeout(timeout):
                await self._send({'id': ask, 'op': 'chat', 'body': body})
                reply = await parts.get()
            while True:
                if isinstance(reply, LinkError):
                    raise reply
                if not reply['ok']:
                    finished = True
                    raise Refused(sync_ws._printable(reply.get('error') or 'refused', 240))
                if reply.get('more') is not True:
                    finished = True
                    return
                yield reply['body']
                async with asyncio.timeout(chat_replies.TURN_TIMEOUT):
                    reply = await parts.get()
        except TimeoutError:
            raise LinkError(f'{self.name} did not answer in time') from None
        finally:
            if self._listening.pop(ask, None) is not None and not finished and self.online:
                self._spawn(self._cancel_chat(ask))

    async def request(self, op: str, body: dict | None = None, timeout: float = REQUEST_TIMEOUT):
        if op == 'chat':
            return [part async for part in self.chat(body or {}, timeout)]
        if not self.online:
            raise Unsent(f'{self.name} is offline')
        if op in FILE_OPS and body and isinstance(body.get('confirmed'), dict) and self._granted('words'):
            began = time.monotonic()
            try:
                answer = await self.request('mark', timeout=timeout)
            except Refused:
                raise
            except LinkError as error:   # the message itself did not go yet
                raise Unsent(str(error)) from None
            mark = answer.get('mark') if isinstance(answer, dict) else None
            body = {**body, 'confirmed': {**body['confirmed'], 'mark': mark}}
            timeout -= time.monotonic() - began
        if op in FILE_OPS and body and body.get('attachments'):
            if not self.takes_files:  # an earlier release would deliver the text and drop them (ADR 0596)
                raise Refused(f'{self.name} runs an earlier Istaryo, which takes no files with a message: update it')
            if len(_compact(body)) >= MAX_REQUEST:
                raise FrameTooLarge(TOO_LARGE)
        ask = secrets.token_hex(8)
        waiting = asyncio.get_running_loop().create_future()
        self._pending[ask] = waiting
        try:
            # One deadline for sending and the answer: a send may wait behind
            # other frames or for room in the socket. Cancelling it keeps the
            # frames in order: websockets writes a frame whole as send() starts
            # and only then waits, and the send lock is left in order.
            async with asyncio.timeout(timeout):
                await self._send({'id': ask, 'op': op, 'body': body or {}})
                reply = await waiting
        except TimeoutError:
            raise LinkError(f'{self.name} did not answer in time') from None
        finally:
            self._pending.pop(ask, None)
        if reply.get('ok') is not True:
            raise Refused(sync_ws._printable(reply.get('error') or 'refused', 240))
        answer = reply.get('body')
        if op == 'live' and isinstance(answer, dict) and isinstance(answer.get('agents'), list):
            answer = self._taken(answer)  # as a push is kept
        return answer

    def want_watch(self, on: bool, every: float | None = None) -> None:
        """Whether this device wants the other one's reports, and how often
        (PUSH_EVERY unless named); asked over the link."""
        self._want, self._want_every = on, PUSH_EVERY if every is None else every
        self._sync_watch()

    def _sync_watch(self) -> None:
        changed = self._want != self.watching or (self._want and self._want_every != self._watching_every)
        if self.online and changed and (self._watch_change is None or self._watch_change.done()):
            self._watch_change = self._spawn(self._ask_watch(self._want, self._want_every))

    async def _ask_watch(self, on: bool, every: float) -> None:
        try:
            await self.request('watch', {'on': on, 'every': every} if on and every != PUSH_EVERY else {'on': on})
        except LinkError as error:
            self.error = str(error)
            # The peer may have applied the request before its answer was lost.
            # Reconcile even if the wish went back to the last acknowledged state.
            self.watching = None
            await asyncio.sleep(TICK)
        else:
            self.watching, self._watching_every = on, every
            if not on:
                self._forget_report()
        self._watch_change = None
        self._sync_watch()  # the wish may have changed meanwhile

    def _announce(self) -> None:
        if (self.online and self._told != self.scope.told()
                and (self._telling is None or self._telling.done())):
            self._telling = self._spawn(self._tell())

    async def _tell(self) -> None:
        while self.online and self._told != (told := self.scope.told()):
            try:
                await self._send({'pairs': told})
            except LinkError:
                return
            self._told = told

    def watched_on(self, on: bool, every: float | None = None) -> None:
        every = PUSH_EVERY if every is None else every
        if on and every != self.push_every and self._cadence is not None:
            self._cadence.set()  # a page that opens wants its first report now, not after a slow wait
        self.push_every = every
        self.watched = on
        if on and (self._pusher is None or self._pusher.done()):
            self._pusher = self._spawn(self._push())
        elif not on and self._pusher is not None:
            self._pusher.cancel()
            self._pusher = None

    async def _push(self) -> None:
        loop = asyncio.get_running_loop()
        self._cadence = cadence = asyncio.Event()
        while self.watched and self.online:
            began = loop.time()
            try:
                report = await self._read_report(for_peer=True)
                await self._send_report({'push': 'live', 'body': report, 'at': time.time()})
            except LinkError:
                return
            except Exception as error:  # one report that failed to read; the next one may not
                self.error = _describe(error)
            cadence.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(cadence.wait(), max(0.0, self.push_every - (loop.time() - began)))


def _describe(error: Exception) -> str:
    if isinstance(error, websockets.exceptions.ConnectionClosed):
        return 'The link closed'
    if isinstance(error, FrameError):
        return 'A frame failed authentication; the link closed'
    if isinstance(error, (sync_ws.HandshakeError, sync_ws.PeerNotice, LinkError)):
        return str(error)
    if isinstance(error, OSError):  # TimeoutError too: the relay did not open the connection in time
        return f'Cannot reach the relay: {error or type(error).__name__}'[:240]
    return f'{type(error).__name__}: {error}'[:240]


# ── Every link of this process ───────────────────────────────────

_links: dict[str, Link] = {}
_loop: asyncio.AbstractEventLoop | None = None
_wake: asyncio.Event | None = None
_wanted_until = 0.0  # the Agents page: reports every PUSH_EVERY
_slow_until = 0.0    # only Needs you: every SLOW_PUSH_EVERY


def _poke() -> None:
    loop, wake = _loop, _wake
    if loop is not None and wake is not None:
        with contextlib.suppress(RuntimeError):  # the loop closed meanwhile
            loop.call_soon_threadsafe(wake.set)


def recheck() -> None:
    """Read the pairs again now (a pause, forget or remove), from any thread."""
    _poke()


def runs_here() -> bool:
    """Whether this process holds the links of its data directory: the
    dashboard server once ``manage`` owns them, never a terminal command."""
    return _loop is not None


def want(seconds: float = WATCH_LEASE, *, slow: bool = False) -> None:
    """Ask every linked device to push its report for the next ``seconds``,
    from any thread; the dashboard calls it while its Agents page polls,
    and ``slow`` while a Needs you list or count polls (ADR 0566)."""
    global _wanted_until, _slow_until
    now = time.monotonic()
    before = _watch_every(now)
    if slow:
        _slow_until = max(_slow_until, now + seconds)
    else:
        _wanted_until = max(_wanted_until, now + seconds)
    if _watch_every(now) != before:  # a lease that runs on needs no wake-up: the next tick reads it
        _poke()


def _watch_every(now: float) -> float | None:
    """How often the linked devices should push their reports now, if at all."""
    if now < _wanted_until:
        return PUSH_EVERY
    return SLOW_PUSH_EVERY if now < _slow_until else None


def peers() -> list[dict]:
    """Each linked device: online, name, last report and when, from any thread."""
    return [link.state() for link in list(_links.values())]


def seen_at(fingerprint: str) -> float | None:
    """When that device was last heard on its live link, up or not."""
    link = _links.get(fingerprint)
    return link.seen_at if link is not None else None


def peer_is_satellite(fingerprint: str) -> bool:
    """Whether that device said in its last live hello that it is a
    satellite, up or not (ADR 0511)."""
    link = _links.get(fingerprint)
    return link is not None and link.peer_satellite


def takes_claims(fingerprint: str, pair_id: str) -> bool:
    """Whether a claim can go to that device over its live link now, for the
    workspace of that pair; from any thread."""
    link = _links.get(fingerprint)
    return (link is not None and link.online and link.claims and not link.peer_satellite
            and _claim_pair(link, pair_id) is not None)


def dispatch_access(fingerprint: str, pair_id: str) -> str:
    """Whether that device lets this one control its Dispatcher by that pair
    now (ADR 0610): ``ready``, ``refused``, ``paused`` when it does not send by
    the pair, or ``offline``; from any thread."""
    link = _links.get(fingerprint)
    theirs = link.theirs if link is not None and link.online else None
    if theirs is None:
        return 'offline'
    if pair_id not in theirs['sends']:
        return 'paused'
    return 'ready' if pair_id in theirs['dispatches'] else 'refused'


def home_access(op: str, fingerprint: str, pair_id: str) -> str:
    """Whether that device does the home op ``op`` for this satellite by that
    pair now: ``ready``, ``outdated`` when its release does not know the op,
    ``paused`` when it does not both send and receive by the pair, or
    ``offline``; from any thread."""
    link = _links.get(fingerprint)
    theirs = link.theirs if link is not None and link.online else None
    if theirs is None:
        return 'offline'
    if op not in link.serves:
        return 'outdated'
    return 'ready' if pair_id in theirs['sends'] and pair_id in theirs['receives'] else 'paused'


def _home(op: str, workspace: str, device: str = '') -> tuple[Link, str, str]:
    """Choose once, translating the satellite's workspace through the same pair.
    A fingerprint pins the request to the device that already keeps a chat."""
    from . import config
    from .config_schema import resolve
    preferred = resolve('sync.home_device')[0]
    workspace = workspace or config.get_active_workspace()
    candidates = []
    for link in list(_links.values()):
        scope, theirs = link.scope, link.theirs
        if device and link.plan.fingerprint != device:
            continue
        if not link.online or op not in link.serves or not theirs:
            continue
        local = dict(scope.sends)
        if op != 'ingest':
            local.update(scope.receive_only)
        for pair, remote in scope.receives:
            if local.get(pair) != workspace or pair not in theirs['sends']:
                continue
            if op == 'ingest' and pair not in theirs['receives']:
                continue
            candidates.append((link, remote, pair))
            break
    if not candidates:
        raise LinkError(f'No linked device serves {op} for this workspace')
    return max(candidates, key=lambda item: (item[0].plan.fingerprint == preferred, item[0].seen_at or 0))


def home_device(op: str, workspace: str = '') -> str:
    """The fingerprint this satellite would ask now, or LinkError when offline."""
    return _home(op, workspace)[0].plan.fingerprint


def home_pair(op: str, workspace: str = '') -> tuple[str, str]:
    """The device and exact pair that would answer, even with several workspaces on one laptop."""
    link, _, pair_id = _home(op, workspace)
    return link.plan.fingerprint, pair_id


async def home_request(op: str, body: dict, timeout: float = REQUEST_TIMEOUT, device: str = '', *, pair_id: str = ''):
    """Ask one home device. Even on a timeout, never repeat a capture elsewhere.
    A capture or a Note's Tidy may take longer than the usual 10 s ``timeout``."""
    if op not in HOME_OPS or op == 'chat':
        raise LinkError('home_request takes a home op other than chat, which home_chat streams')
    link, workspace, selected = _home(op, body.get('workspace', ''), device)
    if pair_id and selected != pair_id:
        raise LinkError('The pairing changed before the request')
    return await request(link.plan.fingerprint, op, {**body, 'workspace': workspace}, timeout)


def home_call(op: str, body: dict, timeout: float = REQUEST_TIMEOUT, device: str = '', *, pair_id: str = ''):
    """``home_request`` for a worker thread, such as a satellite's dashboard."""
    loop = _loop
    if loop is None:
        raise LinkError('No live links run in this process')
    asked = asyncio.run_coroutine_threadsafe(home_request(op, body, timeout, device, pair_id=pair_id), loop)
    try:
        return asked.result(timeout + 5)
    except TimeoutError:
        raise LinkError('The home device did not answer in time') from None
    except concurrent.futures.CancelledError:
        raise LinkError('The live links of this process are closing') from None
    finally:
        asked.cancel()  # nothing once it has answered


def home_chat_parts(body: dict, device: str = ''):
    """``home_chat`` for a worker thread: yield its events in order. Closing
    the iterator stops the reply on the home device as ``aclose`` does."""
    import queue
    loop = _loop
    if loop is None:
        raise LinkError('No live links run in this process')
    parts: queue.Queue = queue.Queue()

    async def pump():
        try:
            async with contextlib.aclosing(home_chat(body, device)) as chat:
                async for part in chat:
                    parts.put(('part', part))
            parts.put(('end', None))
        except Exception as error:  # LinkError, Refused: the reader raises it
            parts.put(('error', error))

    pumping = asyncio.run_coroutine_threadsafe(pump(), loop)
    try:
        while True:
            try:
                kind, value = parts.get(timeout=1.0)
            except queue.Empty:  # the loop may have closed meanwhile
                if pumping.done() and parts.empty():
                    raise LinkError('The live links of this process are closing') from None
                continue
            if kind == 'end':
                return
            if kind == 'error':
                raise value
            yield value
    finally:
        pumping.cancel()  # cancels the pump on the loop, which closes home_chat


async def home_chat(body: dict, device: str = ''):
    """On the live-links loop, yield Chat events. Use aclose() to stop between parts."""
    link, workspace, _ = _home('chat', body.get('workspace', ''), device)
    async with contextlib.aclosing(link.chat({**body, 'workspace': workspace})) as parts:
        async for part in parts:
            yield part


async def request(fingerprint: str, op: str, body: dict | None = None, timeout: float = REQUEST_TIMEOUT):
    """Ask a linked device; raises LinkError when it is offline, refuses or
    does not answer within ``timeout``. Any event loop may await it."""
    loop = _loop
    if loop is None:
        raise LinkError('No live links run in this process')
    if asyncio.get_running_loop() is not loop:
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(
            request(fingerprint, op, body, timeout), loop))
    link = _links.get(fingerprint)
    if link is None:
        raise Unsent('That device has no live link with this one')
    return await link.request(op, body, timeout)


def call(fingerprint: str, op: str, body: dict | None = None, timeout: float = REQUEST_TIMEOUT, *,
         on_wait: Callable[[], None] | None = None):
    """``request`` for code outside the event loop (a worker thread).
    ``on_wait`` runs every second until the answer is there; what it raises
    ends the wait."""
    loop = _loop
    if loop is None:
        raise Unsent('No live links run in this process')
    asked = asyncio.run_coroutine_threadsafe(request(fingerprint, op, body, timeout), loop)
    end = time.monotonic() + timeout + 5
    try:
        while True:
            try:
                return asked.result(min(1.0, max(0.0, end - time.monotonic())) if on_wait else timeout + 5)
            except TimeoutError:
                if asked.done() or time.monotonic() >= end or not on_wait:
                    raise
            on_wait()
    except concurrent.futures.CancelledError:
        raise LinkError('The live links of this process are closing') from None
    finally:
        asked.cancel()  # nothing once it has answered


async def manage(*, tick: float = TICK, report: Callable[[], dict] | None = None) -> None:
    """Keep a link with each device ``plans`` names while this process owns
    the links of its data directory; read the pairs every ``tick``."""
    global _loop, _wake
    from . import sync_pairs
    from .sync_pair_lock import owner
    with owner('sync-live.lock') as acquired:
        if not acquired:
            return
        _loop, _wake = asyncio.get_running_loop(), asyncio.Event()
        tasks: dict[str, asyncio.Task] = {}
        stopping: set[asyncio.Task] = set()
        try:
            while True:
                try:
                    identity = sync_ws.get_device_identity()
                    wanted = plans(await asyncio.to_thread(sync_pairs.pairs), identity['fingerprint'])
                except (OSError, ValueError, sqlite3.Error):  # a busy database: keep the links, read again
                    _wake.clear()
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(_wake.wait(), tick)
                    continue
                for fingerprint in list(_links):
                    if fingerprint not in wanted or wanted[fingerprint][0] != _links[fingerprint].plan:
                        _links.pop(fingerprint)
                        task = tasks.pop(fingerprint)
                        task.cancel()
                        stopping.add(task)
                every = _watch_every(time.monotonic())
                for fingerprint, (plan, scope) in wanted.items():
                    link = _links.get(fingerprint)
                    if link is None:
                        link = _links[fingerprint] = Link(plan, scope, identity, report=report)
                        tasks[fingerprint] = asyncio.create_task(link.run())
                    # Equal but for the names, the other device's and this one's, which may have changed.
                    link.plan, link.identity = plan, identity
                    link.set_scope(scope)
                    link.want_watch(every is not None, every)
                    if line := link.news(time.monotonic()):
                        print(f'[imprint] {line}', file=sys.stderr, flush=True)
                stopping = {task for task in stopping if not task.done()}
                _wake.clear()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(_wake.wait(), tick)
        finally:
            running = [*tasks.values(), *stopping]
            for task in running:
                task.cancel()
            await asyncio.gather(*running, return_exceptions=True)
            _links.clear()
            _loop = _wake = None


async def run(*, report: Callable[[], dict] | None = None) -> None:
    """Take the links over when another owner of this data directory exits."""
    while True:
        await manage(report=report)
        await asyncio.sleep(2)
