"""The forms the dashboards read an Artifact in: its card in the library, its
Versions, its Comments and its Public links.

The desktop's /api/artifacts and Ranyar's loopback server
(android/app/src/main/python/satellite_http.py), which has no FastAPI, both
answer with these forms, so the phone's page reads what the desktop's
Artifact components read (lib/api.ts: ArtifactCard, ArtifactVersion,
ArtifactComments). Each adds a Version's ``view`` itself: the desktop the
Artifact origin's address, the phone the address its own server shows the
Version's files at (satellite_files.py, ADR 0553).
"""

from __future__ import annotations

import time

from .. import config
from . import comments as C, demos
from .deck import every_file
from .links import live
from .view import is_archived, link


def device_names() -> dict[str, str]:
    """Device ids by the names the person knows them by: this device's and
    its paired devices'."""
    names: dict[str, str] = {}
    try:
        from .. import device, sync_pairs
        here = device.current()
        names[here['id']] = here['name']
        names = {**sync_pairs.names(), **names}
    except Exception:
        pass  # names are a courtesy; ids still tell devices apart
    return names


def who(by: dict, names: dict[str, str]) -> dict:
    return {**by, 'device_name': names.get(by.get('device') or '', '')}


def cards(shown: list[dict], every: list[dict], workspace: str, names: dict[str, str]) -> list[dict]:
    """The cards of ``shown``, their Demos counted among ``every`` Artifact."""
    counts, dashboard = demo_counts(every), config.dashboard_url()
    return [card(state, workspace, names, counts.get(state['uid'], 0), dashboard) for state in shown]


def card(state: dict, workspace: str, names: dict[str, str], demo_count: int, dashboard: str | None = None) -> dict:
    """An Artifact as the library shows it, with what waits on it at a
    glance: its open Comments, its live Public links, the Demos on this
    device that replay one of its Versions and its latest Version's note.
    Each comes from the state already read, so listing reads no file:
    ``thumbnail`` only says whether the latest Version has one."""
    latest = state['versions'][-1]
    return {
        'id': state['id'], 'title': state['title'], 'description': state['description'], 'kind': state['kind'],
        'project': state.get('project'), 'tags': state['tags'], 'pinned': state['pinned'],
        'created_at': state['created_at'], 'updated_at': state['updated_at'], 'number': state['number'],
        'latest': state['latest'], 'by': who(latest['by'], names), 'created_by': who(state['created_by'], names),
        'thumbnail': bool(latest['thumbnail']), 'link': link(state, None, workspace, dashboard),
        'latest_note': latest['note'], 'comments_open': len(C.open_ones(state)), 'links_live': len(live(state)),
        'demos': demo_count, 'archived': is_archived(state),
    }


def demo_counts(states: list[dict]) -> dict[str, int]:
    """How many of the listed Demos replay a Version of each Artifact, by
    its uid: what ``demos.demos_of`` lists, counted from the states alone."""
    present = {state['uid'] for state in states if state.get('kind') == demos.KIND}
    return {state['uid']: sum(1 for ref in state.get('demos') or [] if ref['demo'] in present) for state in states}


def version(state: dict, version: dict, workspace: str, names: dict[str, str]) -> dict:
    """One Version as the Versions panel lists it, without the Artifact
    origin's ``view``."""
    twins = sum(1 for v in state['versions'] if v['number'] == version['number'])
    files = every_file(version)
    return {
        'id': version['id'], 'number': version['number'], 'note': version['note'], 'at': version['at'],
        'by': who(version['by'], names), 'task': version['task'], 'kind': version['kind'],
        'entry': version['entry'], 'parent': version['parent'], 'restored_from': version['restored_from'],
        'kept': version['kept'], 'pruned': version['pruned'], 'thumbnail': bool(version['thumbnail']),
        'shared': sum(1 for shared in live(state) if shared['version'] == version['id']),
        'files': [{'path': f['path'], 'size': f['size'], 'type': f['type']} for f in files],
        'size': sum(f['size'] for f in files), 'concurrent': twins > 1,
        'presents': _presents(version, workspace),
        'link': link(state, version, workspace),
    }


def _presents(version: dict, workspace: str) -> dict | None:
    """What a Demo's Version presents (ADR 0419): the Artifact's id, title
    and the Version, while that Artifact is on this device."""
    if version['kind'] != demos.KIND:
        return None
    found = demos.presented_of(workspace, version)
    if found is None:
        return None
    state, presented = found
    return {'artifact': state['id'], 'title': state['title'], 'version': presented['id'],
            'number': presented['number'], 'pruned': presented['pruned']}


def public_links(state: dict, names: dict[str, str], shown: list[dict] | None = None) -> list[dict]:
    """An Artifact's Public links, newest first. ``shown`` are the same
    links with their addresses, given only on the person's POST (ADR 0412)."""
    numbers = {v['id']: v['number'] for v in state['versions']}
    now = time.time()
    urls = {item['link']: item.get('url') for item in shown or []}
    return [{'link': item['link'], 'version': item['version'], 'number': numbers.get(item['version']),
             'host': item.get('viewer_host', item['host']), 'expires_at': item['expires_at'], 'created_at': item['created_at'],
             'created_by': who(item['created_by'], names), 'views': item['views'],
             'ended': item['ended'] and {**item['ended'], 'by': who(item['ended']['by'], names)},
             'live': item['ended'] is None and item['expires_at'] > now,
             **({'url': urls.get(item['link'])} if shown is not None else {})}
            for item in reversed(state.get('links') or [])]


def comment(placed: dict, names: dict[str, str]) -> dict:
    """One Comment from ``comments.placed``: who wrote it, when, on which
    Version, its spot there (``pin``) and where it is on the shown one."""
    author = placed['author']
    return {
        'id': placed['id'], 'version': placed['version'], 'number': placed['number'], 'text': placed['text'],
        'author': {key: author[key] for key in ('kind', 'name', 'link') if key in author},
        'pin': placed['pin'], 'here': placed['here'], 'where': placed['where'], 'state': placed['state'],
        'at': placed['at'], 'by': who(placed['by'], names),
        'resolved': placed['resolved'] and {**placed['resolved'], 'by': who(placed['resolved']['by'], names)},
        'addressed': [{**item, 'by': who(item['by'], names)} for item in placed['addressed']],
    }


def comments(state: dict, workspace: str, shown: dict, names: dict[str, str]) -> dict:
    """Every Comment of an Artifact with where it is on the Version
    ``shown``: its own pin, its spot found again, or none."""
    placed = C.placed(state, shown, lambda v: C.surface_of(workspace, v, state['title']))
    return {'artifact': state['id'], 'version': shown['id'], 'number': shown['number'],
            'open': sum(1 for item in placed if item['state'] == 'open'),
            'comments': [comment(item, names) for item in placed]}


__all__ = ['device_names', 'who', 'card', 'cards', 'demo_counts', 'version', 'public_links', 'comment', 'comments']
