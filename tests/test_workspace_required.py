"""Where the person requires a workspace, a session in a folder nobody assigned
one does without Istaryo: no tools, and nothing kept of it (ADR 0642)."""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from emulation import slack
from imprint import config, config_schema, hook_entry, server, session_learn, workspace_policy as policy
from test_client_scope import ScopeFixture
from test_prompt_notices import SCRIPT, SHELLS
from test_workspace_directories import HOOK

ROOT = Path(__file__).resolve().parents[1]
SESSION = '5c1d2e3f-aaaa-bbbb-cccc-111122223333'


class RequiredFixture(ScopeFixture):
    """``garden`` is assigned to alpha; ``client`` and a plain folder are not."""

    def setUp(self):
        super().setUp()
        os.environ.pop('IMPRINT_WORKSPACE_REQUIRED', None)
        self.addCleanup(server.kg._close_all)
        policy.use_workspace('alpha', self.garden)
        self.plain = self.home / 'notes'
        self.plain.mkdir()
        self.data = Path(config.get_data_dir())
        config_schema.set_value('workspace.required', 'true')

    def kept(self):
        """Every file Istaryo keeps, with its content. SQLite's own side files say nothing by themselves."""
        return {str(path.relative_to(self.data)): path.read_bytes() for path in self.data.rglob('*')
                if path.is_file() and path.suffix not in ('.sqlite3-wal', '.sqlite3-shm')}


class FolderTests(RequiredFixture):
    def test_only_an_assigned_folder_or_a_named_workspace_uses_istaryo(self):
        self.assertFalse(policy.left_out(self.garden))
        self.assertFalse(policy.left_out(self.garden / 'src'))
        for folder in (self.client, self.plain, self.home, None):
            with self.subTest(folder):
                self.assertTrue(policy.left_out(folder))
        with patch.dict(os.environ, {'IMPRINT_WORKSPACE': 'beta'}):  # such as a Dispatched run's
            self.assertFalse(policy.left_out(self.client))

    def test_a_workspace_for_the_rest_does_not_count_as_one_assigned(self):
        config_schema.set_value('workspace.unassigned', 'beta')
        self.assertTrue(policy.left_out(self.client))

    def test_a_folder_several_workspaces_share_equally_has_none(self):
        policy.add_root(str(self.client), 'alpha')
        policy.add_root(str(self.client), 'beta', allow_overlap=True)
        self.assertTrue(policy.left_out(self.client))

    def test_a_project_file_this_device_did_not_approve_assigns_nothing(self):
        self.propose(self.client, {'workspace': 'beta'})
        self.assertTrue(policy.left_out(self.client))

    def test_settings_or_folders_that_cannot_be_read_keep_it_out(self):
        with patch.object(policy, 'resolve', side_effect=OSError('no')):
            self.assertTrue(policy.left_out(self.garden))
        self.break_config()
        self.assertTrue(policy.left_out(self.client))

    def test_a_damaged_config_is_named_as_the_reason(self):
        self.break_config()
        for told in (policy.off(), server.start_session(self.client)['off']):
            self.assertIn('config.json', told)
            self.assertNotIn('the person gave it no workspace', told)
        self.assertIn('no such place', policy.off(ValueError('no such place')))

    def test_a_config_with_a_byte_order_mark_is_read(self):
        path = self.data / 'config.json'
        path.write_text('\ufeff{"workspace": {"required": false}}', encoding='utf-8')
        config_schema.set_value('ui.mode', 'simple')
        self.assertFalse(policy.left_out(self.client))

    def test_not_required_every_folder_uses_a_workspace_as_before(self):
        config_schema.set_value('workspace.required', 'false')
        self.assertFalse(policy.left_out(self.client))
        self.assertNotIn('do without', policy.describe(policy.resolve(self.client)))
        config_schema.set_value('workspace.required', 'true')
        self.assertIn('do without', policy.describe(policy.resolve(self.client)))


class ServerTests(RequiredFixture):
    def call(self, tool, **arguments):
        return '\n'.join(part.text for part in asyncio.run(server.mcp.call_tool(tool, arguments)).content)

    def test_no_tool_is_offered_and_none_runs(self):
        names = [tool.name for tool in asyncio.run(server.mcp.list_tools())]
        self.assertGreater(len(names), 10)
        for folder in (self.client, self.plain, None):
            os.environ['IMPRINT_WORKSPACE'] = ''
            self.assertTrue(server.start_session(folder)['off'])
            self.assertEqual(asyncio.run(server.mcp.list_tools(run_middleware=True)), [])
        before = self.kept()
        with patch('imprint.agent_activity.record_call') as recorded:
            for name in names:  # A client can keep a tool list from before; naming a workspace opens nothing either.
                for arguments in ({}, {'workspace': 'alpha'}):
                    with self.subTest(name, arguments=arguments):
                        self.assertEqual(self.call(name, **arguments), policy.OFF)
            self.assertEqual(self.call('tasks', action='hook', event='PostToolUse'), '{}')
        recorded.assert_not_called()
        self.assertEqual(self.kept(), before)

    def test_an_assigned_folder_has_its_tools(self):
        session = server.start_session(self.garden)
        self.assertFalse(session['off'])
        self.assertTrue(asyncio.run(server.mcp.list_tools(run_middleware=True)))
        self.assertEqual(json.loads(self.call('device_context'))['workspace'], 'alpha')

    def test_a_folder_that_cannot_be_checked_is_left_out(self):
        with patch.object(policy, 'resolve', side_effect=ValueError('no')):
            self.assertTrue(server.start_session(self.garden)['off'])

    def test_the_handshake_says_so_and_nothing_else(self):
        server.start_session(self.client)
        self.assertEqual(server._ClientInstructions._fit({'instructions': 'x'}, 'claude-code')['instructions'], policy.OFF)

    def test_a_shared_cursor_host_serves_no_conversation_without_one(self):
        location = server.client_session.CursorLocation(True, str(self.client), None)
        with patch.object(server.client_session, 'cursor_host', return_value=True), \
                patch.object(server.client_session, 'cursor_location', return_value=location):
            self.assertIn(policy.OFF, self.call('device_context', workspace='alpha'))


class StdioTests(RequiredFixture):
    def serve(self, folder):
        """A session through the server a client starts: its instructions, tools and one call's reply."""
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport
        env = {name: os.environ[name] for name in ('IMPRINT_DATA_DIR', 'HOME', 'USERPROFILE')} | {
            'IMPRINT_WORKSPACE': '', 'IMPRINT_DISPATCH_RUN': '', 'CLAUDE_CODE_SESSION_ID': SESSION, 'PYTHONPATH': str(ROOT),
            **{name: tempfile.gettempdir() for name in ('TMPDIR', 'TMP', 'TEMP')}}

        async def session():
            async with Client(StdioTransport(sys.executable, ['-m', 'imprint'], env=env, cwd=str(folder))) as client:
                tools = await client.list_tools()
                reply = await client.call_tool('device_context', {})
                return client.instructions, [tool.name for tool in tools], reply.content[0].text
        return asyncio.run(session())

    def test_the_real_server_leaves_nothing_of_such_a_session(self):
        # The first server of an installation makes its databases, so one that may record comes first.
        empty = self.kept()
        instructions, tools, reply = self.serve(self.garden)
        self.assertIn('search', tools)
        self.assertEqual(json.loads(reply)['workspace'], 'alpha')
        self.assertNotIn('Istaryo is off', instructions)
        before = self.kept()
        self.assertNotEqual(before, empty)
        for folder in (self.client, self.plain):
            with self.subTest(folder):
                self.assertEqual(self.serve(folder), (policy.OFF, [], policy.OFF))
                after = self.kept()
                self.assertEqual(sorted(name for name in {*before, *after} if before.get(name) != after.get(name)), [])


class HookTests(RequiredFixture):
    def test_the_quick_look_misses_nothing_that_can_require_a_workspace(self):
        path = self.data / 'config.json'
        for content, may in (('{}', False), ('{"ui": {"mode": "simple"}, "workspace": {"locked": true}}', False), ('[]', True), ('{', True),
                             ('{"workspace": {"required": false}}', True), ('{"workspace.required": true}', True),
                             ('\ufeff{"workspace": {"\\u0072equired": true}}', True), ('\ufeff{}', False)):
            path.write_text(content, encoding='utf-8')
            with self.subTest(content):
                self.assertEqual(hook_entry.may_require_workspace(self.data), may)
                if not may:
                    self.assertFalse(policy.left_out(self.client))
        path.unlink()
        self.assertFalse(hook_entry.may_require_workspace(self.data))
        with patch.dict(os.environ, {'IMPRINT_WORKSPACE_REQUIRED': 'false'}):
            self.assertTrue(hook_entry.may_require_workspace(self.data))

    def test_without_the_setting_a_search_or_a_read_loads_nothing_of_istaryo_for_it(self):
        (self.data / 'config.json').write_text('{}', encoding='utf-8')
        run = "import runpy, sys; sys.argv = sys.argv[1:]\ntry: runpy.run_path(sys.argv[0], run_name='__main__')\n" \
              "except SystemExit: pass\nprint([name for name in sys.modules if name.startswith('imprint.')])"
        for action in ('pre-read', 'post-search'):
            result = subprocess.run([sys.executable, '-c', run, str(HOOK), action, str(self.data)], text=True, encoding='utf-8',
                                    input=json.dumps({'session_id': SESSION, 'cwd': str(self.client)}), capture_output=True,
                                    env={**os.environ}, timeout=slack(30), check=True)
            self.assertEqual(result.stdout.splitlines()[-1], '[]', action)

    ACTIONS = ('session-start', 'copilot-session-start', 'pre-compact', 'stop', 'post-search', 'pre-read', 'permission-request')

    def hook(self, action, folder):
        transcript = self.conversation(self.personal, folder or self.client)
        payload = {'session_id': SESSION, 'hook_event_name': 'x', 'transcript_path': transcript, 'tool_name': 'Read', 'tool_input': {}}
        if folder is not None:
            payload['cwd'] = str(folder)
        result = subprocess.run([sys.executable, str(HOOK), action, str(self.data)], input=json.dumps(payload), text=True,
                                encoding='utf-8', capture_output=True, env={**os.environ}, timeout=slack(30))
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_no_hook_keeps_anything_and_only_the_start_says_why(self):
        before = self.kept()
        for folder in (self.client, None):
            said = {action: self.hook(action, folder) for action in self.ACTIONS}
            self.assertEqual(json.loads(said.pop('session-start'))['hookSpecificOutput']['additionalContext'], policy.OFF)
            self.assertEqual(json.loads(said.pop('copilot-session-start'))['additionalContext'], policy.OFF)
            self.assertEqual(set(said.values()), {'{}', ''})
        self.assertEqual(self.kept(), before)

    def test_an_assigned_folder_is_reminded_as_before(self):
        self.assertIn("workspace is 'alpha'", self.hook('session-start', self.garden))
        self.assertIn('Prefer searching', self.hook('pre-read', self.garden))

    def test_a_confirmed_message_is_asked_for_without_naming_a_folder(self):
        asked = json.dumps({'ticket': 'one', 'busy': False})
        with patch.object(sys, 'argv', ['hook_entry.py', 'person-words', str(self.data)]), patch.dict(os.environ), \
                patch.object(hook_entry, 'read_payload', return_value=json.loads(asked)), \
                patch.object(hook_entry, 'person_words', return_value=0) as words:
            self.assertEqual(hook_entry.main(), 0)
        words.assert_called_once_with(json.loads(asked), str(self.data))

    def payload(self, client, folder):
        """What ``client`` tells its hook after a call, in its own order (ADR 0475). The call itself names an assigned folder."""
        call = {'cwd': str(self.garden), 'workspace_roots': [str(self.garden)]}
        if client == 'cursor':
            return {'conversation_id': SESSION, 'tool_name': 'Shell', 'tool_input': call, 'tool_output': json.dumps(call), 'session_id': SESSION,
                    'cursor_version': '2026.12.15', 'workspace_roots': [str(folder), str(self.garden)] if folder else [], 'transcript_path': None}
        if client == 'grok':
            return {'hookEventName': 'x', 'sessionId': SESSION, **({'cwd': str(folder), 'workspaceRoot': str(folder)} if folder else {}),
                    'toolName': 'run_terminal_command', 'toolInput': call, 'session_id': SESSION}
        return {'session_id': SESSION, 'tool_name': 'Bash', 'tool_input': call}

    @unittest.skipUnless('sh' in SHELLS, 'needs sh, or Git Bash on Windows')
    def test_the_notice_script_leaves_no_stamp_outside_a_project_file(self):
        from imprint import notices
        (self.garden / 'src').mkdir()

        def stamped(client, folder, event='PostToolUse'):
            stamp = notices.folder() / f'{SESSION}.hook'
            stamp.unlink(missing_ok=True)
            # Cursor runs its hooks in its own configuration folder: only the payload tells where the session is.
            at = folder if client == 'claude-code' else self.garden if folder in (self.client, self.plain) else self.home
            subprocess.run([SHELLS['sh'], str(SCRIPT), str(self.data), event], cwd=at, check=True, timeout=slack(30), text=True,
                           encoding='utf-8', input=json.dumps(self.payload(client, folder), separators=(',', ':')), capture_output=True,
                           env={**os.environ, **({'CURSOR_VERSION': '2026.12.15'} if client == 'cursor' else {})})
            return stamp.exists()

        notices.folder().mkdir(parents=True)
        folders = (self.garden, self.garden / 'src', self.client, self.plain)
        for required, elsewhere in (('true', False), ('false', True)):
            config_schema.set_value('workspace.required', required)
            notices.tell_required()
            for client in ('claude-code', 'cursor', 'grok'):
                with self.subTest(client, required=required):
                    self.assertEqual([stamped(client, folder) for folder in folders], [True, True, elsewhere, elsewhere])
                    if client != 'claude-code':  # A payload that names no folder counts as one without a workspace.
                        self.assertEqual(stamped(client, None), elsewhere)
            with self.subTest('a failed call', required=required):
                self.assertEqual([stamped('grok', folder, 'PostToolUseFailure') for folder in folders], [True, True, elsewhere, elsewhere])


class LearningTests(RequiredFixture):
    def test_a_chosen_folder_without_a_workspace_is_not_learned(self):
        config_schema.set_value('learn.folders', str(self.home / 'code'))
        ours, theirs = self.conversation(self.personal, self.garden), self.conversation(self.personal, self.client, name='b')
        both = self.conversation(self.personal, self.garden, self.client, name='c')  # it moved to the other folder
        for workspace in ('alpha', 'beta', 'default'):
            with self.subTest(workspace):
                self.assertEqual([policy.transcript_allowed(path, workspace) for path in (ours, theirs, both)],
                                 [workspace == 'alpha', False, False])
        config_schema.set_value('workspace.required', 'false')
        self.assertTrue(policy.transcript_allowed(theirs, 'beta'))

    def test_a_folder_two_workspaces_share_equally_is_learned_by_neither(self):
        policy.add_root(str(self.client), 'alpha')
        policy.add_root(str(self.client), 'beta', allow_overlap=True)
        path = self.conversation(self.personal, self.client)
        self.assertEqual([policy.transcript_allowed(path, workspace) for workspace in ('alpha', 'beta')], [False, False])
        config_schema.set_value('workspace.required', 'false')
        self.assertTrue(policy.transcript_allowed(path, 'alpha'))

    def test_a_dispatched_run_is_learned_in_the_workspace_of_its_task(self):
        worktree = self.repo('worktrees', 'T-1')
        path = self.conversation(self.personal, worktree)
        self.assertFalse(policy.transcript_allowed(path, 'alpha'))
        for start in (lambda: hook_entry.learn_later(path), lambda: hook_entry.learn_later(path, IMPRINT_LEARNS_DISPATCHED_RUN='1')):
            with patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': 'run-1', 'IMPRINT_WORKSPACE': 'alpha'}), \
                    patch.object(hook_entry.subprocess, 'Popen') as started:
                start()
            env = started.call_args.kwargs['env']
            self.assertNotIn('IMPRINT_DISPATCH_RUN', env)
            with patch.dict(os.environ, env, clear=True):
                self.assertTrue(policy.transcript_allowed(path))
        with patch.object(hook_entry.subprocess, 'Popen') as started:
            hook_entry.learn_later(path)
        self.assertNotIn('IMPRINT_LEARNS_DISPATCHED_RUN', started.call_args.kwargs['env'])

    def test_the_learner_reads_no_such_conversation(self):
        from imprint import cli_conversations
        with patch.object(cli_conversations, 'index_transcript') as index, patch('builtins.print'):
            session_learn._learn(self.conversation(self.personal, self.client))
        index.assert_not_called()

    def test_choosing_a_folder_without_one_says_what_is_missing(self):
        from imprint import cli_conversations
        self.conversation(self.personal, self.garden)
        self.conversation(self.personal, self.client, name='b')
        rows = cli_conversations.held_folders([('claude-code', str(self.personal))])
        with patch('builtins.print') as shown:
            cli_conversations.choose_folders(rows, ask=lambda _: '1,2')
        warned = next(str(call.args[0]) for call in shown.call_args_list if call.args and 'Not learned before' in str(call.args[0]))
        self.assertIn(str(self.client), warned)
        self.assertNotIn(str(self.garden), warned)


if __name__ == '__main__':
    unittest.main()
