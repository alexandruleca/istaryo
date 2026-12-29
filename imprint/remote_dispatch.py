"""A device's Dispatcher, read and changed from a paired device (ADRs 0610, 0681).

The person turns on "Let <device> control this Dispatcher" for a pair, here
and nowhere else. The other device then reads and changes, over the live
link, what the Board's strip and Settings change here: the roles of the
pair's workspace, their pinned clients, Decides for you, Keep to this
device, and the limits, which are the whole device's.

A change is checked whole before any of it is made, and made whole or not at
all: a bad value or a store that fails leaves everything as it was.

The other side is here too: ``devices`` says which paired devices' Dispatchers
the person may control from this one, ``ask`` reads or changes one, and
``adds`` says what a change turns on or raises there, which Ranyar takes the
person's PIN for (ADR 0698).
"""

from __future__ import annotations

import math
import sqlite3
import sys
import time
from contextlib import nullcontext

# The limits the person sets from elsewhere; the rest stay in this device's Settings.
LIMITS = ('dispatch.concurrency', 'dispatch.daily_limit', 'dispatch.mend.daily_limit', 'dispatch.session_minutes',
          'dispatch.failure_limit', 'dispatch.review_rounds', 'dispatch.unlanded_limit')
SWITCHES = ('mend_decides', 'keep')
CHANGES = ('roles', 'role_clients', *SWITCHES, 'limits')
# What a person calls each, as the dashboard does.
_ROLES = {'mend': 'Mend', 'review': 'Review', 'work': 'Work', 'refine': 'Refine Backlog', 'land': 'Land'}
_LIMITS = {'dispatch.concurrency': 'sessions at once', 'dispatch.daily_limit': 'sessions a day',
           'dispatch.mend.daily_limit': 'mendings a day', 'dispatch.session_minutes': 'minutes a session may run',
           'dispatch.failure_limit': 'failures in a row', 'dispatch.review_rounds': 'review rounds',
           'dispatch.unlanded_limit': 'tasks waiting to land'}
_CLIENTS = {'claude-code': 'Claude Code', 'codex': 'Codex', 'cursor': 'Cursor', 'grok': 'Grok', 'opencode': 'OpenCode'}
_NONE_AT_0 = ('dispatch.failure_limit', 'dispatch.unlanded_limit')  # 0 is no limit, so the highest


def _limits() -> dict:
    from .config_schema import DISPATCH_LIMITS, resolve
    found = {}
    for key in LIMITS:
        value, source = resolve(key)
        low, high = DISPATCH_LIMITS[key]
        # An environment variable wins over what is saved, so it is not changed from elsewhere.
        found[key] = {'value': value, 'low': low, 'high': high, 'fixed': source == 'env'}
    return found


def view(workspace: str) -> dict:
    """The switches, limits and today's sessions, from this device's stores
    alone: no client is run and git is asked nothing."""
    from . import board_device
    from .dispatch import clients, guards, loop, mending, status, store
    from .dispatch.runners import RUNNERS
    startable = clients.last_allowed()
    switches = status.switch_state(workspace)
    return {
        **{key: switches[key] for key in ('roles', 'role_clients', 'mend_decides', 'keep')},
        'board': board_device.enabled(), 'all_roles': list(store.ROLES),
        # What a role may be pinned to: what the last check found this device can start, or every client before one.
        'clients': list(RUNNERS) if startable is None else startable,
        'limits': _limits(), 'held': guards.held(), 'running': len(loop.running_runs()),
        'today': guards.started_today(), 'mend_today': mending.started_today(),
    }


def _checked(wanted: dict) -> dict:
    """``wanted``, or ValueError saying what is wrong with it."""
    from . import board_device
    from .dispatch import store
    if not isinstance(wanted, dict) or not wanted or set(wanted) - set(CHANGES):
        raise ValueError(f"give one or more of {', '.join(CHANGES)}")
    roles = wanted.get('roles', [])
    if not isinstance(roles, list) or not all(isinstance(role, str) and role in store.ROLES for role in roles):
        raise ValueError(f"roles is a list of {', '.join(store.ROLES)}")
    if roles and not board_device.enabled():
        raise ValueError(board_device.OFF)
    pins = wanted.get('role_clients', {})
    known = ('', *store.runners_clients())
    if not isinstance(pins, dict) or not all(role in store.CLIENT_ROLES and isinstance(client, str) and client in known
                                             for role, client in pins.items()):
        raise ValueError('role_clients maps a role to a client of this device, or to "" for any')
    if any(not isinstance(wanted[key], bool) for key in SWITCHES if key in wanted):
        raise ValueError(f"{' and '.join(SWITCHES)} are true or false")
    limits = wanted.get('limits', {})
    if not isinstance(limits, dict) or set(limits) - set(LIMITS):
        raise ValueError(f"limits takes {', '.join(LIMITS)}")
    now = _limits()
    for key, value in limits.items():
        low, high = now[key]['low'], now[key]['high']
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f'{key} is a whole number from {low} to {high}')
        if now[key]['fixed']:
            raise ValueError(f'{key} is set by an environment variable on this device: change it there')
    return wanted


def change(workspace: str, wanted: dict, source: str, *, until: float = math.inf) -> dict:
    """Make the person's change from the device ``source``, whole or not at
    all; the view after it. ``until``: when that device stops waiting for the
    answer (``time.monotonic``). A change still waiting for a busy store then
    is not made, since the person was told that no answer came."""
    from . import config_schema, tasks
    from .dispatch import loop, status, stopgaps, store
    stopgaps.refuse_dispatched('changing the Dispatcher')
    wanted = _checked(wanted)
    limits = wanted.get('limits', {})
    # What the Board of paired devices shows of this Dispatcher is kept in the Board's own store.
    board = tasks.changing(workspace) if wanted.keys() & {'roles', 'mend_decides', 'keep'} else nullcontext()
    # One change at a time. Both stores are locked before anything changes, so a busy one refuses the
    # change as it was asked, and they are committed last, after the limits are in config.json.
    with config_schema.changing:
        before = config_schema.read_config_for_change() if limits else {}
        try:
            with store.changing(), board:
                if time.monotonic() > until:
                    raise ValueError('its records were busy for too long')
                if 'role_clients' in wanted:
                    status.set_role_clients(workspace, wanted['role_clients'])
                if 'mend_decides' in wanted:
                    status.set_mend_decides(workspace, wanted['mend_decides'])
                if 'keep' in wanted:
                    tasks.set_keep_to_device(wanted['keep'], workspace=workspace)
                if 'roles' in wanted:
                    status.set_roles(workspace, wanted['roles'])
                for key, value in limits.items():
                    config_schema.set_value(key, str(value))
        except BaseException as error:
            config_schema.put_back(before, limits)
            if isinstance(error, (sqlite3.Error, OSError, ValueError)):  # it says why; anything else is a bug
                raise ValueError(f'The change could not be made, and nothing was changed: {error}') from error
            raise
    print(f"[imprint] {source} changed this Dispatcher in {workspace}: {', '.join(sorted(wanted))}",
          file=sys.stderr, flush=True)
    loop.poke()
    return view(workspace)


# ── Paired devices' Dispatchers, from this one ───────────────────

READY = 'ready'
# Why a paired device's Dispatcher takes no change from here, and what the person can do about it.
_WHY = {
    'offline': '{name} is offline, so its Dispatcher takes no change now. Start Istaryo on {name} and check its connection.',
    'refused': "{name} doesn't let this device control its Dispatcher. On {name}, open Devices, then What {here} may do "
               'here, and turn on Let {here} control this Dispatcher. If it has no such switch, update Istaryo there.',
    'paused': 'The pairing with {name} is paused. Resume it on the Devices page here or on {name}, wherever it is paused.',
    'one_way': 'The pairing with {name} goes one way in this workspace. Pair the two devices again in both directions '
               'to control its Dispatcher from here.',
}
_BEST_FIRST = (READY, 'refused', 'paused', 'one_way', 'offline')


class NotNow(Exception):
    """That device's Dispatcher cannot be asked now: ``state``, a key of ``_WHY``, and the reason in words."""

    def __init__(self, state: str, why: str):
        super().__init__(why)
        self.state = state


def _state(pair: dict, sends_to: set[str]) -> str:
    from . import live_link
    from .sync_ws import SyncPolicy
    if pair.get('enabled') is not True:
        return 'paused'
    # That device answers for a workspace it sends here, over a link that needs a way there too (``live_link.plans``).
    if not SyncPolicy.parse(pair['direction']).receive or pair['peer']['fingerprint'] not in sends_to:
        return 'one_way'
    return live_link.dispatch_access(pair['peer']['fingerprint'], pair['id'])


def devices(workspace: str, *, apart: bool = False) -> list[dict]:
    """The devices paired in ``workspace`` that have a Dispatcher, by name:
    ``state``, READY when it lets this one control its own now, else ``why``
    not; and the roles it last announced on the Board, which an offline device
    shows. ``workspace``: what that device calls the workspace. ``apart``: one
    for each workspace of a device, as Ranyar shares them all in one of its
    own; the Board there keeps one announcement for the device, so ``unknown``
    says that nobody can tell which of them it was for."""
    from . import satellite, sync_pairs, tasks
    from .device import device_name
    from .dispatch import store
    from .sync_ws import SyncPolicy
    announced = {device['device']: device for device in tasks.dispatching(workspace)}
    kept = tasks.keeping(workspace)
    active = [pair for pair in sync_pairs.pairs(public=True) if pair['state'] == 'active']
    sends_to = {pair['peer']['fingerprint'] for pair in active
                if pair.get('enabled') is True and SyncPolicy.parse(pair['direction']).send}
    found: dict[tuple, dict] = {}
    for pair in active:
        if pair['workspace'] != workspace or satellite.paired_with(pair):
            continue
        fingerprint, name = pair['peer']['fingerprint'], pair['peer']['hostname']
        state = _state(pair, sends_to)
        key = (fingerprint, pair['remote_workspace'] if apart else None)
        if key in found and _BEST_FIRST.index(found[key]['state']) <= _BEST_FIRST.index(state):
            continue
        last = announced.get(fingerprint, {})
        found[key] = {
            'fingerprint': fingerprint, 'name': name, 'pair': pair['id'], 'workspace': pair['remote_workspace'],
            'state': state, 'why': None if state == READY else _WHY[state].format(name=name, here=device_name()),
            'roles': store.shown_roles(last), 'mend_decides': bool(last.get('decides')), 'keep': fingerprint in kept,
        }
    if apart:
        shared = [fingerprint for fingerprint, _ in found]
        for (fingerprint, _), device in found.items():
            if shared.count(fingerprint) > 1:
                device.update(roles=[], mend_decides=False, keep=False, unknown=True)
    return sorted(found.values(), key=lambda device: (device['name'].lower(), device['workspace'] or ''))


def adds(view: dict, wanted: dict) -> list[str]:
    """What ``wanted`` turns on, raises or lets run in the Dispatcher that
    ``view`` shows, each in words: nothing when it only switches off, lowers
    or changes nothing. ValueError for what that Dispatcher does not have, so
    the words hold no other text of whoever asks."""
    if not isinstance(wanted, dict) or not wanted or set(wanted) - set(CHANGES):
        raise ValueError(f"give one or more of {', '.join(CHANGES)}")
    roles, pins, limits = wanted.get('roles', []), wanted.get('role_clients', {}), wanted.get('limits', {})
    if not isinstance(roles, list) or not isinstance(pins, dict) or not isinstance(limits, dict) \
            or any(role not in view['all_roles'] for role in (*roles, *pins)) \
            or any(client not in ('', view['role_clients'].get(role), *view['clients']) for role, client in pins.items()) \
            or any(key not in view['limits'] or type(value) is not int for key, value in limits.items()) \
            or any(not isinstance(wanted[key], bool) for key in SWITCHES if key in wanted):
        raise ValueError('That Dispatcher has no such role, client, switch or limit')
    found = []
    on = [_ROLES.get(role, role) for role in roles if role not in view['roles']]
    if on:
        found.append('turn on ' + ' and '.join(on))
    if wanted.get('mend_decides') and not view['mend_decides']:
        found.append('let Mend decide for you')
    if wanted.get('keep') is False and view['keep']:
        found.append("take other devices' tasks again")
    # Another client may have other permissions there, or another plan.
    found += [f"run {_ROLES.get(role, role)} with {_CLIENTS.get(client, client) or 'any client'}"
              for role, client in pins.items() if client != view['role_clients'].get(role, '')]
    for key, value in limits.items():
        now, name = view['limits'][key]['value'], _LIMITS.get(key, key)
        if key in _NONE_AT_0 and value == 0 and now != 0:
            found.append(f'have no limit of {name}')
        elif value > now and not (key in _NONE_AT_0 and now == 0):
            found.append(f'raise {name} to {value}')
    return found


def ask(fingerprint: str, workspace: str, wanted: dict | None = None, *, pair: str | None = None) -> dict:
    """The person asks for a paired device's Dispatcher in ``workspace``, after
    the change ``wanted`` of it when one is given: that device's ``view``. From
    a worker thread. It raises NotNow, ``live_link.Refused`` with that device's
    reason, or another LinkError when no answer came. ``pair``: the one of the
    device's workspaces it is about, of those ``devices(apart=True)`` lists."""
    from . import live_link
    from .dispatch import stopgaps
    stopgaps.refuse_dispatched("controlling a paired device's Dispatcher")
    device = next((d for d in devices(workspace, apart=pair is not None)
                   if d['fingerprint'] == fingerprint and pair in (None, d['pair'])), None)
    if device is None:
        raise LookupError('No such device is paired in this workspace')
    if device['state'] != READY:
        raise NotNow(device['state'], device['why'])
    try:
        return live_link.call(fingerprint, 'dispatcher', {'pair': device['pair'],
                                                          **({} if wanted is None else {'change': wanted})})
    except live_link.Unsent as error:  # the link closed since: nothing went
        raise NotNow('offline', _WHY['offline'].format(name=device['name'])) from error
    except live_link.Refused:
        raise
    except (live_link.LinkError, TimeoutError) as error:
        raise live_link.LinkError(
            f"{device['name']} did not answer." if wanted is None else
            f"{device['name']} did not answer, so the change may or may not have been made there.") from error
