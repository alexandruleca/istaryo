"""Daily token use, local and on the live link (ADR 0569)."""

import asyncio
import importlib
import json
import os
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from imprint import agent_activity, agents_live, live_link, live_transcripts, token_days
from imprint.sqlite_rows import fetch
from test_agents_live import answer, prompt
from test_live_link import A, B, BOTH, ONE, REPORT_B, identity


def counts(n):
    return {'new_input': n, 'cached_input': 2 * n, 'output': 3 * n}


def save(day, n, now, workspace='default', model='shared'):
    totals = token_days.Day(day)
    totals.rows[workspace, 'codex', model] = counts(n)
    totals.save(now)


def link():
    plan = live_link.Plan(A, 'room', '', '', False, 'other')
    peer = live_link.Link(plan, BOTH, identity(B))
    peer.theirs = live_link._their_pairs(BOTH.told())
    peer.online = True
    peer._want = True
    return peer


class TokenDaysTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.enterContext(patch.dict(os.environ, {'IMPRINT_DATA_DIR': folder.name, 'IMPRINT_DEVICE_NAME': 'Here',
                                                  'IMPRINT_WORKSPACE': '', 'IMPRINT_HOSTED_SESSION': ''}))
        self.enterContext(patch.object(token_days, 'rates', token_days.Rates()))
        self.enterContext(patch.dict(agents_live._found, clear=True))
        self.enterContext(patch.dict(agents_live._looked, clear=True))
        self.enterContext(patch.object(agents_live, '_boards', return_value={}))
        self.enterContext(patch.object(agents_live, '_runs', return_value=[]))
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        self.addCleanup(live_transcripts.forget)
        self.now = datetime.combine(date.today(), datetime.min.time()).timestamp() + 12 * 3600
        self.days = token_days.dates(self.now)

    def transcript(self, name, start, end, records, *, workspace='default', hook=False):
        path = self.root / (name + '.jsonl')
        path.write_text(''.join(json.dumps(r) + '\n' for r in records), encoding='utf-8')
        with agent_activity.connection() as conn, conn:
            conn.execute("""
                INSERT INTO agent_sessions (id, pid, workspace, client, started_at, last_seen, ended_at, transcript, board_session)
                VALUES (?, ?, ?, 'claude-code', ?, ?, ?, ?, ?)
            """, (name, os.getpid(), workspace, start, end or self.now, end, None if hook else str(path),
                  'conversation:' + name))
        if hook:
            agent_activity.record_transcript(name, 'claude-code', None, str(path))
        return path

    def test_upsert_takes_each_maximum_and_a_restart_keeps_the_day_but_no_rate(self):
        today = self.days[-1]
        save(today, 9, self.now)
        later = token_days.Day(today)
        later.rows['default', 'codex', 'shared'] = {'new_input': 4, 'cached_input': 20, 'output': 15}
        later.save(self.now + 1)
        save(today, 1, self.now + 2)
        token_days.rates.sample(self.now, {'default': 27}, {'default': 1})
        agent_activity.close()
        importlib.reload(token_days)
        local = token_days.dashboard(self.now + 3, [])['devices'][0]
        self.assertEqual(local['days'][today]['codex'], {'new_input': 9, 'cached_input': 20, 'output': 27})
        self.assertEqual(local['rate'], token_days.idle())

    def test_seed_only_once_including_an_empty_seed_then_resume_from_last_day_and_prune(self):
        now = self.now
        oldest = (date.today() - timedelta(days=401)).isoformat()
        save(oldest, 1, now)
        with patch.object(agents_live, 'past_days', wraps=agents_live.past_days) as past:
            token_days.meter(now)
            agent_activity.close()
            token_days.meter(now + 61)
            past.assert_called_once_with(self.days[:-1], now)
            with agent_activity.connection() as conn:
                self.assertEqual(fetch(conn, 'SELECT * FROM token_days'), [])
            later = now + 3 * 86400
            self.transcript('catch-up', now, later - 86400, [answer(now), answer(now + 86400, msg='two')])
            token_days.meter(later)
            past.assert_called_with(token_days.dates(later)[-4:-1], later)
        self.assertEqual(len(token_days.read(later)), 2)

    def test_a_live_read_before_the_worker_does_not_skip_the_seed(self):
        now = self.now
        self.transcript('old', now - 86400, now - 86400, [answer(now - 86400)])
        self.transcript('today', now - 10, None, [answer(now - 10)])
        agents_live.live(now)
        self.assertEqual(len(token_days.read(now)), 1)
        token_days.meter(now + 3)
        self.assertEqual(len(token_days.read(now)), 2)

    def test_background_read_counts_work_without_loading_card_details(self):
        now = self.now
        self.transcript('at-work', now - 10, None, [answer(now - 10), prompt('Again', now - 2)])
        with patch.object(agents_live, '_boards', side_effect=AssertionError('Board read')), \
                patch('imprint.agent_messages.recent', side_effect=AssertionError('messages read')):
            token_days.meter(now)
        self.assertEqual(token_days.rates.report(now, None)['agents'], 1)
        self.assertEqual(token_days.read(now)[0]['output'], 30)

    def test_seed_folds_each_transcript_once_only_on_touched_days_and_respects_the_week(self):
        now = self.now
        week = now - 6 * 86400
        before = week - 86400
        self.transcript('recorded', before, week, [answer(before), answer(week, msg='two'), answer(now, msg='later')])
        self.transcript('from-hook', week, week + 5, [answer(week)], hook=True)
        self.transcript('too-old', now - 40 * 86400, now - 35 * 86400, [answer(before)])
        with patch.object(live_transcripts.Tail, 'read', autospec=True, side_effect=live_transcripts.Tail.read) as read:
            token_days.meter(now)
        self.assertEqual(read.call_count, 2)
        result = token_days.dashboard(now, [])
        self.assertEqual(set(result['devices'][0]['days']), {self.days[-8], self.days[-7]})
        expected = {'new_input': 24, 'cached_input': 2400, 'output': 60}
        self.assertEqual(result['devices'][0]['models'], {'claude-opus-5-5': expected})
        self.assertEqual(result['totals']['week'], expected)
        self.assertEqual(result['totals']['today'], counts(0))

    def test_live_feeds_the_meter_and_midnight_closes_the_day_even_between_reads(self):
        midnight = datetime.combine(date.today(), datetime.min.time()).timestamp()
        path = self.transcript('spans', midnight - 60, None, [answer(midnight - 40), prompt('Again', midnight - 35)])
        with patch.object(live_transcripts, 'read', wraps=live_transcripts.read) as read:
            live = agents_live.live(midnight - 30)
            token_days.meter(midnight - 29)
            self.assertEqual(read.call_count, 1)
        local = token_days.dashboard(midnight - 29, [])['devices'][0]
        self.assertEqual(local['days'][self.days[-2]]['claude-code']['output'], live['today'][0]['output'])
        self.assertEqual(local['rate']['agents'], 1)
        with path.open('a', encoding='utf-8') as stream:
            for i, at in enumerate([midnight - 1, midnight + 1]):
                stream.write(json.dumps(answer(at, msg=f'next{i}')) + '\n')
        token_days.meter(midnight + 31)
        local = token_days.dashboard(midnight + 32, [])['devices'][0]
        self.assertEqual(local['days'][self.days[-2]]['claude-code']['output'], 60)
        self.assertEqual(local['days'][self.days[-1]]['claude-code']['output'], 30)
        self.assertEqual(local['rate']['output_per_s'], 0)

    def test_scoped_rates_use_the_minute_even_with_faster_samples_and_roll_over(self):
        now = self.now
        rates = token_days.Rates()
        rates.sample(now, {'a': 40, 'b': 50}, {})
        rates.sample(now + 55, {'a': 145, 'b': 50}, {})
        rates.sample(now + 60, {'a': 160, 'b': 110}, {'a': 2, 'b': 1})
        self.assertEqual(rates.report(now + 60, {'a'}), {'output_per_s': 2, 'agents': 2,
                                                        'series': [[now + 55, 105 / 55], [now + 60, 2]]})
        self.assertEqual(rates.report(now + 60, None)['output_per_s'], 3)
        burst = token_days.Rates()
        burst.sample(now + 0.99, {'a': 0}, {})
        burst.sample(now + 1.01, {'a': 500}, {})
        self.assertEqual(burst.report(now + 1.01, None)['output_per_s'], 0)
        for i in range(2, 20):
            rates.sample(now + i * 60, {'a': 160 + i}, {})
        self.assertEqual(len(rates.report(now + 19 * 60, None)['series']), 15)
        midnight = datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).timestamp()
        rates.sample(midnight - 30, {'a': 5000}, {'a': 1})
        rates.sample(midnight + 30, {'a': 4}, {'a': 1})
        self.assertEqual(rates.report(midnight + 30, None)['output_per_s'], 0)

    def test_shared_snapshot_is_filtered_at_build_send_receipt_and_disconnect(self):
        now = self.now
        day = token_days.dates(now)[-1]
        save(day, 5, now)
        save(day, 100, now, 'private', 'private-model')
        token_days.rates.sample(now - 60, {'default': 0, 'private': 0}, {})
        token_days.rates.sample(now, {'default': 60, 'private': 600}, {'default': 1, 'private': 3})
        with patch.object(agents_live, 'live', return_value={**REPORT_B, 'now': now}), \
                patch('imprint.needs_you.device_rows', return_value=[]):
            one = live_link._report(frozenset({'default'}))
            both = live_link._report(frozenset({'default', 'private'}))
        self.assertEqual(one['tokens']['models'], {'shared': counts(5)})
        self.assertEqual(both['tokens']['rate']['output_per_s'], 11)
        sent = live_link.shared(both, frozenset({'default'}))
        self.assertEqual(sent['tokens'], one['tokens'])
        self.assertNotIn('private', json.dumps(sent))
        self.assertNotIn('_token_rows', sent)
        self.assertEqual(sent['tokens']['rate']['agents'], 1)
        peer = link()
        peer.scope = ONE
        self.assertNotIn('tokens', peer._taken(live_link.shared(both, frozenset({'default', 'private'}))))
        self.assertNotIn('tokens', peer._taken({'tokens': both['tokens']}))
        asyncio.run(peer._dispatch({'push': 'live', 'body': sent}))
        self.assertEqual(peer.report['tokens'], sent['tokens'])
        at = peer.report_at
        peer._down()
        offline = peer.state()
        self.assertFalse(offline['online'])
        self.assertEqual(offline['report_at'], at)
        self.assertEqual(offline['report']['tokens']['days'], sent['tokens']['days'])
        self.assertEqual(offline['report']['tokens']['rate'], token_days.idle())
        self.assertEqual(offline['report']['agents'], [])
        peer.set_scope(live_link.Scope())
        self.assertIsNone(peer.state()['report'])

    def test_a_pause_discards_cached_totals_during_and_between_watches(self):
        days = {self.days[-1]: {'codex': counts(3)}}
        sent = {'agents': [], 'tokens': {'days': days}, 'token_workspaces': ['default', 'private']}
        for watching in (False, True):
            peer = link()
            asyncio.run(peer._dispatch({'push': 'live', 'body': sent}))
            if not watching:
                peer._forget_report()
                self.assertIsNone(peer.state()['report'])
            now = self.now + 40
            peer.report_at = self.now
            waiting = token_days.dashboard(now, [peer.state()])['devices'][1]
            self.assertFalse(waiting['online'])
            self.assertEqual(waiting['days'], days)
            with patch.object(peer, '_announce'):
                peer.set_scope(ONE)
            self.assertEqual(token_days.dashboard(now, [peer.state()])['devices'][1]['days'], {})

    def test_peer_payload_is_bounded_and_only_has_numbers(self):
        peer = link()
        groups = {'bad': {'new_input': False, 'cached_input': 1, 'output': 3},
                  'other': {'new_input': 0, 'cached_input': '1', 'output': 0}, 'x' * 300: counts(1),
                  **{str(i): {**counts(i), 'extra': 'no'} for i in range(70)}}
        days = {day: groups for day in [*self.days, '9999-02-31', 'bad', '1900-01-01']}
        rate = {'output_per_s': float('nan'), 'agents': True, 'series': [[i, i] for i in range(20)] + [[1, 'bad']]}
        raw = {'token_workspaces': ['default'], 'tokens': {'days': days, 'models': groups, 'rate': rate}}
        tokens = peer._taken(raw)['tokens']
        self.assertEqual(len(tokens['days']), 30)
        self.assertEqual(len(tokens['models']), 50)
        self.assertEqual(tokens['days'][self.days[-1]], {str(i): counts(i) for i in range(50)})
        self.assertEqual(tokens['rate'], {'output_per_s': 0, 'agents': 0, 'series': [[i, i] for i in range(6, 20)]})

    def test_tokens_endpoint_keeps_stale_and_offline_days_and_handles_older_devices(self):
        from fastapi.testclient import TestClient
        from imprint import api
        now = self.now
        days = token_days.dates(now)
        save(days[-1], 1, now)
        save(days[-1], 2, now, 'other')
        save(days[-7], 10, now)
        save(days[-8], 100, now)
        token_days.rates.sample(now - 60, {'default': 0}, {})
        token_days.rates.sample(now, {'default': 120}, {'default': 1})
        tokens = {'days': {days[-1]: {'claude-code': counts(3)}}, 'models': {'m': counts(3)},
                  'rate': {'output_per_s': 5.5, 'agents': 2, 'series': [[now - 1, 5.5]]}}
        online = {'name': 'There', 'fingerprint': 'first', 'online': True, 'report_at': now - 1, 'report': {'tokens': tokens}}
        peers = [online, {**online, 'fingerprint': 'old', 'report': {'agents': []}},
                 {**online, 'fingerprint': 'gone', 'online': False}, {**online, 'fingerprint': 'late', 'report_at': now - 40}]
        api_client = TestClient(api.app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))
        with patch.object(live_link, 'peers', return_value=peers), patch.object(live_link, 'want') as want, \
                patch.object(api, 'time', wraps=time) as clock, \
                patch.object(agents_live, 'live', side_effect=AssertionError('transcripts on request path')):
            clock.time.return_value = now
            response = api_client.get('/api/agents/tokens')
        self.assertEqual(response.status_code, 200)
        want.assert_called_once_with(45, slow=True)
        result = response.json()
        self.assertEqual(set(result), {'now', 'days', 'devices', 'totals'})
        self.assertEqual(result['days'], days)
        here, there, old, gone, late = result['devices']
        self.assertEqual(set(here), {'fingerprint', 'name', 'here', 'online', 'report_at', 'days', 'models', 'rate'})
        self.assertEqual((here['fingerprint'], here['name'], here['here'], here['online']), (None, 'Here', True, True))
        self.assertEqual(here['models'], {'shared': counts(13)})
        self.assertEqual(there, {'fingerprint': 'first', 'name': 'There', 'here': False, 'online': True,
                                 'report_at': now - 1, **tokens})
        self.assertEqual((old['days'], old['models'], old['rate']), ({}, {}, token_days.idle()))
        # An older release sends no token numbers: the page says so instead of showing zeros.
        self.assertIs(old['unreported'], True)
        self.assertNotIn('unreported', there)
        for peer, at in ((gone, now - 1), (late, now - 40)):
            self.assertEqual((peer['online'], peer['report_at'], peer['days'], peer['rate']),
                             (False, at, tokens['days'], token_days.idle()))
            self.assertNotIn('unreported', peer)
        self.assertEqual(result['totals'], {'today': counts(12), 'week': counts(22), 'rate': {'output_per_s': 7.5, 'agents': 3}})
