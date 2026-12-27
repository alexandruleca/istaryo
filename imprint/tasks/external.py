"""The issue a Task was made for, in another tracker (ADR 0667).

A Task's ``external`` is ``{'source', 'host'?, 'repo', 'repo_id'?, 'issue',
'after'?}``: the tracker, the repository's name there, its numeric id where
known, and the issue's id. The same issue is the same source, host and issue id
in the same repository: by its numeric id when both sides know it, so a renamed
repository still matches, else by its name. ``after`` holds the uids of the
closed Tasks the person knew of when they asked for new work on the same issue.

This module reads and compares references. It never changes a Task.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

_SOURCE = re.compile(r'[a-z0-9][a-z0-9.-]{0,39}')
_HOST = re.compile(r'[a-z0-9]([a-z0-9.-]{0,250}[a-z0-9])?(:\d{1,5})?')
_REPO = re.compile(r'[\w.+-]{1,100}(/[\w.+-]{1,100}){0,9}')
_ISSUE = re.compile(r'[\w.-]{1,64}')
_GITHUB = re.compile(r'/([\w.-]+/[\w.-]+)/issues/(\d+)/?')
_GITLAB = re.compile(r'/([\w.+-]+(?:/[\w.+-]+)+)/-/(?:issues|work_items)/(\d+)/?')
_GITLAB_OLD = re.compile(r'/([\w.+-]+(?:/[\w.+-]+)+)/issues/(\d+)/?')  # as gitlab.com linked them before "/-/"
_SHORT = re.compile(r'([A-Za-z0-9][A-Za-z0-9.-]{0,39}):([^#\s]+)#(\S+)')
FORMS = ('an issue\'s URL on GitHub or GitLab, or "source:repository#issue" such as "jira:SHOP#42"')
CLOSED = ('done', 'cancelled')


def clean(value) -> dict | None:
    """A stored reference as far as it is well formed, since a paired device or
    a later release wrote it; None for anything else."""
    if not isinstance(value, dict):
        return None
    source, host, repo, issue = (value.get(key) for key in ('source', 'host', 'repo', 'issue'))
    if not (isinstance(source, str) and _SOURCE.fullmatch(source) and isinstance(repo, str) and _REPO.fullmatch(repo)
            and not {'.', '..'}.intersection(repo.split('/')) and isinstance(issue, str) and _ISSUE.fullmatch(issue)):
        return None
    found = {'source': source, 'repo': repo, 'issue': issue}
    if host is not None:
        if not (isinstance(host, str) and _HOST.fullmatch(host)):
            return None
        found['host'] = host
    if isinstance(value.get('repo_id'), int) and not isinstance(value['repo_id'], bool) and value['repo_id'] > 0:
        found['repo_id'] = value['repo_id']
    if isinstance(value.get('after'), list):
        found['after'] = [uid for uid in value['after'] if isinstance(uid, str)][:50]
    return found


def parse(value) -> dict | None:
    """The reference the caller gave: a URL, ``source:repository#issue``, or a
    dict with ``source``, ``repo``, ``issue`` and optionally ``host`` and
    ``repo_id``. None or empty is no reference. A URL's user, query and fragment
    are not kept."""
    if value is None or value == '':
        return None
    found = None
    if isinstance(value, dict):
        given = {**value, 'source': str(value.get('source') or '').strip().lower(), 'issue': _issue(str(value.get('issue') or ''))}
        found = clean({key: given[key] for key in ('source', 'host', 'repo', 'repo_id', 'issue') if given.get(key) is not None})
    elif isinstance(value, str) and value.strip().lower().startswith(('http://', 'https://')):
        found = _from_url(value.strip())
    elif isinstance(value, str) and (short := _SHORT.fullmatch(value.strip())):
        found = clean({'source': short[1].lower(), 'repo': short[2], 'issue': _issue(short[3])})
    if found is None:
        raise ValueError(f'The issue is {FORMS}')
    from .validation import _redacted
    if _redacted([found['repo'], found['issue']]) != [found['repo'], found['issue']]:
        raise ValueError('That issue reference holds what looks like a secret')
    return found


def _issue(text: str) -> str:
    text = text.strip()
    return str(int(text)) if text.isascii() and text.isdigit() else text


def _from_url(url: str) -> dict | None:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or '').lower() + (f':{parts.port}' if parts.port else '')
    except ValueError:
        return None
    host = host.removeprefix('www.')
    if host == 'github.com':
        match = _GITHUB.fullmatch(parts.path)
        return match and clean({'source': 'github', 'repo': match[1], 'issue': _issue(match[2])})
    match = _GITLAB.fullmatch(parts.path) or (_GITLAB_OLD.fullmatch(parts.path) if host == 'gitlab.com' else None)
    if not match:
        return None
    return clean({'source': 'gitlab', 'repo': match[1], 'issue': _issue(match[2]), **({} if host == 'gitlab.com' else {'host': host})})


def url(ref: dict) -> str | None:
    """Where the person opens it, made from its parts; None for a tracker whose addresses Istaryo does not know."""
    if ref['source'] == 'github' and 'host' not in ref:
        return f"https://github.com/{ref['repo']}/issues/{ref['issue']}"
    if ref['source'] == 'gitlab':
        return f"https://{ref.get('host') or 'gitlab.com'}/{ref['repo']}/-/issues/{ref['issue']}"
    return None


def words(ref: dict) -> str:
    return f"{ref['source']}{' ' + ref['host'] if ref.get('host') else ''} {ref['repo']}#{ref['issue']}"


def with_id(ref: dict) -> dict:
    """The reference with its repository's numeric id, asked from GitHub once
    while a Task is made or given its issue, never while a page is read. Without
    ``gh``, a sign-in or budget, it goes by the repository's name."""
    if ref['source'] != 'github' or 'host' in ref or 'repo_id' in ref or ref['repo'].count('/') != 1:
        return ref
    from ..dispatch import github
    try:
        found = github.gh('api', f"repos/{ref['repo']}", '--jq', '.id', optional=True, timeout=10).strip()
    except (github.GitHubError, OSError, ValueError):
        return ref
    return clean({**ref, 'repo_id': int(found)}) if found.isascii() and found.isdigit() else ref


# ── The same issue ────────────────────────────────────────────────────

def _keys(ref: dict) -> list[tuple]:
    """What a reference is found by: its repository's name, and its id when known."""
    place = (ref['source'], ref.get('host'), ref['issue'].casefold())
    return [(*place, ref['repo'].casefold()), *([(*place, ref['repo_id'])] if 'repo_id' in ref else [])]


def same(one: dict, other: dict) -> bool:
    if _keys(one)[0][:3] != _keys(other)[0][:3]:
        return False
    if 'repo_id' in one and 'repo_id' in other:
        return one['repo_id'] == other['repo_id']  # a name can go to another repository later
    return one['repo'].casefold() == other['repo'].casefold()


def matching(ref: dict, states: list[dict]) -> list[dict]:
    """The Tasks made for this issue: an open one first, then the one changed last."""
    found = [state for state in states if (theirs := clean(state.get('external'))) and same(ref, theirs)]
    return sorted(found, key=lambda s: (s['status'] in CLOSED, -(s.get('updated_at') or 0)))


def index(states: list[dict]) -> dict[tuple, list[dict]]:
    """Every Task with a reference by what it is found by, for ``duplicates``."""
    found: dict[tuple, list[dict]] = {}
    for state in states:
        if ref := clean(state.get('external')):
            for key in _keys(ref):
                found.setdefault(key, []).append(state)
    return found


def duplicates(state: dict, by_key: dict[tuple, list[dict]]) -> list[dict]:
    """The other Tasks for this one's issue, as two devices that made it apart
    leave them. Not a cancelled one, which the person has settled, nor one that
    was made as new work knowing of the other."""
    ref = clean(state.get('external'))
    if not ref or state['status'] == 'cancelled':
        return []
    found = {}
    for key in _keys(ref):
        for other in by_key.get(key, ()):
            theirs = clean(other.get('external'))
            if (other['uid'] != state['uid'] and other['status'] != 'cancelled' and same(ref, theirs)
                    and other['uid'] not in ref.get('after', ()) and state['uid'] not in theirs.get('after', ())):
                found[other['uid']] = other
    return sorted(found.values(), key=lambda s: s['id'])
