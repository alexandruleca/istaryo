"""What a transcript says of the tokens used, one increment at a time, and of
the session that started it (ADR 0661).

``live_transcripts`` folds a transcript into one running state. Here each use
keeps an identity of its own, so the same use read twice, from a restarted
read, a repeated line or a conversation that copied another's history, counts
once:

- Claude Code repeats a reply's usage on the line of each block, growing, and
  copies replies into a resumed conversation under the same message id. The
  id is the identity and the larger numbers win.
- Codex reports running totals. An increment is what they grew by, and its
  identity the totals themselves, within the conversation the history began
  in, since a forked thread starts with a copy of the other's. Totals that
  fall start a new count (``epoch``).
- Grok's and OpenCode's exports have a key for each record.

A parent is only what the client writes: never read from a folder's name.

A reader keeps its place as plain values (:meth:`Reader.state`), so a file is
read on from there after a restart.
"""

from __future__ import annotations

import json
from datetime import datetime

EXPORTED = ('grok', 'opencode')
COUNTS = ('input', 'cache_read', 'cache_write_5m', 'cache_write_1h', 'cache_write', 'output', 'thinking')
# What a line must hold to be worth parsing: a transcript is mostly tool results.
_MARKS = {
    'claude': (b'"usage"', b'"parentSessionId"', b'"isSidechain":true', b'"isSidechain": true'),
    'codex': (b'"token_count"', b'"session_meta"', b'"turn_context"', b'"service_tier"'),
    'exported': (b'.usage"', b'.session"'),
}
STANDARD = {'', 'standard', 'default', 'auto', 'none', 'not_available', 'global'}


def _int(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 2**53 - 1 else 0


def _text(value, limit: int = 200) -> str | None:
    return value[:limit] if isinstance(value, str) and value else None


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _at(record: dict) -> float | None:
    for value in (record.get('at'), record.get('timestamp')):
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            return value / 1000  # an export's, in ms
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
            except ValueError:
                continue
    return None


def _tier(*values) -> str | None:
    """How a request was served when it was not the standard way, whose price is another."""
    named = [str(value).lower() for value in values if value is not None and str(value).lower() not in STANDARD]
    return ' '.join(named)[:40] or None


class Reader:
    """One transcript's reader. ``conversation`` is the client's own id of
    what it reads, ``relation`` and ``parent`` what the client says started
    it: ``relation`` is ``child``, ``fork`` or None, and ``parent`` None with
    ``child`` means that the client did not say whose."""

    def __init__(self, client: str, state: dict | None = None):
        self.client = client
        self.kind = 'exported' if client in EXPORTED else 'codex' if client == 'codex' else 'claude'
        state = state or {}
        self.conversation: str | None = state.get('conversation')
        self.parent: str | None = state.get('parent')
        self.relation: str | None = state.get('relation')
        self.label: str | None = state.get('label')
        self.plan: str | None = state.get('plan')
        self.model: str | None = state.get('model')
        self.tier: str | None = state.get('tier')
        self.root: str | None = state.get('root')
        self.epoch: int = state.get('epoch') or 0
        self.totals: dict | None = state.get('totals')
        self.seen: dict[str, tuple[str | None, str | None]] = {}   # the conversations read so far, with who started each

    def state(self) -> dict:
        return {key: getattr(self, key) for key in ('conversation', 'parent', 'relation', 'label', 'plan', 'model', 'tier',
                                                    'root', 'epoch', 'totals')}

    def lines(self, data: bytes) -> list[dict]:
        """The increments of some whole lines, in order."""
        marks, found = _MARKS[self.kind], []
        for line in data.splitlines():
            if not any(mark in line for mark in marks):
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and (increment := self.feed(record)):
                found.append(increment)
        return found

    def feed(self, record: dict) -> dict | None:
        increment = getattr(self, f'_{self.kind}')(record)
        if self.conversation:
            self.seen[self.conversation] = self.relation, self.parent
        return increment

    def _increment(self, name: str, at: float | None, **fields) -> dict | None:
        found = {**dict.fromkeys(COUNTS, 0), 'id': name, 'at': at, 'conversation': self.conversation, 'model': _text(self.model, 128),
                 'provider': None, 'tier': self.tier, 'prompt': None, 'single': 1, **fields}
        if not self.conversation or at is None or not any(found[key] for key in COUNTS):
            return None
        return found

    # ── Claude Code ──────────────────────────────────────────────────────

    def _claude(self, record: dict) -> dict | None:
        session = _text(record.get('sessionId'))
        agent = _text(record.get('agentId'))
        if agent and (record.get('isSidechain') or 'parentSessionId' in record):
            # A subagent's own file names the session on each line; its first line may name it as the parent.
            parent = _text(record.get('parentSessionId')) or session or self.parent
            self.conversation, self.relation, self.parent = f'{parent or "?"}/{agent}', 'child', parent
        elif session and not record.get('isSidechain'):
            # Also the id of lines without one, which only a file being resumed has.
            self.conversation, self.relation, self.parent = session, None, None
        elif session and not self.conversation:
            self.conversation = session  # an older release wrote its subagents' lines into the session's own file
        message = _dict(record.get('message'))
        usage = _dict(message.get('usage'))
        name = _text(message.get('id'))
        if record.get('type') != 'assistant' or not usage or not name:
            return None
        self.model = message.get('model') or self.model
        written = _int(usage.get('cache_creation_input_tokens'))
        split = _dict(usage.get('cache_creation'))
        short, long = _int(split.get('ephemeral_5m_input_tokens')), _int(split.get('ephemeral_1h_input_tokens'))
        if short + long > written:
            short = long = 0  # they do not add up, so neither is believed
        given, read = _int(usage.get('input_tokens')), _int(usage.get('cache_read_input_tokens'))
        return self._increment(
            name, _at(record), input=given, cache_read=read, cache_write_5m=short, cache_write_1h=long,
            cache_write=written - short - long, output=_int(usage.get('output_tokens')),
            thinking=_int(_dict(usage.get('output_tokens_details')).get('thinking_tokens')),
            prompt=given + read + written, provider='anthropic',
            tier=_tier(usage.get('speed'), usage.get('service_tier'), usage.get('inference_geo')))

    # ── Codex ────────────────────────────────────────────────────────────

    def _codex(self, record: dict) -> dict | None:
        payload = _dict(record.get('payload'))
        kind, sub = record.get('type'), payload.get('type')
        if kind == 'session_meta':
            self._codex_meta(payload)
        elif kind == 'turn_context':
            self.model = payload.get('model') or self.model
        elif sub == 'thread_settings_applied':
            self.tier = _tier(_dict(payload.get('thread_settings')).get('service_tier'))
        elif sub == 'token_count':
            self.plan = _text(_dict(payload.get('rate_limits')).get('plan_type'), 40) or self.plan
            return self._codex_count(_dict(payload.get('info')), _at(record))
        return None

    def _codex_meta(self, payload: dict) -> None:
        name = _text(payload.get('id'))
        if self.conversation and name != self.conversation:
            # A copy of the history it began with: that conversation's uses are not this one's.
            self.root = _text(payload.get('forked_from_id')) or name or self.root
            return
        source = payload.get('source')
        subagent = source.get('subagent') if isinstance(source, dict) else None
        spawned = _dict(_dict(subagent).get('thread_spawn'))
        parent = _text(payload.get('parent_thread_id')) or _text(spawned.get('parent_thread_id'))
        forked = _text(payload.get('forked_from_id'))
        self.conversation = name
        self.root = forked or name
        if parent or subagent:
            self.relation, self.parent = 'child', parent
            self.label = _text(spawned.get('agent_role'), 60) or _text(spawned.get('agent_nickname'), 60)
        elif forked:
            self.relation, self.parent = 'fork', forked

    def _codex_count(self, info: dict, at: float | None) -> dict | None:
        def counts(usage: dict) -> dict:
            given, read, written = (_int(usage.get(f'{key}input_tokens')) for key in ('', 'cached_', 'cache_write_'))
            return {'input': max(0, given - read - written), 'cache_read': read, 'cache_write': written,
                    'output': _int(usage.get('output_tokens')), 'thinking': _int(usage.get('reasoning_output_tokens'))}

        if not _dict(info.get('total_token_usage')):
            return None
        total, last = counts(info['total_token_usage']), counts(_dict(info.get('last_token_usage')))
        before, self.totals = self.totals, total
        if before is None or any(total[key] < before[key] for key in total):
            # The first count, which in a fork goes on from the other's totals, or one that began again.
            self.epoch += before is not None
            copied = before is not None or self.root != self.conversation
            grown = last if copied and any(last.values()) else total
        else:
            grown = {key: total[key] - before[key] for key in total}
        prompt = _dict(info.get('last_token_usage')).get('input_tokens') if grown == last else None
        spent = grown['input'] + grown['cache_read'] + grown['cache_write']
        name = f"{self.root}:{self.epoch}:{total['input'] + total['cache_read'] + total['cache_write']}:{total['cache_read']}:{total['output']}"
        return self._increment(name, at, **grown, prompt=_int(prompt) or spent, single=int(grown == last), provider='openai')

    # ── Grok and OpenCode ────────────────────────────────────────────────

    def _exported(self, record: dict) -> dict | None:
        kind = str(record.get('type') or '').rpartition('.')[2]
        if kind == 'session':
            self.conversation = _text(record.get('id'))
            if parent := _text(record.get('parent')):
                self.relation, self.parent = 'child', parent
                self.label = _text(record.get('agent'), 60)
        elif kind == 'usage':
            self.model = record.get('model') or self.model
            tokens = record.get('tokens')
            if not isinstance(tokens, dict):
                return None
            total = {key: _int(tokens.get(key)) for key in ('new_input', 'cached_input', 'output', 'thinking')}
            before = self.totals or dict.fromkeys(total, 0)
            self.totals = total
            grown = {key: max(0, total[key] - before[key]) for key in total}
            used = _dict(record.get('used'))
            written = min(_int(used.get('cache_write')), grown['new_input'])
            # OpenCode writes a record for a reply; Grok one for a turn, which may be many requests.
            return self._increment(
                f"{self.conversation}:{record.get('key')}", _at(record), input=grown['new_input'] - written,
                cache_read=grown['cached_input'], cache_write=written, output=grown['output'], thinking=grown['thinking'],
                prompt=grown['new_input'] + grown['cached_input'], single=int(self.client == 'opencode'),
                provider='xai' if self.client == 'grok' else _text(used.get('provider'), 60))
        return None
