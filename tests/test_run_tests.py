"""scripts/run-tests.py: the suite in parallel workers (ADR 0333)."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

from emulation import slack

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts' / 'run-tests.py'
spec = importlib.util.spec_from_file_location('run_tests', SCRIPT)
run_tests = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_tests)


class PackTests(unittest.TestCase):
    def test_every_module_goes_to_one_worker_and_the_loads_even_out(self):
        durations = {'test_a': 60, 'test_b': 50, 'test_c': 40, 'test_d': 30, 'test_e': 20, 'test_f': 10}
        groups = run_tests.pack(sorted(durations), durations, 3)
        self.assertEqual(sorted(m for group in groups for m in group), sorted(durations))
        self.assertEqual(sorted(sum(durations[m] for m in group) for group in groups), [70, 70, 70])
        self.assertTrue(all(group == sorted(group) for group in groups))

    def test_a_module_without_a_recorded_duration_counts_as_the_median_one(self):
        groups = run_tests.pack(['test_new', 'test_slow', 'test_mid', 'test_fast'],
                                {'test_slow': 90, 'test_mid': 10, 'test_fast': 2}, 2)
        self.assertIn(['test_slow'], groups)
        self.assertIn(['test_fast', 'test_mid', 'test_new'], groups)

    def test_never_more_workers_than_modules(self):
        self.assertEqual(run_tests.pack(['test_only'], {}, 8), [['test_only']])


class DurationsTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.general, self.windows = self.folder / 'test-durations.json', self.folder / 'test-durations-windows.json'
        self.enterContext(patch.object(run_tests, 'DURATIONS', self.general))
        self.general.write_text('{"test_git": 10, "test_text": 9}', encoding='utf-8')
        self.windows.write_text('{"test_git": 130, "test_text": 12}', encoding='utf-8')

    def test_windows_is_packed_by_durations_of_its_own(self):
        self.assertEqual(run_tests.recorded_durations('win32'), {'test_git': 130, 'test_text': 12})
        self.assertEqual(run_tests.recorded_durations('linux'), {'test_git': 10, 'test_text': 9})
        self.assertEqual(run_tests.recorded_durations('darwin'), run_tests.recorded_durations('linux'))

    def test_the_durations_a_ci_jobs_log_lists_are_recorded_for_its_platform(self):
        log = self.folder / 'job.log'
        log.write_text('2026-12-29T10:00:00.1Z Ran 3 tests in 2 workers\n'
                       '2026-12-29T10:00:00.2Z ##[group]Seconds of each module on win32\n'
                       '2026-12-29T10:00:00.3Z Seconds of each module on win32: {"test_git": 140.5, "test_new": 3.0}\n',
                       encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_tests.record_log(log), 0)
        self.assertEqual(json.loads(self.windows.read_text(encoding='utf-8')), {'test_git': 140.5, 'test_new': 3.0, 'test_text': 12})
        self.assertEqual(json.loads(self.general.read_text(encoding='utf-8')), {'test_git': 10, 'test_text': 9})

    def test_a_log_without_durations_changes_nothing(self):
        log = self.folder / 'job.log'
        log.write_text('cut off', encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(run_tests.record_log(log), 1)
        self.assertIn('lists no durations', said.getvalue())
        self.assertEqual(run_tests.recorded_durations('win32'), {'test_git': 130, 'test_text': 12})


class RunTests(unittest.TestCase):
    def setUp(self):
        self.start = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def module(self, name: str, body: str) -> None:
        (self.start / f'{name}.py').write_text('import unittest\n\n\nclass Case(unittest.TestCase):\n'
                                               + textwrap.indent(textwrap.dedent(body), '    '), encoding='utf-8')

    def run_suite(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), '--start-dir', str(self.start), *args],
                              capture_output=True, encoding='utf-8', errors='replace', timeout=120,
                              env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})

    def test_a_failing_module_fails_the_run_and_its_worker_shows_why(self):
        self.module('test_good', 'def test_fine(self):\n    pass\n')
        self.module('test_bad', "def test_broken(self):\n    self.assertEqual(1, 2, 'the broken one')\n")
        done = self.run_suite('-j', '2')
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn('the broken one', done.stdout)
        self.assertIn('Ran 2 tests in 2 workers', done.stdout)
        self.assertIn('failures=1', done.stdout)

    def test_passing_modules_pass_the_run(self):
        # A worker imports the repository's packages, as `python -m unittest` run from it does.
        self.module('test_one', 'def test_fine(self):\n    import imprint\n')
        self.module('test_two', "@unittest.skip('later')\ndef test_skipped(self):\n    pass\n")
        done = self.run_suite('-j', '2', '-v')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('test_fine', done.stdout)
        self.assertIn('skipped=1', done.stdout)

    def test_a_worker_tries_neither_the_model_hub_nor_onnx_telemetry(self):
        self.module('test_env', '''
            def test_offline(self):
                import os
                self.assertEqual(os.environ.get('HF_HUB_OFFLINE'), '1')
                self.assertEqual(os.environ.get('ORT_DISABLE_TELEMETRY'), '1')
        ''')
        with patch.dict(os.environ):
            os.environ.pop('ORT_DISABLE_TELEMETRY', None)
            done = self.run_suite()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_a_worker_does_not_know_the_agent_session_the_suite_is_run_from(self):
        self.module('test_session', '''
            def test_unknown(self):
                import os
                self.assertEqual({name for name in os.environ if name.startswith(('CLAUDE', 'CODEX', 'IMPRINT_'))},
                                 {'IMPRINT_TEST_KEPT'})
        ''')
        others = {name: value for name, value in os.environ.items() if not name.startswith('IMPRINT_')}
        session = {'CLAUDE_CODE_SESSION_ID': 'one', 'CLAUDECODE': '1', 'CODEX_THREAD_ID': 'two',
                   'IMPRINT_DISPATCH_RUN': 'three', 'IMPRINT_HOSTED_SESSION': 'four'}
        with patch.dict(os.environ, {**others, **session, 'IMPRINT_TEST_KEPT': '1'}, clear=True):
            done = self.run_suite()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    @unittest.skipUnless(sys.platform == 'linux', 'reads /proc; Windows fails such a test by itself')
    def test_a_file_left_open_in_a_temporary_folder_fails_its_test_as_on_windows(self):
        self.module('test_open', """
            def folder(self, **options):
                import pathlib, tempfile
                return pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(**options)))

            def test_left_open(self):
                Case.kept = open(self.folder() / 'store.sqlite3', 'w', encoding='utf-8')

            def test_closed(self):
                with open(self.folder() / 'closed.txt', 'w', encoding='utf-8'):
                    pass

            def test_whose_folder_ignores_errors(self):
                Case.ignored = open(self.folder(ignore_cleanup_errors=True) / 'ignored.txt', 'w', encoding='utf-8')

            def test_open_for_a_moment(self):
                import threading
                held = open(self.folder() / 'moment.txt', 'w', encoding='utf-8')
                closing = threading.Timer(0.3, held.close)
                closing.start()
        """)
        done = self.run_suite()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn('ERROR: test_left_open', done.stdout)
        self.assertIn('fails on Windows: store.sqlite3', done.stdout)
        self.assertIn('Ran 4 tests in 1 workers', done.stdout)
        self.assertIn('errors=1', done.stdout)

    @unittest.skipUnless(sys.platform == 'linux', 'reads /proc; Windows fails such a test by itself')
    def test_an_activity_store_left_open_is_found_although_an_earlier_test_had_it_open(self):
        body = '''
            def test_store(self):
                import os, tempfile
                from unittest.mock import patch
                from imprint import agent_activity
                folder = self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors={ignore}))
                with patch.dict(os.environ, IMPRINT_DATA_DIR=folder), agent_activity.connection():
                    pass
        '''
        self.module('test_1_hides', body.format(ignore=True))
        self.module('test_2_leaves', body.format(ignore=False))
        done = self.run_suite('-j', '1')
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn('ERROR: test_store (test_2_leaves', done.stdout)
        self.assertIn('fails on Windows: agent_activity.sqlite3', done.stdout)
        self.assertIn('errors=1', done.stdout)

    def test_output_the_console_cannot_show_is_escaped_not_fatal(self):
        # On Windows the console was cp1252 and a worker's output crashed the runner (2026-12-02).
        self.module('test_arrows', "def test_prints(self):\n    print('learn: reading \u2192 1/1 \u00b7 done')\n")
        done = subprocess.run([sys.executable, str(SCRIPT), '--start-dir', str(self.start), '-v'], capture_output=True,
                              timeout=120, env={**os.environ, 'PYTHONIOENCODING': 'ascii'})
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(b'learn: reading \\u2192 1/1 \\xb7 done', done.stdout)

    def test_a_hung_worker_prints_its_stacks_and_fails(self):
        self.module('test_hangs', 'def test_waits(self):\n    import time\n    time.sleep(60)\n')
        done = self.run_suite('--timeout', '2')
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn('Timeout', done.stdout)
        self.assertIn('test_waits', done.stdout)
        self.assertIn('ended before its report', done.stdout)

    def test_a_cut_worker_still_shows_the_problems_it_had_found(self):
        self.module('test_1_fails', """
            def test_broken(self):
                import io
                from unittest.mock import patch
                self.enterContext(patch('sys.stdout', io.StringIO()))
                raise RuntimeError('found before the cut')

            def test_parts(self):
                for part in range(3):
                    with self.subTest(part=part):
                        self.assertNotEqual(part, 1, 'one part of three')
        """)
        self.module('test_2_hangs', 'def test_waits(self):\n    import time\n    time.sleep(60)\n')
        self.module('test_3_waits', 'def test_never_reached(self):\n    pass\n')
        done = self.run_suite('-j', '1', '--timeout', str(slack(3)))
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn('1 of its 3 modules done; not finished: test_2_hangs test_3_waits', done.stdout)
        self.assertIn('ERROR: test_broken (test_1_fails', done.stdout)
        self.assertIn('RuntimeError: found before the cut', done.stdout)
        self.assertIn('one part of three', done.stdout)
        self.assertIn('failures=1 errors=1', done.stdout)
        self.assertNotIn(run_tests.MARK, done.stdout)

    def test_a_github_job_lists_every_modules_duration_for_the_next_packing(self):
        self.module('test_one', 'def test_fine(self):\n    pass\n')
        self.module('test_two', 'def test_fine(self):\n    pass\n')
        with patch.dict(os.environ, GITHUB_ACTIONS='true'):
            done = self.run_suite('-j', '2')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        [line] = [line for line in done.stdout.splitlines() if line.startswith(f'{run_tests.SECONDS_OF}{sys.platform}: ')]
        self.assertEqual(set(json.loads(line.split(': ', 1)[1])), {'test_one', 'test_two'})


if __name__ == '__main__':
    unittest.main()
