"""The estimate at API prices (ADR 0662)."""

import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from imprint import agent_activity, agents_live, token_prices, usage_report, usage_store
from imprint.sqlite_rows import fetch
from imprint.token_prices import PRICES, Price, Rate, estimate
from test_agents_live import answer
from test_task_usage import FOLDER, TaskCase

M = 1_000_000


def use(model='claude-opus-5-5', provider='anthropic', *, client='claude-code', tier=None, single=1, band=0, **counts):
    return {'client': client, 'provider': provider, 'model': model, 'tier': tier, 'single': single, 'band': band,
            **{name: counts.get(name, 0) for name in usage_store.COUNTS}}


class RateTests(unittest.TestCase):
    def test_every_rate_is_dated_has_a_source_and_reads_cost_less_than_new_input(self):
        self.assertRegex(token_prices.CHECKED, r'^\d{4}-\d\d-\d\d$')
        self.assertEqual(PRICES.keys(), token_prices.SOURCES.keys())
        official = {'anthropic': 'claude.com', 'openai': 'openai.com', 'xai': 'grok.com'}
        for provider, models in PRICES.items():
            for source in token_prices.SOURCES[provider]:
                self.assertTrue(urlsplit(source).hostname.endswith(official[provider]), source)
            for model, price in models.items():
                self.assertEqual(price.over is None, price.long is None, model)
                for rate in filter(None, (price.rate, price.long)):
                    self.assertTrue(0 < rate.cache_read < rate.input < rate.output, model)
                    self.assertEqual(rate.cache_write_5m is None, provider != 'anthropic', model)

    def test_each_kind_of_token_has_its_own_rate(self):
        rows = [use(input=M, cache_read=10 * M, cache_write_5m=M, cache_write_1h=M, output=M)]
        self.assertEqual(estimate(rows), {'usd': 4 + 2 + 5 + 8 + 20, 'coverage': 1.0, 'checked': token_prices.CHECKED, 'unpriced': []})
        self.assertEqual(estimate([use('claude-haiku-4-5-20251001', input=M)])['usd'], 1)   # the name with its date

    def test_what_has_no_price_lowers_the_coverage_and_is_named(self):
        rows = [use(input=M), use(cache_write=M), use('claude-opus-9', input=M), use(tier='fast', output=M),
                use('claude-opus-5-5', 'amazon-bedrock', client='opencode', input=M), use(None, input=M)]
        found = estimate(rows)
        self.assertEqual((found['usd'], found['coverage']), (4, 1 / 6))
        self.assertEqual({(item['model'], item['why']): item['tokens'] for item in found['unpriced']},
                         {('claude-opus-5-5', 'cache_write'): M, ('claude-opus-9', 'model'): M, ('claude-opus-5-5', 'tier'): M,
                          ('claude-opus-5-5', 'model'): M, (None, 'model'): M})
        self.assertEqual(estimate([use('claude-opus-9', input=5)]),
                         {'usd': None, 'coverage': 0.0, 'checked': token_prices.CHECKED,
                          'unpriced': [{'model': 'claude-opus-9', 'why': 'model', 'tokens': 5}]})
        self.assertIsNone(estimate([])['coverage'])

    def test_a_long_prompt_costs_the_long_rate_and_several_requests_together_none(self):
        limit = token_prices._LIMITS.index(272_000) + 1
        self.assertEqual(estimate([use('gpt-6-sol', 'openai', client='codex', band=limit, input=M, output=M)])['usd'], 4 + 15)
        self.assertEqual(estimate([use('gpt-6-sol', 'openai', client='codex', band=limit - 1, input=M, output=M)])['usd'], 2 + 10)
        together = estimate([use('gpt-6-sol', 'openai', client='codex', band=limit, single=0, input=M)])
        self.assertEqual((together['usd'], together['unpriced'][0]['why']), (None, 'size'))

    def test_a_model_without_a_long_rate_costs_the_same_at_any_size(self):
        limit = token_prices._LIMITS.index(272_000) + 1
        for single in (0, 1):
            self.assertEqual(estimate([use('gpt-5.3-codex', 'openai', client='codex', band=limit, single=single, output=M)])['usd'], 14)

    def test_thinking_an_export_keeps_apart_is_not_priced(self):
        found = estimate([use('grok-4.7', 'xai', client='grok', single=0, input=3 * M, thinking=M)])
        self.assertEqual((found['usd'], found['coverage'], found['unpriced'][0]['why']), (6, 0.75, 'thinking'))
        self.assertEqual(estimate([use(output=M, thinking=M)])['coverage'], 1.0)   # part of the output


class ReportTests(TaskCase):
    def reply(self, minutes, name, model='claude-opus-5-5', **usage):
        record = answer(self.ago(minutes), name, usage={'input_tokens': 0, 'output_tokens': 0, **usage})
        record['message']['model'] = model
        return record

    def test_a_new_price_changes_the_estimate_and_not_what_was_observed(self):
        task = self.task()
        self.claude('c1', FOLDER, [
            self.reply(50, 'm1', input_tokens=M, cache_creation_input_tokens=3 * M, output_tokens=0,
                       cache_creation={'ephemeral_5m_input_tokens': M, 'ephemeral_1h_input_tokens': 2 * M}),
            self.reply(45, 'm2', cache_creation_input_tokens=M),            # an older record: its kind is not known
            self.reply(40, 'm3', 'some-other-model', input_tokens=M)])
        self.claim(task, 'c1', 55)
        self.meter()

        def observed():
            with usage_store.reading() as conn:
                return fetch(conn, 'SELECT * FROM increments ORDER BY id')
        before, report = observed(), usage_report.of_task(task, now=self.now)
        self.assertEqual((report['estimate']['usd'], report['estimate']['coverage']), (4 + 5 + 16, 4 / 6))
        self.assertEqual({(item['model'], item['why']) for item in report['estimate']['unpriced']},
                         {('claude-opus-5-5', 'cache_write'), ('some-other-model', 'model')})
        self.assertEqual((report['counts']['cache_write_5m'], report['counts']['cache_write_1h'], report['counts']['cache_write']), (M, 2 * M, M))
        with patch.dict(PRICES, {'anthropic': {'claude-opus-5-5': Price(Rate(1, 1, 1, 1, 1))}}):
            self.assertEqual(usage_report.of_task(task, now=self.now)['estimate']['usd'], 4)
        self.assertEqual(observed(), before)

    def test_history_has_each_sessions_estimate_with_its_sub_agents(self):
        sid, path = self.claude('c1', FOLDER, [self.reply(50, 'm1', input_tokens=M)])
        self.sub(path, 'a1', [self.reply(45, 's1', output_tokens=M)])
        other, _ = self.claude('c2', FOLDER, [self.reply(50, 'm2', input_tokens=1)])
        cursor = self.session('cursor', FOLDER)
        self.meter()
        rows = {row['id']: row for row in agents_live.history(agent_activity.page_sessions()['running'], self.now)}
        self.assertEqual((rows[sid]['usage']['tokens'], rows[sid]['usage']['estimate']['usd']), (2 * M, 24))
        self.assertEqual(rows[other]['usage']['tokens'], 1)
        self.assertIsNone(rows[cursor]['usage'])

    def test_a_subscription_the_client_reports_is_named(self):
        from test_agents_live import token_count
        task = self.task()
        self.claim(task, 't1', 5, client='codex')
        counted = token_count(self.ago(1), 100, 0, 10, 100)
        counted['payload']['rate_limits']['plan_type'] = 'pro'
        self.codex('t1')
        self.rollout('t1', {'cwd': FOLDER}, [counted])
        self.meter()
        self.assertEqual(usage_report.of_task(task, now=self.now)['plans'], [{'client': 'codex', 'plan': 'pro'}])
        self.assertEqual(usage_report.of_workspace('default', now=self.now)['plans'], [{'client': 'codex', 'plan': 'pro'}])
        self.assertEqual(usage_report.of_workspace('default', days=1, now=self.now + 30 * 86400)['plans'], [])
