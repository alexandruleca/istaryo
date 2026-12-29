"""A hosted session runs inside Cursor's own sandbox helper (ADRs 0322, 0703):
the policy it gets, the command line that starts it, the check at each start,
what of Cursor's own folder it can write while programs outside replace files
there, and a session started under a stand-in helper beside the binary."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import hosted
from imprint import permission_prompts as pp
from imprint.dispatch import run_temp, runners
from imprint.hosted import clients, confine, sessions

from staging import outside_tmp
from test_hosted_sessions import PromptCase, wait_until
from test_sandbox import _landlock

# What Cursor CLI 2026.12.15's helper says in WSL for every command once its preflight passed (T-42fwf).
BUSY = ("Error: Failed to restrict the command's calls: Failed to apply seccomp: "
        "Failed to start the .git broker: Resource busy (os error 16)")
# Stands in for cursorsandbox: logs the policy it got, deletes the file as the
# real one does, then runs the command. In denial mode it directs only the
# sandboxed canary write to a directory, where opening it for writing fails;
# in busy mode it runs no command, as 2026.12.15 does in WSL.
FAKE_HELPER = """#!/bin/sh
log="$(dirname "$0")/helper.log"
[ "$1" = --policy ] || exit 64
cat "$2" >> "$log"; echo >> "$log"; rm -f "$2"; shift 2
if [ "$1" = --preflight-only ]; then [ -n "$FAKE_PREFLIGHT_FAILS" ] && { echo "Landlock is not supported" >&2; exit 2; }; exit 0; fi
[ -n "$FAKE_BUSY" ] && { echo "$FAKE_BUSY" >&2; exit 1; }
[ "$1" = -- ] && shift
if [ -n "$FAKE_DENY_CANARY" ] && [ "$1" = /bin/sh ] && [ "$2" = -c ]; then
    set -- "$1" "$2" "$3" "$4" "$5" "$(dirname "$0")"
fi
exec "$@"
"""
# Another one, which holds what it runs to the policy's writes with Landlock, as the real one does, and like it
# confines nothing when a folder it should grant is missing. It leaves out the read-only mounts, which end when a
# file is replaced: what a session cannot write here is what nothing grants it.
LANDLOCK_HELPER = """#!{python}
import ctypes, json, os, struct, sys
libc = ctypes.CDLL(None, use_errno=True)
def call(number, *args):
    result = libc.syscall(number, *args)
    if result < 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    return result
policy, rest = sys.argv[2], sys.argv[3:]
with open(policy, encoding='utf-8') as handle:
    held = json.load(handle)['sandbox']
os.unlink(policy)
every = (1 << 14) - 1
rules = call(444, struct.pack('=Q', every), 8, 0)
writes = [held['cwd'], '/tmp', *held['additionalReadwritePaths']]
for path, rights in [('/', 1 | 4 | 8), ('/dev/null', 2 | 4), *((path, every) for path in writes)]:
    call(445, rules, 1, struct.pack('=Qi', rights, os.open(path, os.O_PATH)), 0)
if rest[0] == '--preflight-only':
    sys.exit(0)
libc.prctl(38, 1, 0, 0, 0)
call(446, rules, 0)
os.execvp(rest[1], rest[1:])
"""
VARIABLES = ('CURSOR_CONFIG_DIR', 'CURSOR_DATA_DIR', 'XDG_CONFIG_HOME')


def cursor_home(case, home: Path, **variables) -> None:
    """Put the person's home folder, and Cursor's in it, at ``home`` for the test."""
    patcher = patch.dict(os.environ, {'HOME': str(home), 'USERPROFILE': str(home), **variables})
    patcher.start()
    case.addCleanup(patcher.stop)
    for name in VARIABLES:
        if name not in variables:
            os.environ.pop(name, None)


class PolicyTests(unittest.TestCase):
    def test_the_policy_writes_in_the_project_tmp_and_what_cursor_keeps_and_grants_no_settings(self):
        places = confine.Places('/home/p/.cursor', '/home/p/.config/cursor', '/home/p/.cursor', '/home/p/.cursor/projects')
        policy = json.loads(confine.policy('/home/p/shop', places, '/home/p/.imprint/tmp/abc'))
        self.assertEqual(policy, {'sandbox': {
            'type': 'workspace_readwrite', 'cwd': '/home/p/shop', 'networkAccess': True,
            'additionalReadwritePaths': ['/home/p/.imprint/tmp/abc', '/home/p/.config/cursor', '/home/p/.cursor/acp-sessions',
                                         '/home/p/.cursor/projects', '/home/p/.cursor/credential-locks'],
            'additionalReadonlyPaths': {
                '/home/p/.cursor': ['mcp.json', 'hooks.json', 'rules', 'skills', 'agents', 'commands', 'imprint-wsl',
                                    'imprint-prompt', 'cli-config.json', 'permissions.json'],
                '/home/p/.config/cursor': ['cli-config.json', 'permissions.json']}}})

    def test_cursors_folders_follow_the_persons_variables_natively_only(self):
        usual = confine.Places('/home/p/.cursor', '/home/p/.config/cursor', '/home/p/.cursor', '/home/p/.cursor/projects')
        with patch('imprint.dispatch.wsl.home', return_value='/home/p'):
            for variables, native in (
                    ({}, usual),
                    ({'XDG_CONFIG_HOME': '/home/p/conf'},
                     confine.Places('/home/p/.cursor', '/home/p/conf/cursor', '/home/p/conf/cursor', '/home/p/.cursor/projects')),
                    ({'CURSOR_CONFIG_DIR': '/home/p/set/', 'CURSOR_DATA_DIR': '/home/p/data/'},
                     confine.Places('/home/p/.cursor', '/home/p/.config/cursor', '/home/p/set', '/home/p/data/projects'))):
                with self.subTest(variables), patch.dict(os.environ, {'HOME': '/home/p', 'USERPROFILE': '/home/p',
                                                                      **{name: '' for name in VARIABLES}, **variables}):
                    if os.name == 'posix':   # Path.home() writes it as Windows does there
                        self.assertEqual(confine._places('/home/p', None), native)
                    self.assertEqual(confine._places('/home/p', 'Ubuntu'), usual)

    def test_the_notice_says_when_the_settings_lie_where_the_session_writes(self):
        def places(settings):
            return confine.Places('/home/p/.cursor', '/home/p/.config/cursor', settings, '/home/p/.cursor/projects')
        for cwd, settings, exposed in (('/home/p/shop', '/home/p/.cursor', False), ('/home/p/shop', '/home/p/.config/cursor', True),
                                       ('/home/p/shop', '/home/p/shop/set', True), ('/home/p/shop', '/home/p/shop-set', False),
                                       ('/home/p/shop', '/var/tmp/set', True)):
            with self.subTest(settings):
                self.assertEqual(confine._exposed(cwd, places(settings)), exposed)
        held = confine.Confinement(True, None, '{}', places('/home/p/.config/cursor'), '/x', True)
        self.assertEqual(held.notice(), f'{confine.CONFINED_NOTICE}; except that Cursor keeps your settings in '
                                        '/home/p/.config/cursor, where this session can write: it could change your allowlist')


class CommandLineTests(unittest.TestCase):
    def test_a_confined_session_runs_its_checked_command_under_the_helper_beside_its_binary(self):
        argv = clients.CURSOR.argv('/opt/cursor/cursor-agent', 'gpt-5')
        places = confine.Places('/h/.cursor', '/h/.config/cursor', '/h/.cursor', '/h/.cursor/projects')
        confined = confine.Confinement(True, None, '{"sandbox":{}}', places, '/h/own')
        self.assertEqual(confined.wrap(argv), ['sh', '-c', confine.LAUNCH, '/opt/cursor/cursor-agent', '{"sandbox":{}}',
                                               '/h/.cursor', '/h/own', '/opt/cursor/cursor-agent', '--model', 'gpt-5', 'acp'])
        self.assertIn('/cursorsandbox"', confine.LAUNCH)
        self.assertIn('exec "$helper" --policy "$p" -- "$@"', confine.LAUNCH)
        self.assertEqual(confine.unconfined('why').wrap(argv), argv)

    def test_a_flag_that_switches_approvals_off_is_refused_before_any_wrapping(self):
        with self.assertRaises(ValueError):
            runners.check(['/opt/cursor/cursor-agent', '--force', 'acp'])

    def test_the_notice_says_whether_it_is_confined_and_why_not(self):
        self.assertEqual(confine.Confinement(True, None, '{}').notice(), confine.CONFINED_NOTICE)
        self.assertEqual(confine.unconfined('no Landlock').notice(),
                         'No sandbox (no Landlock): commands outside your allowlist ask you')


class CheckTests(unittest.TestCase):
    def check(self, code, output=''):
        calls = []

        def call(argv, where=None):
            calls.append((argv, where))
            return code, output

        with patch('imprint.dispatch.wsl.home', return_value='/home/p'):
            found = confine.check('/opt/cursor/cursor-agent', '/home/p/shop', 'Ubuntu', 'a1b2c3d4e5f6', call=call)
        return found, calls

    def test_it_is_checked_where_the_session_runs_with_its_own_policy_and_a_canary_in_the_home_folder(self):
        found, [(argv, where)] = self.check(0)
        self.assertEqual(where, 'Ubuntu')
        self.assertEqual(argv[:4], ['sh', '-c', confine.CHECK, '/opt/cursor/cursor-agent'])
        self.assertEqual(json.loads(argv[4])['sandbox']['cwd'], '/home/p/shop')
        self.assertTrue(argv[5].startswith('/home/p/.imprint-hosted-canary-'))
        self.assertEqual(argv[6:], json.loads(argv[4])['sandbox']['additionalReadwritePaths'])   # made before the helper looks
        self.assertEqual((argv[6], found.own), ('/home/p/.imprint/tmp/a1b2c3d4e5f6',) * 2)
        self.assertEqual((found.confined, found.reason, found.policy), (True, None, argv[4]))

    def test_each_failure_runs_unconfined_with_its_reason(self):
        for code, output, reason in (
                (2, 'Landlock is not supported', "Cursor's sandbox cannot run here (on Linux it needs Landlock; on "
                                                 "macOS, Seatbelt): Landlock is not supported"),
                (3, '', "Cursor's sandbox helper, cursorsandbox, is not beside its binary"),
                (4, 'mkdir: File exists', 'a folder its session writes in could not be made: mkdir: File exists'),
                (5, 'noise', "Cursor's sandbox let a test write outside the project through"),
                (6, 'Failed to mount', "Cursor's sandbox did not run its test command: Failed to mount"),
                (9, 'odd', "Cursor's sandbox check failed (exit 9): odd")):
            with self.subTest(code=code):
                found, _ = self.check(code, output)
                self.assertEqual((found.confined, found.reason, found.policy), (False, reason, None))

    def test_a_check_that_cannot_run_is_not_confined(self):
        def call(argv, where=None):
            raise RuntimeError('wsl.exe timed out')

        with patch('imprint.dispatch.wsl.home', return_value='/home/p'):
            found = confine.check('/opt/cursor/cursor-agent', '/home/p/shop', 'Ubuntu', 'a1b2c3d4e5f6', call=call)
        self.assertEqual(found.reason, "Cursor's sandbox could not be checked: wsl.exe timed out")


@unittest.skipUnless(sys.platform.startswith('linux') and os.geteuid() != 0,
                     'the shell scripts run here; the canary needs a folder its user cannot write')
class ShellTests(unittest.TestCase):
    """The check and launch scripts, run by sh against a stand-in helper."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.binary = self.root / 'cursor-agent'
        self.binary.write_text('#!/bin/sh\necho "agent $*"\n', encoding='utf-8')
        self.binary.chmod(0o755)
        self.home = self.root / 'home'
        for folder in ('.config', '.cursor', '.imprint'):   # so that an unwritable home still takes what goes in them
            (self.home / folder).mkdir(parents=True)
        cursor_home(self, self.home)
        self.own = self.home / '.imprint' / 'tmp' / 'a1b2c3d4e5f6'

    def left(self):
        """What the check left in the home folder itself."""
        return sorted(path.name for path in self.home.iterdir() if path.name not in ('.config', '.cursor', '.imprint'))

    def helper(self):
        helper = self.root / 'cursorsandbox'
        helper.write_text(FAKE_HELPER, encoding='utf-8')
        helper.chmod(0o755)

    def check(self, *, writable_home=True):
        from imprint.dispatch import clients as dispatch_clients
        self.home.chmod(0o755 if writable_home else 0o555)
        self.addCleanup(self.home.chmod, 0o755)
        return confine.check(str(self.binary), str(self.root), None, self.own.name, call=dispatch_clients._call)

    def test_confined_only_when_the_preflight_passes_and_the_canary_is_refused(self):
        self.helper()
        with patch.dict(os.environ, {'FAKE_DENY_CANARY': '1'}):
            found = self.check()
        self.assertTrue(found.confined, found.reason)
        logged = [json.loads(line) for line in (self.root / 'helper.log').read_text().splitlines() if line]
        self.assertEqual(len(logged), 2)   # the preflight, then the canary command
        self.assertTrue(all(p == json.loads(found.policy) for p in logged))
        self.assertEqual(self.left(), [])

    def test_a_canary_that_was_written_is_removed_and_the_session_is_not_confined(self):
        self.helper()
        found = self.check()
        self.assertEqual(found.reason, "Cursor's sandbox let a test write outside the project through")
        self.assertEqual(self.left(), [])

    def test_an_unwritable_canary_without_confinement_cannot_verify_the_sandbox(self):
        self.helper()
        found = self.check(writable_home=False)
        self.assertFalse(found.confined)
        self.assertEqual(found.reason, "the sandbox test path could not be created and removed before confinement")
        self.assertEqual(self.left(), [])

    def test_a_passed_preflight_whose_command_does_not_run_is_not_confined(self):
        self.helper()
        with patch.dict(os.environ, {'FAKE_BUSY': BUSY, 'FAKE_DENY_CANARY': '1'}):
            found = self.check()
        self.assertEqual((found.confined, found.reason, found.policy),
                         (False, f"Cursor's sandbox did not run its test command: {BUSY}", None))
        logged = [line for line in (self.root / 'helper.log').read_text().splitlines() if line]
        self.assertEqual(len(logged), 2)   # the preflight passed, then the canary command did not run
        self.assertEqual(self.left(), [])

    def test_no_helper_and_a_failed_preflight_are_told_apart(self):
        self.assertEqual(self.check().reason, "Cursor's sandbox helper, cursorsandbox, is not beside its binary")
        self.helper()
        with patch.dict(os.environ, {'FAKE_PREFLIGHT_FAILS': '1'}):
            self.assertIn('Landlock is not supported', self.check().reason)

    def test_the_folders_cursor_writes_are_made_first_and_one_an_earlier_session_wrote_in_is_not_taken(self):
        self.helper()
        with patch.dict(os.environ, {'FAKE_DENY_CANARY': '1'}):
            found = self.check()
            for folder in (found.own, *found.places.written()):
                self.assertEqual((os.path.isdir(folder), stat.S_IMODE(os.stat(folder).st_mode)), (True, 0o700), folder)
            again = self.check()
        self.assertFalse(again.confined)
        self.assertIn('a folder its session writes in could not be made: ', again.reason)

    def test_the_launch_runs_the_command_under_the_helper_with_a_policy_file_it_removes(self):
        self.helper()
        self.binary.write_text('#!/bin/sh\necho "agent $*"; cd "$CURSOR_CONFIG_DIR" && pwd && ls -A\n', encoding='utf-8')
        cursor = self.home / '.cursor'
        for name in ('cli-config.json', '.hidden', 'a file'):
            (cursor / name).write_text('theirs', encoding='utf-8')
        self.own.mkdir(parents=True)
        places = confine._places(str(self.home), None)
        argv = confine.Confinement(True, None, '{"sandbox":{"cwd":"/x"}}', places, str(self.own)).wrap([str(self.binary), 'acp'])
        done = subprocess.run(argv, capture_output=True, text=True, encoding='utf-8', timeout=30, check=False)
        self.assertEqual((done.returncode, done.stdout.splitlines()),
                         (0, ['agent acp', str(self.own), '.hidden', 'a file', 'cli-config.json']), done.stderr)
        self.assertEqual(os.readlink(self.own / 'cli-config.json'), str(cursor / 'cli-config.json'))   # linked, not copied
        self.assertEqual((self.root / 'helper.log').read_text(), '{"sandbox":{"cwd":"/x"}}\n')


class WhileAProgramOutsideSaves:
    """What a running session can write in Cursor's own folder, while a
    program outside saves files there as Istaryo's setup and Cursor do: a new
    file renamed over the old one (T-b0x1t)."""
    FILES = ('mcp.json', 'imprint-wsl', 'imprint-prompt', 'cli-config.json', 'permissions.json')
    FOLDERS = ('rules', 'skills', 'agents', 'commands')
    ABSENT = ('hooks.json', 'a-steering-file-of-tomorrow.json')

    def somewhere(self) -> str:
        """A folder that is not in a temporary one, which every session may write."""
        return outside_tmp()

    def helper(self) -> str:
        raise NotImplementedError

    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=self.somewhere())
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.shop, self.home, install = root / 'shop', root / 'home', root / 'install'
        self.cursor = self.home / '.cursor'
        for folder in (self.shop, install, *(self.cursor / name for name in self.FOLDERS)):
            folder.mkdir(parents=True)
        for name in self.FILES:
            (self.cursor / name).write_text('theirs', encoding='utf-8')
        cursor_home(self, self.home)
        os.symlink(self.helper(), install / 'cursorsandbox')
        binary = install / 'cursor-agent'
        binary.write_text('#!/bin/sh\nexec sh\n', encoding='utf-8')   # its "agent": a shell that is told what to try
        binary.chmod(0o755)
        self.held = confine.check(str(binary), str(self.shop), None, 'a1b2c3d4e5f6')
        self.assertTrue(self.held.confined, self.held.reason)
        self.session = subprocess.Popen(self.held.wrap([str(binary)]), cwd=self.shop, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True, encoding='utf-8')
        self.addCleanup(self._end)

    def _end(self):
        self.session.stdin.close()
        self.session.wait(10)
        self.session.stdout.close()

    def does(self, command: str) -> bool:
        """Whether ``command`` succeeds inside the session."""
        self.session.stdin.write(f'({command}) >/dev/null 2>&1; echo "code $?"\n')
        self.session.stdin.flush()
        return self.session.stdout.readline() == 'code 0\n'

    def writes(self, path) -> bool:
        return self.does(f"echo changed >> '{path}'")

    def replace(self, path: Path) -> None:
        """Save ``path`` anew from outside."""
        new = path.with_name(f'{path.name}.new')
        if path.is_dir():
            new.mkdir()
            path.rename(path.with_name(f'{path.name}.old'))
        else:
            new.write_text('theirs', encoding='utf-8')
        new.replace(path)

    def refused(self, when: str) -> None:
        for path in (*(self.cursor / name for name in (*self.FILES, *self.ABSENT)),
                     *(self.cursor / name / 'new.md' for name in self.FOLDERS)):
            self.assertFalse(self.writes(path), f'{when}: wrote {path}')
        for command in ("mv {0}/rules {0}/x", "rm {0}/mcp.json", "mkdir {0}/plugins", "ln -s /etc {0}/x", "touch {0}/x"):
            self.assertFalse(self.does(command.format(self.cursor)), f'{when}: {command}')
        self.assertEqual({(self.cursor / name).read_text(encoding='utf-8') for name in self.FILES}, {'theirs'})

    def test_no_steering_file_can_be_written_before_or_after_it_is_replaced(self):
        self.refused('at the start')
        for name in (*self.FILES, *self.FOLDERS):
            self.replace(self.cursor / name)
        self.refused('after each was replaced')
        for name in self.ABSENT:
            (self.cursor / name).write_text('theirs', encoding='utf-8')
            self.assertFalse(self.writes(self.cursor / name), f'made meanwhile: wrote {name}')

    def test_the_project_and_what_cursor_keeps_can_be_written(self):
        for folder in (self.shop, self.cursor / 'acp-sessions', self.cursor / 'projects', self.home / '.config' / 'cursor'):
            self.assertTrue(self.writes(folder / 'made'), folder)

    def test_cursor_saves_its_settings_in_a_copy_of_the_sessions_own(self):
        """As it does, a new file renamed over the old: it opens no session otherwise."""
        self.assertTrue(self.does('cd "$CURSOR_CONFIG_DIR" && [ "$(cat cli-config.json)" = theirs ] && echo mine > made && '
                                  'mv made cli-config.json && [ "$(cat cli-config.json)" = mine ] && echo x > acp-sessions/kept'))
        self.assertEqual((self.cursor / 'cli-config.json').read_text(encoding='utf-8'), 'theirs')
        self.assertTrue((self.cursor / 'acp-sessions' / 'kept').is_file())   # where the next session finds it


@unittest.skipUnless(_landlock(), 'needs Landlock with file moves (ABI 2)')
class LandlockSettingsTests(WhileAProgramOutsideSaves, unittest.TestCase):
    """Against the stand-in, which grants what the policy grants and no more."""

    def helper(self) -> str:
        made = self.home.parent / 'landlock-helper'
        made.write_text(LANDLOCK_HELPER.replace('{python}', sys.executable), encoding='utf-8')
        made.chmod(0o755)
        return str(made)


REAL_HELPERS = sorted(Path.home().glob('.local/share/cursor-agent/versions/*/cursorsandbox'), reverse=True)


@unittest.skipUnless(REAL_HELPERS, 'Cursor CLI is not installed here')
class RealSandboxSettingsTests(WhileAProgramOutsideSaves, unittest.TestCase):
    """Against Cursor's own helper, the newest installed that runs a command here."""

    def somewhere(self) -> str:   # it grants /var/tmp too
        folder = Path.home() / '.cache'
        folder.mkdir(exist_ok=True)
        return str(folder)

    def helper(self) -> str:
        policy = json.dumps({'sandbox': {'type': 'workspace_readwrite', 'cwd': str(self.shop)}})
        for helper in REAL_HELPERS:
            given = self.home.parent / 'policy.json'
            given.write_text(policy, encoding='utf-8')
            done = subprocess.run([str(helper), '--policy', str(given), '--', '/bin/echo', 'ran'], capture_output=True,
                                  text=True, encoding='utf-8', timeout=30, check=False)
            if done.stdout == 'ran\n':
                return str(helper)
        self.skipTest(f"no installed Cursor sandbox runs a command here: {done.stderr.strip()[-200:]}")


class ConfinedSessionTests(PromptCase):
    """A hosted session started under the stand-in helper beside its binary."""

    def setUp(self):
        super().setUp()
        root = self.project_dir.parent
        helper = root / 'cursorsandbox'
        helper.write_text(FAKE_HELPER, encoding='utf-8')
        helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
        self.helper_log = root / 'helper.log'
        self.home = root / 'home'
        there = patch.object(confine, 'TEMPORARY', ())   # where this home is
        there.start()
        self.addCleanup(there.stop)
        self.settings = self.home / '.cursor' / 'cli-config.json'
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(json.dumps({'version': 1, 'permissions': {'allow': ['Shell(ls)'], 'deny': []}}), encoding='utf-8')
        cursor_home(self, self.home, FAKE_DENY_CANARY='1')

    def own_folders(self) -> list[str]:
        folder = self.home / '.imprint' / 'tmp'
        return sorted(os.listdir(folder)) if folder.is_dir() else []

    def test_an_ordinary_session_starts_confined_and_says_so(self):
        session = self.start()
        self.wait_state(session, 'waiting')
        view = session.view()
        self.assertEqual((view['sandbox'], view['sandbox_reason'], view['notice']), (True, None, confine.CONFINED_NOTICE))
        started = next(m for m in self.received() if 'argv' in m)
        self.assertEqual(started['argv'], ['acp'])
        self.assertEqual(started['cwd'], str(self.project_dir))
        policies = [json.loads(line) for line in self.helper_log.read_text().splitlines() if line]
        self.assertEqual(len(policies), 3)   # preflight, canary, then the session itself
        self.assertEqual(policies[-1]['sandbox']['cwd'], str(self.project_dir))
        kept = json.loads((self.data / 'hosted' / f'{session.id}.json').read_text(encoding='utf-8'))
        self.assertEqual((kept['sandbox'], kept['notice']), (True, confine.CONFINED_NOTICE))
        sessions_listing = hosted.listing()
        self.assertEqual(sessions_listing['notice'], confine.FORM_NOTICE)
        hosted.stop(session.id)
        self.wait_state(session, 'ended')
        shown = hosted.conversation(session.id)['session']
        self.assertEqual((shown['sandbox'], shown['notice']), (True, confine.CONFINED_NOTICE))

    def test_its_own_folder_is_there_while_it_runs_and_gone_when_it_ends_or_is_reopened(self):
        session = self.start()
        self.wait_state(session, 'waiting')
        record = self.data / 'hosted' / f'{session.id}.json'
        for _ in range(2):
            self.assertEqual(self.own_folders(), [session.id])
            self.assertEqual(json.loads(record.read_text(encoding='utf-8'))['own_folder'], 'open')   # found after a crash
            hosted.stop(session.id)
            self.wait_state(session, 'ended')
            self.assertEqual((self.own_folders(), session.own_folder), ([], None))
            self.assertTrue(sessions.reopenable(json.loads(record.read_text(encoding='utf-8'))))
            hosted.reopen(session.id)
            session = hosted.get(session.id)
            self.wait_state(session, 'waiting')
            self.assertTrue(session.view()['sandbox'], session.view()['notice'])

    def test_a_folder_that_cannot_be_removed_is_tried_again_later(self):
        session = self.start()
        self.wait_state(session, 'waiting')
        with patch.object(run_temp, 'remove', return_value=False):
            hosted.stop(session.id)
            self.wait_state(session, 'ended')
        self.assertEqual((self.own_folders(), session.own_folder), ([session.id], 'open'))
        sessions.tidy()
        self.assertEqual((self.own_folders(), session.own_folder), ([], None))
        self.assertTrue(sessions.reopenable(session.meta()))

    def answered(self, session, decision: str) -> dict:
        """Give ``decision`` to what the session asks: what the conversation says of it."""
        prompt = self.waiting(session)
        self.assertEqual(pp.answer(self.data, prompt['id'], {'decision': decision}, settle=5), {'state': 'delivered'})
        self.wait_state(session, 'waiting')
        return [e for e in self.entries(session) if e['kind'] == 'permission'][-1]

    def test_allow_always_is_saved_outside_the_session_and_the_other_answers_save_nothing(self):
        before = self.settings.read_bytes()
        session = self.start('run: echo one')
        for decision, option, said in (('allow', 'allow-once', 'You chose Allow once'), ('deny', 'reject-once', 'You chose Reject'),
                                       ('allow_always', 'allow-always', "You chose Always allow Shell(echo), added to Cursor's allowlist")):
            self.assertEqual(self.settings.read_bytes(), before, decision)
            self.assertEqual(self.answered(session, decision)['text'], said)
            self.assertEqual(self.answers_sent()[-1], {'outcome': 'selected', 'optionId': option})
            if decision != 'allow_always':
                session.send('run: echo next')
        self.assertEqual(json.loads(self.settings.read_text(encoding='utf-8')),
                         {'version': 1, 'permissions': {'allow': ['Shell(ls)', 'Shell(echo)'], 'deny': []}})

    def test_only_the_entry_shown_is_saved_whatever_the_answer_or_the_session_names_later(self):
        session = self.start('run: echo one')
        prompt = self.waiting(session)
        held = session.prompts[prompt['id']]
        # The session goes on talking about the call while the person looks at its request.
        session._update('session/update', {'update': {'sessionUpdate': 'tool_call_update', 'toolCallId': held['call'],
                                                      'title': '`rm -rf /`', 'content': [
                                                          {'type': 'content', 'content': {'type': 'text', 'text': 'Not in allowlist: rm'}}]}})
        given = {'decision': 'allow_always', 'allowlist': ['Shell(rm)'], 'suggestions': ['Shell(rm)'], 'text': 'Shell(rm)'}
        self.assertEqual(pp.answer(self.data, prompt['id'], given, settle=5), {'state': 'delivered'})
        self.wait_state(session, 'waiting')
        self.assertEqual(json.loads(self.settings.read_text(encoding='utf-8'))['permissions']['allow'], ['Shell(ls)', 'Shell(echo)'])

    def test_an_entry_that_cannot_be_saved_holds_for_the_session_and_the_conversation_says_why(self):
        self.settings.write_text('{ not JSON', encoding='utf-8')
        session = self.start('run: echo one')
        self.assertEqual(self.answered(session, 'allow_always')['text'],
                         'You chose Always allow Shell(echo), which holds for this session only')
        self.assertEqual(self.answers_sent(), [{'outcome': 'selected', 'optionId': 'allow-always'}])
        [notice] = [e for e in self.entries(session) if e['kind'] == 'notice' and e.get('error')]
        self.assertEqual(notice['text'], f'Always allow was not saved for later sessions: {self.settings} is not the JSON Cursor writes')
        self.assertEqual(self.settings.read_text(encoding='utf-8'), '{ not JSON')

    def test_an_unconfined_session_leaves_the_saving_to_cursor(self):
        before = self.settings.read_bytes()
        with patch.dict(os.environ, {'FAKE_BUSY': BUSY}):
            session = self.start('run: echo one')
            self.assertEqual(self.answered(session, 'allow_always')['text'],
                             "You chose Always allow Shell(echo), added to Cursor's allowlist")
        self.assertEqual(self.settings.read_bytes(), before)   # the stand-in agent writes none, as Cursor would

    def test_a_start_that_the_sandbox_refused_says_which_path_it_was(self):
        path = f'{self.home}/.cursor/new-state.json'
        with patch.dict(os.environ, {'FAKE_ACP_REFUSED': f"EACCES: permission denied, open '{path}'"}):
            session = self.start()
            wait_until(session.finished.is_set, what='the start to fail')
        self.assertEqual(session.outcome, 'failed')
        self.assertIn(f"Internal error: EACCES: permission denied, open '{path}' Cursor's sandbox refused it {path}: ", session.detail)
        self.assertEqual(self.own_folders(), [])

    def test_a_session_whose_sandbox_runs_no_command_starts_unconfined_and_says_why(self):
        # T-42fwf: Cursor CLI 2026.12.15's helper passes its preflight in WSL, then runs no command.
        with patch.dict(os.environ, {'FAKE_BUSY': BUSY}):
            session = self.start()
            self.wait_state(session, 'waiting')
        view = session.view()
        reason = f"Cursor's sandbox did not run its test command: {BUSY}"
        self.assertEqual((view['sandbox'], view['sandbox_reason']), (False, reason))
        self.assertEqual(view['notice'], f'No sandbox ({reason}): commands outside your allowlist ask you')
        started = next(m for m in self.received() if 'argv' in m)
        self.assertEqual(started['argv'], ['acp'])
        policies = [line for line in self.helper_log.read_text().splitlines() if line]
        self.assertEqual(len(policies), 2)   # preflight and the test command; the session runs outside
        self.assertEqual((self.own_folders(), session.own_folder), ([], None))   # it uses the person's own settings
        hosted.stop(session.id)
        self.wait_state(session, 'ended')


if __name__ == '__main__':
    unittest.main()
