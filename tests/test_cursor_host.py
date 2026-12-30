"""One Cursor MCP server, conversations in different workspaces."""
import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastmcp.exceptions import ToolError
from emulation import slack
from imprint import agent_activity, agents_live, artifacts, client_session, config, notices, server, tasks, tasks_tool
from imprint import workspace_policy
from imprint.artifacts import comments, comment_notices
from test_workspace_directories import Fixture

SCRIPT = Path(__file__).resolve().parents[1] / 'imprint' / 'prompt_notices.sh'
A, B = 'conversation-a', 'conversation-b'


class CursorHostTests(Fixture):
    def setUp(self):
        super().setUp()
        for key in ('IMPRINT_CLIENT_SESSION', 'CLAUDE_CODE_SESSION_ID', 'IMPRINT_HOSTED_SESSION'):
            os.environ.pop(key, None)
        os.environ['IMPRINT_WORKSPACE'] = 'default'
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        self.addCleanup(server.kg._close_all)
        client_session.forget()
        self.addCleanup(client_session.forget)
        for setting in (patch.object(agent_activity, '_client', None),
                        patch.object(agent_activity, '_session_id', None),
                        patch.object(server.session_env, '_client', None),
                        patch.object(client_session, 'client_key', return_value=str(os.getpid())),
                        patch('imprint.artifacts.search.index_later'),
                        patch.object(tasks.actors, '_device', return_value='device-a')):
            setting.start()
            self.addCleanup(setting.stop)
        self.daemon = self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd'
        self.daemon.mkdir(parents=True)
        self.a, self.b = self.repo('shop'), self.repo('accounts')
        for conversation, folder, workspace in ((A, self.a, 'alpha'), (B, self.b, 'beta')):
            agent_activity.record_transcript(conversation, 'cursor', str(folder), '')
            workspace_policy.add_root(str(folder), workspace)
            workspace_policy.map_project(folder.name, str(folder), workspace)
        self.start()

    def start(self, client='Cursor', folder=None):
        client_session.forget()
        server.start_session(folder or self.daemon)
        client_session.announce()
        server._ActivityLog()._name(SimpleNamespace(name=client, version='1'))

    def before(self, conversation, tool, arguments, **extra):
        if os.name == 'nt':
            self.skipTest('Cursor has no native Windows shell hook')
        payload = {'conversation_id': conversation, 'mcp_server_name': 'imprint', 'tool_name': f'MCP:{tool}',
                   'tool_input': arguments, 'session_id': conversation, 'transcript_path': None, **extra}
        result = subprocess.run(['sh', str(SCRIPT), str(config.get_data_dir()), 'PreToolUse'],
                                env={**os.environ, 'CURSOR_VERSION': '3'}, timeout=slack(20),
                                input=json.dumps(payload, separators=(',', ':')), text=True, capture_output=True, check=True)
        return json.loads(result.stdout or '{}').get('updated_input', arguments)

    def approve(self, conversation, tool, arguments, *, process=False, **extra):
        """The Cursor app's beforeMCPExecution for a call Istaryo leaves to Cursor (ADR 0710)."""
        payload = {'conversation_id': conversation, 'session_id': conversation, 'mcp_server_name': 'user-imprint',
                   'tool_name': tool, 'tool_input': json.dumps(arguments), 'hook_event_name': 'beforeMCPExecution',
                   'cursor_version': '3.36.19', 'transcript_path': f'/x/agent-transcripts/{conversation}/{conversation}.jsonl',
                   **extra}
        if not process:
            from imprint import hook_entry
            with patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': '1'}):
                hook_entry.cursor_approval(payload, str(config.get_data_dir()))
            return
        entry = Path(__file__).resolve().parents[1] / 'imprint' / 'hook_entry.py'
        result = subprocess.run([sys.executable, str(entry), 'cursor-approval', str(config.get_data_dir())],
                                env={**os.environ, 'IMPRINT_DISPATCH_RUN': '1'}, input=json.dumps(payload), text=True,
                                capture_output=True, timeout=slack(30), check=True)
        self.assertEqual((result.stdout, result.stderr), ('', ''))

    def announcements(self):
        return sorted(notices.folder().glob('cursor-mcp-*'))

    def call(self, conversation, tool, **arguments):
        if conversation:
            arguments = self.before(conversation, tool, arguments)
        result = asyncio.run(server.mcp.call_tool(tool, arguments))
        return '\n'.join(part.text for part in result.content)

    def test_both_hosts_follow_the_folder_on_every_call(self):
        for client, directory in [('Cursor', self.daemon), ('cursor-vscode', self.home)]:
            with self.subTest(client=client):
                self.start(client, directory)
                for who, workspace in ((A, 'alpha'), (B, 'beta'), (A, 'alpha')):
                    result = json.loads(self.call(who, 'device_context'))
                    self.assertEqual(result['workspace'], workspace)
                    self.assertEqual(result['session']['workspace'], workspace)
                self.assertEqual(os.environ['IMPRINT_WORKSPACE'], 'default')

    @unittest.skipIf(os.name == 'nt', 'Cursor has no native Windows shell hook')
    def test_stdio_handshake_enables_the_hook_and_refusals_fit_the_output_schema(self):
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport
        from mcp.types import Implementation

        async def run():
            env = {'IMPRINT_WORKSPACE': 'default', 'IMPRINT_DISPATCH_RUN': '', 'IMPRINT_CLIENT': '',
                   'IMPRINT_DATA_DIR': str(config.get_data_dir()), 'HOME': str(self.home),
                   'PYTHONPATH': str(SCRIPT.parents[1])}
            transport = StdioTransport(sys.executable, ['-m', 'imprint'], env=env, cwd=str(self.daemon))
            async with Client(transport, client_info=Implementation(name='Cursor', version='1')) as client:
                for who, ws in [(A, 'alpha'), (B, 'beta'), (A, 'alpha')]:
                    result = await client.call_tool('tasks', self.before(who, 'tasks', {}))
                    self.assertIn(f'workspace {ws}', result.structured_content['result'])
                for args in [{}, {'workspace': 'unknown'}]:
                    result = await client.call_tool('tasks', args)
                    self.assertEqual(result.content[0].text, result.structured_content['result'])
                    self.assertIn('workspace', result.content[0].text)

        client_session.withdraw()
        asyncio.run(run())

    def test_no_caller_cannot_write_to_the_host_board(self):
        reply = self.call(None, 'task_edit', action='create', project='shop', title='Hidden')
        self.assertEqual(tasks.listing(workspace='default'), [])
        self.assertIn('workspace', reply)

    def test_trusted_file_wins_then_the_unique_deepest_root(self):
        workspace_policy.add_root(str(self.home), 'beta', allow_overlap=True)
        self.propose(self.a, {'workspace': 'beta'})
        self.assertIn('workspace beta', self.call(A, 'tasks'))
        self.propose(self.a, {'workspace': 'default'})  # unapproved here
        self.assertIn('workspace alpha', self.call(A, 'tasks'))
        workspace_policy.add_root(str(self.a), 'beta', allow_overlap=True)
        self.assertIn('workspace="<name>"', self.call(A, 'tasks'))
        self.propose(self.a, {'workspace': 'alpha'})
        self.assertIn('workspace alpha', self.call(A, 'tasks'))

    def test_no_folder_no_owner_or_lookup_failure_never_uses_a_default(self):
        from imprint import config_schema
        config_schema.set_value('workspace.unassigned', 'beta')
        config.switch_workspace('alpha')
        loose = self.repo('loose')
        self.propose(loose, {'workspace': 'alpha'})
        with (patch.object(tasks, 'listing') as listing, patch.object(tasks, 'name_of') as name,
              patch.object(notices, 'gather') as gather, patch.object(server.vs, 'store') as store):
            for i, folder in enumerate([None, 'relative', str(loose), str(self.home / 'unknown')]):
                who = f'unknown-{i}'
                agent_activity.record_transcript(who, 'cursor', folder, '')
                reply = self.call(who, 'store', content='Private note')
                self.assertIn('workspace="<name>"', reply)
                self.assertIn('workspace use', reply)
            agent_activity.record_transcript(A, 'grok', str(self.a), '')
            self.assertIn('workspace="<name>"', self.call(A, 'tasks', action='list'))
            for failure in (patch.object(agents_live, 'conversation_workspace', side_effect=sqlite3.Error),
                            patch.object(agents_live, 'conversation_workspace', side_effect=RuntimeError),
                            patch.object(agent_activity, 'transcripts', side_effect=sqlite3.Error),
                            patch.object(agent_activity, 'transcripts', side_effect=OSError)):
                with failure:
                    self.assertIn('workspace="<name>"', self.call(B, 'tasks', action='list'))
            for read in (listing, name, gather, store):
                read.assert_not_called()

    def test_explicit_without_identity_never_delivers_notices_or_changes_the_pin(self):
        with patch.object(notices, 'gather') as gather:
            self.assertIn('workspace beta', self.call(None, 'tasks', workspace='beta'))
            self.assertIn('Created', self.call(None, 'task_edit', action='create', project='abc',
                                               title='Private task', workspace='alpha'))
            [created] = tasks.listing(workspace='alpha')
            self.assertEqual(created['project'], 'abc')
            with self.assertRaisesRegex(ToolError, 'identify'):
                self.call(None, 'task_edit', action='comment', task=created['id'], text='Hi', workspace='alpha')
            self.assertIn('Invalid workspace', self.call(None, 'tasks', workspace='../bad'))
            self.assertIn('Unknown workspace', self.call(None, 'tasks', workspace='missing'))
            self.assertIn('workspace="<name>"', self.call(None, 'tasks'))
            self.assertEqual(self.call(None, 'tasks', action='hook', session=A, event='PostToolUse',
                                       workspace='beta'), '{}')
            gather.assert_not_called()
        self.assertEqual(os.environ['IMPRINT_WORKSPACE'], 'default')

    def test_an_explicit_workspace_is_for_one_call_and_purge_still_needs_one(self):
        self.assertIn('workspace alpha', self.call(A, 'tasks'))
        self.assertIn('workspace beta', self.call(A, 'tasks', workspace='beta'))
        with patch.object(agents_live, 'conversation_workspace', side_effect=OSError):
            self.assertIn('workspace beta', self.call(A, 'tasks', workspace='beta'))
        self.assertIn('Unknown workspace', self.call(A, 'tasks', workspace='unknown'))
        self.assertIn('Invalid workspace', self.call(A, 'tasks', workspace='invalid!'))
        with patch('imprint.purge.run_purge', return_value={}) as run:
            self.assertIn('explicit workspace', self.call(A, 'purge_sources', apply=True, target='a'))
            run.assert_not_called()
            self.call(A, 'purge_sources', apply=True, target='a', workspace='beta')
            self.assertEqual(run.call_args.kwargs['workspace'], 'beta')
        self.assertIn('workspace alpha', self.call(A, 'tasks'))

    def test_use_workspace_never_assigns_the_shared_server_or_approves_a_root(self):
        self.propose(self.daemon, {'workspace': 'alpha'})
        self.start()
        self.assertIn('workspace use', self.call(A, 'use_workspace', name='gamma', allow_overlap=True))
        self.assertFalse(workspace_policy.roots('gamma'))
        self.assertEqual(workspace_policy.place(self.daemon).proposal, 'alpha')
        self.assertIn('workspace alpha', self.call(A, 'tasks'))
        self.assertIn('workspace beta', self.call(B, 'tasks'))
        self.assertEqual(os.environ['IMPRINT_WORKSPACE'], 'default')

    def test_legacy_announcements_stamps_and_live_cards_cannot_choose_a_caller(self):
        self.assertIn('workspace alpha', self.call(A, 'tasks'))
        notices.leave_stamp(A, 'PostToolUse')
        with patch.dict(agents_live._hosted, {'main': 'conversation:' + A}):
            for who in (A, B):
                (notices.folder() / f'client-{os.getpid()}.{who}').write_text('tasks')
            for _ in range(2):
                self.assertIn('workspace="<name>"', self.call(None, 'tasks'))
            self.before(A, 'tasks', {})  # a call Cursor refused
            self.assertIn('workspace="<name>"', self.call(None, 'tasks'))
            self.assertIn('workspace beta', self.call(B, 'tasks'))

    def test_conflicting_evidence_does_not_name_the_caller(self):
        self.call(A, 'tasks')
        for conflict in [{'session_id': A}, {'transcript_path': False}, {'transcript_path': 'unknown'},
                         {'transcript_path': f'/x/agent-transcripts/{A}/{A}.jsonl'},
                         {'transcript_path': f'/x/agent-transcripts/{B}/{A}.jsonl'},
                         {'transcript_path': f'/x/agent-transcripts/{B}/subagents/{B}.jsonl'},
                         {'transcript_path': f'/x/agent-transcripts/{A}/subagents/another.jsonl'}]:
            args = self.before(B, 'tasks', {}, **conflict)
            self.assertIn('workspace="<name>"', self.call(None, 'tasks', **args))
        with self.assertRaisesRegex(ToolError, 'identify'):
            self.call(None, 'task_edit', action='name', name='Unknown', workspace='alpha')
        self.assertIsNone(tasks.name_of('conversation:' + A, workspace='alpha'))

    def test_only_the_announced_call_can_use_its_ticket_once(self):
        a = self.before(A, 'tasks', {})
        b = self.before(B, 'tasks', {})
        self.assertIn('workspace beta', self.call(None, 'tasks', **b))
        self.assertIn('workspace alpha', self.call(None, 'tasks', **a))
        self.assertIn('workspace="<name>"', self.call(None, 'tasks', **a))
        for tool, extra in [('device_context', {}), ('tasks', {'action': 'list'})]:
            altered = self.before(A, 'tasks', {})
            self.assertIn('workspace="<name>"', self.call(None, tool, **altered, **extra))
            self.assertIn('workspace="<name>"', self.call(None, 'tasks', **altered))
        stale = self.before(A, 'tasks', {})
        path = next(notices.folder().glob('client-*.call-*'))
        os.utime(path, (time.time() - 120,) * 2)
        self.assertIn('workspace="<name>"', self.call(None, 'tasks', **stale))

    def test_the_cursor_app_names_its_caller_from_the_approval_hook(self):
        # The app's preToolUse names no server: no ticket, and no rewrite it would refuse.
        app = {'mcp_server_name': None, 'hook_event_name': 'preToolUse'}
        self.assertEqual(self.before(A, 'task_edit', {'action': 'name', 'name': 'Cedar'}, **app),
                         {'action': 'name', 'name': 'Cedar'})
        self.approve(A, 'task_edit', {'action': 'name', 'name': 'Cedar'}, process=True)
        self.assertIn('Cedar', self.call(None, 'task_edit', action='name', name='Cedar'))
        self.assertEqual(tasks.name_of('conversation:' + A, workspace='alpha'), 'Cedar')
        self.approve(B, 'tasks', {}, mcp_server_name='imprint')
        self.assertIn('workspace beta', self.call(None, 'tasks'))
        self.assertIn('workspace="<name>"', self.call(None, 'tasks'))  # used once
        self.assertEqual(client_session.served(), [A, B])
        self.assertEqual(self.announcements(), [])

    def test_approval_announcements_that_cannot_be_told_apart_name_nobody(self):
        self.approve(A, 'tasks', {})
        self.approve(B, 'tasks', {})
        for _ in range(2):  # both spent by the first
            self.assertIn('workspace="<name>"', self.call(None, 'tasks'))
        self.approve(A, 'tasks', {})  # a call Cursor refused
        self.approve(A, 'tasks', {})
        self.assertIn('workspace alpha', self.call(None, 'tasks'))
        self.assertIn('workspace alpha', self.call(None, 'tasks'))
        self.approve(A, 'task_edit', {'action': 'name', 'name': 'Cedar'})
        self.approve(B, 'task_edit', {'action': 'name', 'name': 'Elm'})
        self.call(None, 'task_edit', action='name', name='Elm')
        self.call(None, 'task_edit', action='name', name='Cedar')
        self.assertEqual(tasks.name_of('conversation:' + A, workspace='alpha'), 'Cedar')
        self.assertEqual(tasks.name_of('conversation:' + B, workspace='beta'), 'Elm')
        for unvouched in [{'session_id': A}, {'transcript_path': False}, {'conversation_id': None}]:
            with self.subTest(unvouched=unvouched):
                self.approve(B, 'tasks', {}, **unvouched)
                self.assertIn('workspace="<name>"', self.call(None, 'tasks'))
                self.approve(B, 'tasks', {}, **unvouched)  # it still stands in the way of another's
                self.approve(A, 'tasks', {})
                self.assertIn('workspace="<name>"', self.call(None, 'tasks'))
                self.assertEqual(self.announcements(), [])
        self.approve(A, 'tasks', {})
        os.utime(self.announcements()[0], (time.time() - 120,) * 2)
        self.assertIn('workspace="<name>"', self.call(None, 'tasks'))
        self.assertEqual(self.announcements(), [])

    def test_a_file_dated_a_moment_ahead_of_the_clock_still_names_its_caller(self):
        # Python 3.12 on Windows can date a file just written after its own time.time().
        for ahead, said in ((0.5, 'workspace alpha'), (60, 'workspace="<name>"')):
            with self.subTest(ahead=ahead):
                self.approve(A, 'tasks', {})
                os.utime(self.announcements()[0], (time.time() + ahead,) * 2)
                self.assertIn(said, self.call(None, 'tasks'))
                self.assertEqual(self.announcements(), [])
                if os.name == 'nt':
                    continue  # no shell hook there to leave a ticket
                ticket = self.before(A, 'tasks', {})
                os.utime(next(notices.folder().glob('client-*.call-*')), (time.time() + ahead,) * 2)
                self.assertIn(said, self.call(None, 'tasks', **ticket))

    def test_only_a_call_of_istaryo_that_goes_on_is_announced_for_a_shared_host(self):
        from imprint import hook_entry, permission_prompts
        for skipped in [{'mcp_server_name': 'user-other'}, {'mcp_server_name': 'project-imprint'},
                        {'hook_event_name': 'beforeShellExecution'}, {'tool_input': '{"_istaryo_call": "x"}'},
                        {'tool_input': 'not json'}, {'tool_input': '[]'}]:
            with self.subTest(skipped=skipped):
                self.approve(A, 'tasks', {}, **skipped)
                self.assertEqual(self.announcements(), [])
        denied = {'permission': 'deny', 'user_message': 'No', 'agent_message': 'No'}
        payload = {'conversation_id': A, 'session_id': A, 'mcp_server_name': 'user-imprint', 'tool_name': 'tasks',
                   'tool_input': '{}', 'hook_event_name': 'beforeMCPExecution', 'cursor_version': '3.36.19'}
        with patch.object(permission_prompts, 'cursor_applies', return_value=True), \
                patch.object(permission_prompts, 'cursor_wait', return_value=denied), \
                patch('sys.stdout'):
            hook_entry.cursor_approval(payload, str(config.get_data_dir()))
        self.assertEqual(self.announcements(), [])
        (notices.folder() / f'client-{os.getpid()}').unlink()
        self.approve(A, 'tasks', {})
        self.assertEqual(self.announcements(), [])

    def test_a_known_subagent_acts_for_its_parent(self):
        args = self.before('child-123', 'task_edit', {'action': 'name', 'name': 'Cedar'},
                           transcript_path=f'/x/agent-transcripts/{A}/subagents/child-123.jsonl')
        self.assertIn('Cedar', self.call(None, 'task_edit', **args))
        self.assertEqual(tasks.name_of('conversation:' + A, workspace='alpha'), 'Cedar')
        self.assertIsNone(tasks.name_of('conversation:child-123', workspace='alpha'))
        self.assertEqual(client_session.served(), [A])

    def test_first_subagent_call_cannot_orphan_a_claim(self):
        self.call(A, 'task_edit', action='name', name='Cedar')
        self.call(A, 'task_edit', action='create', title='Check the work', status='Ready', acceptance=['Checked'])
        [task] = tasks.listing(workspace='alpha')
        child = 'child-123'
        with self.assertRaisesRegex(ToolError, 'Could not identify.*subagent.*retry'):
            self.call(child, 'task_edit', action='claim', task=task['id'], workspace='alpha')
        self.assertIsNone(tasks.get(task['id'], workspace='alpha')['holder'])
        self.assertIsNone(tasks.name_of('conversation:' + child, workspace='alpha'))
        self.assertEqual(tasks_tool.renew_now(), 0)

        # Cursor supplies the parent only once the child has a transcript.
        path = f'/x/agent-transcripts/{A}/subagents/{child}.jsonl'
        for edit in [{'action': 'claim'}, {'action': 'checkpoint', 'text': 'Checked'}]:
            args = self.before(child, 'task_edit', {'task': task['id'], **edit}, transcript_path=path)
            self.call(None, 'task_edit', **args)
        state = tasks.get(task['id'], workspace='alpha')
        self.assertEqual(state['holder']['session'], 'conversation:' + A)
        self.assertEqual(state['last_checkpoint']['by']['session'], 'conversation:' + A)
        self.assertEqual(client_session.served(), [A])
        self.assertEqual(tasks_tool.renew_now(), 1)

    def test_ticket_without_a_transcript_needs_a_cursor_main_conversation_record(self):
        child = 'child-123'
        notices.leave_stamp(child, 'PostToolUse')
        self.assertIn('workspace="<name>"', self.call(child, 'tasks'))
        self.assertIn('workspace alpha', self.call(child, 'tasks', workspace='alpha'))
        self.assertIn('Created', self.call(child, 'task_edit', action='create', title='Draft', project='shop',
                                           workspace='alpha'))
        [task] = tasks.listing(workspace='alpha')
        with self.assertRaisesRegex(ToolError, 'Could not identify'):
            self.call(child, 'tasks', action='inbox', workspace='alpha')
        for action in ('name', 'comment', 'checkpoint', 'release'):
            with self.subTest(action=action), self.assertRaisesRegex(ToolError, 'Could not identify'):
                self.call(child, 'task_edit', action=action, task=task['id'], name='Elm', text='Hello',
                          workspace='alpha')
        for client, path in [('grok', ''), ('cursor', f'/x/agent-transcripts/{A}/subagents/{child}.jsonl')]:
            agent_activity.record_transcript(child, client, str(self.b), path)
            self.assertIn('workspace="<name>"', self.call(child, 'tasks'))
            with self.assertRaisesRegex(ToolError, 'Could not identify'):
                self.call(child, 'task_edit', action='name', name='Elm', workspace='alpha')
        self.assertEqual(client_session.served(), [])

    def test_main_conversation_can_call_before_and_after_a_transcript_is_recorded(self):
        from imprint import hook_entry
        main = 'conversation-c'
        start = {'cursor_version': '3', 'session_id': main, 'conversation_id': main, 'workspace_roots': [str(self.b)]}
        hook_entry.remember_transcript({**start, 'hook_event_name': 'sessionStart', 'transcript_path': None})
        self.assertIn('Elm', self.call(main, 'task_edit', action='name', name='Elm'))
        self.assertEqual(tasks.name_of('conversation:' + main, workspace='beta'), 'Elm')
        path = f'/x/agent-transcripts/{main}/{main}.jsonl'
        hook_entry.remember_transcript({**start, 'hook_event_name': 'stop', 'transcript_path': path})
        for transcript in (None, path):
            args = self.before(main, 'tasks', {}, transcript_path=transcript)
            self.assertIn('workspace beta', self.call(None, 'tasks', **args))

    def test_recorded_main_can_name_itself_explicitly_even_when_the_folder_has_no_owner(self):
        workspace_policy.add_root(str(self.a), 'beta', allow_overlap=True)
        self.assertIn('workspace="<name>"', self.call(A, 'tasks'))
        self.assertIn('Cedar', self.call(A, 'task_edit', action='name', name='Cedar', workspace='alpha'))
        self.assertEqual(tasks.name_of('conversation:' + A, workspace='alpha'), 'Cedar')
        self.assertIn('workspace="<name>"', self.call(A, 'tasks'))

    @unittest.skipIf(os.name == 'nt', 'Cursor has no native Windows shell hook')
    def test_overlapping_calls_and_a_tool_failure_do_not_share_context(self):
        seen = []

        async def run():
            from fastmcp.server.middleware import MiddlewareContext
            from fastmcp.tools import ToolResult
            from mcp.types import CallToolRequestParams
            entered, released = asyncio.Event(), asyncio.Event()

            async def answer(context):
                if tasks_tool.session() == 'conversation:' + A:
                    entered.set()
                    await released.wait()
                else:
                    released.set()
                seen.append((tasks_tool.session(), server._board_project(), context.message.arguments['workspace']))
                return ToolResult(content='done')

            async def request(who):
                args = self.before(who, 'tasks', {})
                context = MiddlewareContext(message=CallToolRequestParams(name='tasks', arguments=args),
                                            fastmcp_context=None)
                return await server._CursorHost().on_call_tool(context, answer)

            first = asyncio.create_task(request(A))
            await asyncio.wait_for(entered.wait(), slack(10))
            await request(B)
            await first
            with self.assertRaises(ToolError):
                await server.mcp.call_tool('task_edit', self.before(B, 'task_edit', {'action': 'edit'}))
            self.assertIsNone(client_session.conversation())
            self.assertIsNone(server._cursor_call.get())

        asyncio.run(run())
        self.assertEqual(seen, [('conversation:' + B, 'accounts', 'beta'), ('conversation:' + A, 'shop', 'alpha')])
        self.assertIn('workspace="<name>"', self.call(None, 'tasks'))
        self.assertIn('workspace alpha', self.call(A, 'tasks'))

    def test_other_clients_and_dispatch_keep_their_pin(self):
        for client, folder in [('Cursor', self.a), ('cursor-vscode', self.b), ('opencode', self.daemon),
                               ('grok', self.daemon)]:
            with self.subTest(client=client):
                self.start(client, folder)
                self.assertIn('workspace default', self.call(None, 'tasks'))
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': 'run', 'IMPRINT_CLIENT_SESSION': A}):
            self.start()
            self.assertIn('workspace default', self.call(None, 'tasks'))
            self.assertEqual(client_session.conversation(), A)
        with patch.object(server.session_env, '_client', 'grok'):
            self.start('Cursor')
            self.assertIn('workspace default', self.call(None, 'tasks'))

    def test_memory_tools_read_their_own_records_and_search_context(self):
        from qdrant_client import QdrantClient
        from imprint import vectorstore as vs
        client = QdrantClient(':memory:')
        self.addCleanup(client.close)
        for setting in (patch.object(vs, '_get_client', return_value=client), patch.object(vs, '_wal_log'),
                        patch.object(config, 'EMBEDDING_DIM', 3), patch.object(client, 'create_payload_index'),
                        patch.object(server, '_woken_workspaces', set()),
                        patch.dict(vs._id_caches, clear=True),
                        patch('imprint.embeddings.embed_document', return_value=[1., 0., 0.]),
                        patch('imprint.embeddings.embed_documents_batch', side_effect=lambda batch: [[1., 0., 0.]] * len(batch)),
                        patch('imprint.embeddings.embed_query', return_value=[1., 0., 0.]),
                        patch('imprint.embeddings.default_batch_size', return_value=1),
                        patch('imprint.tagger.derive_zero_shot', return_value=[])):
            setting.start()
            self.addCleanup(setting.stop)
        vs._collections_ready.clear()
        self.addCleanup(vs._collections_ready.clear)
        mids = {}
        for who, workspace in [(None, 'default'), (A, 'alpha'), (B, 'beta')]:
            reply = self.call(who, 'store', content=f'Needle in {workspace} haystack', type='finding',
                              project='same', **({} if who else {'workspace': workspace}))
            self.assertIn('Stored [', reply)
            mids[workspace] = reply.partition('[')[2].partition(']')[0]
            self.assertEqual(vs.status(workspace)['total_memories'], 1)
        for who, workspace, other in [(A, 'alpha', 'beta'), (B, 'beta', 'alpha'), (A, 'alpha', 'beta')]:
            self.assertNotIn(f'{other} haystack', self.call(who, 'get_memory', memory_id=mids[other]))
            for reply in [self.call(who, 'search', query='needle', detail='full'),
                          self.call(who, 'get_memory', memory_id=mids[workspace]),
                          self.call(who, 'recall', question='needle', condense=False)]:
                self.assertIn(f'{workspace} haystack', reply)
                self.assertNotIn(f'{other} haystack', reply)
                self.assertNotIn('default haystack', reply)
        self.assertEqual(server._woken_workspaces, {'alpha', 'beta'})

    def publish(self, who, **extra):
        return self.call(who, 'artifact_edit', action='create', title=f'Notes of {who}',
                         description='The notes for this conversation and its project.',
                         files={'notes.md': f'# Notes of {who}'}, **extra)

    def test_projects_and_artifacts_follow_the_conversation_but_file_roots_stay_fixed(self):
        for who, ws, project in [(A, 'alpha', 'shop'), (B, 'beta', 'accounts')]:
            self.assertIn('Created', self.publish(who))
            [state] = artifacts.listing(workspace=ws)
            self.assertEqual(state['project'], project)
            self.assertEqual(state['versions'][0]['by']['session'], 'conversation:' + who)
            self.assertIn('Created', self.call(who, 'task_edit', action='create', title=f'Task of {who}'))
            self.assertEqual(tasks.listing(workspace=ws)[0]['project'], project)
        for tool in ('tasks', 'artifacts'):
            reply = self.call(A, tool)
            self.assertIn(A, reply)
            self.assertNotIn(B, reply)
        self.assertEqual(tasks.listing(workspace='default'), [])
        self.assertEqual(artifacts.listing(workspace='default'), [])
        self.publish(A, project='website')
        self.call(A, 'task_edit', action='create', project='website', title='Another')
        self.assertEqual(len(artifacts.listing(project='website', workspace='alpha')), 1)
        self.assertEqual(len(tasks.listing(project='website', workspace='alpha')), 1)
        denied = self.a / 'extra.md'
        denied.write_text('The conversation folder is not a new file root.')
        with patch.dict(server._session, {'roots': [str(self.daemon)]}):
            self.assertIn('outside', self.publish(A, paths={'extra.md': str(denied)}))

    def pending(self, who, ws):
        board = 'conversation:' + who
        actor = tasks.agent(board, client='cursor')
        made = tasks.create('Private task', project='same', workspace=ws)
        tasks.claim(made['id'], actor=actor, workspace=ws)
        tasks.comment(made['id'], f'Board {ws}', actor=tasks.USER, workspace=ws)
        page = artifacts.create(title='Private notes', files={'n.md': '# Notes'}, actor=actor,
                                description='The notes for this conversation and its project.', workspace=ws)
        comments.add(page['id'], None, f'Artifact {ws}', workspace=ws)
        return made['id']

    def assert_pending(self, who, ws, waiting):
        board = 'conversation:' + who
        self.assertEqual(bool(comment_notices._pending(board, ws)), waiting)
        self.assertEqual(bool(tasks_tool._pending({'session': board, 'client': 'cursor'}, ws)[0]), waiting)

    def test_reply_hook_renewal_and_pokes_only_tell_each_owner(self):
        for who, ws, name in [(A, 'alpha', 'Ash'), (B, 'beta', 'Elm')]:
            self.assertIn(name, self.call(who, 'task_edit', action='name', name=name))
            self.call(who, 'task_edit', action='create', title='Review me', status='Ready', acceptance=['Done'])
            [task] = tasks.listing(workspace=ws)
            self.assertIn('Claimed', self.call(who, 'task_edit', action='claim', task=task['id']))
            holder = tasks.get(task['id'], workspace=ws)['holder']
            self.assertEqual((holder['session'], holder['name']), ('conversation:' + who, name))
            self.publish(who)
            tasks.comment(task['id'], f'Board {ws}', actor=tasks.USER, workspace=ws)
            [page] = artifacts.listing(workspace=ws)
            comments.add(page['id'], None, f'Artifact {ws}', workspace=ws)
        for who, ws in [(A, 'default'), (B, 'default'), (A, 'beta'), (B, 'alpha')]:
            self.pending(who, ws)
        notices.leave_stamp(B, 'PostToolUse')
        self.assertGreaterEqual(tasks_tool.renew_now(), 2)
        reply = self.call(A, 'tasks', action='list')
        self.assertIn('Board alpha', reply)
        self.assertIn('Artifact alpha', reply)
        self.assertNotIn('default', reply)
        self.assertNotIn('beta', reply)
        self.assert_pending(A, 'alpha', False)
        self.assert_pending(B, 'beta', True)
        self.assertNotIn('Artifact', self.call(B, 'tasks', action='list'))
        payload = {'conversation_id': B, 'transcript_path': None}
        result = subprocess.run(['sh', str(SCRIPT), str(config.get_data_dir()), 'PostToolUse'],
                                env={**os.environ, 'CURSOR_VERSION': '3'}, timeout=slack(20),
                                input=json.dumps(payload, separators=(',', ':')), text=True, capture_output=True, check=True)
        heard = json.loads(result.stdout)['additional_context']
        self.assertIn('Board beta', heard)
        self.assertIn('Artifact beta', heard)
        self.assertNotIn('default', heard)
        self.assertNotIn('alpha', heard)
        notices.poke(['conversation:' + A, 'conversation:' + B])
        tasks_tool._refresh_poked()
        self.assert_pending(B, 'beta', False)
        for who, ws in [(A, 'default'), (B, 'default'), (A, 'beta'), (B, 'alpha')]:
            self.assert_pending(who, ws, True)
            self.assertFalse(notices.files('conversation:' + who).notice.exists())

    def test_background_refresh_rechecks_ownership_and_settles_only_the_original_keys(self):
        self.call(A, 'tasks')
        self.pending(A, 'alpha')
        self.pending(A, 'beta')
        tasks_tool.renew_now()
        found = notices.files('conversation:' + A)
        self.assertIn('Artifact alpha', notices.take(found, 'PostToolUse'))
        workspace_policy.add_root(str(self.a), 'beta', allow_overlap=True)
        self.propose(self.a, {'workspace': 'beta'})
        notices.poke(['conversation:' + A])
        tasks_tool._refresh_poked()
        self.assert_pending(A, 'alpha', False)
        self.assert_pending(A, 'beta', True)
        self.assertIn('Artifact beta', found.notice.read_text())
        self.propose(self.a, {'workspace': 'default'})  # unapproved file, tied roots
        tasks_tool.renew_now()
        self.assertFalse(found.notice.exists())
        self.assert_pending(A, 'beta', True)

    def test_dashboard_messages_stay_with_the_workspace_that_received_them(self):
        from imprint import agent_messages
        board = 'conversation:' + A
        host = {'id': 'host', 'board_session': board, 'client': 'Cursor', 'directory': str(self.daemon)}
        with patch.object(agent_messages, 'running', return_value=host):
            agent_messages.send(board, 'private alpha')
            workspace_policy.add_root(str(self.a), 'beta', allow_overlap=True)
            agent_messages.send(board, 'local message')
            self.assertNotIn('local message', self.call(A, 'tasks'))
            self.propose(self.a, {'workspace': 'beta'})
            agent_messages.send(board, 'private beta')
        reply = self.call(A, 'tasks')
        self.assertIn('private beta', reply)
        self.assertIn('local message', reply)
        self.assertNotIn('private alpha', reply)
        self.assertEqual({m['workspace']: m['state'] for m in agent_messages.messages(board)},
                         {'alpha': 'waiting', None: 'delivered', 'beta': 'delivered'})

    def test_an_unnamed_host_of_one_conversation_refuses_a_message_until_it_is_named(self):
        self.refused_until_named(several=False)

    def test_an_unnamed_host_of_several_conversations_refuses_a_message_until_they_are_named(self):
        self.refused_until_named(several=True)

    def test_the_cursor_app_hosts_card_takes_a_message_once_its_approval_hook_names_it(self):
        self.refused_until_named(several=True, approval=True)

    def refused_until_named(self, several, approval=False):
        """``approval``: the Cursor app's hook names the calls, not preToolUse's shell script."""
        from dashboard_client import dashboard_client
        from imprint import agent_messages
        from imprint.api import app
        api = dashboard_client(app)

        def working(conversation, folder):
            """Its transcript, in a turn under way: it is the host's, on the host's card or its own."""
            path = self.home / '.cursor' / 'projects' / 'one' / 'agent-transcripts' / conversation / f'{conversation}.jsonl'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({'role': 'user', 'message': {'content': [{'type': 'text', 'text': 'Go'}]}}) + '\n')
            agent_activity.record_transcript(conversation, 'cursor', str(folder), str(path))

        def ask(conversation):
            if not approval:
                return self.call(conversation, 'tasks')
            self.approve(conversation, 'tasks', {})
            return self.call(None, 'tasks')

        def cards():
            with patch.object(agents_live, '_runs', return_value=[]):
                return {card['id']: card for card in agents_live.live()['agents']}

        def post(card, text):
            return api.post(f'/api/agents/{card}/messages', json={'text': text})

        host = agent_activity.start_session(str(self.daemon), 'default')
        self.addCleanup(agent_activity.end_session)
        agent_activity.name_client('Cursor', '3')
        working(A, self.a)
        if several:
            working(B, self.b)
        shown = cards()
        self.assertEqual(len(shown), 2 if several else 1)
        self.assertEqual((shown[host]['board_session'], shown[host]['served_by']), (f'process:{host}', host))
        refused = post(host, 'Too early')
        self.assertEqual(refused.status_code, 409, refused.text)
        self.assertIn('send it again once', refused.json()['error'])
        for who, workspace in ((A, 'alpha'), (B, 'beta')):
            reply = ask(who)
            self.assertIn(f'workspace {workspace}', reply)
            self.assertNotIn('Too early', reply)
        tasks_tool.renew_now()
        with agent_activity.connection() as conn:
            self.assertEqual(conn.execute("SELECT * FROM agent_messages WHERE text = 'Too early'").fetchall(), [])
        # Named now, each card takes a message for the conversation it shows, which alone hears it.
        notices.leave_stamp(A, 'PostToolUse')
        [card] = [card for card in cards().values() if card['board_session'] == 'conversation:' + A]
        self.assertNotIn('served_by', card)
        text = 'For the shop'
        sent = post(card['id'], text)
        self.assertEqual(sent.status_code, 200, sent.text)
        self.assertNotIn(text, ask(B))
        ask(A)
        self.assertFalse(notices.files('conversation:' + B).notice.exists())
        self.assertIn(text, notices.take(notices.files('conversation:' + A), 'PostToolUse'))  # A's hook tells it
        tasks_tool.renew_now()
        self.assertEqual([m['state'] for m in agent_messages.messages('conversation:' + A)], ['delivered'])
        for who in (A, B):
            self.assertNotIn(text, ask(who))

    def test_refusal_withdraws_prepared_text_before_the_post_hook_can_take_it(self):
        self.call(A, 'tasks')
        self.pending(A, 'alpha')
        found = notices.files('conversation:' + A)
        tasks_tool.renew_now()
        self.assertTrue(found.notice.exists())
        with patch.object(agent_activity, 'transcripts', side_effect=OSError):
            self.assertIn('workspace="<name>"', self.call(A, 'tasks'))
        self.assertFalse(found.notice.exists())
        self.assert_pending(A, 'alpha', True)
        tasks_tool.renew_now()
        self.assertTrue(found.notice.exists())
        workspace_policy.add_root(str(self.a), 'beta', allow_overlap=True)
        self.assertIn('workspace="<name>"', self.call(A, 'tasks'))
        self.assertFalse(found.notice.exists())
        self.assert_pending(A, 'alpha', True)
