"""What the person's Stop on a Dispatched run ends, and what is recorded of it (T-3v522)."""

import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from imprint import agent_activity, agents_live, cli_tasks, processes, session_stops
from imprint.dispatch import dispatched, store

from test_dispatch_run import end, gone


class StopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / 'work'
        self.folder.mkdir()
        env = patch.dict(os.environ, {'IMPRINT_DATA_DIR': str(Path(temp.name) / 'data'), 'IMPRINT_WORKSPACE': 'default'})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('IMPRINT_DISPATCH_RUN', None)
        agent_activity.close()
        self.addCleanup(agent_activity.close)

    def client(self) -> subprocess.Popen:
        """A process of its own group in the shared folder, as a session's client is."""
        flags = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == 'win32' else {'start_new_session': True}
        proc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], cwd=self.folder, **flags)
        self.addCleanup(proc.wait)
        self.addCleanup(end, proc.pid)
        return proc

    def run_of(self, pid: int | None, *, identity: str | None = None, session: str = 'claude-1') -> dict:
        return store.add({'id': uuid.uuid4().hex[:8], 'workspace': 'default', 'task': 'T-aaaa1', 'title': 'Fix the cart', 'project': 'shop',
                          'client': 'claude-code', 'role': 'work', 'session': session, 'pid': pid, 'pid_started': identity,
                          'worktree': str(self.folder), 'started_at': time.time()})

    def test_stopping_one_of_two_sessions_in_a_folder_leaves_the_other_running(self):
        stopped, other = self.client(), self.client()
        run = self.run_of(stopped.pid, identity=processes.started(stopped.pid))
        beside = self.run_of(other.pid, identity=processes.started(other.pid), session='claude-2')

        result = session_stops.stop(run['id'])

        self.assertEqual(result['outcome'], 'stopped', result)
        self.assertTrue(gone(stopped.pid))
        self.assertIsNone(other.poll())
        self.assertEqual(result['run']['stop_reason'], 'was stopped by the person')
        self.assertIsNone(store.get(beside['id'])['stop_reason'])
        [kept] = session_stops.of_session('claude-1')
        self.assertEqual((kept['run'], kept['outcome'], kept['source']), (run['id'], 'stopped', None))
        self.assertEqual(session_stops.of_session('claude-2'), [])

    def test_a_run_that_ended_before_the_request_is_told_apart_from_one_it_stopped(self):
        proc = self.client()
        run = self.run_of(proc.pid, identity=processes.started(proc.pid))
        end(proc.pid)
        proc.wait()
        self.assertEqual(session_stops.stop(run['id'])['outcome'], 'already_ended')
        self.assertIsNone(store.get(run['id'])['stop_reason'])  # its own end is not the person's stop

        store.update(run['id'], ended_at=time.time(), outcome='review', detail='moved it to Review')
        again = session_stops.stop(run['id'], source='laptop')
        self.assertEqual((again['outcome'], again['detail']), ('already_ended', 'It had already ended: moved it to Review'))

    def test_a_process_that_may_be_another_ones_is_left_alone(self):
        proc = self.client()
        run = self.run_of(proc.pid)  # no identity: the pid may belong to another process now
        result = session_stops.stop(run['id'])
        self.assertEqual(result['outcome'], 'refused')
        self.assertIn('cannot tell', result['detail'])
        self.assertIsNone(proc.poll())
        self.assertIsNone(store.get(run['id'])['stop_reason'])

        starting = session_stops.stop(self.run_of(None)['id'])
        self.assertEqual((starting['outcome'], starting['detail']), ('refused', 'Its client is still starting. Try again in a moment'))

    def test_a_client_that_outlives_the_stop_is_a_failure_and_its_later_end_is_its_own(self):
        proc = self.client()
        run = self.run_of(proc.pid, identity=processes.started(proc.pid))
        with patch.object(dispatched, 'kill'), patch.object(session_stops, 'SETTLE', 0):
            result = session_stops.stop(run['id'], source='laptop')
        self.assertEqual(result['outcome'], 'failed')
        self.assertIsNone(store.get(run['id'])['stop_reason'])
        self.assertEqual([n['text'] for n in session_stops.notices('claude-1')],
                         ['Stop requested from laptop: the run still goes on (Its client still runs after being told to end)'])

        with patch.object(dispatched, 'kill', side_effect=PermissionError('not permitted')):
            self.assertEqual(session_stops.stop(run['id'])['detail'], 'It could not be stopped: not permitted')

    def test_an_unknown_run_is_an_error_and_records_nothing(self):
        with self.assertRaises(LookupError):
            session_stops.stop('nope')
        self.assertEqual(session_stops.of_session('claude-1'), [])

    def test_the_cli_fails_when_nothing_was_stopped(self):
        run = self.run_of(self.client().pid)
        said = io.StringIO()
        with redirect_stderr(said):
            self.assertEqual(cli_tasks.main(['dispatch', 'stop', run['id']]), 1)
        self.assertIn('was not stopped. Istaryo cannot tell', said.getvalue())

    def test_the_record_is_kept_for_a_limited_time(self):
        run = self.run_of(None)
        with patch.object(session_stops.time, 'time', return_value=time.time() - (session_stops.KEEP_DAYS + 1) * 86400):
            session_stops.record(run, session_stops.STOPPED, 'long ago')
        session_stops.record(run, session_stops.REFUSED, 'now', source='laptop')
        self.assertEqual([row['detail'] for row in session_stops.of_session('claude-1')], ['now'])


class ShownTests(unittest.TestCase):
    def test_a_card_names_the_children_and_an_earlier_release_names_none(self):
        run = {'id': 'run1', 'role': 'work'}
        self.assertEqual(session_stops.shown(run), {'run': 'run1', 'role': 'work', 'children': None})   # its session is not known yet
        child = {'id': 'k1', 'name': 'bellows', 'client': 'codex', 'task': None}
        with patch.object(session_stops, 'children', return_value=[child]):
            self.assertEqual(session_stops.remote_shown(session_stops.shown(run))['children'], [child])
        self.assertEqual(session_stops.remote_shown({'run': 'run1', 'role': 'work'}), {'run': 'run1', 'role': 'work'})
        self.assertEqual(session_stops.remote_shown({'run': 'run1', 'role': 3, 'children': ['x', {'id': 'k2', 'name': 7}]}),
                         {'run': 'run1', 'role': None, 'children': [{'id': 'k2', 'name': None, 'client': None, 'task': None}]})
        self.assertIsNone(session_stops.remote_shown('run1'))
        remote = agents_live._remote_agent({'id': 'a', 'state': 'working', 'dispatched': {'run': 5}, 'activity': {'since': 1.0}})
        self.assertIsNone(remote['dispatched'])


if __name__ == '__main__':
    unittest.main()
