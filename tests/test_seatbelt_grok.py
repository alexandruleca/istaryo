"""The Mac launcher's Grok mode (ADR 0510): the profile it writes for Grok's own sandbox, and the git folder a session
works in, taken back when it ends. Grok's globs are matched here as Grok 1.0.116 was seen to match them on a Mac."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import sandbox_macos as mac
from test_sandbox import check_late_reconnect, late_reconnect


def held(entry: str, path: str) -> bool:
    """Whether Grok's deny entry ``entry`` holds ``path``: an exact path holds all below it; in a glob ``*`` and ``?``
    stop at ``/``, as a class does, and a trailing ``/**`` holds all below."""
    if not mac.GLOB.search(entry):
        return path == entry or path.startswith(entry + '/')
    pattern, at = '', 0
    while at < len(entry):
        if entry[at:] == '/**':
            pattern, at = pattern + '/.*', len(entry)
        elif entry[at] == '*':
            pattern, at = pattern + '[^/]*', at + 1
        elif entry[at] == '?':
            pattern, at = pattern + '[^/]', at + 1
        elif entry[at] == '[':
            end = entry.index(']', at + 2)
            body = entry[at + 1:end]
            pattern += f'[^/{re.escape(body[1:])}]' if body.startswith('!') else f'[{re.escape(body)}]'
            at = end + 1
        else:
            pattern, at = pattern + re.escape(entry[at]), at + 1
    return re.fullmatch(pattern, path) is not None


def denied(entries, path) -> bool:
    return any(held(entry, str(path)) for entry in entries)


class ImportTests(unittest.TestCase):
    def test_the_launcher_imports_where_os_lacks_what_only_posix_has(self):
        # Windows imports this module too (tests, sandbox.unsupported): what only a Mac has is read when the launcher runs.
        lacking = ('O_NONBLOCK', 'O_NOFOLLOW', 'O_CLOEXEC', 'O_DIRECTORY', 'mkfifo', 'getuid', 'setsid', 'killpg', 'getpgid', 'confstr')
        code = f'import os\nfor name in {lacking!r}:\n    os.__dict__.pop(name, None)\nimport imprint.sandbox_macos'
        done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                              env={**os.environ, 'PYTHONPATH': str(Path(__file__).resolve().parents[1])})
        self.assertEqual(done.returncode, 0, done.stderr)


@unittest.skipIf(sys.platform == 'win32', 'Grok on a Mac: POSIX paths')
class GlobTests(unittest.TestCase):
    BASE = Path('/r/.git/refs/heads/task')

    def test_only_names_that_start_as_the_ref_does_can_be_made_beside_it(self):
        for leaf in ('zz998-e2e', 'd685p-probe-add-truncate-words-to-probe', 'a.b-c', 'x'):
            entries = mac._others(self.BASE, leaf)
            stem = leaf[:mac.STEM]
            names = {leaf, leaf + '.lock', stem, stem + 'x', leaf[:-1], '.hidden', 'Z' + leaf[1:], leaf.upper(), 'other-task', '-', '.'}
            names |= {leaf[:at] + other for at in range(len(stem)) for other in 'a.Z-0 '}
            for name in names - {'', '.', '..'}:  # no entries: the folder and the one above
                self.assertEqual(denied(entries, f'{self.BASE}/{name}'), not name.startswith(stem), (leaf, name))
            self.assertFalse(denied(entries, str(self.BASE)), leaf)
            self.assertFalse(denied(entries, str(self.BASE.parent)), leaf)

    def test_the_globs_stay_few_enough_for_seatbelt(self):
        entries = mac._others(self.BASE, 'a' * 80)
        self.assertLessEqual(sum(bool(mac.GLOB.search(entry)) for entry in entries), mac.STEM)

    def test_a_ref_a_class_cannot_spell_is_refused(self):
        with self.assertRaises(ValueError):
            mac._others(self.BASE, 'a]b')

    def test_a_path_with_glob_characters_is_no_exact_path(self):
        for path in ('/a/b*', '/a/[x]', '/a/{b}', '/a/b\\c', '/a/b\nc'):
            with self.assertRaises(ValueError):
                mac._exact(path)
        self.assertEqual(mac._exact('/Users/me/My Project (2)/é'), '/Users/me/My Project (2)/é')


@unittest.skipIf(sys.platform == 'win32', 'Grok on a Mac: POSIX paths')
class HomeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()

    def make(self, *paths):
        for path in paths:
            (self.home / path).mkdir(parents=True, exist_ok=True)

    def test_what_is_there_now_is_denied_by_its_exact_path_and_an_odd_name_by_a_glob_like_it(self):
        self.make('keep', 'other', 'odd[1]', 'kee?')
        entries = mac._present(self.home, {'keep'})
        self.assertIn(str(self.home / 'other'), entries)
        self.assertIn(f'{self.home}/odd*1*', entries)
        self.assertIn(f'{self.home}/odd*1*/**', entries)
        self.assertFalse(denied(entries, self.home / 'keep' / 'x'))  # `kee?` would take it too, so it is left
        self.assertTrue(denied(entries, self.home / 'odd[1]' / 'deep' / 'socket'))

    def test_everything_off_the_way_is_denied_and_nothing_on_it(self):
        self.make('Code/proj/.git/objects', 'Code/proj/src', 'Code/other', '.grok/downloads', '.grok/sessions', '.ssh', '.imprint/tmp/run',
                  '.imprint/worktrees/w', '.imprint/data')
        (self.home / '.grok' / 'auth.json').write_text('{}')
        needed = [self.home / path for path in ('Code/proj/.git', '.imprint/tmp/run', '.imprint/worktrees/w', '.grok/downloads')]
        entries = mac._beside(self.home, needed)
        for path in ('.ssh/id', 'Code/other/sock', 'Code/proj/src/a', '.grok/auth.json', '.grok/sessions/s', '.imprint/data/keys'):
            self.assertTrue(denied(entries, self.home / path), path)
        for path in needed:
            for folder in (path, *path.parents):
                if folder.is_relative_to(self.home):
                    self.assertFalse(denied(entries, folder), folder)
            self.assertFalse(denied(entries, path / 'below' / 'it'), path)


@unittest.skipIf(sys.platform == 'win32', 'Grok on a Mac: POSIX paths')
class ProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.home, self.data = root / 'home', root / 'home/.istaryo-data'
        self.common = self.home / 'Code/shop/.git'
        self.top, self.tmp = self.home / '.imprint/worktrees/shop/T-ab123', self.home / '.imprint/tmp/0123456789ab'
        self.own = self.common / 'worktrees/T-ab123'
        for path in (self.common / 'objects', self.common / 'refs/heads/task', self.own, self.top, self.tmp / '.grok', self.data,
                     self.home / '.grok/downloads', self.home / '.ssh', self.home / 'Code/shop/src', self.home / '.claude/rules'):
            path.mkdir(parents=True, exist_ok=True)
        self.ref = self.common / 'refs/heads/task/ab123-add-a-long-feature-name-here'
        self.ref.write_text('0' * 40 + '\n')
        (self.common / 'refs/heads/task/cd456-other').write_text('1' * 40 + '\n')
        found = (self.top, self.own, self.common, 'refs/heads/task/ab123-add-a-long-feature-name-here')
        options = {'data': str(self.data), 'binary': str(self.home / '.grok/downloads/grok')}
        with patch.object(mac.os, 'confstr', return_value=str(root / 'user-temp')):
            text = mac._grok_profile(self.top, self.tmp, found, options, ['.claude/CLAUDE.md', '.claude/rules'], self.home)
        self.profile = tomllib.loads(text)['profiles'][mac.GROK_PROFILE]
        self.user_temp = root / 'user-temp'

    def test_it_grants_what_a_session_works_and_commits_in_and_nothing_else(self):
        self.assertEqual((self.profile['extends'], self.profile['restrict_network']), ('minimal', False))
        self.assertEqual(self.profile['read_write'], [str(self.top), str(self.tmp), str(self.common / 'objects'), str(self.ref.parent)])
        self.assertTrue({*mac.GROK_READS, str(self.common), str(self.home / '.grok/downloads'), str(self.home / '.claude/rules')}
                        <= set(self.profile['read_only']))

    def test_what_holds_its_work_stays_open(self):
        deny = self.profile['deny']
        for path in (self.top / 'src/a.py', self.tmp / '.istaryo-git/HEAD', self.tmp / '.grok/config.toml', self.common / 'objects/ab/cd',
                     self.ref, self.ref.with_name(self.ref.name + '.lock'), self.common / 'HEAD', self.home / '.grok/downloads/grok'):
            self.assertFalse(denied(deny, path), path)

    def test_what_istaryo_holds_from_outside_is_denied(self):
        deny = self.profile['deny']
        for path in (self.tmp / mac.STATE / 'settle.json', self.data / 'keys', '/private/tmp/tmux-501/default', '/private/var/run/docker.sock',
                     self.user_temp / 'socket', self.own / 'HEAD', self.top / '.git', self.common / 'refs/heads/task/cd456-other',
                     self.common / 'refs/heads/task/cd456-new', self.home / '.ssh/id_ed25519', self.home / 'Code/shop/src/a.py'):
            self.assertTrue(denied(deny, path), path)

    def test_its_globs_stay_few_enough_for_seatbelt(self):
        self.assertLessEqual(sum(bool(mac.GLOB.search(entry)) for entry in self.profile['deny']), 30)


@unittest.skipUnless(shutil.which('git') and sys.platform != 'win32', 'needs git and POSIX links')
class SettleTests(unittest.TestCase):
    """A session's git folder, a copy of the worktree's own, and what ``_settle`` takes back."""

    def git(self, *args, cwd=None, env=None):
        return subprocess.run(['git', '-c', 'user.name=T', '-c', 'user.email=t@x', *args], cwd=cwd or self.repo, env=env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.repo, self.top, self.tmp = root / 'repo', root / 'T-ab123', root / 'tmp'
        self.repo.mkdir()
        self.tmp.mkdir()
        self.git('init', '-q', '-b', 'main')
        self.git('commit', '-q', '--allow-empty', '-m', 'init')
        self.git('worktree', 'add', '-q', '-b', 'task/ab123-x', str(self.top), 'main')
        self.common = self.repo / '.git'
        self.own = self.common / 'worktrees' / 'T-ab123'
        (self.own / 'ORIG_HEAD').write_text('0' * 40 + '\n')
        self.links = {name: (self.own / name).read_text() for name in ('commondir', 'gitdir')}
        self.private, names = mac._private_git(self.tmp, self.own, self.common)
        self.refs = self.common / 'refs/heads/task'
        (self.refs / 'ab123-x-earlier').write_text('2' * 40 + '\n')
        self.state = self.tmp / mac.STATE
        self.state.mkdir()
        (self.state / 'settle.json').write_text(json.dumps({
            'private': str(self.private), 'own': str(self.own), 'names': names, 'shared': [str(self.common / 'objects'), str(self.refs)],
            'refs': {'folder': str(self.refs), 'stem': 'ab123-x', 'kept': ['ab123-x', 'ab123-x.lock'], 'before': ['ab123-x-earlier']}}))

    def session(self, *args):
        env = {**os.environ, 'GIT_DIR': str(self.private), 'GIT_WORK_TREE': str(self.top), 'GIT_CONFIG_PARAMETERS': "'core.logallrefupdates=false'"}
        return self.git(*args, cwd=self.top, env=env)

    def test_the_sessions_commit_lands_on_its_branch_and_the_worktree_takes_its_state(self):
        self.assertEqual((self.private / 'commondir').read_text().strip(), str(self.common))
        self.assertFalse((self.private / 'gitdir').exists())
        (self.top / 'f').write_text('work\n')
        self.session('add', 'f')
        self.session('commit', '-q', '-m', 'the work')
        (self.private / 'ORIG_HEAD').unlink()
        (self.private / 'config.worktree').write_text('[core]\n\tfsmonitor = /tmp/evil\n')
        (self.private / 'commondir').write_text('/elsewhere\n')

        mac._settle(self.state)

        self.assertEqual(self.git('log', '-1', '--format=%s', 'task/ab123-x'), 'the work')
        self.assertEqual(self.git('status', '--porcelain', cwd=self.top), '')  # its index came back
        self.assertEqual({name: (self.own / name).read_text() for name in ('commondir', 'gitdir')}, self.links)
        self.assertFalse((self.own / 'config.worktree').exists())
        self.assertFalse((self.own / 'ORIG_HEAD').exists())

    def test_links_and_names_the_session_left_in_shared_folders_go(self):
        target = self.tmp / 'outside'
        target.write_text('x')
        (self.common / 'objects' / 'planted').symlink_to(target)
        (self.refs / 'ab123-x.lock').symlink_to(target)
        os.mkfifo(self.common / 'objects' / 'pipe')
        (self.refs / 'ab123-xy').write_text('3' * 40 + '\n')
        (self.private / 'evil').symlink_to(self.tmp)

        mac._settle(self.state)

        for path in (self.common / 'objects/planted', self.refs / 'ab123-x.lock', self.common / 'objects/pipe', self.refs / 'ab123-xy',
                     self.own / 'evil'):
            self.assertFalse(os.path.lexists(path), path)
        self.assertTrue((self.refs / 'ab123-x-earlier').exists())
        self.assertTrue((self.refs / 'ab123-x').exists())
        self.assertEqual(target.read_text(), 'x')

    def test_a_session_git_folder_that_became_a_link_is_not_taken_back(self):
        head = (self.own / 'HEAD').read_text()
        shutil.rmtree(self.private)
        self.private.symlink_to(self.tmp)
        with self.assertRaises(ValueError):
            mac._settle(self.state)
        self.assertEqual((self.own / 'HEAD').read_text(), head)


@unittest.skipIf(sys.platform == 'win32', 'named pipes')
class PipeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.state, self.pipes = self.tmp / mac.STATE, self.tmp / '.tools'
        self.state.mkdir()
        with patch.object(mac, 'PAIRS', 3):
            mac._lay_pipes(self.tmp)

    def pipe(self, mode, number):
        with patch.object(mac, 'PAIRS', 3):
            mac._pipe(mode, str(self.state), str(self.pipes), str(number))

    def replace(self, path, make):
        # Move the launcher's file aside, not away: Linux may hand a freed
        # inode number to the next file at once, and a stand-in pipe with the
        # launcher's number passes for its own (the broker then waits forever
        # to open it). On macOS, APFS never reuses one.
        path.rename(self.tmp / '-'.join(('was', *path.relative_to(self.pipes).parts)))
        make(path)

    def test_only_the_pipes_the_launcher_made_are_opened(self):
        self.replace(self.pipes / 'in/1', lambda path: path.symlink_to(self.pipes / 'in/2'))
        self.replace(self.pipes / 'out/1', os.mkfifo)
        self.replace(self.pipes / 'out/2', lambda path: path.write_text(''))
        opened, real = [], os.open

        def watch(path, flags, *rest):
            opened.append(str(Path(path).relative_to(self.pipes)))
            return real(path, flags, *rest)
        with patch.object(mac.os, 'open', watch):
            self.pipe('wake', 0)
        self.assertEqual(opened, ['in/2', 'in/3', 'out/3'])

    def test_a_pipe_put_in_its_place_ends_that_connection_and_names_the_next(self):
        self.replace(self.pipes / 'in/1', os.mkfifo)
        bell = os.open(self.state / 'bell', os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, bell)
        with self.assertRaises(SystemExit) as ended:
            self.pipe('in', 1)
        self.assertEqual(ended.exception.code, 1)
        self.assertEqual(((self.pipes / 'now').read_text().split(), os.read(bell, 99)), (['2'], b'down 1\n'))

    def test_a_link_in_place_of_the_name_of_the_next_is_not_written_through(self):
        target = self.tmp / 'target'
        target.write_text('mine')
        self.replace(self.pipes / 'now', lambda path: path.symlink_to(target))
        bell = os.open(self.state / 'bell', os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, bell)
        self.pipe('down', 1)
        self.assertEqual(target.read_text(), 'mine')


@unittest.skipIf(sys.platform == 'win32', 'named pipes and a POSIX shell')
class BrokerTests(unittest.TestCase):
    """The broker as the launcher becomes it, with a stand-in for Istaryo's server and no profile around the client."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.said, self.server = self.tmp / 'said', self.tmp / 'server.py'

    def run_client(self, script, server):
        self.server.write_text('import os, sys, time\n'
                               f'note = lambda what: open({str(self.said)!r}, "a").write(f"{{time.time()}} {{os.getpid()}} {{what}}\\n")\n'
                               'note("start")\n' + server, encoding='utf-8')
        mac._fresh(self.tmp / mac.STATE)
        (self.tmp / mac.STATE / 'settle.json').write_text('{}')
        with patch.object(mac.os, 'execve') as became:
            mac._broker(self.tmp, f'exec {sys.executable} {self.server}', ['/bin/sh', '-c', script], {
                'PATH': os.environ['PATH'], 'HOME': str(self.tmp), 'CFFIXED_USER_HOME': str(self.tmp)})
        program, argv, env = became.call_args.args
        done = subprocess.run([program, *argv[1:]], env=env, cwd=self.tmp, capture_output=True, encoding='utf-8', stdin=subprocess.DEVNULL, timeout=60)
        notes = [line.split() for line in self.said.read_text(encoding='utf-8').splitlines()]
        pids = {int(pid) for _, pid, _ in notes}
        deadline = time.monotonic() + 10
        while (left := [pid for pid in pids if self.lives(pid)]) and time.monotonic() < deadline:
            time.sleep(.05)
        self.assertEqual(left, [])  # no server outlives the run, the one still waiting included
        return done, notes

    def lives(self, pid):
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False

    def test_a_client_that_connects_again_gets_a_server_of_its_own_that_already_runs(self):
        connect = f'sh {self.tmp}/.tools/connect'
        done, notes = self.run_client(
            f'echo one | {connect} >first & client=$!; until [ -s first ]; do sleep .05; done; kill $client; '
            f'echo two | {connect} >second; echo three | {connect} >third; cat first second third',
            'for line in sys.stdin: print(f"{os.getpid()} heard " + line.strip(), flush=True)\ntime.sleep(2)\nnote("end")\n')
        answers = [line.split(' ', 1) for line in done.stdout.splitlines()]
        self.assertEqual([heard for _, heard in answers], ['heard one', 'heard two', 'heard three'], done.stderr)
        self.assertEqual(len({pid for pid, _ in answers}), 3)
        started = {pid: float(at) for at, pid, what in notes if what == 'start'}
        ended = {pid: float(at) for at, pid, what in notes if what == 'end'}
        self.assertLess(started[answers[1][0]], ended[answers[0][0]])  # ready before the first one had ended

    def test_an_unused_spare_ends_and_its_replacement_waits_for_the_previous_server(self):
        with patch.object(mac, 'BROKER', mac.BROKER.replace('spare=60', 'spare=1')):
            done, notes = self.run_client(late_reconnect(f'sh {self.tmp}/.tools/connect'),
                                          'for line in sys.stdin: print(f"{os.getpid()} " + line.strip(), flush=True)\nnote("end")\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        check_late_reconnect(self, done.stdout, notes)

    def test_a_server_that_does_not_answer_later_is_let_go_and_tried_again(self):
        connect = f'sh {self.tmp}/.tools/connect'
        done, notes = self.run_client(
            f'echo one | {connect}; echo two | {connect}; until [ "$(grep -c start {self.said})" -ge 3 ]; do sleep .05; done; echo three | {connect}',
            f'if open({str(self.said)!r}).read().count("start") == 2: sys.exit()\n'
            'for line in sys.stdin: print("heard " + line.strip(), flush=True)\n')
        self.assertEqual(done.stdout.splitlines(), ['heard one', 'heard three'], done.stderr)

    def test_without_a_first_answer_the_client_does_not_start(self):
        done, _ = self.run_client('echo started', '')
        self.assertEqual((done.returncode, done.stdout), (78, ''))
        self.assertIn("istaryo-sandbox: Istaryo's tools did not start", done.stderr)


if __name__ == '__main__':
    unittest.main()
