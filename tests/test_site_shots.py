"""The website's screenshots come from a demo workspace of their own
(scripts/site-shots.py): it reaches no real data, and holds what the
pictures are meant to show. Taking them needs a browser and is not tested."""

import contextlib
import importlib.util
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), SCRIPTS / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class IsolationTests(unittest.TestCase):
    def test_the_server_gets_nothing_that_leads_to_real_data(self):
        real = {'PATH': '/bin', 'HOME': '/home/me', 'IMPRINT_DATA_DIR': '/home/me/data', 'IMPRINT_WORKSPACE': 'work', 'CODEX_HOME': '/home/me/.codex',
                'CLAUDE_CONFIG_DIR': '/home/me/.claude', 'XDG_CONFIG_HOME': '/home/me/.config', 'ANTHROPIC_API_KEY': 'k'}
        with patch.dict(os.environ, real, clear=True):
            given = load('site-shots')._demo_environment(Path('/tmp/istaryo-shots-x'), 'secret', 47001)
        self.assertEqual([value for value in given.values() if 'me' in value.split('/')], [])
        self.assertEqual(set(given) & set(real), {'PATH', 'HOME', 'IMPRINT_DATA_DIR'})
        # Its memory store is a port nobody listens on, never the default one.
        self.assertEqual((given['IMPRINT_QDRANT_NO_SPAWN'], given['IMPRINT_QDRANT_PORT']), ('1', '47001'))

    def test_the_demo_is_never_written_into_another_folder(self):
        shots = load('site-shots')
        with tempfile.TemporaryDirectory() as folder:
            for data in (Path(folder) / 'data', Path(folder)):
                with patch.dict(os.environ, {'IMPRINT_DATA_DIR': str(data)}), self.assertRaises(SystemExit):
                    shots.serve(1)
            self.assertEqual(list(Path(folder).iterdir()), [])
        with tempfile.TemporaryDirectory(prefix='istaryo-shots-') as folder:
            (Path(folder) / 'data').mkdir()
            with patch.dict(os.environ, {'IMPRINT_DATA_DIR': str(Path(folder) / 'data')}), self.assertRaises(SystemExit):
                shots.serve(1)


class DemoWorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        environment = {name: value for name, value in os.environ.items() if not name.startswith('IMPRINT_')}
        environment |= {'IMPRINT_DATA_DIR': str(Path(temp.name) / 'data'), 'IMPRINT_DEVICE_NAME': 'alice-laptop'}
        change = patch.dict(os.environ, environment, clear=True)
        change.start()
        self.addCleanup(change.stop)
        from imprint import chat_store, config
        self.addCleanup(chat_store._close_all)
        config.register_workspace('default')
        self.demo = load('site_shots_demo')
        self.ids = self.demo.seed()

    def test_the_board_shows_ada_and_cy_at_work_and_tasks_in_each_open_column(self):
        from imprint import tasks
        columns = tasks.board()['columns']
        self.assertEqual({name: len(cards) for name, cards in columns.items()},
                         {'backlog': 2, 'ready': 3, 'in_progress': 2, 'review': 1, 'done': 2, 'cancelled': 0})
        holders = {card['holder']['name'] for card in columns['in_progress']}
        self.assertEqual(holders, {'Ada', 'Cy'})
        self.assertFalse(any(card['stale'] or card['stalling'] for card in columns['in_progress']))
        self.assertEqual({card['project'] for cards in columns.values() for card in cards}, {'harbor', 'atlas', 'lighthouse'})

    def test_two_things_need_alice_and_one_is_the_question_the_phone_answers(self):
        from imprint import agents_live, needs_you
        with contextlib.ExitStack() as undo:
            undo.enter_context(patch.object(agents_live, 'answer_report', lambda: {'agents': self.demo._agents(self.ids['tasks'])}))
            undo.enter_context(patch.object(agents_live, 'with_devices', lambda live: {**live, 'devices': []}))
            rows = needs_you.rows()['rows']
        self.assertEqual(sorted(row['kind'] for row in rows), ['answer', 'comment'])
        answer = next(row for row in rows if row['kind'] == 'answer')
        self.assertEqual(answer['task'], self.ids['tasks']['resume'])
        self.assertEqual(answer['prompt']['questions'][0]['question'], self.demo.QUESTION)

    def test_echo_set_the_reminder_it_speaks_of(self):
        from imprint import chat_store, schedule
        said = [message['content'] for message in chat_store.get_messages(self.ids['chat']) if message['role'] == 'assistant'][-1]
        entry = schedule.get(self.ids['reminder'])
        self.assertEqual((entry['kind'], entry['status']), ('reminder', 'scheduled'))
        self.assertIn(schedule._local(entry['due_at'], schedule.zone_for(entry['timezone'])).strftime('%A, %-d %B' if sys.platform != 'win32' else '%A, %#d %B'), said)

    def test_what_is_staged_names_no_path_command_or_part_of_istaryo(self):
        words = repr([self.demo._trail(), self.demo._hits(), self.demo._summary()['recent'], self.demo.QUESTION, self.demo.OPTIONS])
        self.assertIsNone(re.search(r'/home/|[A-Z]:\\|~/|qdrant|imprint|istaryo|\bnpm\b|\bgit\b', words, re.I))


if __name__ == '__main__':
    unittest.main()
