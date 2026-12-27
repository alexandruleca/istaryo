"""Which sessions a session started, and which one started it, as the clients
report it (ADR 0661).

The relation is for reading only. It moves no claim, answers no prompt and
stops nothing: a sub-agent acts through the session that started it, and an
unknown parent stays unknown. A folder, a time or a Task two sessions share
says nothing about who started whom.
"""

from __future__ import annotations

import json
import sqlite3
import sys

from . import usage_collect, usage_store
from .sqlite_rows import fetch

RECENT = 8            # sub-agents a card names
DEPTH = 8             # sub-agents of sub-agents
_STATES = ('person', 'known', 'unknown', 'unreported', 'dispatcher')

_TOTAL = "COALESCE(SUM(i.input + i.cache_read + i.cache_write_5m + i.cache_write_1h + i.cache_write + i.output), 0)"
_TREE = f"""
    WITH RECURSIVE started (client, top, id, depth) AS (
        SELECT client, parent, id, 1 FROM conversations
        WHERE relation = 'child' AND parent IN (SELECT value FROM json_each(?))
        UNION
        SELECT c.client, s.top, c.id, s.depth + 1 FROM conversations c JOIN started s ON c.client = s.client AND c.parent = s.id
        WHERE c.relation = 'child' AND s.depth < {DEPTH} AND c.id != s.top
    )
    SELECT s.top AS top, c.client AS client, c.id AS id, c.parent AS parent, c.label AS label, c.session AS session,
           c.first_at AS first_at, c.last_at AS last_at, {_TOTAL} AS tokens
    FROM started s JOIN conversations c ON c.client = s.client AND c.id = s.id
    LEFT JOIN increments i ON i.client = c.client AND i.conversation = c.id
    GROUP BY s.top, c.client, c.id ORDER BY c.last_at DESC, c.id
"""


def _started(conn, conversations: list[str]) -> dict[tuple[str, str], list[dict]]:
    """Every sub-agent below each conversation, the last used first."""
    found: dict[tuple[str, str], list[dict]] = {}
    for row in fetch(conn, _TREE, (json.dumps(conversations),)) if conversations else []:
        found.setdefault((row['client'], row.pop('top')), []).append(row)
    return found


def _conversation(conn, session: str) -> dict | None:
    """The conversation of an agent session: by Live's id of the session, the
    Board's name of it, or the client's own id."""
    from .tasks.sessions import PROCESS, conversation_id
    name = conversation_id(session) or session.removeprefix(PROCESS)
    rows = fetch(conn, 'SELECT * FROM conversations WHERE session = ? OR id = ? ORDER BY id = ? DESC, last_at DESC LIMIT 1',
                 (name, name, name))
    return rows[0] if rows else None


def children_of(session: str, *, fresh: bool = True) -> list[dict] | None:
    """The sub-agents a session started, and theirs, the last used first:
    ``id``, ``client``, ``parent``, ``label`` (its type), ``session`` (its own
    agent session, when it has one), ``first_at``, ``last_at`` and ``tokens``.

    ``session`` is Live's id, the Board's name (``conversation:<id>``) or the
    client's conversation id, as a Dispatched run records it. None when that
    is not known here: the client does not report sub-agents, or its
    transcript was not read yet. An empty list means that it started none.

    ``fresh=False`` answers from what the last pass of the meter wrote, at
    most a minute old: a page that asks again and again reads no transcript.
    """
    try:
        with usage_store.reading() as conn:
            known = _conversation(conn, session) if conn else None
        if known is None or known['client'] not in usage_collect.REPORTS_CHILDREN:
            return None
        if fresh and known['path']:
            usage_collect.refresh(known['client'], known['path'])   # one started a moment ago counts too
        with usage_store.reading() as conn:
            return _started(conn, [known['id']]).get((known['client'], known['id']), [])
    except (sqlite3.Error, OSError) as error:
        print(f'[imprint] could not read the sub-agents: {type(error).__name__}', file=sys.stderr)
        return None


def _parent(card: dict, own: dict | None, names: dict[str, dict], runs: dict[str, str]) -> dict | None:
    if run := (card.get('dispatched') or {}).get('run') or runs.get(card['id']):
        return {'state': 'dispatcher', 'run': run}
    if card['client'] not in usage_collect.REPORTS_CHILDREN:
        return {'state': 'unreported'}
    if own is None:
        return None   # its transcript was not read yet
    if own['relation'] is None:
        return {'state': 'person'}
    if own['parent'] is None:
        return {'state': 'unknown'}
    started = names.get(own['parent'])
    if started and started.get('workspace') != card.get('workspace'):
        started = None   # a paired device may see this card and not the other
    return {'state': 'known', 'relation': own['relation'], 'conversation': own['parent'],
            **({'session': started['id'], 'name': started.get('name')} if started else {})}


def attach(cards: list[dict]) -> dict[str, tuple[str, str]]:
    """Give Live's cards ``parent`` and ``children``: ``{count, tokens,
    last_at, recent}``, or None when the client reports no sub-agents or its
    transcript was not read yet. The client and conversation of each card
    known here come back, by the card's id."""
    from .tasks.sessions import conversation_id
    try:
        with usage_store.reading() as conn:
            rows = fetch(conn, 'SELECT client, id, relation, parent, session FROM conversations WHERE id IN (SELECT value FROM json_each(?1))'
                               ' OR session IN (SELECT value FROM json_each(?2)) ORDER BY last_at',
                         _ids(cards, conversation_id)) if conn else []
            started = _started(conn, [row['id'] for row in rows]) if rows else {}
            # A client that names its conversation itself is known by the run its server was started in.
            runs = {row['session']: row['run'] for row in fetch(
                conn, 'SELECT session, run FROM served WHERE run IS NOT NULL AND session IN (SELECT value FROM json_each(?))',
                (json.dumps([card['id'] for card in cards]),))} if conn else {}
    except (sqlite3.Error, OSError):
        rows, started, runs = [], {}, {}   # Live shows the agents without who started them
    by_name = {(row['client'], row['id']): row for row in rows}
    by_session = {row['session']: row for row in rows if row['session']}   # the one used last
    own = {}
    for card in cards:
        conversation = conversation_id(card.get('board_session'))
        own[card['id']] = by_name.get((card['client'], conversation)) or by_session.get(card['id'])
    names = {found['id']: card for card in cards if (found := own[card['id']])}
    for card in cards:
        found = own[card['id']]
        card['parent'] = _parent(card, found, names, runs)
        if found is None or card['client'] not in usage_collect.REPORTS_CHILDREN:
            card['children'] = None
            continue
        children = started.get((found['client'], found['id']), [])
        card['children'] = {'count': len(children), 'tokens': sum(child['tokens'] for child in children),
                            'last_at': max((child['last_at'] or 0 for child in children), default=None),
                            'recent': [{key: child[key] for key in ('id', 'label', 'last_at', 'tokens', 'session')}
                                       for child in children[:RECENT]]}
    return {card: (row['client'], row['id']) for card, row in own.items() if row}


def attach_history(sessions: list[dict], cards: list[dict]) -> None:
    """The same for History's sessions, with their ``usage``, sub-agents
    included (None where nothing was recorded); ``cards``: each as a card of Live."""
    from . import usage_report
    own = attach(cards)
    try:
        used = usage_report.of_sessions(list(own.values()))
    except (sqlite3.Error, OSError):
        used = {}   # History shows the sessions without it
    for session, card in zip(sessions, cards):
        session.update(parent=card['parent'], children=card['children'], usage=used.get(own.get(card['id'])))


def _ids(cards: list[dict], conversation_id) -> tuple[str, str]:
    return (json.dumps([name for card in cards if (name := conversation_id(card.get('board_session')))]),
            json.dumps([card['id'] for card in cards]))


def validated(card: dict) -> dict:
    """``parent`` and ``children`` of a paired device's card, as far as this
    release can show them; neither from a release that does not send them."""
    if 'parent' not in card and 'children' not in card:
        return {}

    def number(value):
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else None

    def text(value, limit):
        return value[:limit] if isinstance(value, str) and value else None

    parent, children = card.get('parent'), card.get('children')
    if isinstance(parent, dict) and parent.get('state') in _STATES:
        relation = parent.get('relation')
        parent = {'state': parent['state'], 'relation': relation if relation in ('child', 'fork') else None,
                  **{key: text(parent.get(key), 200) for key in ('conversation', 'session', 'name', 'run') if text(parent.get(key), 200)}}
    else:
        parent = None
    if isinstance(children, dict) and isinstance(children.get('count'), int) and not isinstance(children['count'], bool):
        recent = children.get('recent')
        children = {'count': max(0, children['count']), 'tokens': number(children.get('tokens')) or 0, 'last_at': number(children.get('last_at')),
                    'recent': [{'id': child['id'][:200], 'label': text(child.get('label'), 60), 'last_at': number(child.get('last_at')),
                                'tokens': number(child.get('tokens')) or 0, 'session': text(child.get('session'), 200)}
                               for child in (recent if isinstance(recent, list) else [])[:RECENT]
                               if isinstance(child, dict) and isinstance(child.get('id'), str)]}
    else:
        children = None
    return {'parent': parent, 'children': children}
