"""What the person allows always in a confined Cursor session is saved in
Cursor's own settings by Istaryo (ADR 0703): only the entries, whatever else
writes the file or goes wrong."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint.hosted import allowlist

SETTINGS = {'permissions': {'allow': ['Shell(ls)'], 'deny': ['Shell(rm)']}, 'version': 1, 'approvalMode': 'allowlist',
            'model': {'name': 'gpt-5', 'größe': 'ü'}, 'authInfo': {'email': 'p@example.com'}, 'streak': 0, 'ratio': 0.5}


class Case(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(os.path.realpath(directory.name))
        self.path = self.folder / 'cli-config.json'
        self.write(SETTINGS)

    def write(self, settings) -> bytes:
        self.path.write_text(settings if isinstance(settings, str) else json.dumps(settings, indent=2, ensure_ascii=False) + '\n',
                             encoding='utf-8', newline='')
        return self.path.read_bytes()

    def allowed(self) -> list[str]:
        return json.loads(self.path.read_text(encoding='utf-8'))['permissions']['allow']

    def refused(self, *entries) -> str:
        with self.assertRaises(allowlist.Refused) as caught:
            allowlist.save(str(self.path), list(entries or ['Shell(npm test)']))
        self.assertEqual([p.name for p in self.folder.iterdir() if 'istaryo' in p.name], [])
        return str(caught.exception)


class SaveTests(Case):
    def test_it_adds_the_entries_and_leaves_every_other_byte_as_cursor_wrote_it(self):
        before = self.path.read_text(encoding='utf-8')
        allowlist.save(str(self.path), ['Shell(npm test)', 'Write(/home/p/ü.txt)'])
        self.assertEqual(self.path.read_text(encoding='utf-8'), before.replace(
            '      "Shell(ls)"\n', '      "Shell(ls)",\n      "Shell(npm test)",\n      "Write(/home/p/ü.txt)"\n'))
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ['cli-config.json'])   # no lock, no leftover

    def test_an_entry_that_is_there_changes_nothing_and_none_is_added_twice(self):
        before = self.path.stat()
        allowlist.save(str(self.path), ['Shell(ls)'])
        self.assertEqual((self.path.stat().st_ino, self.path.stat().st_mtime_ns), (before.st_ino, before.st_mtime_ns))
        allowlist.save(str(self.path), ['Shell(make)', 'Shell(ls)', 'Shell(make)'])
        self.assertEqual(self.allowed(), ['Shell(ls)', 'Shell(make)'])

    def test_a_file_that_is_not_what_cursor_writes_is_refused_and_kept(self):
        for text in ('', '{ not JSON', '[]', '{}', '{"permissions": []}', '{"permissions": {"allow": "Shell(ls)"}}',
                     '{"permissions": {"allow": ["Shell(ls)", 7]}}', '\ufeff{"permissions": {"allow": []}}',
                     '// mine\n{"permissions": {"allow": []}}'):
            with self.subTest(text):
                before = self.write(text)
                self.assertEqual(self.refused(), f'{self.path} is not the JSON Cursor writes')
                self.assertEqual(self.path.read_bytes(), before)
        self.path.write_bytes(b'{"permissions": {"allow": ["\xff"]}}')
        self.assertEqual(self.refused(), f'{self.path} is not the JSON Cursor writes')

    def test_a_missing_file_is_not_made_up(self):
        self.path.unlink()
        self.assertEqual(self.refused(), f'{self.path} is not there: Cursor makes it the first time it runs')
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_folder_or_a_read_only_file_in_its_place_is_refused(self):
        self.path.chmod(0o444)
        self.addCleanup(self.path.chmod, 0o644)
        if not getattr(os, 'geteuid', lambda: 1)() == 0:
            self.assertEqual(self.refused(), f'{self.path} is read-only')
            self.assertEqual(self.allowed(), ['Shell(ls)'])
        self.path.chmod(0o644)
        self.path.unlink()
        self.path.mkdir()
        self.assertEqual(self.refused(), f'{self.path} is not a file')

    def test_what_another_program_saves_meanwhile_is_kept(self):
        """Cursor saves between Istaryo's reading and its writing: a new file over the old."""
        wrote, real = [], tempfile.mkstemp

        def meanwhile(*args, **kwargs):
            if not wrote:
                other = self.folder / 'cursors-own.tmp'
                other.write_text(json.dumps({**SETTINGS, 'streak': 9}), encoding='utf-8')
                os.replace(other, self.path)
            wrote.append(1)
            return real(*args, **kwargs)
        with patch.object(allowlist.tempfile, 'mkstemp', meanwhile):
            allowlist.save(str(self.path), ['Shell(make)'])
        saved = json.loads(self.path.read_text(encoding='utf-8'))
        self.assertEqual((saved['streak'], saved['permissions']['allow'], len(wrote)), (9, ['Shell(ls)', 'Shell(make)'], 2))

    def test_a_file_that_never_rests_is_left_alone(self):
        with patch.object(allowlist, '_seen', side_effect=lambda at, count=iter(range(1000)): next(count)):
            self.assertIn('was changed by another program each time', self.refused())
        self.assertEqual(self.allowed(), ['Shell(ls)'])

    def test_a_crash_before_the_file_is_replaced_leaves_it_whole(self):
        before = self.path.read_bytes()
        for step in ('fsync', 'replace'):
            with self.subTest(step), patch.object(allowlist.os, step, side_effect=OSError(28, 'No space left on device')):
                self.assertEqual(self.refused(), f'{self.path}: No space left on device')
                self.assertEqual(self.path.read_bytes(), before)

    def test_sessions_that_save_at_once_lose_nothing_of_each_other(self):
        if os.name != 'posix':
            self.skipTest('no session runs natively here, and the lock is POSIX')
        failed = []

        def add(number):
            try:
                allowlist.save(str(self.path), [f'Shell(tool{number})'])
            except allowlist.Refused as error:
                failed.append(str(error))
        threads = [threading.Thread(target=add, args=(number,)) for number in range(12)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual((failed, sorted(self.allowed())), ([], sorted(['Shell(ls)', *(f'Shell(tool{n})' for n in range(12))])))


@unittest.skipUnless(os.name == 'posix', 'links, modes and locks as POSIX has them')
class PosixTests(Case):
    def test_a_linked_file_stays_linked_and_keeps_its_mode(self):
        kept = self.folder / 'dotfiles'
        kept.mkdir()
        self.path.rename(kept / 'cursor.json')
        (kept / 'cursor.json').chmod(0o600)
        self.path.symlink_to(kept / 'cursor.json')
        allowlist.save(str(self.path), ['Shell(make)'])
        self.assertTrue(self.path.is_symlink())
        self.assertEqual((self.allowed(), stat.S_IMODE((kept / 'cursor.json').stat().st_mode)), (['Shell(ls)', 'Shell(make)'], 0o600))

    def test_a_pipe_in_its_place_is_not_waited_for(self):
        self.path.unlink()
        os.mkfifo(self.path)
        self.assertEqual(self.refused(), f'{self.path} is not a file')

    def test_a_program_that_holds_the_folder_is_not_waited_for_long(self):
        import fcntl
        handle = os.open(self.folder, os.O_RDONLY)
        self.addCleanup(os.close, handle)
        fcntl.flock(handle, fcntl.LOCK_EX)
        with patch.object(allowlist, 'LOCK_SECONDS', 0.1):
            self.assertEqual(self.refused(), f'another program holds {self.folder}')


class WhereTests(Case):
    """``add`` finds the file where Cursor reads it, there."""

    def test_natively_it_is_the_folder_cursors_variables_name(self):
        for variables in ({'CURSOR_CONFIG_DIR': str(self.folder)}, {'HOME': str(self.folder / 'home'), 'USERPROFILE': str(self.folder / 'home')}):
            with self.subTest(variables), patch.dict(os.environ, {'CURSOR_CONFIG_DIR': '', 'XDG_CONFIG_HOME': '', **variables}):
                if 'HOME' in variables:
                    (self.folder / 'home' / '.cursor').mkdir(parents=True)
                    self.path = self.path.rename(self.folder / 'home' / '.cursor' / 'cli-config.json')
                allowlist.add([f'Shell(tool{len(variables)})'])
                self.assertIn(f'Shell(tool{len(variables)})', self.allowed())

    def test_in_a_distribution_its_own_python_saves_it(self):
        asked = []

        def call(distro, argv, timeout=None, given=b''):
            asked.append((distro, argv[:4], json.loads(given)))
            done = subprocess.run([sys.executable, *argv[1:]], input=given, capture_output=True, timeout=30, check=False)
            return done.returncode, done.stdout.decode(), done.stderr.decode()
        home = self.folder / 'home'
        (home / '.cursor').mkdir(parents=True)
        self.path = self.path.rename(home / '.cursor' / 'cli-config.json')
        with patch('imprint.dispatch.wsl.home', return_value=home.as_posix()), patch('imprint.dispatch.wsl.call', call):
            allowlist.add(['Write(/home/p/ü.txt)'], 'Ubuntu')
            self.assertEqual(self.allowed(), ['Shell(ls)', 'Write(/home/p/ü.txt)'])
            self.path.write_text('{', encoding='utf-8')
            with self.assertRaisesRegex(allowlist.Refused, 'is not the JSON Cursor writes'):
                allowlist.add(['Shell(make)'], 'Ubuntu')
        self.assertEqual(asked[0], ('Ubuntu', ['python3', '-I', '-S', '-c'],
                                    {'path': f'{home.as_posix()}/.cursor/cli-config.json', 'entries': ['Write(/home/p/ü.txt)']}))

    def test_a_distribution_that_does_not_answer_or_has_no_python_says_so(self):
        with patch('imprint.dispatch.wsl.home', return_value='/home/p'):
            for answer, why in ((RuntimeError('wsl.exe did not answer within 15 seconds in Ubuntu'), 'did not answer within 15 seconds'),
                                ((127, '', 'python3: not found'), "Ubuntu's python3 did not save it: python3: not found"),
                                ((1, '', ''), "Ubuntu's python3 did not save it: exit 1")):
                with self.subTest(why), patch('imprint.dispatch.wsl.call', side_effect=[answer]):
                    with self.assertRaisesRegex(allowlist.Refused, why):
                        allowlist.add(['Shell(make)'], 'Ubuntu')


if __name__ == '__main__':
    unittest.main()
