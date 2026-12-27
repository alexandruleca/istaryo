"""What tokens cost at the providers' API prices (ADR 0662).

An estimate, never a bill: a subscription is not paid by the token, and a
contract may have other prices. It is worked out when it is shown, from what
was observed (``usage_store``), so a new price changes no record.

A model is here only when its provider's own pages, read on ``CHECKED``, state
its price without doubt. Everything else counts as not priced, and the answer
says how much of the tokens it covers.

To renew the table, read each page of ``SOURCES``, correct the rates, set
``CHECKED`` to that day and note in ADR 0662 what changed.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import NamedTuple

from .usage_log import EXPORTED

CHECKED = '2026-12-27'
SOURCES = {
    'anthropic': ('https://platform.claude.com/docs/en/about-claude/pricing',
                  'https://platform.claude.com/docs/en/build-with-claude/prompt-caching'),
    'openai': ('https://developers.openai.com/api/docs/pricing',),
    'xai': ('https://docs.grok.com/developers/pricing',),   # where docs.x.ai sends its readers
}


class Rate(NamedTuple):
    """US dollars for a million tokens of each kind; None: the provider has none, or states it in a way the client's record does not match."""
    input: float
    cache_read: float
    output: float
    cache_write_5m: float | None = None
    cache_write_1h: float | None = None


class Price(NamedTuple):
    rate: Rate
    over: int | None = None    # a request with more tokens than this in its prompt
    long: Rate | None = None   # costs this, all of it


def _claude(given: float, read: float, output: float) -> Rate:
    """Anthropic prices a cache write at 1.25 times the input for 5 minutes, and at twice for 1 hour."""
    return Rate(given, read, output, given * 1.25, given * 2)


def _gpt(given: float, read: float, output: float) -> Price:
    """Over 272,000 tokens OpenAI doubles input and cache and takes 1.5 times the output, for the models its page says
    so of; the others are a plain :class:`Price`. Its cache writes have two prices, and Codex does not say which
    applied, so they have none here."""
    return Price(Rate(given, read, output), 272_000, Rate(given * 2, read * 2, output * 1.5))


def _grok(given: float, read: float, output: float) -> Price:
    return Price(Rate(given, read, output), 199_999, Rate(given * 2, read * 2, output * 2))


PRICES: dict[str, dict[str, Price]] = {
    'anthropic': {
        **dict.fromkeys(('claude-fable-5-2', 'claude-mythos-5-2'), Price(_claude(8, 0.20, 40))),
        **dict.fromkeys(('claude-fable-5-1', 'claude-mythos-5-1'), Price(_claude(10, 0.25, 50))),
        **dict.fromkeys(('claude-fable-5', 'claude-mythos-5'), Price(_claude(10, 1, 50))),
        **dict.fromkeys(('claude-opus-5-6', 'claude-opus-5-5'), Price(_claude(4, 0.20, 20))),
        **dict.fromkeys(('claude-opus-5', 'claude-opus-4-8', 'claude-opus-4-7', 'claude-opus-4-6', 'claude-opus-4-5'),
                        Price(_claude(5, 0.50, 25))),
        **dict.fromkeys(('claude-sonnet-5-6', 'claude-sonnet-5-5'), Price(_claude(2, 0.10, 10))),
        'claude-sonnet-5': Price(_claude(2, 0.20, 10)),
        **dict.fromkeys(('claude-sonnet-4-6', 'claude-sonnet-4-5'), Price(_claude(3, 0.30, 15))),
        'claude-haiku-5-5': Price(_claude(0.10, 0.01, 0.50), 100_000, _claude(0.50, 0.05, 2.50)),
        'claude-haiku-4-5': Price(_claude(1, 0.10, 5)),
    },
    'openai': {
        **dict.fromkeys(('gpt-6.3-astra', 'gpt-6.2-astra'), _gpt(8, 0.40, 40)),
        **dict.fromkeys(('gpt-6.2-sol', 'gpt-6.1-sol'), _gpt(2, 0.10, 10)),
        'gpt-6.1-terra': _gpt(1, 0.05, 5),
        'gpt-6-astra': _gpt(10, 1, 50),
        'gpt-6-sol': _gpt(2, 0.20, 10),
        'gpt-6-luna': _gpt(0.10, 0.01, 0.50),
        **dict.fromkeys(('gpt-5.6-sol', 'gpt-5.5'), _gpt(5, 0.50, 30)),
        'gpt-5.6-terra': _gpt(2, 0.20, 12),
        'gpt-5.6-luna': _gpt(0.20, 0.02, 1.20),
        'gpt-5.4': _gpt(2.50, 0.25, 15),
        'gpt-5.4-mini': Price(Rate(0.75, 0.075, 4.50)),
        'gpt-5.4-nano': Price(Rate(0.20, 0.02, 1.25)),
        **dict.fromkeys(('gpt-5.3-codex', 'gpt-5.2'), Price(Rate(1.75, 0.175, 14))),
        'gpt-5.1': Price(Rate(1.25, 0.125, 10)),
    },
    # grok-code-fast-1 and grok-build-0.1 are left out: xAI's page does not list them.
    'xai': {
        **dict.fromkeys(('grok-4.7', 'grok-4.6'), _grok(2, 0.50, 6)),
        'grok-4.5': _grok(2, 0.30, 6),
        'grok-4.3': _grok(1.25, 0.20, 2.50),
    },
}

_LIMITS = sorted({price.over for models in PRICES.values() for price in models.values() if price.over})
# The columns that decide a use's price, for a query that adds uses up: ``band`` is how many of the limits its prompt is over.
BY = ('client', 'provider', 'model', 'tier', 'single')
BAND = ' + '.join(f'(prompt > {limit})' for limit in _LIMITS) or '0'
_KINDS = ('input', 'cache_read', 'cache_write_5m', 'cache_write_1h', 'output')
_DATED = re.compile(r'-20\d{6}$')   # a model's name with the day it was published


def _rate(row: dict) -> tuple[Rate | None, str | None]:
    """The rate of a group of uses, or why it has none."""
    price = PRICES.get(row['provider'] or '', {}).get(_DATED.sub('', row['model'] or ''))
    if price is None:
        return None, 'model'
    if row['tier']:
        return None, 'tier'
    if price.over is not None and row['band'] > _LIMITS.index(price.over):
        # Several requests recorded as one: together they are over the limit, each of them perhaps not.
        return (price.long, None) if row['single'] else (None, 'size')
    return price.rate, None


def estimate(rows: list[dict]) -> dict:
    """The cost of these uses, grouped by :data:`BY` and ``band``:
    ``usd`` (None when nothing has a price), ``coverage``, the share of the
    tokens that has one, and ``unpriced``, the others by model and ``why``:
    ``model`` (no confirmed price), ``tier`` (not served the standard way),
    ``size`` (several requests in one record), ``cache_write`` (its kind is
    not known) or ``thinking`` (the client does not say whether the output
    has it already)."""
    usd, priced, without = 0.0, 0, defaultdict(int)
    for row in rows:
        rate, why = _rate(row)
        for kind in _KINDS:
            if not row[kind]:
                continue
            each = getattr(rate, kind) if rate else None
            if each is None:
                without[(row['model'], why or 'cache_write')] += row[kind]
            else:
                usd += row[kind] * each / 1_000_000
                priced += row[kind]
        if row['cache_write']:
            without[(row['model'], why or 'cache_write')] += row['cache_write']
        if row['thinking'] and row['client'] in EXPORTED:
            without[(row['model'], why or 'thinking')] += row['thinking']
    every = priced + sum(without.values())
    return {'usd': round(usd, 6) if priced else None, 'coverage': priced / every if every else None, 'checked': CHECKED,
            'unpriced': [{'model': model, 'why': why, 'tokens': tokens}
                         for (model, why), tokens in sorted(without.items(), key=lambda item: (-item[1], str(item[0])))]}
