"""An Artifact's Public links on the phone (ADR 0711).

A laptop makes a link: it holds the relay's share token and answers the
visitors. The phone asks the person's default laptop first, then the others,
and takes the person's PIN before one makes a link. Listing links, reading one's
address and revoking it work from the phone's own store, which syncs them.
"""
from __future__ import annotations

import contextlib
import json
import sqlite3
import unicodedata

from imprint import live_link, satellite, sync_pairs
from imprint.artifacts import links
from imprint.artifacts.store import workspace_name
from imprint.config_schema import resolve
from imprint.sync_ws import SyncPolicy

OP = 'artifact_share'
WAIT = 20         # seconds for a laptop's answer: it may ask its relay before
TITLE_CHARS = 80  # of a title on the PIN's screen
READY = 'ready'
# Why a laptop is not asked now, and what the person can do about it.
WHY = {
    'offline': '{name} is offline. Start Istaryo there and check its connection.',
    'outdated': '{name} runs an earlier Istaryo, which makes no Public links for this device. Update Istaryo there.',
    'paused': 'The pairing with {name} is paused. Resume it on the Devices page, here or on {name}.',
    'one_way': 'The pairing with {name} goes one way. Pair the two devices again in both directions.',
}
UNPAIRED = 'A laptop makes and serves Public links, and none is paired with this device. Pair one under Devices.'


def _laptops() -> list[dict]:
    """The paired laptops, each of a laptop's shared workspaces by itself: the
    default device first, then those heard last. ``state``, READY when it can be asked now."""
    here, preferred, found = workspace_name(None), resolve('sync.home_device')[0], []
    for pair in sync_pairs.pairs(public=True):
        if pair['state'] != 'active' or pair['workspace'] != here or satellite.paired_with(pair):
            continue
        fingerprint, policy = pair['peer']['fingerprint'], SyncPolicy.parse(pair['direction'])
        state = ('paused' if pair.get('enabled') is not True else 'one_way' if not (policy.send and policy.receive)
                 else live_link.home_access(OP, fingerprint, pair['id']))
        found.append({'fingerprint': fingerprint, 'name': pair['peer'].get('hostname') or 'Your laptop', 'pair': pair['id'],
                      'workspace': pair['remote_workspace'], 'state': state})
    return sorted(found, key=lambda laptop: (laptop['fingerprint'] != preferred, -(live_link.seen_at(laptop['fingerprint']) or 0)))


def _ask(laptop: dict, artifact: str, version: str, **more) -> dict:
    return live_link.call(laptop['fingerprint'], OP, {'workspace': laptop['workspace'], 'artifact': artifact,
                                                      'version': version, **more}, WAIT)


def _words(body: dict, *names: str) -> list[str]:
    found = [body.get(name) for name in names]
    if not all(isinstance(value, str) and value for value in found):
        raise ValueError('Name the ' + ', the '.join(names))
    return found


def options(body: dict) -> dict:
    """What Share shows of ``{id, version}`` before a link is made: the first
    laptop that can make one, as the dashboard's share host with the laptop's
    ``device``, ``fingerprint`` and ``pair``; or no host, and each laptop's
    reason on a line of its own. ``fresh`` has the laptops ask their relay again."""
    artifact, version = _words(body, 'id', 'version')
    reasons: dict[str, tuple[bool, str]] = {}
    for laptop in _laptops():
        name, held = laptop['name'], False
        if laptop['state'] != READY:
            why = WHY[laptop['state']].format(name=name)
        else:
            try:
                answer = _ask(laptop, artifact, version, fresh=body.get('fresh') is True)
                if answer['host']:
                    return {**{key: answer[key] for key in ('host', 'default_hours', 'max_hours', 'viewer_mode', 'viewer_host')},
                            'reason': '', 'device': name, 'fingerprint': laptop['fingerprint'], 'pair': laptop['pair']}
                held, why = bool(answer['held']), f"{name}: {answer['reason']}"
            except live_link.Refused as error:
                why = f'{name}: {error}'
            except (live_link.LinkError, TimeoutError):
                why = f'{name} did not answer. Check its connection.'
        # Of a laptop's workspaces, the one that has the Version says more than the others.
        if held or not reasons.get(laptop['fingerprint'], (False, ''))[0]:
            reasons[laptop['fingerprint']] = (held, why)
    return {'host': None, 'reason': '\n'.join(why for _, why in reasons.values()) or UNPAIRED,
            'default_hours': links.DEFAULT_HOURS, 'max_hours': links.MAX_HOURS}


def _lasts(hours: int) -> str:
    count, unit = (hours // 24, 'day') if hours > 24 and hours % 24 == 0 else (hours, 'hour')
    return f"{count} {unit}{'' if count == 1 else 's'}"


def _title(text: str) -> str:
    """An agent wrote it, so on the PIN's screen it cannot end its own quotes or hide a part of the line."""
    clean = ''.join(' ' if unicodedata.category(c)[0] in 'CZ' else "'" if c in '“”„‟"' else c for c in text)
    clean = ' '.join(clean.split())
    return clean if len(clean) <= TITLE_CHARS else clean[:TITLE_CHARS - 1].rstrip() + '…'


def create(payload: str, confirmed: bool) -> str:
    """Native-only: have the laptop of ``{fingerprint, body: {pair, artifact,
    version, hours}}`` make the link, as JSON ``{created, device}``. Without
    the PIN (``confirmed``) it is never made: the laptop says what it would
    show, and ``{ask}`` holds the words for the PIN's screen. ``{error}`` says
    why there is no link, with ``unanswered`` when nobody knows."""
    try:
        request = json.loads(payload)
        body = request['body']
        pair, artifact, version = _words(body, 'pair', 'artifact', 'version')
        hours = body['hours']
        if type(hours) is not int or not 1 <= hours <= links.MAX_HOURS:
            raise ValueError(f'A Public link lasts from 1 to {links.MAX_HOURS} hours')
        laptop = next((found for found in _laptops() if (found['fingerprint'], found['pair']) == (request['fingerprint'], pair)), None)
        if laptop is None:
            raise ValueError('That laptop is no longer paired with this device')
        name = laptop['name']
        if laptop['state'] != READY:
            raise ValueError(WHY[laptop['state']].format(name=name))
    except (KeyError, TypeError, AttributeError):
        return json.dumps({'error': 'Malformed share'})
    except ValueError as error:
        return json.dumps({'error': str(error)})
    try:
        if not confirmed:
            now = _ask(laptop, artifact, version)
            if not now['host']:
                return json.dumps({'error': f"{name}: {now['reason']}"})
            # What is asked stands before the title, which is nobody's word but its author's.
            return json.dumps({'ask': f"Make v{int(now['number'])} public for {_lasts(hours)} from {name}? “{_title(str(now['title']))}”"})
        made = _ask(laptop, artifact, version, hours=hours)
    except live_link.Refused as error:
        return json.dumps({'error': f'{name}: {error}'})
    except live_link.Unsent:
        return json.dumps({'error': WHY['offline'].format(name=name)})
    except (live_link.LinkError, TimeoutError):
        return json.dumps({'error': f'{name} did not answer.'} if not confirmed else
                          {'error': f'{name} did not answer, so the link may or may not have been made. If it was, it '
                                    'shows under Public links once the two have synced.', 'unanswered': True})
    with contextlib.suppress(sqlite3.Error):  # the link is made; its record then comes with the next exchange
        sync_pairs.request_exchange()  # the list and Revoke here need that record
    return json.dumps({'created': made, 'device': name})


def address(body: dict) -> dict:
    """One live link's address, for the person who copies or shares it."""
    artifact, link = _words(body, 'id', 'link')
    found = next((item for item in links.live({'links': links.addresses(artifact)}) if item['link'] == link), None)
    if found is None:
        raise LookupError('That link no longer works. Make a new one.')
    if not found['url']:
        raise ValueError('It opens in a viewer that this device does not know. Copy it on the laptop that made it.')
    return {'url': found['url']}


def revoke(body: dict) -> None:
    """End a link: the laptops stop serving it once this reaches them."""
    artifact, link = _words(body, 'id', 'link')
    links.revoke(artifact, link)
