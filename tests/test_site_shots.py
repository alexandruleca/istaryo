"""The website's screenshots come from a demo workspace of their own
(scripts/site-shots.py): it reaches no real data, and holds what the
pictures are meant to show. Taking them needs a browser and is not tested."""

import contextlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
import urllib.error
import urllib.request
from datetime import datetime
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
        self.assertEqual(set(given) & set(real), {'HOME', 'IMPRINT_DATA_DIR'})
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


@unittest.skipIf(os.name == 'nt', 'the pictures are taken on Linux')
class GuardTests(unittest.TestCase):
    def test_a_guarded_process_starts_reaches_and_changes_nothing_outside_its_folder(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as outside:
            kept = Path(outside) / 'kept'
            kept.write_text('mine', encoding='utf-8')
            tries = textwrap.dedent(f'''
                import importlib.util, multiprocessing.util, os, pathlib, shutil, signal, socket, sqlite3, subprocess, sys
                spec = importlib.util.spec_from_file_location('shots', {str(SCRIPTS / 'site-shots.py')!r})
                shots = importlib.util.module_from_spec(spec); spec.loader.exec_module(shots)
                folder, kept = pathlib.Path({folder!r}), pathlib.Path({str(kept)!r})
                (folder / 'link').symlink_to(kept.parent)
                (folder / 'mine' / 'deep').mkdir(parents=True)
                os.chdir(folder)  # as the server runs: a relative name must not count as inside for that
                shots.guard(folder)
                shutil.rmtree(folder / 'mine'); os.kill(os.getpid(), 0)
                (folder / 'a').write_text('x'); (folder / 'a').rename(folder / 'b'); sqlite3.connect(folder / 'db').close(); kept.read_text()
                for name, attempt in {{
                    'program': lambda: subprocess.run([sys.executable, '-c', '']), 'shell': lambda: os.system('true'),
                    'connection': lambda: socket.create_connection(('127.0.0.1', 6333), 1), 'lookup': lambda: socket.getaddrinfo('example.com', 443),
                    'write': lambda: kept.write_text('gone'), 'append': lambda: open(kept, 'a'), 'new file': lambda: open(kept.parent / 'new', 'x'),
                    'through a link': lambda: (folder / 'link' / 'new').write_text('x'), 'remove': kept.unlink, 'move away': lambda: kept.rename(folder / 'c'),
                    'move out': lambda: (folder / 'b').rename(kept), 'folder': lambda: (kept.parent / 'd').mkdir(), 'tree': lambda: shutil.rmtree(kept.parent),
                    'database': lambda: sqlite3.connect(kept.parent / 'db'),
                    'database address': lambda: sqlite3.connect('file:' + str(kept.parent / 'db'), uri=True),
                    'worker': lambda: multiprocessing.util.spawnv_passfds(b'/bin/true', [b'true'], []), 'signal': lambda: os.kill(os.getppid(), signal.SIGTERM),
                }}.items():
                    try:
                        attempt()
                    except OSError:
                        continue
                    sys.exit(f'{{name}} was allowed')
            ''')
            done = subprocess.run([sys.executable, '-c', tries], capture_output=True, text=True, timeout=60)
            self.assertEqual((done.returncode, done.stderr), (0, ''))
            self.assertEqual({path.name: path.read_text(encoding='utf-8') for path in Path(outside).iterdir()}, {'kept': 'mine'})

    def test_the_server_is_guarded_before_it_loads_the_app(self):
        shots = load('site-shots')
        with tempfile.TemporaryDirectory(prefix='istaryo-shots-') as folder, \
                patch.dict(os.environ, {'IMPRINT_DATA_DIR': str(Path(folder) / 'data')}), \
                patch.object(shots, 'guard', side_effect=InterruptedError) as guard, patch.dict(sys.modules, {'uvicorn': None, 'site_shots_demo': None}):
            with self.assertRaises(InterruptedError):  # not the import of the app, which would fail here
                shots.serve(1)
            guard.assert_called_once_with(Path(folder))

    def test_the_demos_server_answers_for_the_demo_alone_and_leaves_nothing_beside_it(self):
        shots = load('site-shots')
        port = shots._free_port()
        with tempfile.TemporaryDirectory(prefix='istaryo-shots-') as folder:
            server = shots.start(Path(folder), port, 'the-secret')
            self.addCleanup(shots.stop, server)

            def ask(path, method='GET'):
                request = urllib.request.Request(f'http://127.0.0.1:{port}/api/{path}', method=method, headers={'X-Imprint-Dashboard': 'the-secret'})
                try:
                    with urllib.request.urlopen(request, timeout=30) as answer:
                        return answer.status, json.load(answer)
                except urllib.error.HTTPError as error:
                    return error.code, json.load(error)
            board = ask('tasks/board')[1]
            self.assertIn('Resume an upload after the connection drops', [card['title'] for card in board['columns']['in_progress']])
            self.assertEqual(sorted(row['kind'] for row in ask('tasks/needs-you')[1]['rows']), ['answer', 'comment'])
            # Neither of these may look for the person's own programs or a newer release.
            self.assertEqual(ask('tasks/dispatch/refresh', 'POST')[0], 404)
            self.assertFalse(ask('update')[1]['update_available'])
            shots.stop(server)
            self.assertEqual([path.name for path in Path(folder).iterdir()], ['data'])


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
        request, tool, reply = chat_store.get_messages(self.ids['chat'])[-3:]
        self.assertEqual((request['role'], tool['role'], reply['role']), ('user', 'tool', 'assistant'))
        self.assertEqual(request['content'], 'Remind me an hour before.')
        self.assertEqual(tool['tool_name'], 'set_reminder')
        entry = schedule.get(self.ids['reminder'])
        self.assertEqual((entry['kind'], entry['status'], entry['created_by']), ('reminder', 'scheduled', 'voice'))
        due = schedule._local(entry['due_at'], schedule.zone_for(entry['timezone']))
        self.assertEqual(due.strftime('%H:%M'), '09:00')
        self.assertEqual(tool['tool_args'], {'message': entry['message'], 'at': f'{due:%Y-%m-%dT%H:%M}'})
        self.assertIn(f'Reminder "{entry["message"]}" set for', tool['content'])
        self.assertIn(entry['id'][:8], tool['content'])
        self.assertIn(f'{due:%A}, {due.day} {due:%B}, at 9:00', reply['content'])

    def test_what_is_staged_names_no_path_command_or_part_of_istaryo(self):
        words = repr([self.demo.CALL, self.demo._trail(), self.demo._hits(), self.demo._summary()['recent'], self.demo.QUESTION, self.demo.OPTIONS])
        self.assertIsNone(re.search(r'/home/|[A-Z]:\\|~/|qdrant|imprint|istaryo|\bnpm\b|\bgit\b', words, re.I))

    def test_ada_names_the_month_the_upload_decision_is_dated_in(self):
        # The review's retake: dated 61 days before a 25 January 2027 capture, the decision falls on
        # 25 November 2026, and Ada must name November rather than the October she used to hardcode.
        with patch('time.time', return_value=datetime(2027, 1, 25, 12, 0).timestamp()):
            trail, hits = self.demo._trail(), self.demo._hits()
        said = next(entry['text'] for entry in trail['entries'] if entry['id'] == 'a1')
        decision = next(hit for hit in hits['nodes'] if hit['id'] == 'decision')
        decided = datetime.fromtimestamp(decision['source_mtime'])
        self.assertEqual(decided.month, 11)
        self.assertIn(f'In {decided:%B}', said)


if __name__ == '__main__':
    unittest.main()
