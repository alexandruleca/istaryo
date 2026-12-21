"""Automode: a paired phone has this device allow its agents' permission
requests for a while (ADR 0553)."""

import asyncio
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from emulation import until
from test_live_link import SECRET, A, B, LinkHarness, identity, pair

from imprint import automode, live_link, permission_prompts as pp, sync_pairs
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
        self.assertEqual(automode.turn_on(B, 'Pixel', 1, NOW), {'on': True, 'since': NOW, 'until': NOW + 3600})
        self.assertEqual(automode.public(NOW + 10), [{'fingerprint': B, 'device': 'Pixel', 'since': NOW,
                                                      'until': NOW + 3600, 'workspaces': ['default']}])
        self.assertEqual(automode.view(B, NOW + 3601), {'on': False, 'since': None, 'until': None})
        for hours in (2, True, '1', None):
            with self.assertRaises(ValueError):
                automode.turn_on(B, 'Pixel', hours, NOW)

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

    def test_a_pairing_database_that_cannot_be_read_leaves_reports_without_automode(self):
        automode.turn_on(B, 'Pixel', 1)
        with patch.object(automode, 'granted', side_effect=sqlite3.OperationalError('database is locked')):
            self.assertIsNone(live_link._automode_of(B))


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
        self.assertIn("doesn't let host-b turn on automode", str(refused.exception))

        sync_pairs.set_lets_peer_automode('p1', True)
        laptop.set_scope(plans(sync_pairs.pairs(), A)[B][1])
        self.assertTrue(await until(lambda: phone.state()['automode_workspaces'] == ['default']))
        with self.assertRaises(LinkError):
            await phone.request('automode', {'on': True, 'hours': 3})
        on = await phone.request('automode', {'on': True, 'hours': 8})
        self.assertTrue(on['on'])
        self.assertAlmostEqual(on['until'] - on['since'], 8 * 3600)
        self.assertEqual(automode.public()[0]['device'], 'host-b')
        phone.want_watch(True)
        self.assertTrue(await until(lambda: (phone.report or {}).get('automode', {}).get('on') is True))

        off = await phone.request('automode', {'on': False})
        self.assertFalse(off['on'])
        self.assertEqual(automode.public(), [])
        with self.assertRaises(LinkError):
            await phone.request('automode', {'on': 'yes'})


if __name__ == '__main__':
    unittest.main()
