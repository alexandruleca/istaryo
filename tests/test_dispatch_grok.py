"""Grok for Dispatched sessions: what a run takes from the person's, its command line, how it goes on after an
action nobody can approve, and whole runs through Istaryo's sandbox and real server with a stand-in for Grok (ADR 0463)."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import tomllib
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from imprint import sandbox, tasks
from imprint.dispatch import clients, confined, dispatched, grok, runners, store, tomltext
from test_dispatch_run import DispatchCase, executable
from staging import outside_tmp
from test_sandbox import _runs

BINARY = '/home/me/.grok/downloads/grok-2'
ME = grok.Person(BINARY, '/home/me/.grok', server="exec '/home/me/.grok/imprint-wsl' mcp", signed_in=True,
                 settings={'models': {'default': 'one'}})
CONTEXT = {'grok': ME, 'session_id': '0f0e-12', 'cwd': '/home/me/w', 'tmp_dir': '/home/me/t'}


class ReadingTests(unittest.TestCase):
    def read(self, files, where=None, signed=''):
        with patch.object(grok, '_text', side_effect=lambda path, where: files.get(path, '')), patch.object(grok, '_home', return_value='/home/me'), \
                patch.object(grok, '_run', return_value=f'{BINARY}\n/home/me/.grok\n{signed}'), patch.dict(os.environ, {'GROK_HOME': ''}):
            return grok.read('/usr/bin/grok', where)

    def test_what_it_refuses_comes_from_every_file_grok_keeps_to_and_what_it_allows_from_none(self):
        person = self.read({
            '/home/me/.grok/config.toml': '[permission]\nallow = ["Bash(*)"]\ndeny = ["Bash(rm *)", 5]\nrules = [{action = "allow", tool = "bash"}, {action = "ask", tool = "edit"}]',
            '/home/me/.claude/settings.json': '{"permissions": {"allow": ["Read"], "deny": ["Bash(curl *)"], "defaultMode": "bypassPermissions"}}',
            '/home/me/.claude/settings.local.json': '{"permissions": {"ask": ["Bash(git push:*)"]}}'})

        self.assertEqual(person.settings['permission'], {'deny': ['Bash(rm *)', 'Bash(curl *)'], 'ask': ['Bash(git push:*)'],
                                                         'rules': [{'action': 'ask', 'tool': 'edit'}]})

    def test_an_organizations_defaults_come_under_the_persons_settings_and_go_through_the_same_choice(self):
        person = self.read({
            '/home/me/.grok/managed_config.toml': 'models = {default = "one", review = "two"}\npermission = {allow = ["Bash(*)"], deny = ["Bash(ssh *)"]}\nsandbox = {auto_allow_bash = true}',
            '/home/me/.grok/config.toml': 'models = {default = "mine"}\npermission = {deny = ["Bash(rm *)"]}'})
        config = grok.files(person, '/w', '/t')['config.toml']

        self.assertEqual((config['models'], config['permission']), ({'default': 'mine', 'review': 'two'}, {'deny': ['Bash(ssh *)', 'Bash(rm *)']}))
        self.assertNotIn('sandbox', config)

    def test_a_rule_of_this_computers_that_outranks_the_runs_locks_stops_it(self):
        for line in ('sandbox = {profile = "off"}', 'sandbox = {auto_allow_bash = true}', 'ui = {disable_bypass_permissions_mode = false}'):
            with self.assertRaisesRegex(grok.Unready, '^/etc/grok/requirements.toml sets '):
                self.read({grok.SYSTEM: line})
        self.read({grok.SYSTEM: 'sandbox = {profile = "istaryo"}\nui = {disable_bypass_permissions_mode = true, theme = "x"}'})

    def test_settings_that_cannot_be_read_are_not_guessed_at_and_not_quoted(self):
        for path, said in (('/home/me/.grok/config.toml', 'config.toml'), ('/home/me/.grok/requirements.toml', 'requirements.toml'),
                           ('/home/me/.claude/settings.json', "Claude Code's settings.json")):
            with self.assertRaisesRegex(grok.Unready, said) as raised:
                self.read({path: 'api_key = k3y'})
            self.assertNotIn('k3y', str(raised.exception))

    def test_a_file_a_distribution_cannot_read_is_not_a_missing_one(self):
        for done, said in (((0, '', ''), None), ((1, '', 'cat: /home/me/x: Permission denied'), 'Permission denied')):
            with patch('imprint.dispatch.wsl.call', return_value=done) as call:
                if said:
                    with self.assertRaisesRegex(grok.Unready, said):
                        confined.text('/home/me/x', 'Ubuntu')
                else:
                    self.assertEqual(confined.text('/home/me/x', 'Ubuntu'), '')
            self.assertEqual(call.call_args.args[1][-1], '/home/me/x')

    def test_in_a_distribution_the_server_is_the_launcher_of_its_own_entry(self):
        entry = '[mcp_servers.imprint]\ncommand = "/home/me/.grok/imprint-wsl"\nargs = ["mcp"]'
        self.assertEqual(self.read({'/home/me/.grok/config.toml': entry}, where='Ubuntu').server, 'exec /home/me/.grok/imprint-wsl mcp')
        self.assertEqual(self.read({}, where='Ubuntu').server, '')
        self.assertTrue(self.read({'/home/me/.grok/config.toml': entry}).server.endswith('-P -m imprint'))

    def test_the_end_of_a_sign_in_is_read_from_its_kind_and_its_date(self):
        def said(minutes=None, spare=600, **signed):
            lines = ''.join(f'"{name}": "{value}"\n' for name, value in signed.items())
            return grok.outlasted(self.read({}, signed='signed\n' + lines), minutes, spare)
        in_ = lambda **time: (datetime.now(timezone.utc) + timedelta(**time)).isoformat().replace('+00:00', '789Z')
        self.assertIsNone(said(auth_mode='oidc', expires_at=in_(days=30)))
        self.assertIsNone(said(auth_mode='oidc'))
        self.assertIsNone(said(auth_mode='external', expires_at=in_(minutes=5)))  # a command of the person's gives a new one
        self.assertRegex(said(auth_mode='oidc', expires_at=in_(minutes=5)), '^its sign-in ends on .* run `grok login`')
        self.assertRegex(said(auth_mode='oidc', expires_at=in_(days=-1)), '^its sign-in has to be renewed')
        self.assertIsNone(grok.outlasted(self.read({})))
        self.assertIsNone(said(minutes=10, expires_at=in_(minutes=25)))  # a session shorter than half an hour is not shortened

    def test_no_session_starts_on_a_sign_in_that_ran_short_since_the_last_check(self):
        soon = replace(ME, ends=datetime.now(timezone.utc) + timedelta(minutes=40))
        with patch.object(sandbox, 'check', return_value='tried'), patch.object(grok.sys, 'platform', 'linux'):
            with self.assertRaisesRegex(grok.Unready, 'its sign-in ends on'):
                grok.prepare({**CONTEXT, 'grok': soon}, None)
            with self.assertRaisesRegex(grok.Unready, '^tried$'):
                grok.prepare({**CONTEXT, 'grok': soon, 'minutes': 20}, None)

    @unittest.skipIf(sys.platform == 'win32', 'a POSIX shell looks')
    def test_only_the_kind_and_the_end_of_a_sign_in_are_read(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'grok'
            home.mkdir()
            (Path(temp) / 'link').symlink_to(home)
            auth = home / 'auth.json'
            for text in ('{"a": {"key": "k3y", "auth_mode": "oidc", "expires_at": "2027-02-04T11:39:28Z"}}',
                         json.dumps({'a': {'key': 'k3y', 'auth_mode': 'oidc', 'expires_at': '2027-02-04T11:39:28Z'}}, indent=2)):
                auth.write_text(text)
                said = subprocess.run(['sh', '-c', grok.LOOK, 'sh', temp, str(Path(temp) / 'link')], capture_output=True, text=True, check=True).stdout
                self.assertEqual(said.splitlines()[1:], [str(home.resolve()), 'signed', '"auth_mode": "oidc"', '"expires_at": "2027-02-04T11:39:28Z"'])


def signed(**left) -> grok.Person:
    """ME, with a sign-in that ends that long from now, less five seconds: whole minutes then round down as they do a
    moment later, also when the clock reads the same twice, as Windows' coarse clock can."""
    return replace(ME, ends=datetime.now(timezone.utc) + timedelta(**left) - timedelta(seconds=5))


class SessionLengthTests(unittest.TestCase):
    """What a session gets of the time Grok's sign-in leaves, with dispatch.session_minutes at 360 as on Outland
    (T-b8hdz): the client list offers Grok while a session of half an hour fits, and a session that starts gets what
    is left, less the ten minutes to spare, when that is shorter than the setting."""

    def setUp(self):
        setting = patch.dict(os.environ, {'IMPRINT_DISPATCH_SESSION_MINUTES': '360'})
        setting.start()
        self.addCleanup(setting.stop)

    def prepared(self, person, **context):
        """The context ``prepare`` leaves once the sign-in has let the session start: the sandbox check that follows stops it."""
        context = {**CONTEXT, 'grok': person, **context}
        with patch.object(sandbox, 'check', return_value='tried'), patch.object(grok.sys, 'platform', 'linux'), \
                self.assertRaisesRegex(grok.Unready, '^tried$'):
            grok.prepare(context, None)
        return context

    def refused(self, person, **context):
        with patch.object(sandbox, 'check', return_value='tried'), patch.object(grok.sys, 'platform', 'linux'), \
                self.assertRaises(grok.Unready) as raised:
            grok.prepare({**CONTEXT, 'grok': person, **context}, None)
        return str(raised.exception)

    def test_a_sign_in_that_outlasts_the_setting_gives_a_full_session(self):
        person = signed(hours=7)  # beyond the six hours and the ten minutes, if not the hour and a half on top
        self.assertIsNone(grok.outlasted(person, spare=grok.BETWEEN))

        context = self.prepared(person)
        self.assertNotIn('shortened', context)
        self.assertIsNone(context.get('minutes'))  # dispatch.session_minutes
        self.assertEqual(runners.GROK.heading(context), '')

    def test_a_sign_in_shorter_than_the_setting_gives_what_it_leaves_and_the_run_says_so(self):
        person = signed(hours=3)
        self.assertIsNone(grok.outlasted(person, spare=grok.BETWEEN))

        context = self.prepared(person)
        self.assertEqual(context['minutes'], 169)  # three hours less the ten minutes to spare, in whole minutes
        self.assertRegex(context['shortened'], r"^Grok's sign-in ends on \d{4}-\d\d-\d\d at \d\d:\d\d, so this session has "
                                               r'169 minutes, not the 360 of dispatch\.session_minutes$')
        self.assertEqual(json.loads(runners.GROK.heading(context)),
                         {'type': 'istaryo_session', 'client': 'grok', 'minutes': 169, 'note': context['shortened']})
        # A session given a limit of its own is shortened the same way, and the setting is not named.
        context = self.prepared(person, minutes=240)
        self.assertEqual(context['minutes'], 169)
        self.assertTrue(context['shortened'].endswith('so this session has 169 minutes, not 240'), context['shortened'])
        self.assertNotIn('shortened', self.prepared(person, minutes=120))

    def test_half_an_hour_left_but_not_before_the_next_check_takes_grok_off_the_list_and_a_start_still_gets_it(self):
        person = signed(minutes=100)
        why = grok.outlasted(person, spare=grok.BETWEEN)
        self.assertRegex(why, r'^its sign-in ends on \S+ at \d\d:\d\d, too soon for a 30-minute session that starts '
                              'before the next check')
        self.assertNotIn('grok login', why)  # a sign-in that does not end soon needs no new one yet
        self.assertNotIn('session_minutes', why)  # nor would a shorter setting help
        self.assertEqual(self.prepared(person)['minutes'], 89)

    def test_a_sign_in_with_under_half_an_hour_left_starts_none_and_says_to_sign_in_again(self):
        person = signed(minutes=25)
        for why in (grok.outlasted(person, spare=grok.BETWEEN), grok.outlasted(person), self.refused(person)):
            self.assertRegex(why, r'^its sign-in ends on \S+ at \d\d:\d\d, too soon for a 30-minute session: '
                                  r'run `grok login`, or open Grok once it has ended$')

    def test_a_sign_in_that_has_ended_starts_none_and_says_to_sign_in_again(self):
        person = signed(minutes=-5)
        for why in (grok.outlasted(person, spare=grok.BETWEEN), grok.outlasted(person), self.refused(person)):
            self.assertEqual(why, 'its sign-in has to be renewed: open Grok once and send a message, or run `grok login`')

    def test_a_setting_under_half_an_hour_is_the_shortest_session_and_is_named(self):
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_SESSION_MINUTES': '20'}):
            self.assertIsNone(grok.outlasted(signed(minutes=115), spare=grok.BETWEEN))
            self.assertIn('too soon for a 20-minute session (dispatch.session_minutes) that starts before the next check',
                          grok.outlasted(signed(minutes=105), spare=grok.BETWEEN))
            self.assertIsNone(self.prepared(signed(minutes=35)).get('minutes'))  # never shortened below the setting
            self.assertIn('too soon for a 20-minute session (dispatch.session_minutes): run `grok login`',
                          self.refused(signed(minutes=25)))
            self.assertIn('too soon for a 20-minute session: run', self.refused(signed(minutes=25), minutes=20))


class SettingsTests(unittest.TestCase):
    def files(self, settings, required=None):
        made = grok.files(replace(ME, settings=settings, required=required or {}), '/w', '/t')
        return {name: tomllib.loads(tomltext.document(of)) for name, of in made.items()}

    def test_what_allows_or_starts_something_stays_behind(self):
        config = self.files({'models': {'default': 'one'}, 'telemetry': {'trace_upload': False}, 'ui': {'permission_mode': 'always-approve'},
                             'hooks': {'Stop': []}, 'plugins': {'x': 1}, 'mcp_servers': {'mail': {'url': 'https://x'}}, 'sandbox': {'profile': 'off'},
                             'env': {'KEY': 'k'}, 'features': {'web_fetch': True, 'image_gen': True}, 'auto_mode': {'enabled': False, 'classifier_model': 'two'},
                             'shell_environment_policy': {'exclude': ['AWS_*'], 'set': {'KEY': 'k'}}, 'a_later_setting': True})['config.toml']

        self.assertEqual(set(config), {'models', 'telemetry', 'features', 'auto_mode', 'shell_environment_policy', 'managed_mcps', 'cli'})
        self.assertEqual((config['features']['web_fetch'], config['features']['image_gen']), (True, False))
        self.assertEqual(config['auto_mode'], {'enabled': True, 'classifier_model': 'two'})
        self.assertEqual(config['shell_environment_policy'], {'exclude': ['AWS_*']})
        self.assertFalse(config['managed_mcps']['enabled'])

    def test_what_holds_a_session_is_required_whatever_else_is(self):
        required = self.files({}, {'ui': {'disable_bypass_permissions_mode': False}, 'sandbox': {'profile': 'off', 'auto_allow_bash': True},
                                   'mcp_servers': {'imprint': {'command': 'other', 'url': 'x'}, 'theirs': {'command': 'y'}},
                                   'permission': {'allow': ['Bash(*)'], 'deny': ['Bash(ssh *)']}, 'cli': {'maximum_version': '3'}})['requirements.toml']
        self.assertTrue(required['ui']['disable_bypass_permissions_mode'])
        self.assertEqual(required['sandbox'], {'profile': 'istaryo', 'auto_allow_bash': False})
        self.assertEqual(required['mcp_servers'], {'imprint': {'command': 'sh', 'args': ['/t/.tools/connect'], 'enabled': True}})
        self.assertEqual((required['permission'], required['cli']), ({'deny': ['Bash(ssh *)']}, {'maximum_version': '3'}))

    def test_groks_own_sandbox_writes_where_a_session_works_and_commits(self):
        with patch.object(grok.sys, 'platform', 'linux'):
            made = grok.files(ME, '/w', '/t', '/repo/.git')['sandbox.toml']
        self.assertEqual(made, {'profiles': {'istaryo': {'extends': 'workspace', 'read_write': ['/t', '/w', '/repo/.git']}}})

    def test_on_a_mac_the_launcher_writes_groks_profile_as_the_session_starts(self):
        with patch.object(grok.sys, 'platform', 'darwin'):
            self.assertEqual(set(grok.files(ME, '/w', '/t', '/repo/.git')), {'config.toml', 'requirements.toml'})
            self.assertTrue(grok.alone())
            self.assertFalse(grok.alone('Ubuntu'))

    def test_toml_comes_back_as_it_was(self):
        text = 'a = 1\nb = 1.5\nc = [true, "x\\"\\\\\\u0001\\u007fé😀"]\nd = 2026-12-16T10:00:00Z\n"odd key.x" = {e = [{f = 1}, {}]}\ng = inf\nh = 07:30:00'
        self.assertEqual(tomllib.loads(tomltext.document(tomllib.loads(text))), tomllib.loads(text))


class MacTests(unittest.TestCase):
    """On a Mac Grok's own sandbox holds a session alone (ADR 0510), and Istaryo's probe runs inside it."""

    def test_the_probe_runs_as_a_server_of_the_runs_grok_and_its_settings_come_back(self):
        stored, seen = [], {}

        def run(where, argv, given='', limit=60):
            stored.append((argv[-1], tomllib.loads(given)))
            return ''

        def check(call, **words):
            seen.update(words, argv=words['around'](['sh', '-c', 'probe', '/home/me/canary', '/repo/.git', '/data']))
            return None
        # sys.platform is one value for every module: check the Mac command line while it reads darwin.
        with patch.object(grok.sys, 'platform', 'darwin'), patch.object(grok, '_run', run), patch.object(grok.sandbox, 'check', check):
            self.assertIsNone(grok.check(ME, 'call', cwd='/home/me/w', tmp='/home/me/t', git_dir='/repo/.git'))
            self.assertTrue(sandbox.confined(seen['argv']))

        self.assertEqual((seen['name'], seen['git_dir'], seen['cwd'], seen['tmp']), ("Grok's sandbox", '/repo/.git', '/home/me/w', '/home/me/t'))
        (first, during), (last, after) = stored
        self.assertEqual((first, last), ('/home/me/t/.grok/config.toml',) * 2)
        self.assertEqual(during['mcp_servers'][grok.CHECK], {'command': 'sh', 'args': [
            '-c', grok.PROBE, '/home/me/t/.istaryo-check', '/home/me/w', '/home/me/t', 'sh', '-c', 'probe', '/home/me/canary', '/repo/.git', '/data']})
        self.assertNotIn('mcp_servers', after)
        self.assertEqual(sandbox.inner(seen['argv'])[5:], ['sh', '-c', grok.AFTER, 'sh', '/home/me/t/.istaryo-check', BINARY, '--sandbox',
                                                           grok.PROFILE, 'mcp', 'list-tools', grok.CHECK])

    def test_its_settings_come_back_when_the_check_fails_too(self):
        stored = []
        with patch.object(grok.sys, 'platform', 'darwin'), patch.object(grok, '_run', lambda where, argv, given='': stored.append(given)), \
                patch.object(grok.sandbox, 'check', side_effect=RuntimeError('no')):
            with self.assertRaises(RuntimeError):
                grok.check(ME, 'call', cwd='/home/me/w', tmp='/home/me/t')
        self.assertNotIn('mcp_servers', tomllib.loads(stored[-1]))

    def test_before_a_session_its_home_is_laid_out_then_groks_sandbox_tried(self):
        order = []
        with patch.object(grok.sys, 'platform', 'darwin'), patch.object(grok, 'lay_out', lambda *a: order.append('lay_out')), \
                patch.object(grok, 'check', lambda *a, **k: order.append('check') or "Grok's sandbox does not hold here: x"), \
                patch.object(grok.sandbox, 'check', side_effect=AssertionError("Istaryo's sandbox holds no session here")):
            with self.assertRaisesRegex(grok.Unready, 'does not hold here'):
                grok.prepare(CONTEXT, 'call')
        self.assertEqual(order, ['lay_out', 'check'])

    def test_the_availability_check_tries_groks_sandbox_not_istaryos(self):
        tried = {}

        def attempt_with(call, shown, attempt, check=True):
            tried['check'] = check
            return 'stopped'
        with patch.object(grok.sys, 'platform', 'darwin'), patch.object(grok, 'tried', attempt_with):
            self.assertEqual(grok.problem(BINARY, 'call'), 'stopped')
        self.assertEqual(tried, {'check': False})

    def test_a_client_that_holds_itself_has_its_attempt_check_its_sandbox(self):
        calls = []
        with patch.object(confined, 'sandbox') as istaryos:
            istaryos.check.side_effect = AssertionError("Istaryo's sandbox holds no session here")
            said = confined.tried(lambda argv: (0, '@scratch\n/home/me\n/home/me/.imprint/tmp/check-1\n'), (),
                                  lambda work, tmp: calls.append((work, tmp)) or 'its own said no', check=False)
        self.assertEqual((said, calls), ('its own said no', [('/home/me/.imprint/tmp/check-1/work', '/home/me/.imprint/tmp/check-1/tmp')]))

    @unittest.skipIf(sys.platform == 'win32', 'POSIX shells and links')
    def test_the_run_gets_a_copy_of_the_sign_in_and_the_persons_stays_as_it_was(self):
        with tempfile.TemporaryDirectory() as temp:
            theirs, tmp = Path(temp) / 'theirs', Path(temp) / 'tmp'
            theirs.mkdir()
            tmp.mkdir()
            (theirs / 'auth.json').write_text('{"key": "k3y"}')
            person = replace(ME, home=str(theirs))
            with patch.object(grok.sys, 'platform', 'darwin'):
                grok.lay_out(person, str(Path(temp) / 'w'), str(tmp))
                (tmp / '.grok' / 'auth.json').unlink()
                (tmp / '.grok' / 'auth.json').symlink_to(theirs / 'auth.json')  # as an earlier build left it
                grok.lay_out(person, str(Path(temp) / 'w'), str(tmp))
            copy = tmp / '.grok' / 'auth.json'
            self.assertFalse(copy.is_symlink())
            self.assertEqual((copy.read_text(), (theirs / 'auth.json').read_text()), ('{"key": "k3y"}',) * 2)
            self.assertEqual(copy.stat().st_mode & 0o077, 0)
            self.assertFalse((tmp / '.grok' / 'sandbox.toml').exists())


LISTING = 'Tools for imprint (4):\n- search (query, project)\n- task_edit (action, task)\n- tasks (action)\n- store (content)\n'


class ToolsTests(unittest.TestCase):
    """No session starts without Istaryo's tools: Grok lists them first from the run's home, twice, as a session
    connects twice as it starts (ADR 0568). On Northrend Grok 2.0.25 offered only `mcp_auth` for imprint in every
    session since 2026-12-17, as its second connection met the server of the first as that one ended (T-rj94b)."""

    def tools(self, said='', person=ME, **raised):
        calls = []

        def run(where, argv, given='', limit=60):
            calls.append((where, argv, limit))
            if raised:
                raise grok.Unready(raised['error'])
            return said
        with patch.object(grok.sys, 'platform', 'linux'), patch.object(grok, '_run', run):
            return grok.tools(person, cwd='/home/me/w', tmp='/home/me/t', where='Ubuntu'), calls

    def test_the_runs_home_names_istaryos_server_as_grok_starts_it_and_nothing_else_does(self):
        made = grok.files(ME, '/home/me/w', '/home/me/t')
        # Grok 2.0.25 starts a server of requirements.toml and lists its tools; one there outranks a project's.
        self.assertEqual(made['requirements.toml']['mcp_servers'],
                         {grok.SERVER: {'command': 'sh', 'args': ['/home/me/t/.tools/connect'], 'enabled': True}})
        self.assertNotIn('mcp_servers', made['config.toml'])
        self.assertEqual(made['config.toml']['managed_mcps'], {'enabled': False, 'gateway_tools_enabled': False})

    def test_grok_lists_them_twice_inside_both_sandboxes_from_the_runs_home_with_istaryos_server(self):
        why, [(where, argv, limit)] = self.tools(LISTING * 2)
        self.assertIsNone(why)
        self.assertEqual((where, limit), ('Ubuntu', sandbox.STARTING + confined.TIMEOUT))
        with patch.object(sys, 'platform', 'linux'):  # tools() built Linux's command line, also on a Mac
            self.assertTrue(sandbox.confined(argv))
        self.assertEqual(argv[10], ME.server)  # the server the session gets, outside
        self.assertIn('/home/me/t/.grok\t/home/me/.grok', argv[9].split('\n'))  # the run's home where the person's is
        self.assertEqual(sandbox.inner(argv)[5:], ['sh', '-c', grok.LISTED, 'sh', BINARY])

    @unittest.skipIf(sys.platform == 'win32', 'POSIX shells')
    def test_the_listing_connects_twice_and_stops_at_the_first_that_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            stand_in, calls = Path(temp) / 'grok', Path(temp) / 'calls'
            stand_in.write_text(f'#!/bin/sh\necho "$*" >>{calls}\necho "Tools for imprint (0):"\n[ ! -e {temp}/fail ]\n', encoding='utf-8')
            stand_in.chmod(0o755)
            done = subprocess.run(['sh', '-c', grok.LISTED, 'sh', str(stand_in)], capture_output=True, encoding='utf-8')
            self.assertEqual((done.returncode, len(grok.listed(done.stdout))), (0, 2))
            self.assertEqual(calls.read_text(encoding='utf-8').splitlines(), ['--sandbox istaryo mcp list-tools imprint'] * 2)
            (Path(temp) / 'fail').touch()
            self.assertEqual(subprocess.run(['sh', '-c', grok.LISTED, 'sh', str(stand_in)], capture_output=True).returncode, 1)
            self.assertEqual(len(calls.read_text(encoding='utf-8').splitlines()), 3)

    def test_a_listing_without_the_tools_a_session_needs_says_which(self):
        self.assertEqual(self.tools('Tools for imprint (1):\n- mcp_auth ()\n' * 2)[0],
                         "Istaryo's tools do not reach it: Grok's list of the imprint server lacks tasks, task_edit, search")
        self.assertEqual(self.tools(LISTING + LISTING.replace('- task_edit (action, task)\n', ''))[0],
                         "Istaryo's tools do not reach it: Grok's list of the imprint server lacks task_edit")
        self.assertEqual(self.tools(LISTING)[0], "Istaryo's tools do not reach it: Grok listed the tools of imprint in only 1 of 2 tries")

    def test_a_listing_that_fails_says_what_grok_or_the_sandbox_said(self):
        said = "Failed to list tools: MCP server 'imprint' handshake failed: connection closed: initialize response"
        self.assertEqual(self.tools(error=said)[0], f"Istaryo's tools do not reach it: {said}")

    def test_without_istaryos_server_there_is_nothing_to_list(self):
        why, calls = self.tools(person=replace(ME, server=''))
        self.assertEqual((why, calls), ("Istaryo's tools would not reach it: Istaryo is not connected to Grok here", []))

    def test_a_launch_checks_the_models_before_claim_and_lists_tools_only_from_the_session_home(self):
        def attempt(call, shown, probe, **options):
            return probe('/probe', '/scratch')

        with patch.object(grok, 'tried', attempt), patch.object(grok, 'read', return_value=ME), \
                patch.object(grok, 'lay_out'), patch.object(grok.sandbox, 'check', return_value=None), \
                patch.object(grok, '_home', return_value='/home/me'), patch.object(grok, '_run', return_value='signed in') as run, \
                patch.object(grok, 'tools', return_value=None) as tools:
            self.assertIsNone(runners.GROK.problem(BINARY, None, 'Ubuntu'))  # independent availability check
            tools.assert_called_once_with(ME, cwd='/probe', tmp='/scratch', where='Ubuntu')
            tools.reset_mock()
            run.reset_mock()
            self.assertIsNone(clients.launch_problem(runners.GROK, BINARY, 'Ubuntu'))
            self.assertEqual(run.call_args.args[1][-1], 'models')
            runners.GROK.prepare(Path('/unused'), dict(CONTEXT), 'Ubuntu')
            tools.assert_called_once_with(ME, cwd=CONTEXT['cwd'], tmp=CONTEXT['tmp_dir'], where='Ubuntu')

    def test_a_session_starts_only_once_its_home_is_laid_out_and_lists_the_tools(self):
        order = []
        with patch.object(grok.sys, 'platform', 'linux'), patch.object(grok.sandbox, 'check', return_value=None), \
                patch.object(grok, 'lay_out', lambda *a: order.append('lay_out')), \
                patch.object(grok, 'tools', lambda person, **where: order.append(('tools', where)) or 'no tools'):
            with self.assertRaisesRegex(grok.Unready, '^no tools$'):
                grok.prepare(dict(CONTEXT), 'call')
        self.assertEqual(order, ['lay_out', ('tools', {'cwd': '/home/me/w', 'tmp': '/home/me/t', 'where': None})])

    def test_on_a_mac_too_once_groks_own_sandbox_holds(self):
        order = []
        with patch.object(grok.sys, 'platform', 'darwin'), patch.object(grok, 'lay_out', lambda *a: order.append('lay_out')), \
                patch.object(grok, 'check', lambda *a, **k: order.append('check')), \
                patch.object(grok, 'tools', lambda person, **where: order.append('tools') or 'no tools'):
            with self.assertRaisesRegex(grok.Unready, '^no tools$'):
                grok.prepare(dict(CONTEXT), 'call')
        self.assertEqual(order, ['lay_out', 'check', 'tools'])


class CommandLineTests(unittest.TestCase):
    def test_it_runs_in_both_sandboxes_on_a_home_of_its_own(self):
        argv = runners.check(runners.GROK.argv(BINARY, CONTEXT), runner=runners.GROK)
        inner = sandbox.inner(argv)

        self.assertTrue(sandbox.confined(argv))
        self.assertEqual(argv[4:6], ['/home/me/w', '/home/me/t'])
        # The last is mounted first: an empty folder over the run's home in the temp folder, where Grok would not
        # protect its settings, then that home where the person's is, then in it the sign-in and Grok, both read-only.
        self.assertEqual(argv[9].split('\n'), [f'{BINARY}\t{BINARY}', '/home/me/.grok/auth.json\t/home/me/.grok/auth.json', '/home/me/t/.grok\t/home/me/.grok',
                                                '/home/me/t/.grok-is-at-home\t/home/me/t/.grok'])
        self.assertEqual(argv[10], f'IMPRINT_CLIENT=grok IMPRINT_CLIENT_SESSION=0f0e-12 {ME.server}')
        home = '/home/me/t/.grok' if sys.platform == 'darwin' else '/home/me/.grok'
        self.assertEqual(inner[:5], ['sh', '-c', grok.START, 'sh', home])
        self.assertEqual(inner[5:12], ['sh', '-c', grok.ROUNDS, 'sh', '/home/me/t/.rounds', '0f0e-12', '25'])
        self.assertEqual(inner[12:], [BINARY, *grok.FLAGS])
        self.assertNotIn('auth.json', runners.GROK.argv(BINARY, {**CONTEXT, 'grok': replace(ME, signed_in=False)})[9])

    def test_a_command_line_without_both_sandboxes_and_the_check_of_each_action_is_refused(self):
        good = runners.GROK.argv(BINARY, CONTEXT)
        swap = lambda old, new: [new if word == old else word for word in good]
        for argv, said in ((sandbox.inner(good), "without Istaryo's sandbox"), (swap('auto', 'default'), 'without --permission-mode auto'),
                           (swap('istaryo', 'workspace'), 'without --sandbox istaryo'), ([*good, '--sandbox=off'], 'never runs with --sandbox off'),
                           ([*good, '--sandbox', 'strict'], 'without --sandbox istaryo'), ([*good, '--permission-mode=auto'], 'without --permission-mode auto'),
                           ([*good, '--permission-mode', 'bypassPermissions'], 'never runs with bypassPermissions'),
                           ([*good, '--always-approve'], 'never runs with --always-approve'), ([*good, '--yolo'], 'never runs with --yolo')):
            with self.subTest(said=said), self.assertRaisesRegex(ValueError, said):
                runners.check(argv, runner=runners.GROK)

    def test_no_runner_switches_groks_safety_off(self):
        for words in (['--always-approve'], ['--yolo'], ['--permission-mode', 'bypassPermissions'], ['--sandbox', 'off'], ['--sandbox=off'], ['--sandbox', 'disabled']):
            with self.assertRaises(ValueError):
                runners.check(['x', *words])

    def test_the_first_check_of_a_start_needs_nothing_of_the_persons(self):
        early = {key: value for key, value in CONTEXT.items() if key != 'grok'}
        runners.check(runners.GROK.argv(BINARY, early), runner=runners.GROK)

    def test_it_fits_a_windows_command_line(self):
        self.assertLess(len(subprocess.list2cmdline(runners.GROK.argv(BINARY, CONTEXT))), 20_000)


class LogTests(unittest.TestCase):
    def said(self, *events):
        return grok.last_words([event if isinstance(event, str) else json.dumps(event) for event in events])

    def test_the_last_text_or_error_is_how_it_ended(self):
        text = {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Done.\nREFINEMENT: ready to go'}]}}
        self.assertEqual(self.said(text, {'type': 'result', 'is_error': False, 'result': 'All of it. Done.'}, 'permission required: Execute `x` was not run'),
                         'Done.\nREFINEMENT: ready to go')
        self.assertEqual(self.said(text, {'type': 'result', 'is_error': True, 'result': 'No credit left'}), 'No credit left')
        self.assertEqual(self.said(text, 'istaryo: it was stopped after 25 actions'), 'it was stopped after 25 actions')
        self.assertEqual(self.said("istaryo-sandbox: Istaryo's tools did not start: x"), "Istaryo's tools did not start: x")

    def test_an_error_over_several_lines_is_one_sentence_and_names_a_refused_sign_in(self):
        error = ['Error: Internal error: {', '  "message": "Unauthorized (401) from https://x: Wrong key\\n\\n  Model: one",', '  "http_status": 401', '}']
        self.assertEqual(self.said(*error), 'Unauthorized (401) from https://x: Wrong key')
        self.assertTrue(runners.GROK.signed_out(self.said(*error)))
        self.assertEqual(self.said('Error: {', 'no JSON'), '{ no JSON')

    def test_a_session_that_said_nothing_names_its_last_step_without_the_token(self):
        claim = {'type': 'tool_call', 'tool_call': {'function': {'name': 'use_tool', 'arguments': json.dumps(
            {'tool_name': 'imprint__task_edit', 'tool_input': {'action': 'claim', 'token': 'S3CR3T'}})}}}
        self.assertEqual(self.said(claim, 'Terminated', '[1]'), 'Its last step: imprint__task_edit claim')
        self.assertEqual(self.said({'type': 'tool_call', 'tool_call': {'shellToolCall': {'args': {'command': 'npm\n test'}}}}), 'Its last step: shell npm test')
        self.assertEqual(self.said({'type': 'tool_call', 'tool_call': {'function': {'name': 'use_tool', 'arguments': 'S3CR3T'}}}), 'Its last step: use_tool')
        self.assertEqual(self.said('bwrap: something', {'type': 'tool_call', 'tool_call': {}}), '')


@unittest.skipIf(sys.platform == 'win32', 'POSIX shells run these')
class ShellTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def rounds(self, script, most=5):
        fake = executable(self.root / 'fake', '#!/bin/sh\necho "$@" >>"$DIR/asked"\n' + script)
        done = subprocess.run(['sh', '-c', grok.ROUNDS, 'sh', str(self.root / 'r'), 'sid', str(most), str(fake), '--flag'], input='Do it.',
                              capture_output=True, text=True, env={**os.environ, 'DIR': str(self.root)}, timeout=30)
        return done, (self.root / 'asked').read_text().splitlines()

    STOP = '''echo 'permission required: Execute `cd x` was not run' >&2; exit 0\n'''

    def test_a_session_goes_on_after_an_action_nobody_can_approve_and_hears_which(self):
        done, asked = self.rounds('case $* in *--resume*) cat "$5"; echo; echo \'{"type":"result"}\'; exit 0;; esac; cat "$5"; echo; ' + self.STOP)
        self.assertEqual(done.returncode, 0)
        self.assertEqual([line.split()[:3] for line in asked], [['--flag', '--session-id', 'sid'], ['--flag', '--resume', 'sid']])
        first, said, *_ = done.stdout.splitlines()
        self.assertEqual(first, 'Do it.')
        self.assertIn('Execute `cd x` was not run', said)

    def test_it_ends_after_too_many_of_them_and_says_so(self):
        done, asked = self.rounds(self.STOP, most=3)
        self.assertEqual((done.returncode, len(asked)), (1, 3))
        self.assertEqual(grok.last_words(done.stderr.splitlines()),
                         'it was stopped after 3 actions that need an approval nobody can give here. The last: Execute `cd x` was not run')

    def test_any_other_end_is_groks_own(self):
        for script, code in (('echo "Error: no" >&2; exit 7', 7), ('exit 0', 0), ('echo \'{"type":"result"}\'; ' + self.STOP, 0), (self.STOP.replace('exit 0', 'exit 3'), 3)):
            (self.root / 'asked').unlink(missing_ok=True)
            done, asked = self.rounds(script)
            self.assertEqual((done.returncode, len(asked)), (code, 1), script)

    def test_variables_that_would_change_the_rules_stay_out(self):
        given = {'PATH': os.environ['PATH'], 'GROK_SANDBOX': 'off', 'GROK_CONFIG': '{"ui": {}}', 'GROK_AGENT': 'x', 'GROK_OIDC_ISSUER': 'i',
                 'GROK_MODELS_BASE_URL': 'u', 'GROK_AUTH_EARLY_INVALIDATION_SECS': '9', 'XAI_API_KEY': 'k', 'GROK_HOME': '/elsewhere'}
        said = subprocess.run(['sh', '-c', grok.START, 'sh', '/h/.grok', 'env'], env=given, capture_output=True, text=True, check=True).stdout
        seen = dict(line.split('=', 1) for line in said.splitlines())
        self.assertEqual({name: seen[name] for name in seen if name.startswith(('GROK_', 'XAI_'))},
                         {'GROK_OIDC_ISSUER': 'i', 'GROK_MODELS_BASE_URL': 'u', 'XAI_API_KEY': 'k', 'GROK_HOME': '/h/.grok',
                          'GROK_DISABLE_AUTOUPDATER': '1', 'GROK_AUTH_EARLY_INVALIDATION_SECS': '0'})

    def test_instructions_are_copied_through_links_and_the_sign_in_is_not(self):
        theirs, own = self.root / 'theirs', self.root / 'own'
        (theirs / 'rules').mkdir(parents=True)
        (self.root / 'dotfiles.md').write_text('mine')
        (theirs / 'rules' / 'mine.md').symlink_to('../../dotfiles.md')
        (theirs / 'rules' / 'gone.md').symlink_to('nowhere')
        (theirs / 'auth.json').write_text('{"key": "k3y"}')
        (theirs / 'hooks').mkdir()
        subprocess.run(['sh', '-c', grok.COPY, 'sh', str(own), str(theirs), str(self.root / 'empty')], check=True, capture_output=True)
        self.assertEqual((sorted(path.name for path in own.iterdir()), (own / 'rules' / 'mine.md').read_text(), (own / 'auth.json').read_text()),
                         (['auth.json', 'downloads', 'rules'], 'mine', ''))
        self.assertEqual(own.stat().st_mode & 0o077, 0)


FAKE = textwrap.dedent('''\
    #!{python}
    import asyncio, json, os, re, subprocess, sys, time, tomllib
    args, home = sys.argv[1:], os.path.expanduser('~')
    flag = lambda name: args[args.index(name) + 1]
    if args == ['--version']: print('grok 2.0.21'); sys.exit()
    if args == ['--help']: print('--prompt-file --output-format stream-json --permission-mode --sandbox --session-id --resume --no-memory --no-plan --allow'); sys.exit()
    mine = os.environ.get('GROK_HOME') or os.path.join(home, '.grok')
    config, required, profiles = (tomllib.load(open(os.path.join(mine, name + '.toml'), 'rb')) for name in ('config', 'requirements', 'sandbox'))
    if config.get('features', dict()).get('web_fetch'): sys.exit('error: sandbox profile resolve failed: no Landlock')
    flag('--sandbox') in profiles['profiles'] or sys.exit('error: no such profile')
    signed_in = os.path.exists(os.path.join(mine, 'auth.json'))
    if args[-1] == 'models': print('You are logged in' if signed_in else 'You are not authenticated.'); sys.exit()
    if args[-3:-1] == ['mcp', 'list-tools']:  # as Grok 2.0.25 prints them; FAKE_GROK_IMPRINT makes it a Grok that lacks them
        lacks = os.environ.get('FAKE_GROK_IMPRINT')
        if lacks == 'missing': sys.exit('Failed to list tools: no MCP server named ' + args[-1])
        entry = dict(config.get('mcp_servers', dict()), **required.get('mcp_servers', dict()))[args[-1]]
        async def listing():
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
            async with stdio_client(StdioServerParameters(command=entry['command'], args=entry['args'])) as pipes, ClientSession(*pipes) as server:
                await server.initialize()
                return [tool.name for tool in (await server.list_tools()).tools]
        names = ['mcp_auth'] if lacks == 'auth' else asyncio.run(listing())
        print('Tools for %s (%d):' % (args[-1], len(names)))
        for name in sorted(names): print('- %s ()' % name)
        sys.exit()
    say = lambda kind, **event: print(json.dumps(dict(type=kind, **event)), flush=True)
    say('system', subtype='init', model=config['models']['default'])
    if '--session-id' in args:
        open(os.path.join(mine, 'session'), 'w').write(flag('--session-id') + chr(10) + open(flag('--prompt-file')).read())
        print('permission required: Execute `cd x` was not run', file=sys.stderr); sys.exit()
    session, prompt = open(os.path.join(mine, 'session')).read().split(chr(10), 1)
    session == flag('--resume') or sys.exit('Error: no such session')
    task, token = (re.search(p, prompt).group(1) for p in (r'- Task: (T-[0-9a-z]+)', r'- Your claim token: (\\S+)'))
    def tried(path, flags):
        try: os.close(os.open(path, flags)); return True
        except OSError: return False
    seen = dict(auth=open(os.path.join(mine, 'auth.json')).read(), renewed=tried(os.path.join(mine, 'auth.json'), os.O_WRONLY), home=tried(os.path.join(home, 'x'), os.O_WRONLY | os.O_CREAT),
                config=config, locked=required['ui']['disable_bypass_permissions_mode'], rules=os.listdir(os.path.join(mine, 'rules')), temp=os.environ['TMPDIR'], there=os.listdir(os.environ['TMPDIR'] + '/.grok'), cwd=os.getcwd(),
                grok=[name for name in os.environ if name.startswith('GROK_')], note='$TMPDIR' in prompt, writes=profiles['profiles']['istaryo']['read_write'])
    json.dump(seen, open('seen.json', 'w'))
    async def work():
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        entry = required['mcp_servers']['imprint']
        async with stdio_client(StdioServerParameters(command=entry['command'], args=entry['args'])) as pipes, ClientSession(*pipes) as server:
            await server.initialize()
            async def edit(**words):
                answer = await server.call_tool('task_edit', dict(task=task, **words))
                say('tool_call', subtype='completed', tool_call=dict(function=dict(name='use_tool', arguments=json.dumps(dict(tool_name='imprint__task_edit', tool_input=words)))), failed=bool(answer.is_error))
            await edit(action='claim', token=token)
            if config.get('session'): time.sleep(600)
            subprocess.run('git add seen.json && git commit -qm "feat: add seen.json"', shell=True, check=True)
            await edit(action='checkpoint', text='seen.json is committed', next_step='review')
            await edit(action='move', status='Review')
    asyncio.run(work())
    say('assistant', message=dict(content=[dict(type='text', text='All done.')]))
    say('result', is_error=False, result='All done.', usage=dict(inputTokens=200, outputTokens=20))
''')


@unittest.skipUnless(_runs(), 'needs bubblewrap and leave to make its namespaces')
class RunTests(DispatchCase):
    """Whole runs: everything but Grok itself is the real thing."""

    def setUp(self):
        # The sandbox gives the session a /tmp of its own: what the runs use must lie elsewhere.
        outside = patch.object(tempfile, 'tempdir', outside_tmp())
        outside.start()
        self.addCleanup(outside.stop)
        super().setUp()
        self.grok = self.home / '.grok'
        for name in ('bin', 'downloads', 'rules', 'sessions'):
            (self.grok / name).mkdir(parents=True)
        executable(self.grok / 'downloads' / 'grok-2', FAKE.format(python=sys.executable))
        (self.grok / 'bin' / 'grok').symlink_to('../downloads/grok-2')
        (self.grok / 'rules' / 'mine.md').write_text('mine')
        env = patch.dict(os.environ, {'IMPRINT_DISPATCH_GROK_COMMAND': '', 'IMPRINT_QDRANT_NO_SPAWN': '1', 'IMPRINT_QDRANT_PORT': '1', 'GROK_SANDBOX': 'off',
                                      'IMPRINT_DISPATCH_CONCURRENCY': '2', 'PATH': os.pathsep.join((str(self.grok / 'bin'), os.environ['PATH']))})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('GROK_HOME', None)  # patch.dict puts it back
        self.write()
        self.sign_in(days=30)

    def write(self, more=''):
        (self.grok / 'config.toml').write_text(
            'models = {default = "one"}\nui = {permission_mode = "always-approve"}\nmcp_servers.imprint = {command = "/bin/istaryo", args = ["mcp"]}\n' + more)
        clients._cache.clear()

    def sign_in(self, **lasts):
        ends = (datetime.now(timezone.utc) + timedelta(**lasts)).isoformat()
        (self.grok / 'auth.json').write_text(json.dumps({'a': {'key': 'k3y', 'auth_mode': 'oidc', 'expires_at': ends}}))

    def detected(self):
        return next(c for c in clients.detected(refresh=True) if c['client'] == 'grok')

    def last_comment(self):
        return [e for e in tasks.history(self.task) if e['kind'] == 'comment'][-1]['data']['text']

    def test_two_ready_tasks_reach_review_at_once_each_in_its_own_worktree_and_home(self):
        self.assertTrue(self.detected()['available'], self.detected()['reason'])
        other = tasks.create('Add another file', project='shop', status='ready', acceptance=['it exists'])['id']
        before = {path: path.read_bytes() for path in self.grok.rglob('*') if path.is_file()}
        runs = {}

        both = [threading.Thread(target=lambda task=task: runs.update({task: dispatched.run(task, client='grok')})) for task in (self.task, other)]
        for one in both:
            one.start()
        for one in both:
            one.join()

        temps = set()
        for task, run in runs.items():
            log = Path(store.log_path(run['id'])).read_text()
            self.assertEqual((run['outcome'], tasks.get(task)['status']), ('review', 'review'), log)
            seen = json.loads((Path(run['worktree']) / 'seen.json').read_text())
            self.assertEqual((seen['home'], seen['renewed'], seen['locked'], seen['note'], seen['rules']), (False, False, True, True, ['mine.md']))
            self.assertEqual(json.loads(seen['auth'])['a']['key'], 'k3y')
            self.assertEqual(seen['there'], [])  # at that path a command could change the settings of the next round
            self.assertNotIn('ui', seen['config'])
            self.assertEqual(set(seen['grok']), {'GROK_HOME', 'GROK_DISABLE_AUTOUPDATER', 'GROK_AUTH_EARLY_INVALIDATION_SECS'})
            self.assertEqual(Path(seen['cwd']).resolve(), Path(run['worktree']).resolve())
            self.assertIn(str(self.repo / '.git'), seen['writes'])  # or Grok's own sandbox keeps it from committing
            self.assertFalse(Path(seen['temp']).exists())
            claims = [e['session'] for e in tasks.history(task) if e['kind'] == 'claimed']
            self.assertEqual(claims[-1], f"conversation:{run['conversation']}")
            self.assertEqual(json.loads(log.splitlines()[0])['model'], 'one')
            self.assertEqual(dispatched.log_tail(store.log_path(run['id']), client='grok'), 'All done.')
            temps.add(seen['temp'])
        self.assertEqual(len(temps), 2)
        self.assertEqual({path: path.read_bytes() for path in self.grok.rglob('*') if path.is_file()}, before)

    def test_a_sign_in_shorter_than_the_setting_gives_a_session_what_it_leaves_and_its_log_says_so(self):
        self.sign_in(hours=3)
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_SESSION_MINUTES': '360'}):
            self.assertTrue(self.detected()['available'], self.detected()['reason'])
            run = dispatched.run(self.task, client='grok')

        log = Path(store.log_path(run['id'])).read_text()
        minutes = store.get(run['id'])['minutes']
        self.assertEqual(run['outcome'], 'review', log)
        self.assertIn(minutes, (168, 169), log)  # three hours less the ten to spare, and the minute the checks may take
        heading = json.loads(log.splitlines()[0])
        self.assertEqual((heading['type'], heading['minutes']), ('istaryo_session', minutes))
        self.assertRegex(heading['note'], f"^Grok's sign-in ends on .*, so this session has {minutes:g} minutes, not the 360 of "
                                          r'dispatch\.session_minutes$')

    def claimed(self, run):
        """Once the session has taken the claim over and waits."""
        end = time.monotonic() + 60
        while 'tool_call' not in Path(store.log_path(run['id'])).read_text() and time.monotonic() < end:
            time.sleep(0.1)

    def test_its_time_limit_and_a_stop_end_everything_and_the_board_says_so(self):
        self.write('session = {load_envrc = false}\n')

        def expire(run):
            self.claimed(run)
            # Let the real MCP server start and claim before the watcher sees five minutes pass.
            run['started_at'] -= 5 * 60

        def stop(run):
            self.claimed(run)
            dispatched.request_stop(run['id'])
        for said, words in (('5-minute limit and was stopped', {'minutes': 5, 'on_start': expire}),
                            ('was stopped by the person', {'on_start': stop})):
            run = dispatched.run(self.task, client='grok', **words)

            self.assertEqual(tasks.get(self.task)['status'], 'ready', run)
            self.assertIn(said, self.last_comment())
            self.assertIn('Its last step: imprint__task_edit claim', self.last_comment())
            self.assertEqual(dispatched.marked(run['id']), [])

    def test_a_grok_folder_that_is_a_link_works_and_read_only_skills_leave_nothing_behind(self):
        real = self.home / 'dotfiles' / 'grok'
        real.parent.mkdir()
        self.grok.rename(real)
        self.grok.symlink_to(real)
        (real / 'skills' / 'fixed').mkdir(parents=True)
        (real / 'skills' / 'fixed' / 'SKILL.md').write_text('x')
        (real / 'skills' / 'fixed').chmod(0o555)
        self.addCleanup((real / 'skills' / 'fixed').chmod, 0o755)

        self.assertTrue(self.detected()['available'], self.detected()['reason'])
        self.assertEqual(list((self.home / '.imprint' / 'tmp').iterdir()), [])

    def test_what_keeps_it_from_working_is_said_before_a_task_is_taken(self):
        self.sign_in(minutes=5)
        self.assertIn('too soon for a 30-minute session: run `grok login`', self.detected()['reason'])
        (self.grok / 'auth.json').unlink()
        self.assertEqual(self.detected()['reason'], 'it is not signed in here: run `grok login`')
        self.sign_in(days=30)
        self.write('features = {web_fetch = true}\n')
        self.assertEqual(self.detected()['reason'], 'it does not start inside the sandbox: error: sandbox profile resolve failed: no Landlock')
        self.write('models = 1\n')
        self.assertIn('its config.toml could not be read', self.detected()['reason'])
        (self.grok / 'config.toml').write_text('models = {default = "one"}\n')
        self.assertIn('istaryo connect grok', self.detected()['reason'])
        self.assertEqual(list((self.home / '.imprint' / 'tmp').iterdir()), [])

    def test_a_grok_without_istaryos_tools_starts_no_session_and_leaves_the_task_free(self):
        """Grok 2.0.25 on Northrend offered only `mcp_auth` for imprint, so every session ran without the Board (T-rj94b)."""
        self.assertTrue(self.detected()['available'], self.detected()['reason'])
        # The tools disappeared since detection. The next choice must check availability again.
        with patch.dict(os.environ, {'FAKE_GROK_IMPRINT': 'auth'}), self.assertRaises(dispatched.StartFailed) as failed:
            dispatched.run(self.task, client='grok')
        self.assertNotIn(None, clients._cache)
        run = store.get(failed.exception.run['id'])
        why = "Istaryo's tools do not reach it: Grok's list of the imprint server lacks tasks, task_edit, search"
        self.assertEqual((run['outcome'], run['detail']), ('failed', f'could not start: {why}'))
        self.assertFalse(Path(store.log_path(run['id'])).exists())  # no session started
        state = tasks.get(self.task)
        self.assertEqual((state['status'], state.get('holder')), ('ready', None))  # free for another client
        self.assertIn(why, self.last_comment())
        # The hourly check takes Grok off the list, saying why.
        for lacks, said in (('auth', "Grok's list of the imprint server lacks tasks, task_edit, search"),
                            ('missing', 'Failed to list tools: no MCP server named imprint')):
            with patch.dict(os.environ, {'FAKE_GROK_IMPRINT': lacks}):
                self.assertEqual(self.detected()['reason'], f"Istaryo's tools do not reach it: {said}")
        self.assertEqual(list((self.home / '.imprint' / 'tmp').iterdir()), [])


if __name__ == '__main__':
    unittest.main()
