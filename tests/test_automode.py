"""Automode: a paired phone has this device allow its agents' permission
requests for a while (ADR 0554)."""

import asyncio
import contextlib
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import httpx

from emulation import slack, until
from test_live_link import SECRET, A, B, LinkHarness, identity, pair

from imprint import automode, dashboard_auth, live_link, permission_prompts as pp, sync_pairs
from imprint.live_link import Link, LinkError, plans

NOW = 1_800_000_000.0


class StateCase(unittest.TestCase):
    def setUp(self):
        self.data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=self.data))
        automode._tried.clear()
        self.pair(answer=True, automode=True)

    def pair(self, *, answer, automode, id_='p1', workspace='default', **given):
        sync_pairs.save({**pair(id_, B, workspace=workspace, **given), 'lets_peer_answer': answer, 'lets_peer_automode': automode})

    def prompt(self, **given):
        payload = {'tool_name': 'Bash', 'tool_input': {'command': 'npm test'}, 'session_id': 's1', 'cwd': '/w'}
        record = {**pp.describe(payload, now=NOW), **given}
        pp.folder(self.data).mkdir(parents=True, exist_ok=True)
        pp._write(pp.folder(self.data) / f"{record['id']}.json", record)
        return record

    def tick(self, *records, workspace='default', now=NOW + 60):
        agents = [{'id': 'a1', 'workspace': workspace, 'prompts': [{'id': r['id']} for r in records]}]
        with patch('imprint.agents_live.answer_report', return_value={'agents': agents}):
            return automode.tick(now)

    def given(self, record):
        return pp._read(pp.folder(self.data) / f"{record['id']}.answer.json")


class StateTests(StateCase):
    def test_a_phone_turns_it_on_for_its_hours_and_it_ends_by_itself(self):
        self.assertEqual(automode.turn_on(B, 'Pixel', 1, NOW), {'on': True, 'since': NOW, 'until': NOW + 3600, 'at': NOW})
        self.assertEqual(automode.public(NOW + 10), [{'fingerprint': B, 'device': 'host-b', 'since': NOW,
                                                      'until': NOW + 3600, 'workspaces': ['default']}])
        self.assertEqual(automode.view(B, NOW + 3601), {'on': False, 'since': None, 'until': None, 'at': NOW + 3601})

    def test_only_1_8_or_24_hours_as_integers_are_allowed(self):
        on = automode.turn_on(B, 'Pixel', 24, NOW)
        self.assertEqual(on['until'], NOW + 24 * 3600)
        for hours in (2, 0, '8', True, 8.0, None):
            with self.subTest(hours=hours), self.assertRaisesRegex(ValueError, '1, 8 or 24 hours'):
                automode.turn_on(B, 'Pixel', hours, NOW)

    def test_extend_adds_to_the_end_and_keeps_the_start_and_phone(self):
        on = automode.turn_on(B, 'Pixel', 1, NOW)
        later = automode.turn_on(B, 'Renamed', 8, NOW + 600, extend=True)
        self.assertEqual(later, {'on': True, 'since': NOW, 'until': on['until'] + 8 * 3600, 'at': NOW + 600})
        self.assertEqual(automode.entries(NOW + 3600)[B]['device'], 'Pixel')

    def test_this_dashboard_names_the_phone_as_the_person_does(self):
        automode.turn_on(B, 'Pixel', 1, NOW)
        sync_pairs.rename('p1', 'My phone')
        self.assertEqual(automode.public(NOW + 10)[0]['device'], 'My phone')

    def test_extend_stops_at_a_day_from_now_and_never_shortens(self):
        automode.turn_on(B, 'Pixel', 8, NOW)
        later = automode.turn_on(B, 'Pixel', 24, NOW + 600, extend=True)
        self.assertEqual(later['until'], NOW + 600 + 24 * 3600)
        # A clock set back puts that end beyond the cap.
        again = automode.turn_on(B, 'Pixel', 1, NOW + 300, extend=True)
        self.assertEqual(again['until'], later['until'])

    def test_extend_when_off_or_already_ended_turns_it_on_from_now(self):
        on = automode.turn_on(B, 'Pixel', 1, NOW, extend=True)
        self.assertEqual(on, {'on': True, 'since': NOW, 'until': NOW + 3600, 'at': NOW})
        after = on['until'] + 60
        fresh = automode.turn_on(B, 'Pixel', 8, after, extend=True)
        self.assertEqual(fresh, {'on': True, 'since': after, 'until': after + 8 * 3600, 'at': after})

    def test_either_switch_turned_off_here_ends_it(self):
        for grant in ('lets_peer_automode', 'lets_peer_answer'):
            automode.turn_on(B, 'Pixel', 8, NOW)
            getattr(sync_pairs, f'set_{grant}')('p1', False)
            self.assertFalse(automode.view(B, NOW + 1)['on'], grant)
            self.assertEqual(automode._load(), {}, 'and it is gone, not only hidden')
            getattr(sync_pairs, f'set_{grant}')('p1', True)
            self.assertFalse(automode.view(B, NOW + 1)['on'], 'switching it back on does not turn automode on')

    def test_a_paused_or_receive_only_pair_keeps_it_off(self):
        automode.turn_on(B, 'Pixel', 8, NOW)
        sync_pairs.set_enabled('p1', False)
        self.assertFalse(automode.view(B, NOW + 1)['on'])
        self.pair(answer=True, automode=True, direction='receive')
        automode.turn_on(B, 'Pixel', 8, NOW)
        self.assertFalse(automode.view(B, NOW + 1)['on'])

    def test_off_from_this_device_ends_one_or_all(self):
        automode.turn_on(B, 'Pixel', 8, NOW)
        automode.turn_off('another')
        self.assertTrue(automode.view(B, NOW + 1)['on'])
        automode.turn_off()
        self.assertFalse(automode.view(B, NOW + 1)['on'])


class AllowTests(StateCase):
    def test_it_allows_a_permission_request_once_and_names_the_phone(self):
        automode.turn_on(B, 'Pixel', 1, NOW)
        record = self.prompt()
        self.assertEqual(self.tick(record), [record['id']])
        given = self.given(record)
        self.assertEqual((given['decision'], given['remote_device'], given['remote_agent']), ('allow', 'Pixel (automode)', 'a1'))
        self.assertEqual(self.tick(record), [], 'an answered prompt is not answered again')

    def test_nothing_is_allowed_while_it_is_off_past_its_time_or_elsewhere(self):
        record = self.prompt()
        self.assertEqual(self.tick(record), [], 'off')
        automode.turn_on(B, 'Pixel', 1, NOW)
        self.assertEqual(self.tick(record, now=NOW + 3601), [], 'past its hour')
        automode.turn_on(B, 'Pixel', 1, NOW)
        self.assertEqual(self.tick(record, workspace='private'), [], 'a workspace the pair does not cover')
        self.assertIsNone(self.given(record))

    def test_questions_plans_mode_switches_and_cursor_calls_wait_for_the_person(self):
        automode.turn_on(B, 'Pixel', 1, NOW)
        waiting = [self.prompt(kind='question', questions=[{'question': 'Which?', 'options': [{'label': 'a'}]}]),
                   self.prompt(tool='ExitPlanMode'),
                   self.prompt(terminal_allow=True, client='cursor'),
                   self.prompt(hosted=True, switches_mode=True, options=[{'name': 'Yes', 'kind': 'allow_once'}]),
                   self.prompt(hosted=True, options=[{'name': 'Always', 'kind': 'allow_always'}])]
        self.assertEqual(self.tick(*waiting), [])
        self.assertEqual([self.given(r) for r in waiting], [None] * len(waiting))

    def test_a_hosted_request_and_a_codex_one_take_allow_once(self):
        automode.turn_on(B, 'Pixel', 1, NOW)
        hosted = self.prompt(hosted=True, switches_mode=False,
                             options=[{'name': 'Allow', 'kind': 'allow_once'}, {'name': 'Always', 'kind': 'allow_always'}])
        codex = self.prompt(client='codex')
        self.assertEqual(sorted(self.tick(hosted, codex)), sorted([hosted['id'], codex['id']]))
        self.assertEqual([self.given(r)['decision'] for r in (hosted, codex)], ['allow', 'allow'])


    def test_a_hosted_request_recorded_before_this_release_waits_since_it_may_be_a_plan(self):
        automode.turn_on(B, 'Pixel', 1, NOW)
        older = self.prompt(hosted=True, options=[{'name': 'Yes', 'kind': 'allow_once'}])  # no switches_mode
        self.assertEqual(self.tick(older), [])
        self.assertIsNone(self.given(older))

    def test_a_prompt_it_cannot_answer_is_looked_at_again_only_after_a_while(self):
        automode.turn_on(B, 'Pixel', 1, NOW)
        record = self.prompt()
        elsewhere = [{'id': 'a1', 'workspace': 'private', 'prompts': [{'id': record['id']}]}]
        with patch('imprint.agents_live.answer_report', return_value={'agents': elsewhere}) as report:
            for second in range(5):
                automode.tick(NOW + 60 + second)
            self.assertEqual(report.call_count, 1, 'one look, not one a second')
            automode.tick(NOW + 60 + automode.UNMATCHED + 1)
            self.assertEqual(report.call_count, 2)

    def test_a_prompt_whose_hook_has_gone_is_not_looked_at(self):
        automode.turn_on(B, 'Pixel', 1, NOW)
        record = self.prompt(pid=2 ** 22 + 12345)
        with patch('imprint.processes.is_alive', return_value=False), \
                patch('imprint.agents_live.answer_report', side_effect=AssertionError('looked')):
            self.assertEqual(automode.tick(NOW + 60), [])

    @contextlib.contextmanager
    def held_read(self, record, workspace='default'):
        """A tick in a thread, held inside its read of the agents until ``release`` is set."""
        reading, release, result = threading.Event(), threading.Event(), []
        agents = [{'id': 'a1', 'workspace': workspace, 'prompts': [{'id': record['id']}]}]

        def report(now):
            reading.set()
            self.assertTrue(release.wait(slack(10)))
            return {'agents': agents}
        thread = threading.Thread(target=lambda: result.append(automode.tick(NOW + 60)))
        with patch('imprint.agents_live.answer_report', side_effect=report):
            thread.start()
            self.assertTrue(reading.wait(slack(10)))
            yield
            release.set()
            thread.join(slack(10))
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, [[]], 'the tick answered nothing')
        self.assertIsNone(self.given(record))

    def test_turned_off_while_a_tick_reads_the_agents_it_allows_nothing(self):
        automode.turn_on(B, 'Pixel', 1, NOW)
        record = self.prompt()
        with self.held_read(record):
            automode.turn_off()
            self.assertFalse(automode.view(B, NOW + 60)['on'], 'both dashboards already say Off')

    def test_a_switch_taken_back_while_a_tick_reads_the_agents_stops_it_too(self):
        for grant in ('lets_peer_automode', 'lets_peer_answer'):
            with self.subTest(grant=grant):
                self.pair(answer=True, automode=True)
                automode.turn_on(B, 'Pixel', 1, NOW)
                record = self.prompt()
                with self.held_read(record):
                    getattr(sync_pairs, f'set_{grant}')('p1', False)
                automode._tried.clear()

    def test_its_time_running_out_while_a_tick_reads_the_agents_allows_nothing(self):
        automode.turn_on(B, 'Pixel', 1, NOW - 3600 + 60.2)  # until NOW + 60.2; the tick begins at NOW + 60
        record = self.prompt()
        with self.held_read(record):
            time.sleep(0.4)

    def test_turning_it_off_waits_for_an_answer_being_written_and_none_follows(self):
        automode.turn_on(B, 'Pixel', 1, NOW)
        records = [self.prompt(), self.prompt()]
        writing, release, off = threading.Event(), threading.Event(), threading.Event()
        begun_after_off = []
        answer = pp.answer

        def held(*args, **given):
            begun_after_off.append(off.is_set())
            writing.set()
            self.assertTrue(release.wait(slack(10)))
            return answer(*args, **given)
        ticking = threading.Thread(target=lambda: self.tick(*records))
        stopping = threading.Thread(target=lambda: (automode.turn_off(), off.set()))
        with patch('imprint.permission_prompts.answer', side_effect=held):
            ticking.start()
            self.assertTrue(writing.wait(slack(10)))
            stopping.start()
            self.assertFalse(off.wait(0.3), 'turning it off waits for the answer being written')
            release.set()
            ticking.join(slack(10))
            stopping.join(slack(10))
        self.assertTrue(off.is_set())
        self.assertEqual(begun_after_off[0], False)
        self.assertNotIn(True, begun_after_off, 'no answer is begun once turning it off returned')
        self.assertIsNotNone(self.given(records[0]) or self.given(records[1]), 'the one begun before was written')

    def test_a_pairing_database_that_cannot_be_read_leaves_reports_without_automode(self):
        automode.turn_on(B, 'Pixel', 1)
        with patch.object(automode, 'granted', side_effect=sqlite3.OperationalError('database is locked')):
            self.assertIsNone(live_link._automode_of(B))


class OffRouteTests(StateCase):
    def request(self, headers):
        from imprint.api import app

        async def post():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=('127.0.0.1', 1234)),
                                         base_url='http://127.0.0.1:8420') as client:
                return await client.post('/api/agents/automode/off', json={}, headers=headers)
        return asyncio.run(post())

    def test_only_the_persons_dashboard_turns_it_off_here(self):
        from imprint.api import app
        automode.turn_on(B, 'Pixel', 1)
        self.assertTrue(dashboard_auth.person_action('POST', '/api/agents/automode/off'))
        refused = self.request({})
        self.assertEqual(refused.status_code, 403, 'an agent that can reach the loopback cannot end it')
        self.assertTrue(automode.view(B)['on'])
        self.assertEqual(self.request({dashboard_auth.HEADER: 'not-the-secret'}).status_code, 403)
        done = self.request({dashboard_auth.HEADER: app.state.dashboard_secret})
        self.assertEqual((done.status_code, done.json()), (200, {'automode': []}))
        self.assertFalse(automode.view(B)['on'])


class LinkOpTests(LinkHarness):
    async def test_the_phone_turns_it_on_only_with_both_switches_and_hears_it_in_reports(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        sync_pairs.save({**pair('p1', B), 'relay': self.endpoint, 'room': 'paired_r', 'secret': SECRET,
                         'lets_peer_answer': True, 'lets_peer_automode': False})
        laptop = Link(*plans(sync_pairs.pairs(), A)[B], identity(A), report=lambda: {'agents': []})
        self.tasks.append(asyncio.create_task(laptop.run()))
        phone = self.link(B, A)
        self.assertTrue(await until(lambda: laptop.online and phone.online), (laptop.error, phone.error))
        self.assertEqual(phone.state()['automode_workspaces'], [])
        with self.assertRaises(LinkError) as refused:
            await phone.request('automode', {'on': True, 'hours': 8})
        self.assertIn("doesn't let device-b turn on automode", str(refused.exception))

        sync_pairs.set_lets_peer_automode('p1', True)
        laptop.set_scope(plans(sync_pairs.pairs(), A)[B][1])
        self.assertTrue(await until(lambda: phone.state()['automode_workspaces'] == ['default']))
        with self.assertRaises(LinkError):
            await phone.request('automode', {'on': True, 'hours': 3})
        on = await phone.request('automode', {'on': True, 'hours': 8})
        self.assertTrue(on['on'])
        self.assertAlmostEqual(on['until'] - on['since'], 8 * 3600)
        self.assertEqual(automode.public()[0]['device'], 'device-b')
        phone.want_watch(True)
        self.assertTrue(await until(lambda: (phone.report or {}).get('automode', {}).get('on') is True))
        self.assertGreaterEqual(phone.report['automode']['at'], on['at'], 'the report says when it was read, after the answer')

        off = await phone.request('automode', {'on': False})
        self.assertFalse(off['on'])
        self.assertEqual(automode.public(), [])
        with self.assertRaises(LinkError):
            await phone.request('automode', {'on': 'yes'})


if __name__ == '__main__':
    unittest.main()
