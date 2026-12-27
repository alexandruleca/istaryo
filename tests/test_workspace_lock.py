"""A locked session uses only its own workspace (ADR 0640)."""
import asyncio
import json
import os
import unittest
from unittest.mock import patch

from imprint import client_scope, config, config_schema, server, workspace_policy as policy
from test_workspace_directories import Fixture


class WorkspaceLockTests(Fixture):
    def setUp(self):
        super().setUp()
        os.environ.pop('IMPRINT_WORKSPACE_LOCKED', None)
        os.environ['IMPRINT_WORKSPACE'] = 'alpha'
        self.addCleanup(server.kg._close_all)

    def call(self, tool, **arguments):
        result = asyncio.run(server.mcp.call_tool(tool, arguments))
        return '\n'.join(part.text for part in result.content)

    def lock(self):
        config_schema.set_value('workspace.locked', 'true')

    def test_unlocked_a_call_may_name_another_workspace(self):
        self.assertEqual(json.loads(self.call('device_context', workspace='beta'))['workspace'], 'beta')

    def test_every_tool_that_takes_a_workspace_refuses_another_before_it_runs(self):
        self.lock()
        tools = asyncio.run(server.mcp.list_tools())
        checked = 0
        for tool in tools:
            if 'workspace' not in (tool.parameters or {}).get('properties', {}):
                continue
            checked += 1
            with self.subTest(tool.name):
                # No other argument: one that ran, or was only checked, would complain of those instead.
                reply = self.call(tool.name, workspace='beta')
                self.assertIn('Refused', reply)
                self.assertIn('alpha', reply)
        self.assertGreater(checked, 15)

    def test_its_own_workspace_works_named_or_not(self):
        self.lock()
        for arguments in ({}, {'workspace': 'alpha'}, {'workspace': ''}):
            with self.subTest(arguments):
                self.assertEqual(json.loads(self.call('device_context', **arguments))['workspace'], 'alpha')

    def test_the_session_cannot_move_or_create_a_workspace(self):
        self.lock()
        for name in ('beta', 'gamma'):
            self.assertIn('Refused', self.call('use_workspace', name=name))
        self.assertNotIn('gamma', config.get_known_workspaces())
        self.assertEqual(os.environ['IMPRINT_WORKSPACE'], 'alpha')

    def test_a_session_without_a_folder_keeps_to_the_active_workspace(self):
        self.lock()
        os.environ['IMPRINT_WORKSPACE'] = ''
        config.switch_workspace('beta')
        self.assertIn('Refused', self.call('device_context', workspace='alpha'))
        self.assertEqual(json.loads(self.call('device_context', workspace='beta'))['workspace'], 'beta')

    def test_settings_that_cannot_be_read_lock(self):
        config_file = os.path.join(str(config.get_data_dir()), 'config.json')
        with open(config_file, 'w', encoding='utf-8') as file:
            file.write('{')
        self.assertTrue(client_scope.workspace_locked())
        self.assertIn('Refused', self.call('device_context', workspace='beta'))

    def test_the_session_is_not_told_of_other_workspaces(self):
        folder = self.repo('unassigned')
        os.environ['IMPRINT_WORKSPACE'] = ''
        told = policy.notice(policy.resolve(folder, session=True))
        self.assertIn('beta', told)
        self.assertNotIn('locked', server._instructions('claude-code'))
        self.lock()
        told = policy.notice(policy.resolve(folder, session=True))
        self.assertTrue(told)
        self.assertNotIn('beta', told)
        self.assertNotIn('use_workspace', told)
        policy.add_root(str(folder), 'beta')
        policy.add_root(str(folder), 'alpha', allow_overlap=True)
        told = policy.notice(policy.resolve(folder, session=True))
        self.assertTrue(told)
        self.assertNotIn('beta', told)
        self.assertIn('Workspaces are locked', server._instructions('claude-code'))

    def test_a_shared_cursor_host_checks_each_conversations_own_workspace(self):
        self.lock()
        call = server._CursorCall(None, 'beta', True, False, False)  # nobody's, naming a workspace
        own = server._CursorCall(None, 'beta', False, True, False, 'beta')
        with patch.object(server.client_session, 'cursor_host', return_value=True):
            for current, workspace, refused in ((call, 'beta', True), (None, 'alpha', True), (own, 'beta', False)):
                token = server._cursor_call.set(current)
                try:
                    self.assertEqual(bool(server._outside('search', {'workspace': workspace})), refused)
                finally:
                    server._cursor_call.reset(token)


if __name__ == '__main__':
    unittest.main()
