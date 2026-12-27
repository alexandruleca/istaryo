"""Which workspaces a locked session may use beside its own: both sides decide (ADR 0641)."""
import asyncio
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import client_scope, config, config_schema, server, tasks, workspace_access as access, workspace_policy as policy
from test_workspace_directories import Fixture

ROOT = Path(__file__).resolve().parents[1]
NAMES = ('client', 'garden', 'home', 'shared')


class AccessFixture(Fixture):
    def setUp(self):
        super().setUp()
        for name in ('IMPRINT_WORKSPACE_LOCKED', 'IMPRINT_WORKSPACE_REACHES', 'IMPRINT_WORKSPACE_ADMITS'):
            os.environ.pop(name, None)
        for name in ('alpha', 'beta'):
            config.remove_workspace(name)
        for name in NAMES:
            config.register_workspace(name)
        config_schema.set_value('workspace.locked', 'true')

    def example(self):
        """client is closed, home reaches for all, garden and shared differ on the level."""
        access.choose('client', reaches='shared')
        access.choose('home', reaches='all')
        access.choose('garden', reaches='shared:write', admits='home')
        access.choose('shared', admits='all')


class RuleTests(AccessFixture):
    def test_nothing_is_open_at_first(self):
        self.assertEqual({access.level(a, b) for a in NAMES for b in NAMES}, {''})

    def test_access_takes_both_sides_at_the_lower_level_and_one_way(self):
        self.example()
        opened = {(a, b): level for a in NAMES for b in NAMES if (level := access.level(a, b))}
        self.assertEqual(opened, {('client', 'shared'): 'read', ('home', 'garden'): 'read', ('home', 'shared'): 'read',
                                  ('garden', 'shared'): 'read'})

    def test_a_workspace_that_admits_nobody_stays_closed(self):
        for name in ('garden', 'home', 'shared'):
            access.choose(name, reaches='all:write')
        self.assertEqual({access.level(name, 'client') for name in NAMES}, {''})
        access.choose('client', admits='home')
        self.assertEqual([access.level(name, 'client') for name in ('garden', 'home', 'shared')], ['', 'read', ''])

    def test_every_workspace_covers_those_added_later_but_still_takes_both_sides(self):
        access.choose('shared', admits='all')
        config.register_workspace('later')
        self.assertEqual(access.level('later', 'shared'), '')
        access.choose('later', reaches='shared')
        self.assertEqual(access.level('later', 'shared'), 'read')

    def test_a_name_counts_before_every_workspace(self):
        access.choose('shared', admits='all:write,client:read')
        for name in ('client', 'garden'):
            access.choose(name, reaches='all:write')
        self.assertEqual([access.level('client', 'shared'), access.level('garden', 'shared')], ['read', 'write'])

    def test_one_pair_opens_no_third(self):
        access.choose('home', reaches='garden')
        access.choose('garden', reaches='shared', admits='home')
        access.choose('shared', admits='garden')
        self.assertEqual([access.level('home', 'garden'), access.level('garden', 'shared'), access.level('home', 'shared')],
                         ['read', 'read', ''])

    def test_choosing_replaces_one_side_of_one_workspace(self):
        self.example()
        access.choose('shared', admits='garden:write')
        self.assertEqual(access.level('garden', 'shared'), 'write')
        self.assertEqual(access.level('client', 'shared'), '')
        self.assertEqual(access.level('home', 'garden'), 'read')
        access.choose('garden', admits='none')
        self.assertEqual(access.level('home', 'garden'), '')
        self.assertEqual(access.level('garden', 'shared'), 'write')

    def test_what_cannot_be_read_opens_nothing(self):
        self.example()
        file = Path(config.get_data_dir()) / 'config.json'
        good = json.loads(file.read_text(encoding='utf-8'))
        for side in ('reaches', 'admits'):
            for value in ('home', 'home=all', 'home=home', '*=shared', 'home=shared:all', 'home=shared:', 'home=shared,shared',
                          'home=shared;home=garden', 'Home=shared', None, True, {'home': 'shared'}):
                with self.subTest(side=side, value=value):
                    file.write_text(json.dumps({'workspace': {**good['workspace'], side: value}}), encoding='utf-8')
                    self.assertEqual({access.level(a, b) for a in NAMES for b in NAMES}, {''})
        file.write_text('{', encoding='utf-8')
        self.assertEqual(access.level('home', 'shared'), '')
        self.assertEqual(access.open_to('home'), '')

    def test_a_mistake_changes_nothing(self):
        self.example()
        before = config_schema.resolve('workspace.reaches'), config_schema.resolve('workspace.admits')
        for name, sides in (('nowhere', {'admits': 'all'}), ('home', {'reaches': 'gardne'}), ('home', {'reaches': 'home'}),
                            ('home', {'reaches': ''}), ('home', {'reaches': 'garden,none'}), ('home', {'reaches': 'garden:change'}),
                            ('home', {'reaches': 'garden', 'admits': 'nowhere'})):
            with self.subTest(name=name, **sides), self.assertRaises(ValueError):
                access.choose(name, **sides)
        with patch.dict(os.environ, {'IMPRINT_WORKSPACE_ADMITS': 'shared=*'}), self.assertRaises(ValueError):
            access.choose('client', admits='none')
        self.assertEqual((config_schema.resolve('workspace.reaches'), config_schema.resolve('workspace.admits')), before)

    def test_a_deleted_workspace_leaves_no_opening_for_a_later_one_of_its_name(self):
        self.example()
        policy.remove_workspace('garden')
        self.assertEqual(config_schema.resolve('workspace.reaches')[0], 'client=shared;home=*')
        self.assertEqual(config_schema.resolve('workspace.admits')[0], 'shared=*')
        access.choose('client', admits='home')
        policy.remove_workspace('home')
        self.assertEqual(config_schema.resolve('workspace.admits')[0], 'shared=*')

    def test_the_report_names_the_side_that_is_missing_and_how_to_add_it(self):
        self.example()
        access.choose('garden', reaches='shared:write,client')
        report = access.report()
        self.assertTrue(report['locked'])
        self.assertIn({'name': 'client', 'reaches': 'shared', 'admits': 'none'}, report['workspaces'])
        self.assertIn({'from': 'garden', 'to': 'shared', 'level': 'read', 'held_by': 'shared'}, report['allowed'])
        # home reaches for every workspace: that names none, so client is not reported as waiting for it.
        self.assertEqual([(pair['from'], pair['to'], pair['missing']) for pair in report['waiting']], [('garden', 'client', 'client')])
        self.assertEqual(report['waiting'][0]['command'], 'istaryo workspace access client --from garden')
        access.choose('client', admits='garden')
        self.assertEqual(access.report()['waiting'], [])
        # The command keeps what the side already lists.
        access.choose('client', admits='garden,shared:write')
        self.assertEqual(access.report('shared')['waiting'][0]['command'], 'istaryo workspace access shared --to client:write')
        self.assertEqual({name for pair in access.report('home')['allowed'] for name in (pair['from'], pair['to'])},
                         {'home', 'garden', 'shared'})

    def test_the_command_shows_and_changes_both_sides(self):
        def run(*args):
            return subprocess.run([sys.executable, '-m', 'imprint.cli_workspace', 'access', *args], cwd=ROOT,
                                  capture_output=True, text=True, encoding='utf-8')
        done = run('home', '--to=garden', '--from=none')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)['waiting'][0]['missing'], 'garden')
        self.assertEqual(json.loads(run('garden', '--from=home').stdout)['allowed'],
                         [{'from': 'home', 'to': 'garden', 'level': 'read', 'held_by': ''}])
        for args in (('--to=home',), ('home', '--to=gardne'), ('nowhere',)):
            with self.subTest(args):
                refused = run(*args)
                self.assertEqual(refused.returncode, 1)
                self.assertNotIn('Traceback', refused.stderr)
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': 'run'}):
            self.assertNotEqual(run('garden', '--from=all').returncode, 0)
        self.assertEqual(access.level('client', 'garden'), '')


class SessionTests(AccessFixture):
    def setUp(self):
        super().setUp()
        os.environ['IMPRINT_WORKSPACE'] = 'garden'
        self.addCleanup(server.kg._close_all)

    def call(self, tool, **arguments):
        result = asyncio.run(server.mcp.call_tool(tool, arguments))
        return '\n'.join(part.text for part in result.content)

    def pair(self, level=''):
        access.choose('garden', reaches='shared' + level)
        access.choose('shared', admits='garden' + level)

    def titles(self, workspace):
        return [task['title'] for task in tasks.listing(workspace=workspace)]

    def test_one_side_alone_is_refused_like_a_workspace_that_does_not_exist(self):
        access.choose('garden', reaches='all')
        closed, absent = (self.call('device_context', workspace=name) for name in ('shared', 'nowhere'))
        self.assertIn('Refused', closed)
        self.assertEqual(closed, absent)
        access.choose('garden', reaches='none')
        access.choose('shared', admits='all')
        self.assertEqual(self.call('device_context', workspace='shared'), absent)

    def test_open_for_reading_it_reads_and_changes_nothing(self):
        self.pair()
        self.assertEqual(json.loads(self.call('device_context', workspace='shared'))['workspace'], 'shared')
        reply = self.call('task_edit', action='create', title='Water', project='p', workspace='shared')
        self.assertIn('for reading only', reply)
        self.assertEqual(self.titles('shared'), [])

    def test_open_for_writing_it_changes_that_workspace_only(self):
        self.pair(':write')
        self.assertNotIn('Refused', self.call('task_edit', action='create', title='Water', project='p', workspace='shared'))
        self.assertEqual((self.titles('shared'), self.titles('garden')), (['Water'], []))
        self.assertIn('Refused', self.call('device_context', workspace='client'))

    def test_only_a_tool_marked_read_only_may_be_used_for_reading(self):
        self.pair()
        reads = set()
        for tool in asyncio.run(server.mcp.list_tools()):
            if 'workspace' in (tool.parameters or {}).get('properties', {}):
                changes = asyncio.run(server._changes(tool.name, {}))
                self.assertEqual(bool(server._outside(tool.name, {'workspace': 'shared'}, changes)), changes, tool.name)
                if not changes:
                    reads.add(tool.name)
        self.assertLessEqual({'search', 'recall', 'get_memory', 'tasks', 'artifacts'}, reads)
        self.assertFalse(reads & {'store', 'delete', 'purge_sources', 'kg_edit', 'task_edit', 'artifact_edit', 'ingest_content'})
        self.assertTrue(asyncio.run(server._changes('a_tool_added_later', {})))
        # The inbox marks its comments read.
        self.assertIn('for reading only', self.call('tasks', action='inbox', workspace='shared'))

    def test_the_session_never_moves(self):
        self.pair(':write')
        self.assertIn('Refused', self.call('use_workspace', name='shared'))
        self.assertEqual(os.environ['IMPRINT_WORKSPACE'], 'garden')

    def test_the_session_is_told_only_of_what_is_open_to_it(self):
        self.pair()
        access.choose('garden', reaches='all')  # client and home admit nobody
        self.assertEqual(access.open_to('garden'), 'shared (read only)')
        for text in (server._instructions('claude-code'), self.call('device_context', workspace='client')):
            self.assertIn(': shared (read only)', text)
        access.choose('shared', admits='none')
        self.assertNotIn('shared (read only)', server._instructions('claude-code'))
        self.assertIn('Refused', self.call('device_context', workspace='shared'))

    def test_unlocked_the_sides_do_not_matter(self):
        config_schema.set_value('workspace.locked', 'false')
        self.assertFalse(client_scope.workspace_locked())
        self.assertEqual(json.loads(self.call('device_context', workspace='client'))['workspace'], 'client')

    def test_a_shared_cursor_host_goes_by_each_conversations_own_workspace(self):
        self.pair()
        with patch.object(server.client_session, 'cursor_host', return_value=True):
            for own, refused in (('garden', False), ('home', True), (None, True)):
                # As _CursorHost makes it for a call that names shared: that workspace, and whose conversation it is.
                token = server._cursor_call.set(server._CursorCall(None, 'shared', True, False, False, own) if own else None)
                try:
                    self.assertEqual(bool(server._outside('search', {'workspace': 'shared'}, False)), refused, own)
                finally:
                    server._cursor_call.reset(token)


if __name__ == '__main__':
    unittest.main()
