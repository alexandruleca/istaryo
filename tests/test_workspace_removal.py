"""What deleting a workspace takes and what a wipe leaves (ADR 0703): its
chats with the files attached to them, what shared stores hold of it, and
stores another process has open (T-stetq). A refused unlink stands in for
Windows, where such a file stays. All of it on made-up data."""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from imprint import (agent_activity, browser_capture, chat_store, config, imprint_graph as kg, organize, project_associations,
                     remote_controllers, schedule, source_snapshots, sync_deletions, sync_pairs, usage_store, workspace_copies,
                     workspace_policy, workspace_removal)
from imprint.chat_attachments import Upload
from imprint.connectors import changes
from imprint.dispatch import mend_log, mending, stopgaps, store as dispatch_store

ROOT = Path(__file__).resolve().parents[1]
WORKSPACES = ('default', 'trial', 'trial-2', 'my-trial')
# Tables that go on naming a deleted workspace, and why.
KEPT = {
    'agent_activity.sqlite3': 'the history of this device\'s agents, and what they said they edit, which go by age',
    'dispatch.sqlite3': 'the history of the Dispatcher\'s runs, and folders it still has to clean up',
    'schedule.sqlite3': 'reminders and jobs belong to no workspace, and are the same on paired devices',
    'usage.sqlite3': 'token use is counted for the device',
}
KEPT_TABLES = {
    'agent_activity.sqlite3': {'agent_sessions', 'token_days', 'checkout_edits'},
    'dispatch.sqlite3': {'runs', 'base_ci', 'mend_flake_fixes', 'release_offers', 'mend_attempts', 'mend_log', 'mend_filed', 'stopgaps'},
    'schedule.sqlite3': {'entries'},
    'usage.sqlite3': {'conversations', 'increments', 'budgets'},
}


class RemovalCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        for item in (patch.dict(os.environ, {'IMPRINT_DATA_DIR': temp.name, 'IMPRINT_WORKSPACE': ''}),
                     patch.dict(kg._conns, clear=True), patch.dict(kg._files, clear=True),
                     patch.dict(chat_store._conns, clear=True), patch.dict(chat_store._files, clear=True)):
            item.start()
            self.addCleanup(item.stop)
        for close in (kg._close_all, chat_store._close_all, agent_activity.close):
            self.addCleanup(close)
        agent_activity.close()
        for name in WORKSPACES[1:]:
            config.register_workspace(name)

    def chat(self, workspace, words='what the client said'):
        """A chat with a file attached to its question, and the file."""
        sid = chat_store.create_session(workspace)
        info = {'id': 'a' * 32, 'name': 'notes.txt', 'kind': 'text', 'mime': 'text/plain', 'size': len(words)}
        chat_store.question(sid, workspace, [], words, [Upload(info, words.encode(), words)], retry=False, images=False)[1]()
        chat_store.append_message(sid, 'assistant', 'An answer', workspace=workspace)
        [kept] = [path for path in chat_store.places(workspace)[1].rglob('*') if path.is_file() and sid in path.parts]
        return sid, kept

    def run_step(self, *step):
        """A step as `istaryo` runs it: in a process of its own."""
        return subprocess.run([sys.executable, '-P', '-m', 'imprint.workspace_removal', *step], capture_output=True, text=True,
                              encoding='utf-8', env={**os.environ, 'PYTHONPATH': str(ROOT)})

    def named(self, name):
        """Files and folders of the data folder with ``name`` as the workspace's part."""
        return sorted(str(path.relative_to(self.data)) for path in self.data.rglob('*')
                      if re.search(rf'(?<![a-z0-9-]){name}(?![a-z0-9-])', path.name))

    def left(self):
        """What a delete left. On Windows that is, until the dashboard starts
        again, the emptied store this process has open."""
        if os.name == 'nt':
            chat_store._close_all()
            workspace_removal.finish()
        return self.named('trial')

    def in_use(self, *starts):
        """Files cannot be deleted while this holds, as on Windows."""
        unlink = Path.unlink

        def refuse(path, missing_ok=False):
            if path.name.startswith(starts) and path.exists():
                raise PermissionError(13, 'in use', str(path))
            unlink(path, missing_ok=missing_ok)
        return patch.object(Path, 'unlink', refuse)


class DeletedChatsTests(RemovalCase):
    def test_a_workspace_made_again_shows_no_chat_and_no_file_of_the_deleted_one(self):
        for name in WORKSPACES:
            self.chat(name, f'words of {name}')
        done = self.run_step('delete', 'trial')   # while this process holds connections, as the dashboard does
        self.assertEqual((done.returncode, done.stderr), (0, ''), done.stdout)
        self.assertIn('emptied chat_trial.sqlite3' if os.name == 'nt' else 'removed chat_trial.sqlite3', done.stdout)
        self.assertEqual(self.left(), [])
        config.register_workspace('trial')
        self.assertEqual(chat_store.list_sessions('trial'), [])
        self.assertEqual(self.named('trial'), ['chat_trial.sqlite3', 'chat_trial.sqlite3-shm', 'chat_trial.sqlite3-wal'])
        for name in ('default', 'trial-2', 'my-trial'):   # names that hold the deleted one's are other workspaces
            [session] = chat_store.list_sessions(name)
            self.assertEqual(chat_store.get_messages(session['id'], name)[0]['content'], f'words of {name}')
            self.assertEqual(len([path for path in chat_store.places(name)[1].rglob('*') if path.is_file()]), 1)

    def test_a_wipe_keeps_the_chats_and_drops_what_was_made_from_the_memories(self):
        sid, kept = self.chat('trial')
        with organize._db() as conn:
            for name in WORKSPACES:
                conn.execute('INSERT INTO passes VALUES (?, ?, ?)', (name, 'seen', 1.0))
        with project_associations._db() as conn:
            for name in WORKSPACES:
                conn.execute('INSERT INTO scans (workspace, origin, source) VALUES (?, ?, ?)', (name, 'here', 'notes/a.md'))
        done = self.run_step('wiped', 'trial')
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        self.assertEqual([session['id'] for session in chat_store.list_sessions('trial')], [sid])
        self.assertTrue(kept.exists())
        for store, table in ((organize, 'passes'), (project_associations, 'scans')):
            with store._db() as conn:
                left = {row[0] for row in conn.execute(f'SELECT workspace FROM {table}')}
            self.assertEqual(left, set(WORKSPACES) - {'trial'}, table)

    def test_wiping_everything_keeps_chats_and_leaves_no_folder_exclusion_or_pair_of_another_workspace(self):
        sid, kept = self.chat('trial')
        folders = {name: self.data / 'work' / name for name in WORKSPACES}
        peer = {'fingerprint': 'f' * 64, 'hostname': 'laptop'}
        from imprint import sync_ws
        for name, folder in folders.items():
            folder.mkdir(parents=True)
            workspace_policy.add_root(str(folder), name)
            workspace_policy.exclude(str(folder / 'private'), 'path', True, name)
            sync_pairs.save(sync_pairs.offer(name, peer, sync_ws.SyncPolicy(), name, sync_ws.parse_relay(None)))
        config.remove_workspace('my-trial')   # as an earlier release's wipe left it: off the list, its folders approved
        done = self.run_step('drop-others')
        self.assertEqual((done.returncode, done.stderr), (0, ''), done.stdout)
        self.assertIn('trial no longer syncs with laptop', done.stdout)
        self.assertEqual(workspace_policy.assigned_workspaces(), {'default'})
        self.assertEqual({pair['workspace'] for pair in sync_pairs.pairs() if pair['state'] == 'active'}, {'default'})
        (self.data / 'workspace.json').unlink()   # which `istaryo wipe --all` does next
        self.assertTrue(kept.exists())
        config.register_workspace('trial')
        self.assertEqual([session['id'] for session in chat_store.list_sessions('trial')], [sid])
        self.assertEqual(workspace_policy.roots('trial'), [])

    def test_an_unreadable_list_does_not_keep_wipe_all_from_dropping_what_is_approved(self):
        folder = self.data / 'work'
        folder.mkdir()
        workspace_policy.add_root(str(folder), 'trial')
        (self.data / 'workspace.json').write_text('x', encoding='utf-8')
        self.assertEqual(self.run_step('drop-others').returncode, 0)
        self.assertEqual(workspace_policy.assigned_workspaces(), set())

    def test_the_default_workspace_and_names_that_are_paths_are_refused(self):
        _, kept = self.chat('default')
        for name in ('default', '..', 'trial/../default', 'trial_2', '*', '', 'trial\n'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                workspace_removal.delete(name)
        self.assertTrue(kept.exists())
        self.assertNotEqual(self.run_step('delete', 'default').returncode, 0)

    def test_what_a_delete_takes_can_be_counted_without_making_a_store(self):
        self.assertEqual(workspace_removal.held('trial'), {'chats': 0, 'sessions': 0, 'running': None})
        self.assertEqual(self.named('trial'), [])
        self.chat('trial')
        self.assertEqual(json.loads(self.run_step('look', 'trial').stdout)['chats'], 1)
        chat_store._close_all()
        (self.data / 'chat_trial-2.sqlite3').write_text('not a database', encoding='utf-8')
        self.assertIsNone(workspace_removal.held('trial-2')['chats'])


class DashboardTests(RemovalCase):
    def test_the_dialogs_delete_is_not_asked_again_and_an_older_pages_deletes_nothing(self):
        from imprint.queue import build_command_args
        body = {'action': 'delete', 'name': 'trial'}
        self.assertEqual(build_command_args('workspace', {**body, 'force': True}), ['delete', 'trial', '--force'])
        self.assertEqual(build_command_args('workspace', body), ['delete', 'trial'])

    def test_the_dialog_is_told_what_goes(self):
        from dashboard_client import dashboard_client
        from imprint.api import _after_job, app
        self.chat('trial')
        api = dashboard_client(app)
        self.assertEqual(api.get('/api/workspace/held?workspace=trial').json(),
                         {'workspace': 'trial', 'chats': 1, 'sessions': 0, 'running': None})
        for name in ('', 'gone', '../trial'):
            self.assertEqual(api.get('/api/workspace/held', params={'workspace': name}).status_code, 404)
        self.assertEqual(self.run_step('delete', 'trial').returncode, 0)
        if os.name != 'nt':
            self.assertIn('trial', chat_store._conns)   # still open, and with it the deleted file's space
        with patch('imprint.api._reset_after_wipe'):
            _after_job('workspace', 'done')
        if os.name != 'nt':
            self.assertNotIn('trial', chat_store._conns)


class UnfinishedDeleteTests(RemovalCase):
    def test_a_file_that_stays_keeps_the_workspace_until_the_command_is_repeated(self):
        _, kept = self.chat('trial')
        with patch.object(shutil, 'rmtree', side_effect=PermissionError(13, 'in use')), patch.object(workspace_removal.time, 'sleep'):
            with self.assertRaises(PermissionError):
                workspace_removal.delete('trial')
        self.assertTrue(kept.exists())
        self.assertIn('trial', config.get_known_workspaces())
        workspace_removal.delete('trial')
        self.assertFalse(kept.exists())
        self.assertNotIn('trial', config.get_known_workspaces())
        self.assertEqual(self.left(), [])

    def test_a_file_that_stays_once_the_name_is_gone_puts_the_workspace_back(self):
        """A reply that began before the delete saves a chat while it runs."""
        remove, calls = config.remove_workspace, []

        def remove_and_write(name):
            store, _ = chat_store.places(name)
            store.write_bytes(b'late')
            remove(name)
            calls.append(name)
        with patch.object(config, 'remove_workspace', remove_and_write), patch.object(sqlite3, 'connect', side_effect=sqlite3.OperationalError('locked')), \
                self.in_use('chat_'), self.assertRaises(RuntimeError), patch.object(workspace_policy, 'remove_workspace'):
            workspace_removal.delete('trial')
        self.assertEqual(calls, ['trial'])
        self.assertIn('trial', config.get_known_workspaces())

    def test_what_was_still_written_while_it_ran_goes_with_it(self):
        remove = config.remove_workspace

        def write_and_remove(name):
            self.chat(name)   # the workspace is still listed, and its files are gone already
            remove(name)
        with patch.object(config, 'remove_workspace', write_and_remove):
            workspace_removal.delete('trial')
        self.assertEqual(self.left(), [])

    def test_a_failed_step_says_why_and_does_not_end_well(self):
        self.chat('trial')
        with sqlite3.connect(self.data / 'workspace-policy.sqlite3') as conn:
            conn.execute('CREATE TABLE roots (x)')   # a store that cannot be read
        conn.close()
        done = self.run_step('delete', 'trial')
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn('Traceback', done.stderr)
        self.assertIn('trial', config.get_known_workspaces())

    def test_an_open_store_is_emptied_at_once_and_deleted_at_the_next_start(self):
        kg.add('api', 'uses', 'redis', workspace='trial')
        self.chat('trial', 'a private question')
        with self.in_use('imprint_graph_', 'chat_'):
            said = workspace_removal.delete('trial')
            self.assertIn('emptied imprint_graph_trial.sqlite3, chat_trial.sqlite3, which Istaryo has open; the dashboard deletes them '
                          'when it next starts', said)
            workspace_removal.finish()  # still open somewhere: kept for the start after this one
            self.assertTrue(config.graph_db_path('trial').exists())
            self.assertTrue(chat_store.places('trial')[0].exists())
        self.assertEqual(kg.query(subject='api', workspace='trial'), [])  # the connection that held it
        self.assertEqual(chat_store.list_sessions('trial'), [])
        left = b''.join(path.read_bytes() for path in self.data.glob('*_trial.*') if path.is_file())
        for words in (b'redis', b'a private question', b'An answer'):
            self.assertNotIn(words, left)
        kg._close_all()
        chat_store._close_all()
        workspace_removal.finish()
        self.assertEqual(self.named('trial'), [])
        self.assertFalse((self.data / 'removed-workspaces.json').exists())

    def test_a_workspace_made_again_keeps_its_new_facts_and_chats(self):
        kg.add('api', 'uses', 'redis', workspace='trial')
        self.chat('trial')
        with self.in_use('imprint_graph_', 'chat_'):
            workspace_removal.delete('trial')
        config.register_workspace('trial')
        self.assertEqual(chat_store.list_sessions('trial'), [])
        kg.add('web', 'uses', 'sqlite', workspace='trial')
        sid = chat_store.create_session('trial')
        workspace_removal.finish()
        self.assertEqual([fact['object'] for fact in kg.query(subject='web', workspace='trial')], ['sqlite'])
        self.assertEqual([session['id'] for session in chat_store.list_sessions('trial')], [sid])
        self.assertFalse((self.data / 'removed-workspaces.json').exists())

    def test_only_the_noted_workspaces_own_stores_are_deleted(self):
        kg.add('a', 'b', 'c', workspace='default')
        kg.add('a', 'b', 'c', workspace='trial')
        (self.data / 'removed-workspaces.json').write_text(
            '{"trial": ["imprint_graph.sqlite3", "../x.sqlite3"], "../up": ["x"], "default": ["imprint_graph.sqlite3"]}',
            encoding='utf-8')
        config.remove_workspace('trial')
        workspace_removal.finish()
        self.assertTrue(config.graph_db_path('default').exists())
        self.assertTrue(config.graph_db_path('trial').exists())

    @unittest.skipIf(os.name == 'nt', 'Windows does not delete an open file')
    def test_facts_go_to_the_new_file_after_the_old_one_was_deleted(self):
        """The dashboard holds a connection to the store a command deleted."""
        kg.add('api', 'uses', 'redis', workspace='trial')
        facts = config.graph_db_path('trial')
        for suffix in ('', '-shm', '-wal'):
            Path(f'{facts}{suffix}').unlink(missing_ok=True)
        with closing(sqlite3.connect(str(facts))) as other:  # another process makes the workspace again
            other.execute('PRAGMA journal_mode=WAL')
            other.execute('CREATE TABLE kept (x)')
            other.commit()
            kg.add('web', 'uses', 'sqlite', workspace='trial')
            self.assertEqual(other.execute('SELECT count(*) FROM facts').fetchone()[0], 1)
            self.assertEqual(other.execute('SELECT count(*) FROM kept').fetchone()[0], 0)


class EveryStoreTests(RemovalCase):
    """A store that begins to keep something for a workspace fails here until
    a delete takes it, or KEPT says why it stays."""

    def test_every_file_named_after_a_workspace_goes_with_it(self):
        pattern = re.compile(r"""f(['"])([A-Za-z][\w.-]*[_-])\{(?:ws|workspace|config\.get_active_workspace\(\))\}(\.\w+)?\1""")
        found = {f'{match[2]}trial{match[3] or ""}' for path in (ROOT / 'imprint').rglob('*.py') if 'ui' not in path.parts
                 for match in pattern.finditer(path.read_text(encoding='utf-8'))}
        others = {'memories_trial',   # the collection, which the command deletes
                  'dashboard-summary-trial', 'mend-ci-trial', 'mend-waiting-trial'}   # names of threads
        files = {path.name for path in [*workspace_removal.stores('trial'), *workspace_removal._others('trial')]}
        self.assertEqual(found - others, files - {'chat_trial.attachments', 'trial'})
        self.assertGreater(len(found), 8)
        for name in WORKSPACES[1:]:
            for path in [*workspace_removal.stores(name), *workspace_removal._others(name)]:
                if path.suffix == '.attachments' or path.parent.name == 'artifacts':
                    path.mkdir(parents=True)
                    (path / 'file').write_text('x', encoding='utf-8')
                else:
                    path.write_bytes(b'')
        count = len(self.named('trial-2'))
        workspace_removal.delete('trial')
        self.assertEqual(self.named('trial'), [])
        self.assertEqual((len(self.named('trial-2')), len(self.named('my-trial'))), (count, count))

    def test_no_shared_store_names_a_deleted_workspace_but_the_histories(self):
        for make in (organize._db, project_associations._db, source_snapshots._db, sync_deletions._db, workspace_policy._db,
                     workspace_copies._db, changes._db, browser_capture._db, remote_controllers.connection, usage_store.writing, schedule._db,
                     agent_activity.connection):
            with make():
                pass
        with closing(dispatch_store._connect()) as conn:
            for ensure in (mending._ensure_tables, mend_log._ensure, stopgaps._ensure):
                ensure(conn)
            conn.commit()
        agent_activity.close()
        filled = self.fill()
        self.assertGreater(len(filled), 30)
        workspace_removal.delete('trial')
        agent_activity.close()
        for database, table, columns in filled:
            with closing(sqlite3.connect(self.data / database)) as conn:
                left = {name for column in columns for (value,) in conn.execute(f'SELECT {column} FROM {table}')
                        for name in ([value] if not str(value).startswith('[') else json.loads(value))}
            kept = table in KEPT_TABLES.get(database, ())
            self.assertEqual(left, set(WORKSPACES) - (set() if kept else {'trial'}),
                             f'{table} in {database}: {KEPT[database] if kept else "goes with the workspace"}')

    def fill(self):
        """One row for each workspace in every table that has a column for it."""
        filled = []
        for database in sorted(self.data.glob('*.sqlite3')):
            with closing(sqlite3.connect(database)) as conn:
                conn.execute('PRAGMA foreign_keys=OFF')
                conn.execute('PRAGMA ignore_check_constraints=ON')
                for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                    columns = [(row[1], (row[2] or '').upper()) for row in conn.execute(f'PRAGMA table_info({table})')]
                    names = [name for name, _ in columns if name in ('workspace', 'workspaces', 'origin' if table == 'copies' else 'workspace')]
                    if not names:
                        continue
                    for number, workspace in enumerate(WORKSPACES, 1):
                        values = [json.dumps([workspace]) if name == 'workspaces' else workspace if name in names
                                  else number if kind in ('REAL', 'INTEGER') else f'{number:032x}' if name == 'id'
                                  else f'{workspace}-{name}' for name, kind in columns]
                        conn.execute(f"INSERT INTO {table} VALUES ({', '.join('?' * len(values))})", values)
                    filled.append((database.name, table, names))
                conn.commit()
        return filled


class WritingAfterwardsTests(RemovalCase):
    def test_a_reply_still_being_written_makes_no_chat_again(self):
        sid, _ = self.chat('trial')

        def events():
            yield {'type': 'token', 'text': 'Half an'}
            self.assertEqual(self.run_step('delete', 'trial').returncode, 0)
            yield {'type': 'assistant_message', 'text': 'Half an answer'}
        with self.assertRaises((chat_store.WorkspaceGone, sqlite3.IntegrityError)):
            list(chat_store.recorded(sid, events(), 'trial'))
        self.assertEqual(self.left(), [])

    def test_a_reply_is_not_written_to_a_new_workspace_of_that_name(self):
        sid, _ = self.chat('trial')
        workspace_removal.delete('trial')
        config.register_workspace('trial')
        with self.assertRaises(sqlite3.IntegrityError):
            chat_store.append_message(sid, 'assistant', 'late', workspace='trial')
        chat_store.set_summary(sid, 'late', 1, workspace='trial')
        self.assertEqual(chat_store.list_sessions('trial'), [])
        info = {'id': 'b' * 32, 'name': 'late.txt', 'kind': 'text', 'mime': 'text/plain', 'size': 4}
        with self.assertRaises(sqlite3.IntegrityError):
            chat_store.question(sid, 'trial', [], 'late', [Upload(info, b'late', 'late')], retry=False, images=False)[1]()
        self.assertFalse(chat_store.places('trial')[1].exists())
        with closing(sqlite3.connect(chat_store.places('trial')[0], timeout=0)) as other:   # no write was left open
            other.execute('BEGIN IMMEDIATE')

    def test_no_chat_begins_in_a_deleted_workspace(self):
        workspace_removal.delete('trial')
        with self.assertRaises(chat_store.WorkspaceGone):
            chat_store.create_session('trial')
        self.assertEqual(self.named('trial'), [])

    def test_a_chat_that_begins_as_its_workspace_leaves_the_list_is_taken_back(self):
        chat_store.list_sessions('trial')   # its store is there
        with patch.object(config, 'has_workspace', return_value=False), self.assertRaises(chat_store.WorkspaceGone):
            chat_store.create_session('trial')
        self.assertEqual(chat_store.list_sessions('trial'), [])


if __name__ == '__main__':
    unittest.main()
