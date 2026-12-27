"""Which other workspaces a session may use while workspaces are locked (ADR 0641).

Two settings, one for each side, both in this installation's config.json:
``workspace.reaches`` says which workspaces a workspace's sessions use beside
their own, ``workspace.admits`` whose sessions a workspace lets in. Access
exists only where the two agree, at the lower of their two levels, so a
workspace that admits nobody stays closed whatever the others reach for.

Nothing listed means nobody, settings that cannot be read mean nobody, and
one allowed pair allows no other: not the way back, nor on to a third.
"""
from __future__ import annotations

import os

from . import client_scope, config, config_schema

REACHES, ADMITS = 'workspace.reaches', 'workspace.admits'
READ, WRITE = 'read', 'write'
EVERY = config_schema.EVERY_WORKSPACE


def _rules(key: str) -> dict[str, dict[str, str]]:
    return config_schema.workspace_rules(config_schema.resolve_strict(key))


def _side(rules: dict, workspace: str, other: str) -> str:
    """The level ``workspace`` lists for ``other``: by name, else for every workspace."""
    listed = rules.get(workspace, {})
    return listed.get(other, listed.get(EVERY, ''))


def _agreed(reaches: dict, admits: dict, own: str, other: str) -> str:
    sides = _side(reaches, own, other), _side(admits, other, own)
    return '' if '' in sides else READ if READ in sides else WRITE


def level(own: str | None, other: str) -> str:
    """What a session of ``own`` may do in ``other``: ``read``, ``write`` (which includes reading) or ''."""
    if not own or own == other:
        return ''
    try:
        return _agreed(_rules(REACHES), _rules(ADMITS), own, other)
    except ValueError:
        return ''


def open_to(own: str | None) -> str:
    """The workspaces a session of ``own`` may name, for the agent; '' without any."""
    levels = {name: level(own, name) for name in sorted(config.get_known_workspaces())} if own else {}
    return ', '.join(f'{name} (read only)' if allowed == READ else name for name, allowed in levels.items() if allowed)


def _listed(given: str, workspace: str) -> dict[str, str]:
    """One side of ``workspace`` as the person writes it: names, ``all`` or ``none``, each name or ``all`` with ``:write``."""
    items = [item.strip() for item in given.split(',') if item.strip()]
    if not items:
        raise ValueError('Name workspaces, or all or none')
    if items == ['none']:
        return {}
    items = [EVERY + item[3:] if item == 'all' or item.startswith('all:') else item for item in items]
    others = config_schema.workspace_rules(f"{workspace}={','.join(items)}")[workspace]
    if unknown := sorted(set(others) - {EVERY, *config.get_known_workspaces()}):
        raise ValueError(f"No workspace is called {', '.join(unknown)} on this device. `istaryo workspace` lists them.")
    return others


def choose(workspace: str, *, reaches: str | None = None, admits: str | None = None) -> None:
    """Replace what ``workspace`` lists on either side, or on both."""
    if workspace not in config.get_known_workspaces():
        raise ValueError(f'No workspace is called {workspace} on this device. `istaryo workspace` lists them.')
    changed = {}
    for key, given in ((REACHES, reaches), (ADMITS, admits)):
        if given is None:
            continue
        if (variable := config_schema.SETTINGS_BY_KEY[key].env) in os.environ:
            raise ValueError(f'{key} is set by the variable {variable}; change it there')
        rules = _rules(key)
        rules[workspace] = _listed(given, workspace)
        changed[key] = config_schema.workspace_rules_text(rules)
    for key, value in changed.items():
        config_schema.set_value(key, value)


def forget(workspace: str) -> None:
    """Drop a deleted workspace from both sides, so a later one of its name starts closed."""
    for key in (REACHES, ADMITS):
        value, source = config_schema.resolve(key)
        rules = config_schema.workspace_rules(value)
        kept = {name: {other: allowed for other, allowed in others.items() if other != workspace}
                for name, others in rules.items() if name != workspace}
        if source == 'config' and kept != rules:
            config_schema.set_value(key, config_schema.workspace_rules_text(kept))


def _written(others: dict[str, str]) -> str:
    """One side as the person would write it for :func:`choose`."""
    return ','.join(('all' if name == EVERY else name) + (':write' if allowed == WRITE else '')
                    for name, allowed in others.items()) or 'none'


def report(only: str | None = None) -> dict:
    """Both sides of every workspace, what they come to, and the pairs only
    one side names, each with the command that would complete it. ``only``
    leaves out what does not concern that workspace."""
    names = sorted(config.get_known_workspaces())
    if only is not None and only not in names:
        raise ValueError(f'No workspace is called {only} on this device. `istaryo workspace` lists them.')
    reaches, admits = _rules(REACHES), _rules(ADMITS)
    pairs = [(own, other) for own in names for other in names if own != other and only in (None, own, other)]
    allowed, waiting = [], []
    for own, other in pairs:
        wants, lets = _side(reaches, own, other), _side(admits, other, own)
        if agreed := _agreed(reaches, admits, own, other):
            allowed.append({'from': own, 'to': other, 'level': agreed,
                            'held_by': '' if wants == lets else other if lets == agreed else own})
        elif other in reaches.get(own, {}):
            asked = _written({**admits.get(other, {}), own: wants})
            waiting.append({'from': own, 'to': other, 'level': wants, 'missing': other,
                            'command': f'istaryo workspace access {other} --from {asked}'})
        elif own in admits.get(other, {}):
            asked = _written({**reaches.get(own, {}), other: lets})
            waiting.append({'from': own, 'to': other, 'level': lets, 'missing': own,
                            'command': f'istaryo workspace access {own} --to {asked}'})
    return {'locked': client_scope.workspace_locked(),
            'workspaces': [{'name': name, 'reaches': _written(reaches.get(name, {})), 'admits': _written(admits.get(name, {}))}
                           for name in names if only in (None, name)],
            'allowed': allowed, 'waiting': waiting}
