"""Who works in a workspace and what it used, as ``tasks`` tells an agent (ADR 0680)."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import agent_activity, agents_live, agents_tool, chat_store, cli_rc, config, sync_pairs, usage_report

NOW = time.time()


def agent(name, workspace='default', state='working', task=None, **more):
    return {'id': name or 'x', 'board_session': f'conversation:{name}', 'name': name, 'client': 'codex', 'model': 'm-1',
            'workspace': workspace, 'project': 'shop', 'state': state, 'task': task, 'question': 'Run rm on the shed?',
            'directory': '/home/u/shed', 'activity': {'since': NOW - 300, 'label': 'Bash', 'detail': 'cat shed.key'}, **more}


def device(name, *agents, online=True, report_at=NOW, **more):
    return {'fingerprint': f'fp-{name}', 'name': name, 'online': online, 'report_at': report_at, 'agents': list(agents),
            'workspace_map': {}, 'error': None, **more}


TASK = {'id': 'T-aaaa1', 'title': 'Fix the\n total', 'role': 'reviewing', 'stalling': False}


class Case(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(chat_store._close_all)
        for item in (patch.dict(os.environ, {'IMPRINT_DATA_DIR': str(Path(directory.name) / 'data'), 'IMPRINT_WORKSPACE': ''}),
                     patch.object(sync_pairs, 'names', return_value={'fp-off': 'attic-pc'})):
            item.start()
            self.addCleanup(item.stop)

    def told(self, *reports, workspace='default', session='', wait=0.0):
        asked = patch.object(cli_rc, '_request', side_effect=list(reports))
        with asked as request:
            text = agents_tool.agents(workspace, session, wait=wait)
        self.asked = request.call_count
        return text


class AgentsTests(Case):
    def report(self, *agents, devices=(), others=()):
        return {'agents': list(agents), 'devices': list(devices), 'others': list(others)}

    def test_agents_here_and_on_linked_devices_with_their_tasks(self):
        text = self.told(self.report(agent('brokk', task=TASK), agent('eitri', state='needs_answer'),
                                     devices=[device('laptop', agent('dvalin', state='waiting'))]), session='conversation:brokk')
        lines = text.splitlines()
        self.assertIn('brokk (codex, m-1) on this device, project shop: working, reviewing T-aaaa1 "Fix the total" (you)', lines[1])
        self.assertIn('eitri (codex, m-1) on this device, project shop: waits for the person to answer for 5 min', lines[2])
        self.assertIn('dvalin (codex, m-1) on laptop, project shop: waits for the person for 5 min', lines[3])

    def test_only_the_workspace_asked_about_is_told(self):
        report = self.report(agent('brokk'), agent('secretive', workspace='client'), agent('nowhere', workspace=None),
                             devices=[device('laptop', agent('hidden', workspace='client'), agent('mapped', workspace='work'),
                                             workspace_map={'work': 'default'})],
                             others=[{'workspace': 'client', 'name': 'quiet', 'client': 'codex', 'device': 'fp-off', 'task': 'T-cccc1', 'title': 'Client work'},
                                     {'name': 'older', 'client': 'codex', 'device': 'fp-off', 'task': 'T-cccc2', 'title': 'Unknown place'}])
        text = self.told(report)
        for name in ('brokk', 'mapped'):
            self.assertIn(name, text)
        for name in ('secretive', 'nowhere', 'hidden', 'quiet', 'older', 'Client work', 'client', 'Unknown place'):
            self.assertNotIn(f'{name} ' if name == 'client' else name, text)

    def test_what_an_agent_asks_and_runs_stays_on_the_persons_page(self):
        text = self.told(self.report(agent('brokk', state='needs_answer')))
        for private in ('shed', 'Bash', 'rm '):
            self.assertNotIn(private, text)

    def test_a_linked_device_gets_a_moment_to_answer(self):
        early = self.report(devices=[device('laptop', report_at=None)])
        with patch.object(agents_tool.time, 'sleep'):
            text = self.told(early, self.report(devices=[device('laptop', agent('dvalin'))]), wait=30.0)
        self.assertEqual(self.asked, 2)
        self.assertIn('dvalin', text)

    def test_devices_that_cannot_be_seen_are_named_with_what_they_hold(self):
        text = self.told(self.report(devices=[device('attic-pc', online=False, report_at=None), device('laptop', report_at=None)],
                                     others=[{'workspace': 'default', 'name': 'sindri', 'client': 'cursor', 'device': 'fp-off',
                                              'task': 'T-bbbb1', 'title': 'Paint', 'progress_at': NOW - 600, 'stalling': False}]))
        self.assertIn('No agent runs in workspace default.', text)
        self.assertIn('sindri (cursor) on attic-pc, on T-bbbb1 "Paint", last progress 10 min ago', text)
        self.assertIn('attic-pc (offline)', text)
        self.assertIn('laptop (no report yet', text)

    def test_without_the_dashboards_server_it_tells_of_this_device_and_says_so(self):
        with patch.object(agents_live, 'live', return_value=self.report(agent('brokk'))) as live:
            text = self.told(LookupError('The dashboard is not running'))
        live.assert_called_once_with(tokens=False)
        self.assertIn('brokk', text)
        self.assertIn("The dashboard's server is not running", text)


class LiveTests(Case):
    def test_lives_board_holders_name_their_workspace(self):
        config.register_workspace('garden')
        from imprint import tasks
        made = tasks.create('Dig', project='beds', workspace='default', status='ready', acceptance=['x'])
        tasks.claim(made['id'], actor=tasks.agent('conversation:z', name='quill', client='codex', device='fp-off'), workspace='default')
        self.addCleanup(agent_activity.close)
        [other] = agents_live.live(tokens=False)['others']
        self.assertEqual((other['workspace'], other['task']), ('default', made['id']))


class UsageTests(Case):
    def test_an_empty_store_is_told_as_unknown_not_as_nothing_used(self):
        text = agents_tool.usage('default')
        self.assertIn('No token use is recorded', text)
        self.assertIn('meter has not run', text)

    def test_the_days_asked_for_are_bounded(self):
        for days in (0, 31):
            with self.subTest(days), self.assertRaises(ValueError):
                agents_tool.usage('default', days)

    def test_each_date_names_the_clients_and_models_that_used_most(self):
        figures = {'counts': {}, 'estimate': {'usd': 1.5, 'coverage': 0.9}}
        found = {'workspace': 'default', 'days': 7, 'tokens': 1500, **figures, 'counted_at': NOW, 'stale': False, 'dates': [
            {'date': '2026-12-28', 'tokens': 1500, **figures,
             'used': [{'client': 'codex', 'model': f'm{n}', 'tokens': 500 - n} for n in range(6)]}]}
        with patch.object(usage_report, 'by_day', return_value=found) as asked:
            text = agents_tool.usage('garden', 7)
        asked.assert_called_once_with('garden', 7)
        self.assertIn('1,500 (about $1.50 at API prices for the 90% with a known price)', text)
        self.assertIn('codex m0 500, codex m1 499, codex m2 498, codex m3 497, 2 more 991', text)


if __name__ == '__main__':
    unittest.main()
