"""A Version's files for the sandboxed frames of Ranyar's page (ADR 0549).

The phone has no Artifact origin (ADR 0407): its WebView loads nothing but
its own loopback dashboard. So that dashboard serves each Version's files
itself, read only, at

    /artifact/<key>/<artifact>/<version>/<path>

where ``key`` is an HMAC of the Artifact and the Version under a secret each
unlock draws anew. Only the page knows an address, from ``read/artifact``;
another app on the phone, which can reach the loopback port, cannot make
one, and a frame that knows its own Version's folder cannot name another's.

Every response carries the desktop origin's policy (``origin.policy``) with
the sandbox ``allow-scripts`` and without ``allow-same-origin``, so a page
runs at an opaque origin even if something opens it on its own. Its requests
then carry ``Origin: null`` and no dashboard token, both of which the page's
API refuses, and the policy lets it load and fetch only its own Version's
files and the CDNs Imprint allows; the WebView loads none of those but the
pinned Mermaid that diagrams use. Responses set no cookie, send no referrer
and are kept in no cache.

As on the desktop, a deck's entry gets ``deck.js`` and a canvas's screen
played as a prototype gets ``canvas.js``, each when a frame opens it as a
document; ``?view`` of an SVG, image or diagram entry is Imprint's viewer page
around it. The phone renders documents and code itself, since their viewer
pages need Python packages it does not ship. The speaker notes are never
served here: a deck's own scripts cannot read them.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from urllib.parse import parse_qs, quote, unquote

from imprint import artifacts
from imprint.artifacts import deck, files as F, origin, render
from imprint.artifacts.store import ARTIFACT_ID, VERSION_ID

# What a frame may do: run its scripts, nothing else (no popups, no forms,
# no top navigation, no same origin).
SANDBOX = 'allow-scripts'
PREFIX = '/artifact/'
_ADDRESS = re.compile(rf'{PREFIX}([0-9a-f]{{64}})/({ARTIFACT_ID.pattern})/({VERSION_ID.pattern})/(.+)')
# The Kinds whose viewer page the phone can make: the others need Pygments or markdown-it.
VIEWED = frozenset({'svg', 'image', 'diagram'})


def key(secret: bytes, artifact: str, version: str) -> str:
    return hmac.new(secret, f'{artifact}/{version}'.encode('ascii'), hashlib.sha256).hexdigest()


def folder(secret: bytes, artifact: str, version: str) -> str:
    """The path of a Version's folder, which its files are under."""
    return f'{PREFIX}{key(secret, artifact, version)}/{artifact}/{version}/'


def address(secret: bytes, artifact: str, version: dict) -> str | None:
    """Where a Version's entry is served: the ``view`` the page frames; None
    when it was pruned."""
    if version['pruned']:
        return None
    return folder(secret, artifact, version['id']) + quote(version['entry'], safe='/')


def refusal(status: int, text: str) -> tuple[int, bytes, list[tuple[str, str]]]:
    return status, text.encode('utf-8'), [('Content-Type', 'text/plain; charset=utf-8'),
                                          ('Content-Security-Policy', "default-src 'none'; sandbox"),
                                          ('X-Content-Type-Options', 'nosniff'), ('Cache-Control', 'no-store'),
                                          ('Referrer-Policy', 'no-referrer')]


def respond(secret: bytes, page: str, path: str, query: str,
            dest: str | None) -> tuple[int, bytes, list[tuple[str, str]]]:
    """The answer to a GET of ``path``, as (status, body, headers). ``page``
    is the dashboard's origin, the only one that may frame a file; ``dest``
    is the request's Sec-Fetch-Dest."""
    found = _ADDRESS.fullmatch(path)
    if not found:
        return refusal(404, 'Not found')
    given, artifact, version, rest = found.groups()
    if not hmac.compare_digest(given, key(secret, artifact, version)):
        return refusal(404, 'Not found')
    try:
        file_path = F.clean_path(unquote(rest))
        state = artifacts.get(artifact)
        shown = artifacts.version_of(state, version)
        if shown['id'] != version:
            raise LookupError('Versions are addressed by their id')
    except (LookupError, ValueError):
        return refusal(404, 'Not found')
    if shown['pruned']:
        return refusal(410, f'v{shown["number"]} was pruned: only its line in the history is left')
    # Its own files only: the speaker notes are a Version's too, but no frame's.
    item = next((f for f in shown['files'] if f['path'] == file_path), None)
    if item is None:
        return refusal(404, 'Not found')
    try:
        _, _, _, data = artifacts.read_file(artifact, version, file_path)
    except LookupError:
        return refusal(503, 'This file is still on its way from a paired device')
    media = item.get('type') or ''
    if not F.MEDIA_TYPE.fullmatch(media):
        media = F.media_type(file_path)
    asked = parse_qs(query, keep_blank_values=True)
    entry = file_path == shown['entry']
    if 'view' in asked and entry and shown['kind'] in VIEWED:
        data, media = render.view(shown['kind'], file_path, data, state['title']).encode('utf-8'), 'text/html'
    opened = media == 'text/html' and (dest is None or dest in origin.NAVIGATIONS)
    if opened and entry and shown['kind'] == deck.KIND:
        data = origin.with_deck_script(data)
    elif opened and not entry and shown['kind'] == 'canvas' and 'prototype' in asked:
        data = origin.with_canvas_script(data)
    if media.startswith('text/') or media in ('application/javascript', 'application/json', 'image/svg+xml'):
        media += '; charset=utf-8'
    own = page + folder(secret, artifact, version)
    return 200, data, [('Content-Type', media), ('Content-Security-Policy', origin.policy(own, (page,), SANDBOX)),
                       ('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'no-referrer'),
                       # The page runs at an opaque origin, so its own fetches of its files are cross-origin.
                       ('Access-Control-Allow-Origin', '*'), ('Cross-Origin-Resource-Policy', 'cross-origin'),
                       ('Cache-Control', 'no-store')]
