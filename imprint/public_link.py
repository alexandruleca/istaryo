"""Public address contract shared by settings, the person and Artifact sync."""
from __future__ import annotations

import base64
import hashlib
import re
from urllib.parse import urlencode

OFFICIAL = 'quentistaryo.com'
PATH_RELAY = 'https://sync.' + OFFICIAL
# A previous reader must keep a new format as an unknown event, without
# recreating a URL from its secrets using another format.
SHARE_EVENTS = {1: 'shared', 2: 'shared_external', 3: 'shared_path', 4: 'shared_named'}
EVENT_FORMATS = {kind: fmt for fmt, kind in SHARE_EVENTS.items()}
# The person's link name and its code, as a named address carries them (ADR 0625). It says nothing about who
# made a link. cmd/share/address.mjs reads the same form.
NAME_CHARS = 30
_NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
NAME_CODE = re.compile(r'[a-z2-7]{6}')
_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
_PRIVATE = {'localhost', 'local', 'internal', 'home', 'lan', 'corp', 'private', 'invalid', 'onion', 'alt'}


def authority(raw: str, limit: int = 197) -> str:
    if isinstance(raw, str) and raw.isascii():
        name, sep, port = raw.lower().partition(':')
        labels = name.split('.')
        if (len(name) <= limit and len(labels) >= 2 and re.fullmatch('[a-z]{2,63}', labels[-1])
                and labels[-1] not in _PRIVATE and not name.endswith('.home.arpa')
                and all(_LABEL.fullmatch(s) and not s.startswith('xn--') for s in labels)
                and (not sep or (re.fullmatch('[1-9][0-9]{0,4}', port) and int(port) <= 65535))):
            return name if not sep or port == '443' else name + ':' + port
    raise ValueError('Expected a public ASCII DNS name with an optional port')


def origin(raw: str) -> str:
    if not isinstance(raw, str) or raw[:8].lower() != 'https://':
        raise ValueError('An external viewer requires a public HTTPS relay')
    return 'https://' + authority(raw[8:].removesuffix('/'), 226)


def preview_fields(value: dict | None) -> dict:
    if value is None:
        return {}
    if isinstance(value, dict) and value.keys() == {'title', 'description'}:
        for field, limit in [('title', 100), ('description', 200)]:
            text = value[field]
            if (not isinstance(text, str) or not text.strip() or len(text) > limit
                    or re.search(r'[\x00-\x1f\x7f-\x9f\ud800-\udfff\ufffd]', text)):
                raise ValueError(f'Public {field} must be a single line of 1 to {limit} characters')
        return dict(value)
    raise ValueError('A public preview takes a title and a description')


def link_name(raw: str) -> str:
    """A link name the person may choose, or ValueError saying why not."""
    if not isinstance(raw, str) or not 2 <= len(raw) <= NAME_CHARS or not _NAME.fullmatch(raw):
        raise ValueError(f'A link name has 2 to {NAME_CHARS} lower-case letters and digits, with single hyphens between them')
    if 'istaryo' in raw.replace('-', ''):
        raise ValueError('A link name cannot contain Istaryo: the link would look like one of ours')
    return raw


def named(raw) -> str:
    """The name-and-code part of a named address, or ValueError."""
    name, _, code = raw.rpartition('-') if isinstance(raw, str) else ('', '', '')
    if not NAME_CODE.fullmatch(code):
        raise ValueError('Invalid link name')
    link_name(name)
    return raw


def path_route(host: str, viewer: str, relay: str) -> bool:
    return host == viewer == OFFICIAL and relay == PATH_RELAY


def external(link: str, key: str, relay: str, viewer: str, preview: dict | None, *, path: bool = False,
             name: str = '') -> str:
    from .artifacts.bundle import unb64
    raw = unb64(key)
    if len(raw) != 32 or not re.fullmatch('[a-z2-7]{24}', link):
        raise ValueError('Invalid Public link')
    relay = origin(relay)
    if path:
        if viewer != OFFICIAL or relay != PATH_RELAY:
            raise ValueError('Unsupported Public link route')
        return f'https://{viewer}/{named(name) + "/" if name else ""}{link}#{key}'
    payload = b'\0'.join([b'istaryo-viewer-origin-v2', link.encode(), relay.encode(), raw])
    tag = base64.b32encode(hashlib.sha256(payload).digest()[:16]).decode().lower().rstrip('=')
    query = urlencode({'r': relay, **preview_fields(preview)})
    return f'https://v-{link}-{tag}.{authority(viewer)}/?{query}#v=2&key={key}'


def valid_route(data: dict, kind: str) -> bool:
    try:
        if 'preview' in data and not preview_fields(data['preview']):
            return False
        fmt = data.get('link_format', 1)
        if type(fmt) is not int or fmt != EVENT_FORMATS[kind]:
            return False
        if ('link_name' in data) != (fmt == 4):
            return False
        if fmt == 4:
            named(data['link_name'])
        if fmt in (3, 4):
            return path_route(data.get('host'), data.get('viewer_host'), data.get('relay_origin'))
        if fmt == 1:
            return 'viewer_host' not in data and 'relay_origin' not in data
        return (authority(data.get('viewer_host')) == data['viewer_host']
                and origin(data.get('relay_origin')) == data['relay_origin'])
    except ValueError:
        return False
