"""Reading a Workspace's Artifacts: one, a list, a Version's files, and the
links the person opens them by (ADR 0406)."""

from __future__ import annotations

import time
from urllib.parse import quote

from .. import config
from . import comments, links
from .deck import every_file
from .state import version_of
from .store import get_file, reading, state_of, states, uid_of, workspace_name


# Days without a change after which the library keeps an Artifact in its Archive (ADR 0644).
ARCHIVE_DAYS = 30


def link(state: dict, version: dict | str | None = None, workspace: str | None = None,
         dashboard: str | None = None) -> str:
    """The dashboard's link to an Artifact, which follows its latest Version,
    or to one Version, which never moves. ``dashboard`` is the dashboard's
    address when the caller has read it, since each reading opens the settings."""
    url = f'{dashboard or config.dashboard_url()}/artifacts/?id={quote(state["id"])}'
    if version:
        url += f'&v={quote(version["id"] if isinstance(version, dict) else version)}'
    if workspace and workspace != 'default':
        url += f'&workspace={quote(workspace)}'
    return url


def get(artifact: str, workspace: str | None = None) -> dict:
    with reading(workspace) as conn:
        uid = uid_of(conn, artifact)
        return state_of(conn, uid)


def _matches(state: dict, text: str) -> bool:
    needle = text.lower()
    fields = [state['id'], state['title'], state['description'], state.get('project') or '', *state['tags']]
    return any(needle in str(field).lower() for field in fields)


def is_archived(state: dict, now: float | None = None) -> bool:
    """Whether an Artifact is in the library's Archive (ADR 0644): nothing
    changed it for ``ARCHIVE_DAYS`` and nothing about it waits for the
    person, that is no pin, no open Comment and no live Public link. It is
    worked out at each reading, so a change brings the Artifact back by
    itself, and every device agrees without an event."""
    now = time.time() if now is None else now
    if now - state['updated_at'] <= ARCHIVE_DAYS * 86400:
        return False
    return not (state['pinned'] or comments.open_ones(state) or links.live(state, now))


def listing(*, project: str | None = None, kind: str | None = None, tag: str | None = None, text: str | None = None,
            pinned: bool | None = None, archived: bool | None = None, workspace: str | None = None) -> list[dict]:
    """The Workspace's Artifacts, pinned first, then the most recently
    changed; ``archived`` keeps only those in the Archive or only the
    others. One whose first Version has not reached this device yet, as
    sync can leave it between two streams, waits for it."""
    with reading(workspace) as conn:
        found = [s for s in states(conn) if s['versions']]
    return narrowed(found, project=project, kind=kind, tag=tag, text=text, pinned=pinned, archived=archived)


def narrowed(found: list[dict], *, project: str | None = None, kind: str | None = None, tag: str | None = None,
             text: str | None = None, pinned: bool | None = None, archived: bool | None = None) -> list[dict]:
    """``listing`` over Artifacts already read."""
    if project:
        found = [s for s in found if (s.get('project') or '').lower() == project.lower()]
    if kind:
        found = [s for s in found if s.get('kind') == kind.lower()]
    if tag:
        found = [s for s in found if tag.lower() in s['tags']]
    if pinned is not None:
        found = [s for s in found if s['pinned'] == pinned]
    if archived is not None:
        now = time.time()
        found = [s for s in found if is_archived(s, now) == archived]
    if text:
        found = [s for s in found if _matches(s, text)]
    return sorted(found, key=lambda s: (not s['pinned'], -s['updated_at'], s['id']))


def read_file(artifact: str, version: str | None = None, path: str = '',
              workspace: str | None = None) -> tuple[dict, dict, dict, bytes]:
    """(state, version, file entry, bytes) of one file of a Version: the
    entry file when ``path`` is empty."""
    ws = workspace_name(workspace)
    state = get(artifact, ws)
    found = version_of(state, version)
    if found['pruned']:
        raise LookupError(f'v{found["number"]} of {state["id"]} was pruned: only its line in the history is left')
    target = path or found['entry']
    item = next((f for f in every_file(found) if f['path'] == target), None)
    if item is None:
        raise LookupError(f'v{found["number"]} of {state["id"]} has no file {target}')
    return state, found, item, get_file(ws, item['sha256'])


def read_thumbnail(artifact: str, version: str | None = None, workspace: str | None = None) -> bytes:
    """A Version's thumbnail, a PNG (ADR 0409): the latest Version's when
    ``version`` is empty. LookupError when there is no such Artifact or
    Version, when it has no thumbnail yet, or when sync has not brought its
    file to this device yet."""
    ws = workspace_name(workspace)
    state = get(artifact, ws)
    found = version_of(state, version)
    if not found['thumbnail']:
        raise LookupError(f'v{found["number"]} of {state["id"]} has no thumbnail yet')
    return get_file(ws, found['thumbnail'])
