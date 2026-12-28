"""The Board a page read stays in memory until an event changes it, and the
dashboard's lists send cards instead of whole Tasks (ADR 0677)."""
import copy
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import agent_activity, config, tasks
from imprint.page_reading import page_reading
from imprint.tasks import store
from imprint.tasks.generations import generations
from dashboard_client import dashboard_client

AGENT = tasks.agent('conversation:c1', name='grimforge', client='claude-code')


class KeptBoardTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        for patcher in (patch.object(config, 'get_data_dir', return_value=self.data),
                        patch.object(tasks.actors, '_device', return_value='device-a'),
                        patch.dict(os.environ, {'IMPRINT_WORKSPACE': ''})):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop('IMPRINT_DISPATCH_RUN', None)
        agent_activity.close()  # the dashboard's routes open it here, and Windows deletes no open file
        self.addCleanup(agent_activity.close)
        store._kept.clear()
        self.addCleanup(store._kept.clear)
        self.addCleanup(store.keep_boards, False)
        self.reads = []
        real = store._states

        def states(conn):
            self.reads.append(threading.get_ident())
            return real(conn)
        patcher = patch('imprint.tasks.view._states', states)
        patcher.start()
        self.addCleanup(patcher.stop)

    def create(self, title='Fix the total', **fields):
        return tasks.create(title, project='shop', actor=AGENT, **fields)

    def page(self):
        with page_reading():
            return tasks.listing()

    def test_an_unchanged_board_is_read_once_for_every_page(self):
        made = self.create()
        self.reads.clear()
        first, second = self.page(), self.page()
        self.assertEqual([t['id'] for t in first], [made['id']])
        self.assertEqual(first, second)
        self.assertEqual(len(self.reads), 1)

    def test_a_change_is_seen_by_the_next_page(self):
        made = self.create()
        self.page()
        tasks.edit(made['id'], title='Fix the tax', actor=AGENT)
        self.assertEqual([t['title'] for t in self.page()], ['Fix the tax'])
        self.create('Another')
        self.assertEqual(len(self.page()), 2)

    def test_a_change_inside_a_page_is_seen_by_what_is_read_after_it(self):
        made = self.create()
        with page_reading():
            tasks.listing()
            tasks.edit(made['id'], title='Fix the tax', actor=AGENT)
            self.assertEqual([t['title'] for t in tasks.listing()], ['Fix the tax'])

    def test_a_change_by_another_process_is_seen_by_the_next_page(self):
        made = self.create()
        self.page()
        code = ('import sys; from pathlib import Path; from unittest.mock import patch\n'
                'from imprint import config, tasks\n'
                'with patch.object(config, "get_data_dir", return_value=Path(sys.argv[1])):\n'
                '    tasks.edit(sys.argv[2], title="From elsewhere", actor=tasks.agent("conversation:z", name="other", client="codex"))\n')
        subprocess.run([sys.executable, '-c', code, str(self.data), made['id']], check=True, timeout=120,
                       cwd=Path(__file__).resolve().parents[1], env={**os.environ, 'IMPRINT_DATA_DIR': str(self.data)})
        self.assertEqual([t['title'] for t in self.page()], ['From elsewhere'])

    def test_another_store_at_the_same_place_is_read_again(self):
        self.create('Kept before')
        self.page()
        aside = self.data / 'aside'
        aside.mkdir()
        for file in self.data.glob('tasks.sqlite3*'):
            shutil.move(file, aside / file.name)
        self.create('From a backup')
        self.assertEqual([t['title'] for t in self.page()], ['From a backup'])

    def test_a_reader_outside_a_page_keeps_nothing(self):
        self.create()
        self.reads.clear()
        tasks.listing()
        tasks.listing()
        self.assertEqual(len(self.reads), 2)
        self.assertEqual(dict(store._kept), {})

    def test_the_dashboard_server_keeps_it_for_its_background_threads_too(self):
        """Whether 154 finished Tasks have landed was asked of the whole Board, read from the disk for each."""
        from imprint import landing
        ended = []
        for number in range(5):
            made = self.create(f'Task {number}', status='ready', acceptance=['It holds'])
            tasks.claim(made['id'], actor=AGENT)
            tasks.checkpoint(made['id'], 'Built', branch=f'task/{number}', commit=f'{number}' * 40, actor=AGENT)
            tasks.move(made['id'], 'review', actor=AGENT)
            tasks.move(made['id'], 'done')
            ended.append(made['id'])
        store.keep_boards()
        self.reads.clear()
        with patch.object(landing.folders, 'resolve', return_value={'ok': False}):
            found = landing._refresh('default', memo=None, fresh_ok=False, reuse=True, budget=None)
        self.assertEqual(set(found), set(ended))
        self.assertEqual(len(self.reads), 1)
        tasks.edit(ended[0], title='Renamed', actor=tasks.USER)
        self.assertIn('Renamed', [t['title'] for t in tasks.listing()])

    def test_a_change_in_progress_never_reads_or_fills_what_is_kept(self):
        made = self.create()
        store.keep_boards()
        tasks.listing()
        [(mark, _)] = store._kept.values()
        with self.assertRaises(RuntimeError), store._writing(None) as conn:
            uid = store._uid(conn, made['id'])
            store._append(conn, uid, 'edited', {'title': 'Never saved'}, tasks.actors._actor(AGENT))
            store._project(conn, uid)
            self.assertIn('Never saved', [state['title'] for state in tasks.view._view(conn).by_uid.values()])
            raise RuntimeError('given up')
        self.assertEqual([t['title'] for t in tasks.listing()], ['Fix the total'])
        self.assertEqual([kept[0] for kept in store._kept.values()], [mark])

    def test_a_reading_that_fails_is_tried_again(self):
        self.create()
        with patch('imprint.tasks.view._states', side_effect=OSError('disk')), self.assertRaisesRegex(OSError, 'disk'):
            self.page()
        self.assertEqual(len(self.page()), 1)

    def test_pages_that_ask_at_once_wait_for_one_reading(self):
        self.create()
        self.page()
        store._kept.clear()
        self.reads.clear()
        started, go, found = threading.Event(), threading.Event(), []
        real = store._states

        def slow(conn):
            self.reads.append(1)
            started.set()
            go.wait(10)
            return real(conn)
        with patch('imprint.tasks.view._states', slow):
            threads = [threading.Thread(target=lambda: found.append(self.page())) for _ in range(4)]
            threads[0].start()
            self.assertTrue(started.wait(10))
            for thread in threads[1:]:
                thread.start()
            go.set()
            for thread in threads:
                thread.join(20)
        self.assertEqual(len(self.reads), 1)
        self.assertEqual([len(board) for board in found], [1] * 4)

    def test_it_keeps_only_so_many_boards(self):
        with patch.object(store, '_KEPT_BOARDS', 2):
            for workspace in ('default', 'one', 'two'):
                config.register_workspace(workspace)
                tasks.create('Task', project='shop', actor=AGENT, workspace=workspace)
                with page_reading():
                    tasks.listing(workspace=workspace)
        self.assertEqual(len(store._kept), 2)

    def test_no_page_changes_what_is_kept(self):
        """Every page shares the kept states, so one that changed them in place would show in all others."""
        from imprint.api import app
        api = dashboard_client(app)
        feature = self.create('Checkout', kind='feature')
        blocker = self.create('Blocker', status='ready', feature=feature['id'], acceptance=['It holds'])
        waiting = self.create('Waiting', status='ready', feature=feature['id'], blockers=[blocker['id']], tags=['cart'],
                              acceptance=['Tax included'])
        tasks.claim(blocker['id'], actor=AGENT)
        tasks.comment(blocker['id'], 'Look at this', to=['user'], actor=AGENT)
        tasks.checkpoint(blocker['id'], 'Half way', next_step='The rest', actor=AGENT)
        tasks.block(waiting['id'], 'Which one?', actor=AGENT, options=['A', 'B'], recommendation='A', category='decision')
        with page_reading():
            tasks.listing()
            generations()
        [(_, answers)] = store._kept.values()
        kept = {name: reading.result() for name, reading in answers.items()}
        self.assertLessEqual({'states', 'generations'}, set(kept))
        before = copy.deepcopy(kept)
        with store._reading(None) as conn:
            before['states'] = store._states(conn)  # as they stand in the store, before any page
        for path in ('board', 'board?archived=true', 'features?archived=true', 'progress', 'inbox', 'needs-you', 'found?text=tax',
                     'decisions', 'stats', 'mend-log', 'dispatch', blocker['id'], waiting['id'], feature['id']):
            response = api.get(f'/api/tasks/{path}')
            self.assertEqual(response.status_code, 200, f'{path}: {response.text[:300]}')
        [(_, now)] = store._kept.values()
        self.assertIs(now['states'], answers['states'])  # nothing was read again meanwhile
        self.assertEqual({name: now[name].result() for name in before}, before)

    def test_the_boards_lists_send_cards_and_the_drawer_everything(self):
        from imprint.api import app
        api = dashboard_client(app)
        feature = self.create('Checkout', kind='feature', description='Pay in one step')
        self.create('Open', description='Reads the cart', acceptance=['Tax included'], feature=feature['id'])
        done = self.create('Finished', description='Writes the parquet file', acceptance=['Rounds half up'],
                           feature=feature['id'], status='ready')
        tasks.claim(done['id'], actor=AGENT)
        tasks.comment(done['id'], 'A long talk', actor=AGENT)
        with patch.object(tasks.feature_branches, 'enabled', return_value=False):  # its commit is not on a shared branch
            tasks.checkpoint(done['id'], 'All of it', branch='task/x', commit='a' * 40, actor=AGENT)
        tasks.move(done['id'], 'review', actor=AGENT)
        self.assertEqual(api.post(f"/api/tasks/{done['id']}/move", json={'status': 'done'}).status_code, 200)

        columns = api.get('/api/tasks/board').json()['columns']
        [shown], [ended] = columns['backlog'], columns['done']
        self.assertEqual((shown['description'], shown['acceptance']), ('Reads the cart', ['Tax included']))
        self.assertEqual(ended['comment_count'], 1)
        for key in ('description', 'acceptance', 'comments', 'last_checkpoint', 'worked_by'):
            self.assertNotIn(key, ended)
        [entry] = api.get('/api/tasks/features?archived=true').json()['features']
        self.assertEqual(entry['feature']['description'], 'Pay in one step')
        [row] = [task for task in entry['tasks'] if task['id'] == done['id']]
        self.assertEqual(row['last_checkpoint'], {'commit': 'a' * 40})
        whole = api.get(f"/api/tasks/{done['id']}").json()['task']
        self.assertEqual((whole['description'], whole['last_checkpoint']['text']), ('Writes the parquet file', 'All of it'))

        def found(text):
            return api.get('/api/tasks/found', params={'text': text}).json()['ids']
        self.assertEqual(found('parquet'), [done['id']])
        self.assertEqual(found('half up'), [done['id']])
        self.assertEqual((found('cart'), found(' ')), ([], []))  # an open Task's card has its text; nothing asked, nothing found

    def test_the_persons_inbox_holds_only_what_names_them(self):
        made = self.create()
        for to, text in ((['user'], 'For you'), (['codex'], 'For codex'), (['codex'], 'He said "user"'), (['codex', 'user'], 'Both')):
            tasks.comment(made['id'], text, to=to, actor=AGENT)
        with page_reading():
            found = tasks.user_inbox(mark=False)
        self.assertEqual([item['text'] for item in found], ['For you', 'Both'])
        self.assertEqual(len(tasks.user_inbox(mark=True)), 2)
        with page_reading():
            self.assertEqual(tasks.user_inbox(mark=False), [])


if __name__ == '__main__':
    unittest.main()
