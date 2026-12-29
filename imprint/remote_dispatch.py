"""This device's Dispatcher, read and changed by a paired device (ADR 0610).

The person turns on "Let <device> control this Dispatcher" for a pair, here
and nowhere else. The other device then reads and changes, over the live
link, what the Board's strip and Settings change here: the roles of the
pair's workspace, their pinned clients, Decides for you, Keep to this
device, and the limits, which are the whole device's.

A change is checked whole before any of it is made, and made whole or not at
all: a bad value or a store that fails leaves everything as it was.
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
    from .dispatch import guards, loop, mending, status, store
    from .dispatch.runners import RUNNERS
    switches = status.switch_state(workspace)
    return {
        **{key: switches[key] for key in ('roles', 'role_clients', 'mend_decides', 'keep')},
        'board': board_device.enabled(), 'all_roles': list(store.ROLES), 'clients': list(RUNNERS),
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
