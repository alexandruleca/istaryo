"""Claude Code and Codex as hosted sessions through their ACP adapters (ADR
0530): how each starts, the modes it is set to and those it is never run in,
the questions it asks as ACP elicitation forms, and a terminal conversation
continued as a hosted one, from History or as ``istaryo rc take`` asked for it
(ADR 0697). Sessions are driven against the fake ACP agent of ``test_hosted_sessions``."""
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from dashboard_client import dashboard_client
from imprint import agent_activity, hook_entry, hosted, hosted_api, permission_prompts as pp
from imprint.api import app
from imprint.hosted import adapters, clients, sessions
from test_hosted_sessions import FAKE, PromptCase, wait_until

CLAUDE_FORM = {'mode': 'form', 'sessionId': 's', 'toolCallId': 't', 'message': 'Which greeting?', 'requestedSchema': {
    'type': 'object', 'properties': {
        'question_0': {'type': 'string', 'oneOf': [{'const': 'hi', 'title': 'hi'}, {'const': 'hello', 'title': 'hello'}]},
        'question_0_custom': {'type': 'string', 'title': 'Other'}}}}


class StartTests(unittest.TestCase):
    def setUp(self):
        found = patch.object(adapters, 'node', return_value=('/home/a/.local/bin/node', '/home/a/.local/bin/npx'))
        found.start()
        self.addCleanup(found.stop)

    def test_claude_code_runs_the_pinned_adapter_on_the_persons_own_claude(self):
        argv = adapters.CLAUDE.argv('/home/a/.local/bin/claude', 'Ubuntu')
        self.assertEqual(argv, ['sh', '-c', adapters.START, 'sh', '/home/a/.local/bin',
                                'CLAUDE_CODE_EXECUTABLE=/home/a/.local/bin/claude', '/home/a/.local/bin/npx', '--yes',
                                '@agentclientprotocol/claude-agent-acp@0.118.1'])

    def test_codex_runs_the_pinned_adapter_on_the_persons_own_codex_without_a_browser(self):
        argv = adapters.CODEX.argv('/usr/bin/codex', None)
        self.assertEqual(argv[5:], ['CODEX_PATH=/usr/bin/codex', 'NO_BROWSER=1', '/home/a/.local/bin/npx', '--yes',
                                    '@agentclientprotocol/codex-acp@2.16.1'])

    def test_offline_npx_may_only_run_an_adapter_it_already_holds(self):
        with patch.object(adapters.offline, 'enabled', return_value=True):
            argv = adapters.CODEX.argv('/usr/bin/codex', None)
        self.assertEqual(argv[5:9], ['CODEX_PATH=/usr/bin/codex', 'NO_BROWSER=1', 'npm_config_offline=true',
                                     '/home/a/.local/bin/npx'])

    def test_a_binary_path_with_a_bypass_flag_is_refused(self):
        with self.assertRaises(LookupError) as raised:
            adapters.CLAUDE.start('--dangerously-skip-permissions', {'distro': None}, session_id='s', model=None, task=False,
                                  again=None)
        self.assertIn('never runs with', str(raised.exception))

    def test_codex_reports_its_own_sandbox_and_claude_code_none(self):
        codex = adapters.CODEX.start('/usr/bin/codex', {'distro': None}, session_id='s', model=None, task=False, again=None)
        claude = adapters.CLAUDE.start('/usr/bin/claude', {'distro': None}, session_id='s', model=None, task=False, again=None)
        self.assertEqual((codex.sandbox, codex.reason), (True, None))
        self.assertFalse(claude.sandbox)
        self.assertIn('asks you before each edit or command', claude.notice)

    def test_both_are_hosted_clients_named_as_the_board_names_them(self):
        known = clients.every()
        self.assertIs(known['claude-code'], adapters.CLAUDE)
        self.assertIs(known['codex'], adapters.CODEX)
        self.assertEqual((adapters.CLAUDE.hosted, adapters.CODEX.hosted), ('claude-code-hosted', 'codex-hosted'))
        self.assertEqual(clients.check_mode('plan', adapters.CLAUDE), 'plan')
        with self.assertRaises(ValueError):
            clients.check_mode('ask', adapters.CODEX)


def _wsl_listing(alias: str = '', path: tuple[str, str] | None = None, found: tuple[tuple[str, str], ...] = ()) -> str:
    """What the distribution's one call prints (``adapters._WSL_NODES``)."""
    lines = [f'alias\t{alias}']
    if path:
        lines.append(f'path\t{path[0]}\t{path[1]}')
    lines += [f'found\t{node}\t{version}' for node, version in found]
    return '\n'.join(lines) + '\n'


NVM = '/home/a/.nvm/versions/node'


# node() looks at POSIX places only: this device where a client runs natively, or a WSL distribution.
posix_paths = unittest.skipIf(sys.platform == 'win32', 'needs the paths and file names of a POSIX device')


class NodeTests(unittest.TestCase):
    """Which Node an ACP adapter runs on (T-8r971): the first of 22 or later,
    nvm's default first, never stopped by an older one met before it."""

    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(Path, 'home', return_value=self.home))
        self.enterContext(patch.dict(os.environ, {'NVM_DIR': str(self.home / '.nvm')}))
        self.enterContext(patch.object(adapters.shutil, 'which', return_value=None))
        self.enterContext(patch.object(adapters.runners, 'HOMEBREW_BINS', ()))
        self.versions: dict[str, str] = {}
        self.enterContext(patch.object(adapters, '_local_version', side_effect=lambda path: self.versions.get(path)))

    def install(self, *versions: str, default: str | None = None) -> dict[str, str]:
        """nvm installs of ``versions`` (``22.23.4``) under the temporary home, and its default alias."""
        paths = {}
        for version in versions:
            binary = self.home / '.nvm' / 'versions' / 'node' / f'v{version}' / 'bin' / 'node'
            binary.parent.mkdir(parents=True)
            binary.write_text('')
            binary.chmod(0o755)
            paths[version] = str(binary)
            self.versions[str(binary)] = f'v{version}\n'
        if default is not None:
            (self.home / '.nvm' / 'alias').mkdir(parents=True, exist_ok=True)
            (self.home / '.nvm' / 'alias' / 'default').write_text(default + '\n')
        return paths

    @posix_paths
    def test_the_app_s_short_path_takes_nvm_s_default_not_its_oldest_install(self):
        paths = self.install('18.20.4', '22.23.4', '25.6.1', default='22')
        self.assertEqual(adapters.node(None), (paths['22.23.4'], str(Path(paths['22.23.4']).parent / 'npx')))

    @posix_paths
    def test_an_lts_default_is_followed_through_nvm_s_own_aliases(self):
        paths = self.install('18.20.4', '22.23.4', '25.6.1', default='lts/*')
        (self.home / '.nvm' / 'alias' / 'lts').mkdir()
        (self.home / '.nvm' / 'alias' / 'lts' / '*').write_text('lts/jod\n')
        (self.home / '.nvm' / 'alias' / 'lts' / 'jod').write_text('v22.23.4\n')
        self.assertEqual(adapters.node(None)[0], paths['22.23.4'])

    def test_without_a_default_the_newest_install_is_taken_by_version_number(self):
        paths = self.install('9.11.2', '18.20.4', '22.23.4')
        self.assertEqual(adapters.node(None)[0], paths['22.23.4'])
        self.assertEqual(adapters._ordered(None, list(paths.values()), None),
                         [paths['22.23.4'], paths['18.20.4'], paths['9.11.2']])

    def test_a_default_older_than_22_gives_way_to_a_newer_install(self):
        paths = self.install('18.20.4', '22.23.4', default='18')
        self.assertEqual(adapters.node(None)[0], paths['22.23.4'])

    def test_an_old_node_on_path_no_longer_stops_the_search(self):
        paths = self.install('22.23.4')
        self.versions['/usr/bin/node'] = 'v18.19.1\n'
        with patch.object(adapters.shutil, 'which', return_value='/usr/bin/node'):
            self.assertEqual(adapters.node(None)[0], paths['22.23.4'])

    def test_a_node_22_on_path_is_used_first(self):
        self.install('25.6.1', default='25')
        self.versions['/usr/local/bin/node'] = 'v22.1.0\n'
        with patch.object(adapters.shutil, 'which', return_value='/usr/local/bin/node'):
            self.assertEqual(adapters.node(None)[0], '/usr/local/bin/node')

    def test_none_new_enough_names_the_newest_found(self):
        paths = self.install('16.20.2', '18.20.4', default='16')
        with self.assertRaises(LookupError) as raised:
            adapters.node(None)
        self.assertIn('Node.js 22 or later is needed on this device', str(raised.exception))
        self.assertIn(f'the newest found, {paths["18.20.4"]}, is v18.20.4', str(raised.exception))

    def test_no_node_at_all_is_not_found(self):
        with self.assertRaises(LookupError) as raised:
            adapters.node(None)
        self.assertIn('Node.js 22 or later was not found on this device', str(raised.exception))

    def test_an_alias_never_reads_above_nvm_s_alias_folder(self):
        self.assertIsNone(adapters._read_alias('../../etc/passwd'))
        self.assertIsNone(adapters._read_alias('/etc/passwd'))

    def test_a_nul_in_an_alias_is_no_alias(self):
        paths = self.install('18.20.4', '22.23.4', default='lts/*\0x')
        self.assertEqual(adapters.node(None)[0], paths['22.23.4'])

    def test_nvm_s_installs_are_found_under_its_own_folder(self):
        nvm = self.home / 'tools' / 'nvm'
        binary = nvm / 'versions' / 'node' / 'v22.23.4' / 'bin' / 'node'
        binary.parent.mkdir(parents=True)
        binary.write_text('')
        binary.chmod(0o755)
        self.versions[str(binary)] = 'v22.23.4\n'
        (nvm / 'alias').mkdir()
        (nvm / 'alias' / 'default').write_text('22\n')
        self.install('18.20.4')
        with patch.dict(os.environ, {'NVM_DIR': str(nvm)}):
            self.assertEqual(adapters.node(None)[0], str(binary))

    def test_wsl_lists_its_nodes_and_versions_in_one_call_and_takes_nvm_s_default(self):
        listing = _wsl_listing('22', ('/usr/bin/node', 'v18.19.1'),
                               ((f'{NVM}/v18.20.4/bin/node', 'v18.20.4'), (f'{NVM}/v22.23.4/bin/node', 'v22.23.4'),
                                (f'{NVM}/v25.6.1/bin/node', 'v25.6.1')))
        with patch('imprint.dispatch.wsl.run', return_value=listing) as run:
            self.assertEqual(adapters.node('Ubuntu'), (f'{NVM}/v22.23.4/bin/node', f'{NVM}/v22.23.4/bin/npx'))
        run.assert_called_once()
        self.assertEqual(run.call_args.args[1][:2], ['sh', '-lc'])

    def test_wsl_node_older_than_22_is_refused_with_its_version(self):
        with patch('imprint.dispatch.wsl.run', return_value=_wsl_listing('', ('/usr/bin/node', 'v20.11.0'))):
            with self.assertRaises(LookupError) as raised:
                adapters.node('Ubuntu')
        self.assertIn('Node.js 22 or later is needed in Ubuntu', str(raised.exception))
        self.assertIn('v20.11.0', str(raised.exception))

    def test_wsl_node_22_gives_the_npx_beside_it(self):
        listing = _wsl_listing('', None, (('/home/a/.local/bin/node', 'v22.23.5'),))
        with patch('imprint.dispatch.wsl.run', return_value=listing):
            self.assertEqual(adapters.node('Ubuntu'), ('/home/a/.local/bin/node', '/home/a/.local/bin/npx'))

    @posix_paths
    def test_wsl_script_runs_in_a_posix_shell(self):
        look = ' '.join(f'"$HOME"/{folder}/node' for folder in adapters.runners.USER_BINS)
        script = adapters._WSL_NODES % {'hops': adapters.NVM_HOPS, 'look': look}
        home = self.home / 'wsl-home'
        install = home / '.nvm' / 'versions' / 'node' / 'v22.23.4' / 'bin'
        install.mkdir(parents=True)
        (install / 'node').write_text('#!/bin/sh\necho v22.23.4\n')
        (install / 'node').chmod(0o755)
        (home / '.nvm' / 'alias').mkdir()
        (home / '.nvm' / 'alias' / 'default').write_text('22\n')
        done = subprocess.run(['sh', '-c', script], capture_output=True, text=True, check=True,
                              env={'HOME': str(home), 'PATH': '/usr/bin:/bin'})
        self.assertIn('alias\t22\n', done.stdout)
        self.assertIn(f'found\t{install / "node"}\tv22.23.4\n', done.stdout)
        (home / 'secret').write_text('v99.0.0\n')  # above the alias folder: never read
        for above in ('../../secret', '/etc/hostname'):
            (home / '.nvm' / 'alias' / 'default').write_text(above + '\n')
            done = subprocess.run(['sh', '-c', script], capture_output=True, text=True, check=True,
                                  env={'HOME': str(home), 'PATH': '/usr/bin:/bin'})
            self.assertIn(f'alias\t{above}\n', done.stdout)
        elsewhere = self.home / 'tools' / 'nvm' / 'versions' / 'node' / 'v22.23.4' / 'bin'
        elsewhere.mkdir(parents=True)
        (elsewhere / 'node').write_text('#!/bin/sh\necho v22.23.4\n')
        (elsewhere / 'node').chmod(0o755)
        done = subprocess.run(['sh', '-c', script], capture_output=True, text=True, check=True,
                              env={'HOME': str(home), 'PATH': '/usr/bin:/bin', 'NVM_DIR': str(self.home / 'tools' / 'nvm')})
        self.assertIn(f'found\t{elsewhere / "node"}\tv22.23.4\n', done.stdout)

    def test_no_node_is_a_reason_on_the_start_form(self):
        with patch('imprint.dispatch.wsl.run', return_value=_wsl_listing()):
            offer = adapters.CLAUDE.offer('Ubuntu')
        self.assertIn('Node.js 22 or later was not found in Ubuntu', offer['reason'])


class ModeTests(unittest.TestCase):
    def test_claude_code_is_always_set_to_a_mode_that_asks(self):
        self.assertEqual(adapters.CLAUDE.settle({'modes': {'currentModeId': 'auto'}}, 's', None, 'agent', False),
                         [('session/set_mode', {'sessionId': 's', 'modeId': 'default'})])
        self.assertEqual(adapters.CLAUDE.settle({}, 's', 'opus', 'plan', True),
                         [('session/set_config_option', {'sessionId': 's', 'configId': 'model', 'value': 'opus'}),
                          ('session/set_mode', {'sessionId': 's', 'modeId': 'plan'})])
        self.assertEqual(adapters.CLAUDE.new_session(),
                         {'_meta': {'claudeCode': {'options': {'allowDangerouslySkipPermissions': False}}}})

    def test_codex_runs_in_workspace_write_never_its_auto_review(self):
        self.assertEqual(adapters.CODEX.settle({}, 's', None, 'plan', False), [
            ('session/set_mode', {'sessionId': 's', 'modeId': 'workspace-write'}),
            ('session/set_config_option', {'sessionId': 's', 'configId': 'collaboration_mode', 'value': 'plan'})])

    def test_modes_that_act_without_asking_are_refused_and_others_are_not(self):
        for mode in ('bypassPermissions', 'auto', 'acceptEdits', 'agent-full-access', 'agent'):
            self.assertEqual(adapters.CLAUDE.refused({'sessionUpdate': 'current_mode_update', 'currentModeId': mode}), mode)
        self.assertEqual(adapters.CODEX.refused({'sessionUpdate': 'config_option_update',
                                                 'configOptions': [{'id': 'mode', 'currentValue': 'agent-full-access'}]}),
                         'agent-full-access')
        for mode in ('default', 'plan', 'workspace-write', 'read-only'):
            self.assertIsNone(adapters.CLAUDE.refused({'sessionUpdate': 'current_mode_update', 'currentModeId': mode}))
        # Cursor's own Agent mode is no refusal.
        self.assertIsNone(clients.CURSOR.refused({'sessionUpdate': 'current_mode_update', 'currentModeId': 'agent'}))

    def test_choices_that_leave_plan_mode_for_one_that_does_not_ask_are_not_offered(self):
        offered = [{'optionId': i, 'kind': 'allow_always'} for i in ('exit-plan-auto', 'exit-plan-bypass', 'exit-plan-accept-edits')]
        kept = [{'optionId': 'exit-plan-default', 'kind': 'allow_once'}, {'optionId': 'reject', 'kind': 'reject_once'}]
        self.assertEqual(adapters.CLAUDE.options(offered + kept), kept)

    def test_claude_codes_always_choice_on_a_file_write_is_not_offered_and_elsewhere_it_is(self):
        # claude-agent-acp 0.118.1's choices: on an edit "always" switches Claude Code to acceptEdits (T-v6p4n).
        once = {'optionId': 'allow-once', 'name': 'Yes', 'kind': 'allow_once'}
        always = {'optionId': 'allow-with-updates', 'name': 'Yes, allow all edits during this session', 'kind': 'allow_always'}
        reject = {'optionId': 'reject', 'name': 'No', 'kind': 'reject_once'}
        edit = {'toolCallId': 't2', 'kind': 'edit', 'title': 'Write hello.txt'}
        self.assertEqual(adapters.CLAUDE.options([once, always, reject], edit), [once, reject])
        # NotebookEdit writes too, though the adapter calls it kind "other".
        notebook = {'toolCallId': 't3', 'kind': 'other', 'title': 'NotebookEdit',
                    'rawInput': {'notebook_path': '/w/a.ipynb', 'new_source': 'x = 1'}}
        self.assertEqual(adapters.CLAUDE.options([once, always, reject], notebook), [once, reject])
        self.assertEqual(adapters.CLAUDE.options([once, always, reject], {'kind': 'other', 'rawInput': {'notebook_path': 'a'}}),
                         [once, reject])
        # A command's "always" adds a session rule for it, and stays.
        rule = {**always, 'name': 'Yes, and don\'t ask again for `npm test` this session'}
        self.assertEqual(adapters.CLAUDE.options([once, rule, reject], {'kind': 'execute'}), [once, rule, reject])
        self.assertEqual(adapters.CLAUDE.options([once, rule, reject]), [once, rule, reject])
        # Codex and the ACP clients keep their choices on an edit.
        self.assertEqual(adapters.CODEX.options([once, always, reject], edit), [once, always, reject])
        self.assertEqual(clients.CURSOR.options([once, always, reject], edit), [once, always, reject])


class FormTests(unittest.TestCase):
    def test_claude_codes_question_is_one_choice_without_its_other_box(self):
        [question] = adapters.form_questions(CLAUDE_FORM)
        self.assertEqual((question['prompt'], question['allowMultiple'], question['field']), ('Which greeting?', False, 'question_0'))
        self.assertEqual([o['label'] for o in question['options']], ['hi', 'hello'])
        self.assertEqual(adapters.form_answer([question], [[1]]), {'action': 'accept', 'content': {'question_0': 'hello'}})

    def test_several_questions_carry_their_own_text_and_a_multiple_choice_answers_a_list(self):
        form = {'message': 'Please answer the following questions.', 'requestedSchema': {'type': 'object', 'properties': {
            'question_0': {'type': 'string', 'title': 'DB', 'description': 'Which database?',
                           'oneOf': [{'const': 'pg', 'title': 'Postgres', 'description': 'The usual'}]},
            'question_1': {'type': 'array', 'title': 'Extras', 'items': {'anyOf': [{'const': 'r', 'title': 'Redis'},
                                                                                   {'const': 'q', 'title': 'Queue'}]}}}}}
        asked = adapters.form(form)
        self.assertEqual(asked.title, 'Please answer the following questions.')
        self.assertEqual([(q['prompt'], q['allowMultiple']) for q in asked.questions], [('Which database?', False), ('Extras', True)])
        self.assertEqual(asked.questions[0]['options'][0], {'label': 'Postgres', 'value': 'pg', 'description': 'The usual'})
        self.assertEqual(asked.answer([[0], [1, 0]]), {'action': 'accept', 'content': {'question_0': 'pg', 'question_1': ['q', 'r']}})
        self.assertEqual((asked.skipped, asked.unanswered), ({'action': 'decline'}, {'action': 'cancel'}))

    def test_codexs_required_question_with_an_optional_note_and_an_enum_with_names(self):
        form = {'message': 'Codex asks', 'requestedSchema': {'type': 'object', 'required': ['q1'], 'properties': {
            'q1': {'type': 'string', 'title': 'Which greeting?',
                   'oneOf': [{'const': 'hi', 'title': 'hi'}, {'const': 'None of the above', 'title': 'None of the above'}]},
            'q1_note': {'type': 'string', 'title': 'Additional answer or note'},
            'q2': {'type': 'string', 'title': 'Size', 'enum': ['s', 'l'], 'enumNames': ['Small', 'Large']}}}}
        questions = adapters.form_questions(form)
        self.assertEqual([q['field'] for q in questions], ['q1', 'q2'])
        self.assertEqual([o['label'] for o in questions[1]['options']], ['Small', 'Large'])
        self.assertEqual(adapters.form_answer(questions, [[0], [1]])['content'], {'q1': 'hi', 'q2': 'l'})

    def test_a_form_istaryo_cannot_show_is_none(self):
        text_required = {'requestedSchema': {'type': 'object', 'required': ['key'], 'properties': {'key': {'type': 'string'}}}}
        only_text = {'requestedSchema': {'type': 'object', 'properties': {'note': {'type': 'string'}}}}
        url = {'mode': 'url', 'url': 'https://example.com', 'message': 'Sign in'}
        for form in (text_required, only_text, url, {}):
            self.assertIsNone(adapters.form(form), form)


class HookTests(unittest.TestCase):
    def test_a_hosted_sessions_stop_hook_neither_records_nor_learns_its_transcript(self):
        payload = {'session_id': 'abc', 'transcript_path': '/home/a/.claude/projects/x/abc.jsonl', 'cwd': '/tmp'}
        with patch.dict(os.environ, {hook_entry.HOSTED: 'hosted-123'}), \
                patch.object(sys, 'argv', ['hook_entry', 'stop', '/tmp/data']), \
                patch.object(hook_entry, 'read_payload', return_value=payload), \
                patch.object(hook_entry, 'first_hook', return_value=True), \
                patch.object(hook_entry, 'remember_transcript') as remembered, \
                patch.object(hook_entry, 'learn_later') as learned, \
                patch('builtins.print') as printed:
            self.assertEqual(hook_entry.main(), 0)
        remembered.assert_not_called()
        learned.assert_not_called()
        printed.assert_called_once_with('{}')

    def test_a_hosted_sessions_start_hook_still_gives_context_but_records_no_transcript(self):
        with patch.dict(os.environ, {hook_entry.HOSTED: 'hosted-123'}), \
                patch.object(sys, 'argv', ['hook_entry', 'session-start', '/tmp/data']), \
                patch.object(hook_entry, 'read_payload', return_value={'session_id': 'abc', 'cwd': '/tmp'}), \
                patch.object(hook_entry, 'first_hook', return_value=True), \
                patch.object(hook_entry, 'remember_transcript') as remembered, \
                patch.object(hook_entry, 'session_context', return_value='context'), \
                patch('builtins.print') as printed:
            self.assertEqual(hook_entry.main(), 0)
        remembered.assert_not_called()
        self.assertIn('context', printed.call_args[0][0])

    def test_permission_hooks_already_step_aside_in_an_adapter_session(self):
        payload = {'hook_event_name': 'PermissionRequest', 'tool_name': 'Bash', 'session_id': 'abc'}
        self.assertFalse(pp.applies(payload, {'CLAUDE_CODE_ENTRYPOINT': 'sdk-ts'}))


class AdapterSessionCase(PromptCase):
    """A hosted session of an adapter client, its ACP server the fake agent."""
    client = adapters.CLAUDE

    def setUp(self):
        super().setUp()
        # For every adapter, so that no test starts a real one.
        argv = patch.object(adapters.Adapter, 'argv', lambda client, found, distro: [sys.executable, str(FAKE)])
        argv.start()
        self.addCleanup(argv.stop)
        env = patch.dict(os.environ, {'IMPRINT_DISPATCH_CLAUDE_CODE_COMMAND': sys.executable,
                                      'IMPRINT_DISPATCH_CODEX_COMMAND': sys.executable})
        env.start()
        self.addCleanup(env.stop)

    def start(self, text='Say hello', **options):
        return super().start(text, client=self.client.client, **options)

    def sent(self, key: str) -> dict:
        return wait_until(lambda: next((m[key] for m in self.received() if key in m), None), what=key)


class ClaudeSessionTests(AdapterSessionCase):
    def test_initialize_offers_forms_and_session_new_leaves_bypass_out(self):
        session = self.start()
        self.wait_state(session, 'waiting')
        initialize = next(m for m in self.received() if m.get('method') == 'initialize')
        self.assertEqual(initialize['params']['clientCapabilities']['elicitation'], {'form': {}})
        new = next(m for m in self.received() if m.get('method') == 'session/new')
        self.assertIs(new['params']['_meta']['claudeCode']['options']['allowDangerouslySkipPermissions'], False)
        modes = [m['params']['modeId'] for m in self.received() if m.get('method') == 'session/set_mode']
        self.assertEqual((modes, session.view()['mode']), (['default'], 'agent'))
        self.assertEqual(self.prompts_sent(), ['Say hello'])

    def test_its_questions_wait_in_the_prompt_store_and_the_chosen_values_go_back(self):
        session = self.start('elicit')
        prompt = self.waiting(session)
        self.assertEqual((prompt['kind'], prompt['description']), ('question', 'Please answer the following questions.'))
        self.assertEqual([(q['question'], q['multi']) for q in prompt['questions']],
                         [('Which database?', False), ('Which extras?', True)])
        self.assertEqual(prompt['questions'][0]['options'][0], {'label': 'Postgres', 'description': 'The usual'})
        given = {'decision': 'answer', 'answers': [{'options': [1]}, {'options': [1, 0]}]}
        self.assertEqual(pp.answer(self.data, prompt['id'], given, settle=5), {'state': 'delivered'})
        self.assertEqual(self.sent('elicit_answer')['result'],
                         {'action': 'accept', 'content': {'question_0': 'SQLite', 'question_1': ['Redis', 'Queue']}})
        self.wait_state(session, 'waiting')
        answer = next(e for e in self.entries(session) if e['kind'] == 'permission')
        self.assertEqual(answer['text'], 'You answered: SQLite; Redis, Queue')

    def test_skip_declines_its_form_and_a_stopped_turn_cancels_it(self):
        session = self.start('elicit')
        prompt = self.waiting(session)
        pp.answer(self.data, prompt['id'], {'decision': 'skip'}, settle=5)
        self.assertEqual(self.sent('elicit_answer')['result'], {'action': 'decline'})
        self.wait_state(session, 'waiting')
        session.send('elicit')
        self.waiting(session)
        session.cancel()
        wait_until(lambda: len([m for m in self.received() if 'elicit_answer' in m]) == 2, what='the second answer')
        self.assertEqual([m['elicit_answer']['result'] for m in self.received() if 'elicit_answer' in m][1], {'action': 'cancel'})

    def test_a_form_istaryo_cannot_show_is_answered_with_an_error_at_once(self):
        session = self.start('elicit-text')
        answer = self.sent('elicit_answer')
        self.assertEqual(answer['error']['code'], -32602)
        self.wait_state(session, 'waiting')
        self.assertEqual(pp.pending(self.data), [])

    def test_leaving_plan_mode_offers_only_the_choices_that_keep_asking(self):
        session = self.start('exit-plan', mode='plan')
        prompt = self.waiting(session)
        self.assertEqual([o['name'] for o in prompt['options']], ['Yes, manually approve edits', 'No, keep planning'])
        pp.answer(self.data, prompt['id'], {'decision': 'allow'}, settle=5)
        self.assertEqual(self.sent('exit_plan_answer')['result'], {'outcome': {'outcome': 'selected', 'optionId': 'exit-plan-default'}})

    def test_a_switch_to_bypass_after_it_started_ends_the_session(self):
        session = self.start('switch: bypassPermissions')
        self.wait_state(session, 'ended')
        self.assertEqual(session.outcome, 'failed')
        self.assertIn('bypassPermissions mode, which acts without asking you', session.detail)


class CodexSessionTests(AdapterSessionCase):
    client = adapters.CODEX

    def test_it_is_set_to_workspace_write_and_its_collaboration_mode(self):
        session = self.start(mode='plan')
        self.wait_state(session, 'waiting')
        sent = [(m['method'], m['params'].get('modeId') or m['params'].get('value')) for m in self.received()
                if m.get('method') in ('session/set_mode', 'session/set_config_option')]
        self.assertEqual(sent, [('session/set_mode', 'workspace-write'), ('session/set_config_option', 'plan')])
        self.assertEqual(session.view()['mode'], 'plan')
        self.assertTrue(session.view()['sandbox'])

    def test_a_switch_to_full_access_ends_the_session(self):
        session = self.start('switch: agent-full-access')
        self.wait_state(session, 'ended')
        self.assertIn('agent-full-access mode', session.detail)


CONVERSATION = '0b6f2c1e-9d4a-4e51-8f3b-2a7c6d5e4f10'
THREAD = '01a2c0b4-94b9-7022-8fa2-473973e10fda'


class TerminalCase(AdapterSessionCase):
    """Ended terminal conversations of a folder that is not the project's
    mapped one: a session goes on where it ran."""

    def setUp(self):
        super().setUp()
        root = self.project_dir.parent
        self.folder = root / 'shop-feature'
        self.folder.mkdir()
        self.transcript = root / 'claude-projects' / f'{CONVERSATION}.jsonl'
        self.transcript.parent.mkdir()
        self.transcript.write_text('{}\n', encoding='utf-8')
        self.rollout = root / 'codex-sessions' / f'rollout-2026-01-02T03-04-05-{THREAD}.jsonl'
        self.rollout.parent.mkdir()
        self.rollout.write_text('{}\n', encoding='utf-8')

    def terminal(self, sid='term-1', *, client='claude-code', directory=None, transcript=None, ended=60, pid=None, hosted_id=None,
                 board=None, settled=True):
        """A session that ended ``ended`` seconds ago, or runs; ``settled``:
        its transcript found and saved, as History does."""
        now = time.time()
        agent_activity._write(
            'INSERT INTO agent_sessions (id, pid, client, directory, workspace, started_at, last_seen, ended_at, transcript,'
            ' hosted_id, totals_at, board_session) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (sid, pid or 999_999_999, client, str(directory or self.folder), 'default', now - 600, now - (ended or 0),
             now - ended if ended else None, str(transcript or self.transcript) if settled else None, hosted_id,
             now if settled else None, board))
        return sid


class CarryOnTests(TerminalCase):
    """It goes on in the folder it ran in, which Claude Code finds it by."""

    def test_it_loads_the_conversation_where_it_ran_and_sends_the_next_message(self):
        view = hosted.carry_on(self.terminal(), 'What was left to do?')
        session = hosted.get(view['id'])
        self.wait_state(session, 'waiting')
        load = next(m for m in self.received() if m.get('method') == 'session/load')
        self.assertEqual((load['params']['sessionId'], load['params']['cwd']), (CONVERSATION, str(self.folder)))
        self.assertIs(load['params']['_meta']['claudeCode']['options']['allowDangerouslySkipPermissions'], False)
        self.assertEqual(self.prompts_sent(), ['What was left to do?'])
        self.assertEqual([m['params']['modeId'] for m in self.received() if m.get('method') == 'session/set_mode'], ['default'])
        # Its record begins with what it continues; the replayed terminal turns stay out of it.
        kinds = [(e['kind'], e.get('text')) for e in self.entries(session)]
        self.assertEqual(kinds[0], ('notice', sessions.CARRIED.format(client='Claude Code')))
        self.assertNotIn('Loaded prior conversation.', str(kinds))
        meta = sessions._read(sessions.folder() / f'{session.id}.json')
        self.assertEqual((meta['directory'], meta['carried_from'], meta['acp_session'], meta['project']),
                         (str(self.folder), 'term-1', CONVERSATION, 'shop-feature'))

    def test_reopening_it_later_loads_it_in_that_folder_again(self):
        view = hosted.carry_on(self.terminal(), 'Hello again')
        session = hosted.get(view['id'])
        self.wait_state(session, 'waiting')
        hosted.stop(session.id)
        session.finished.wait(10)
        again = hosted.get(hosted.reopen(session.id)['id'])
        self.wait_state(again, 'waiting')
        loads = [m['params']['cwd'] for m in self.received() if m.get('method') == 'session/load']
        self.assertEqual(loads, [str(self.folder), str(self.folder)])

    def test_one_conversation_runs_in_one_hosted_session_at_a_time(self):
        sid = self.terminal()
        first = hosted.get(hosted.carry_on(sid, 'One')['id'])
        with self.assertRaisesRegex(ValueError, 'already runs as a hosted session'):
            hosted.carry_on(sid, 'Two')
        self.wait_state(first, 'waiting')

    def test_what_cannot_continue_is_refused_with_why(self):
        cases = [
            (self.terminal('open', ended=None, pid=os.getpid()), ValueError, 'still open in its terminal: end it there first$'),
            (self.terminal('codex-open', client='codex-mcp-client', transcript=self.rollout, ended=None, pid=os.getpid()), ValueError,
             'Codex lets go of one about a minute after its terminal closes'),
            (self.terminal('grok', client='grok'), ValueError, 'Only a Claude Code or Codex conversation'),
            # A Codex transcript is named by when it began and its thread's id, not by an id alone.
            (self.terminal('codex-named', client='codex'), ValueError, 'transcript Istaryo found'),
            (self.terminal('hosted', client='claude-code-hosted', hosted_id='abc'), ValueError, 'reopen it instead'),
            (self.terminal('worktree', directory='/home/a/.imprint/worktrees/shop/T-abcde'), ValueError, 'worktree Istaryo keeps'),
            (self.terminal('resumed', transcript=self.transcript.parent / 'aaaaaaaa.jsonl'), ValueError, 'still open in its terminal'),
            (self.terminal('gone', transcript=self.transcript.parent / f'{CONVERSATION[:-1]}9.jsonl'), LookupError, 'no longer on this device'),
            (self.terminal('odd', transcript=self.transcript.parent / 'notes.txt'), ValueError, 'transcript Istaryo found'),
            ('nobody', LookupError, 'No such agent session'),
        ]
        # The conversation of ``resumed`` was resumed in another terminal since, which is still open.
        (self.transcript.parent / 'aaaaaaaa.jsonl').write_text('{}\n', encoding='utf-8')
        self.terminal('again', ended=None, pid=os.getpid(), settled=False, board='conversation:aaaaaaaa')
        for sid, kind, why in cases:
            with self.subTest(sid), self.assertRaisesRegex(kind, why):
                hosted.carry_on(sid, 'Go on')
        self.assertEqual(sessions.running(), [])
        self.assertEqual([sid for sid, *_ in cases if sid != 'nobody' and sessions.continuable(agent_activity.get_session(sid))],
                         ['resumed', 'gone'])   # History offers them from the record; the rest is checked when asked

    def test_a_codex_conversation_loads_by_its_threads_id_in_its_own_sandbox(self):
        session = hosted.get(hosted.carry_on(self.terminal(client='codex-mcp-client', transcript=self.rollout), 'Go on')['id'])
        self.wait_state(session, 'waiting')
        self.assertEqual(session.view()['client'], 'codex-hosted')
        sent = [m for m in self.received() if m.get('method') in ('session/load', 'session/set_mode', 'session/prompt')]
        self.assertEqual([m['method'] for m in sent], ['session/load', 'session/set_mode', 'session/prompt'])
        self.assertEqual((sent[0]['params']['sessionId'], sent[0]['params']['cwd']), (THREAD, str(self.folder)))
        # Whatever it ran with in the terminal, full access included, its next turn runs in the sandbox.
        self.assertEqual(sent[1]['params']['modeId'], 'workspace-write')
        self.assertIn('Continues the Codex conversation', self.entries(session)[0]['text'])

    def test_a_conversation_codex_still_holds_is_waited_for_and_the_message_then_goes(self):
        held = 'Invalid request: This Codex session is in use by another Codex client (the Codex app, the CLI or an IDE extension).'
        with patch.dict(os.environ, {'FAKE_ACP_HOLDS': f'2:{held}'}), patch.object(sessions, 'HELD_ASK', 0.05):
            session = hosted.get(hosted.carry_on(self.terminal(client='codex', transcript=self.rollout), 'Go on')['id'])
            self.wait_state(session, 'waiting')
        self.assertEqual([m['method'] for m in self.received() if m.get('method') in ('session/load', 'session/prompt')],
                         ['session/load'] * 3 + ['session/prompt'])
        notices = [e['text'] for e in self.entries(session) if e['kind'] == 'notice']
        self.assertEqual(len([n for n in notices if 'still holds this conversation' in n]), 1)   # said once

    def test_one_that_codex_never_lets_go_of_ends_with_codexs_own_words(self):
        held = 'This Codex session is in use by another Codex client. Close the session there'
        with patch.dict(os.environ, {'FAKE_ACP_HOLDS': f'99:{held}'}), patch.object(sessions, 'HELD_ASK', 0.05), \
                patch.object(sessions, 'HELD_SECONDS', 0.2):
            session = hosted.get(hosted.carry_on(self.terminal(client='codex', transcript=self.rollout), 'Go on')['id'])
            self.wait_state(session, 'ended')
        self.assertIn('Codex did not reopen: This Codex session is in use by another Codex client', session.detail)
        self.assertEqual(self.prompts_sent(), [])

    def test_the_api_continues_it_and_history_offers_it(self):
        api = dashboard_client(app)
        sid = self.terminal()
        started = api.post('/api/agents/hosted', json={'continue': sid, 'text': 'Carry on', 'remote_control': False})
        self.assertEqual(started.status_code, 200, started.text)
        self.assertEqual(started.json()['session']['client'], 'claude-code-hosted')
        both = api.post('/api/agents/hosted', json={'continue': sid, 'task': 'T-abcde', 'text': 'x'})
        self.assertEqual((both.status_code, both.json()['error']), (400, 'Continue a conversation or work on a Task, not both'))
        self.assertEqual(api.post('/api/agents/hosted', json={'continue': 'nobody', 'text': 'x'}).status_code, 409)
        from imprint import agents_live
        rows = agents_live.history([agent_activity.get_session(s) for s in (
            sid, self.terminal('codex', client='codex', transcript=self.rollout), self.terminal('grok', client='grok'))])
        self.assertEqual([(r['id'], r['continuable']) for r in rows], [(sid, True), ('codex', True), ('grok', False)])


class TakeTests(TerminalCase):
    """``istaryo rc take``: which conversation it means, and the request it
    leaves for the person's dashboard, which continues nothing (ADR 0697)."""

    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, hosted_api, '_request', None)
        self.anyone = TestClient(app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))   # no dashboard secret

    def ask(self, **body):
        answer = self.anyone.post('/api/agents/hosted/request', json=body)
        return answer.status_code, answer.json()

    def taken(self, **body):
        status, answer = self.ask(**body)
        self.assertEqual(status, 200, answer)
        return answer['request']

    def file(self, name):
        path = self.transcript.parent / f'{name}.jsonl'
        path.write_text('{}\n', encoding='utf-8')
        return path

    def test_the_last_to_end_in_the_folder_is_taken(self):
        other = self.project_dir.parent / 'other'
        other.mkdir()
        self.terminal('older', ended=500, transcript=self.file('aaaaaaaa'))
        self.terminal('last', ended=300)
        self.terminal('elsewhere', ended=10, directory=other, transcript=self.file('bbbbbbbb'))
        self.terminal('grok', client='grok', ended=20)
        self.terminal('hosted', client='claude-code-hosted', hosted_id='abc', ended=20)
        self.terminal('left', ended=30, transcript=self.transcript.parent / 'cccccccc.jsonl')   # its transcript is gone
        request = self.taken(folder=str(self.folder))
        self.assertEqual((request['continue']['id'], request['client'], request['cwd'], request['project'], request['remote_control']),
                         ('last', 'claude-code', str(self.folder), 'shop-feature', True))
        self.assertEqual(self.anyone.get('/api/agents/hosted/request').json()['request'], request)
        # A Codex conversation that ended later is the last one.
        self.terminal('codex', client='codex-mcp-client', ended=5, transcript=self.rollout)
        request = self.taken(folder=str(self.folder), remote_control=False)
        self.assertEqual((request['continue']['id'], request['client'], request['remote_control']), ('codex', 'codex', False))
        self.assertEqual(sessions.running(), [])

    def test_a_folder_reached_through_a_link_is_the_same_folder(self):
        link = self.project_dir.parent / 'linked'
        try:
            link.symlink_to(self.folder, target_is_directory=True)
        except OSError:
            self.skipTest('this system does not let the test make a link')
        self.terminal('linked', directory=link)
        self.assertEqual(self.taken(folder=str(self.folder))['continue']['id'], 'linked')

    def test_one_that_ended_just_now_has_its_transcript_looked_for(self):
        # History has not shown it yet: only what the client's hook recorded says where its transcript is.
        self.terminal('older', ended=500, transcript=self.file('aaaaaaaa'))
        agent_activity.record_transcript(CONVERSATION, 'claude-code', str(self.folder), str(self.transcript))
        self.terminal('now', ended=2, settled=False, board=f'conversation:{CONVERSATION}')
        self.assertEqual(self.taken(folder=str(self.folder))['continue']['id'], 'now')

    def test_a_dispatched_sessions_conversation_is_not_the_persons_last_one(self):
        self.terminal('mine', ended=300)
        self.terminal('dispatched', ended=10, transcript=self.file('aaaaaaaa'), board='conversation:aaaaaaaa')
        run = {'conversation': 'aaaaaaaa', 'session': None, 'outcome': 'done', 'role': 'triage'}
        with patch('imprint.agents_live._dispatch_runs', return_value=[run]):
            self.assertEqual(self.taken(folder=str(self.folder))['continue']['id'], 'mine')

    def test_either_id_names_one_in_any_folder(self):
        self.terminal('last', ended=5, transcript=self.file('aaaaaaaa'))
        self.terminal('term-1', ended=300)
        self.terminal('codex', client='codex', ended=300, transcript=self.rollout)
        for name, session in (('term-1', 'term-1'), (CONVERSATION, 'term-1'), ('codex', 'codex'), (THREAD, 'codex')):
            with self.subTest(name):
                self.assertEqual(self.taken(**{'continue': name})['continue']['id'], session)

    def test_what_cannot_be_taken_says_why_and_leaves_no_request(self):
        folder = str(self.folder)
        status, answer = self.ask(folder=folder)
        self.assertEqual((status, answer['error'].split(' of ')[0]), (409, 'No ended Claude Code or Codex conversation'))
        self.terminal('open', ended=None, pid=os.getpid(), settled=False, board=f'conversation:{CONVERSATION}')
        for body in ({'folder': folder}, {'continue': 'open'}, {'continue': CONVERSATION}):
            status, answer = self.ask(**body)
            self.assertEqual(status, 409 if 'folder' in body else 400, body)
            self.assertIn('is still open in its terminal: end it there first', answer['error'])
        self.assertEqual(self.ask(**{'continue': 'nobody'})[0], 409)
        self.terminal('ended', transcript=self.file('bbbbbbbb'))
        self.assertEqual(self.ask(**{'continue': 'bbbb'})[0], 409)   # the whole id, not the end of one
        for body in ({}, {'continue': 'ended', 'folder': folder}, {'continue': ''}, {'folder': 'shop'}, {'folder': 7},
                     {'continue': 'ended', 'text': 'rm -rf ~'}, {'continue': 'ended', 'client': 'codex'},
                     {'continue': 'ended', 'remote_control': 'yes'}):
            self.assertEqual(self.ask(**body)[0], 400, body)
        self.assertIsNone(self.anyone.get('/api/agents/hosted/request').json()['request'])

    def test_only_the_person_continues_what_was_asked_for(self):
        self.terminal()
        session = self.taken(folder=str(self.folder))['continue']['id']
        refused = self.anyone.post('/api/agents/hosted', json={'continue': session, 'text': 'Go on'})
        self.assertEqual(refused.status_code, 403)
        self.assertEqual((sessions.running(), self.received()), ([], []))
        started = dashboard_client(app).post('/api/agents/hosted', json={'continue': session, 'text': 'Go on', 'remote_control': True})
        self.assertEqual(started.status_code, 200, started.text)
        hosted_session = hosted.get(started.json()['session']['id'])
        self.wait_state(hosted_session, 'waiting')
        self.assertEqual(self.prompts_sent(), ['Go on'])
        # It runs now, so it cannot be taken again.
        self.assertIn('already runs as a hosted session', self.ask(**{'continue': session})[1]['error'])


if __name__ == '__main__':
    unittest.main()
