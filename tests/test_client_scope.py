"""One installation keeps to its own clients, Claude Code profile and folders
(ADRs 0638, 0639), so a second one on the computer stays apart from it."""
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import agents_live, cli_conversations, cli_desktop_learn, cli_extract, cli_summarize, client_scope, config, config_schema
from imprint import hook_entry, session_learn, workspace_policy as policy
from test_workspace_directories import Fixture

ROOT = Path(__file__).resolve().parents[1]
SCOPE_ENV = ('IMPRINT_CLIENTS_ONLY', 'IMPRINT_CLAUDE_HOME', 'IMPRINT_LEARN_FOLDERS', 'IMPRINT_WORKSPACE_LOCKED',
             'IMPRINT_UI_PORT', 'CLAUDE_CONFIG_DIR', 'IMPRINT_WSL_DISTRO')


class ScopeFixture(Fixture):
    """Two Claude Code profiles and a Codex home, each with a conversation."""

    def setUp(self):
        super().setUp()
        for name in SCOPE_ENV:
            os.environ.pop(name, None)
        self.personal, self.work, self.codex = self.home / '.claude', self.home / '.claude-work', self.home / '.codex'
        for folder in (self.personal, self.work):
            (folder / 'projects').mkdir(parents=True)
        self.garden, self.client = self.repo('code', 'garden'), self.repo('code', 'client')

    def conversation(self, home, *cwds, name='a'):
        path = home / (f'sessions/2026/12/24/rollout-{name}.jsonl' if home == self.codex else f'projects/code/{name}.jsonl')
        path.parent.mkdir(parents=True, exist_ok=True)
        if home == self.codex:
            rows = [{'type': 'session_meta', 'payload': {'id': name, 'cwd': str(cwds[0])}}]
        else:
            rows = [{'type': 'user', 'cwd': str(cwd), 'message': {'role': 'user', 'content': 'How do I water it?'}} for cwd in cwds]
            rows = rows or [{'type': 'user', 'message': {'role': 'user', 'content': 'No folder'}}]
        path.write_text('\n'.join(map(json.dumps, rows)) + '\n', encoding='utf-8')
        return str(path)

    def allowed(self, path):
        return policy.transcript_allowed(path, 'default')

    def break_config(self):
        config_file = Path(config.get_data_dir()) / 'config.json'
        config_file.parent.mkdir(parents=True, exist_ok=True)
        config_file.write_text('{"clients": {"only": "claude-code"', encoding='utf-8')


class TranscriptTests(ScopeFixture):
    def test_without_limits_every_client_and_folder_is_learned(self):
        for home in (self.personal, self.work, self.codex):
            self.assertTrue(self.allowed(self.conversation(home, self.garden)))
        self.assertEqual(client_scope.describe(), '')

    def test_only_the_named_clients_are_learned(self):
        config_schema.set_value('clients.only', 'claude-code')
        self.assertTrue(self.allowed(self.conversation(self.personal, self.garden)))
        self.assertFalse(self.allowed(self.conversation(self.codex, self.garden)))

    def test_only_the_bound_profile_is_learned(self):
        config_schema.set_value('clients.claude_home', str(self.work))
        self.assertTrue(self.allowed(self.conversation(self.work, self.garden)))
        self.assertFalse(self.allowed(self.conversation(self.personal, self.garden)))
        # A folder whose name only begins like the profile's is another folder.
        beside = self.home / '.claude-work-old'
        self.assertFalse(self.allowed(self.conversation(beside, self.garden)))

    @unittest.skipIf(os.name == 'nt', 'creating a link needs a privilege on Windows')
    def test_a_link_inside_the_profile_does_not_bring_in_another_ones_conversation(self):
        config_schema.set_value('clients.claude_home', str(self.work))
        theirs = self.conversation(self.personal, self.garden)
        link = self.work / 'projects' / 'code' / 'link.jsonl'
        link.parent.mkdir(parents=True)
        link.symlink_to(theirs)
        self.assertFalse(self.allowed(str(link)))

    def test_only_conversations_held_wholly_in_the_chosen_folders_are_learned(self):
        config_schema.set_value('learn.folders', str(self.garden))
        self.assertTrue(self.allowed(self.conversation(self.personal, self.garden / 'beds', name='b')))
        self.assertFalse(self.allowed(self.conversation(self.personal, self.client, name='c')))
        self.assertFalse(self.allowed(self.conversation(self.personal, self.garden, self.client, name='d')))
        self.assertFalse(self.allowed(self.conversation(self.personal, self.home / 'code' / 'garden-old', name='e')))

    def test_a_conversation_without_a_folder_is_not_learned_once_folders_are_chosen(self):
        path = self.conversation(self.personal)
        config_schema.set_value('associations.unassigned_workspace', 'default')
        self.assertTrue(self.allowed(path))
        config_schema.set_value('learn.folders', str(self.garden))
        self.assertFalse(self.allowed(path))

    def test_none_learns_nothing(self):
        config_schema.set_value('learn.folders', 'none')
        self.assertFalse(self.allowed(self.conversation(self.personal, self.garden)))

    def test_a_chosen_folder_still_goes_only_to_the_workspace_that_owns_it(self):
        config_schema.set_value('learn.folders', f'{self.garden};{self.client}')
        policy.add_root(str(self.client), 'beta')
        path = self.conversation(self.personal, self.client)
        self.assertFalse(policy.transcript_allowed(path, 'alpha'))
        self.assertTrue(policy.transcript_allowed(path, 'beta'))

    def test_settings_that_cannot_be_read_learn_nothing(self):
        path = self.conversation(self.personal, self.garden)
        self.break_config()
        self.assertEqual(config._get('clients.only'), '')  # what every other setting falls back to
        with self.assertRaises(ValueError):
            client_scope.refuses_transcript(path)
        self.assertFalse(cli_conversations.owned(path))
        self.assertTrue(client_scope.workspace_locked())
        with patch.object(cli_conversations, 'store_transcripts') as read, patch('builtins.print'):
            self.assertEqual(cli_conversations.learn([('claude-code', str(self.personal))]), 1)
        read.assert_not_called()

    def test_a_value_that_is_not_a_limit_is_refused_when_set_and_when_read(self):
        for key, value in (('clients.only', 'claude-cod'), ('clients.claude_home', 'relative'), ('learn.folders', 'relative;none')):
            with self.subTest(key), self.assertRaises(ValueError):
                config_schema.set_value(key, value)
        with patch.dict(os.environ, {'IMPRINT_CLIENTS_ONLY': 'claude-cod'}), self.assertRaises(ValueError):
            client_scope.clients()

    def test_the_stop_hook_runs_no_step_on_a_conversation_that_is_not_ours(self):
        config_schema.set_value('learn.folders', str(self.garden))
        ours, theirs = self.conversation(self.personal, self.garden), self.conversation(self.personal, self.client, name='b')
        with patch.object(cli_conversations, 'index_transcript', return_value=(1, 0)) as index, \
                patch.object(cli_extract, 'extract', return_value=0) as extract, \
                patch.object(cli_summarize, 'summarize_transcript', return_value={'status': 'ok'}) as summarize, patch('builtins.print'):
            session_learn._learn(theirs)
            for step in (index, extract, summarize):
                step.assert_not_called()
            session_learn._learn(ours)
            for step in (index, extract, summarize):
                step.assert_called_once()

    def test_an_export_of_an_app_that_is_not_ours_is_not_opened(self):
        config_schema.set_value('clients.only', 'claude-code')
        with patch.object(cli_desktop_learn, '_downloads_roots', return_value=[self.home]) as roots:
            result = cli_desktop_learn._scan_once([], verbose=False)
            self.assertEqual(result['scanned'], 0)
            # Named, but no folder is chosen yet: nothing is learned.
            config_schema.set_value('clients.only', 'claude-code,claude-desktop')
            config_schema.set_value('learn.folders', 'none')
            cli_desktop_learn._scan_once([], verbose=False)
            roots.assert_not_called()
            config_schema.set_value('learn.folders', str(self.garden))
            cli_desktop_learn._scan_once([], verbose=False)
        roots.assert_called_once()

    def test_a_limit_written_with_a_dot_is_an_error_not_no_limit(self):
        (Path(config.get_data_dir()) / 'config.json').write_text(json.dumps({'learn.folders': str(self.garden)}), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'as one name'):
            client_scope.folders()
        self.assertFalse(cli_conversations.owned(self.conversation(self.personal, self.client)))


class ChoosingTests(ScopeFixture):
    def setUp(self):
        super().setUp()
        for name in 'abc':
            self.conversation(self.personal, self.garden, name=name)
        self.conversation(self.personal, self.client, name='d')
        self.conversation(self.codex, self.home / 'code' / 'other')
        self.stores = [('claude-code', str(self.personal)), ('codex', str(self.codex))]

    def choose(self, *answers):
        config_schema.set_value('clients.only', 'claude-code')
        given = iter(answers)
        with patch('builtins.print') as shown:
            status = cli_conversations.choose_folders(cli_conversations.held_folders(self.stores), ask=lambda _: next(given))
        self.assertEqual(status, 0)
        return '\n'.join(str(call.args[0]) if call.args else '' for call in shown.call_args_list)

    def test_the_list_names_only_this_installations_conversations(self):
        self.assertEqual(len(cli_conversations.held_folders(self.stores)), 3)
        config_schema.set_value('clients.only', 'claude-code')
        rows = cli_conversations.held_folders(self.stores)
        self.assertEqual([(Path(row['folder']), row['conversations'], row['learned']) for row in rows],
                         [(self.garden, 3, True), (self.client, 1, True)])

    def test_a_choice_is_kept_and_decides_what_is_learned(self):
        config_schema.set_value('learn.folders', 'none')
        self.choose('9', '1')  # a number that is not in the list is asked again
        self.assertEqual(client_scope.folders(), (str(self.garden),))
        rows = cli_conversations.held_folders(self.stores)
        self.assertEqual([row['learned'] for row in rows], [True, False])

    def test_the_folders_of_several_stores_are_one_list(self):
        rows = cli_conversations.together([cli_conversations.held_folders([store]) for store in
                                           [*self.stores, ('claude-code', str(self.personal))]])
        self.assertEqual([(Path(row['folder']).name, row['conversations'], row['clients']) for row in rows],
                         [('garden', 6, ['claude-code']), ('client', 2, ['claude-code']), ('other', 1, ['codex'])])
        held = self.home / 'held.json'
        held.write_text(json.dumps([rows[:1], rows[1:]]), encoding='utf-8')
        with patch.object(sys, 'argv', ['learn', '--held', str(held), '--choose']), patch('sys.stdin', io.StringIO('1\n')), \
                patch('builtins.print'):
            self.assertEqual(cli_conversations.main(), 0)
        self.assertEqual(client_scope.folders(), (str(self.garden),))

    def test_enter_and_none(self):
        config_schema.set_value('learn.folders', str(self.garden))
        self.choose('')
        self.assertEqual(client_scope.folders(), (str(self.garden),))
        self.assertIn(str(self.garden), self.choose('none').split('No longer chosen')[1])
        self.assertEqual(client_scope.folders(), ())

    def test_ranges(self):
        self.assertEqual(cli_conversations._picked('1, 3-5 3', 5), [0, 2, 3, 4])
        for answer in ('0', '6', '4-2', 'x', '-1'):
            with self.subTest(answer), self.assertRaises(ValueError):
                cli_conversations._picked(answer, 5)

    def test_learning_before_a_choice_says_how_to_choose(self):
        config_schema.set_value('learn.folders', 'none')
        with patch.object(cli_conversations, 'store_transcripts') as read, patch('builtins.print') as shown:
            self.assertEqual(cli_conversations.learn(self.stores), 0)
        read.assert_not_called()
        self.assertIn('istaryo learn --choose', ' '.join(str(call.args[0]) for call in shown.call_args_list if call.args))


class ProfileTests(ScopeFixture):
    def environment_of(self, **env):
        """CLAUDE_CONFIG_DIR as a process of this installation has it once imprint.config is loaded."""
        environ = {**os.environ, 'PYTHONPATH': str(ROOT), **env}
        return json.loads(subprocess.run(
            [sys.executable, '-c', 'import json, os, imprint.config; print(json.dumps(os.environ.get("CLAUDE_CONFIG_DIR")))'],
            env=environ, capture_output=True, text=True, check=True).stdout)

    def test_every_process_uses_the_bound_profile_whatever_started_it(self):
        self.assertEqual(self.environment_of(CLAUDE_CONFIG_DIR=str(self.work)), str(self.work))
        config_schema.set_value('clients.claude_home', str(self.personal))
        self.assertIsNone(self.environment_of(CLAUDE_CONFIG_DIR=str(self.work)))
        config_schema.set_value('clients.claude_home', str(self.work))
        self.assertEqual(self.environment_of(), str(self.work))

    def test_hooks_and_live_know_a_profile_that_is_not_named_claude(self):
        elsewhere = self.home / 'profiles' / 'job'
        path = self.conversation(elsewhere, self.garden).replace('\\', '/')
        self.assertIsNone(hook_entry._client_of({'transcript_path': path}))
        config_schema.set_value('clients.claude_home', str(elsewhere))
        self.assertEqual(hook_entry._client_of({'transcript_path': path}), 'claude-code')
        with patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(elsewhere)}):
            self.assertEqual(Path(agents_live._claude_projects(str(self.home))), elsewhere / 'projects')
        self.assertEqual(Path(agents_live._claude_projects(str(self.home))), self.home / '.claude' / 'projects')

    def test_links_open_this_installations_dashboard(self):
        self.assertEqual(config.dashboard_url(), 'http://127.0.0.1:8420')
        config_schema.set_value('ui.port', 8430)
        self.assertEqual(config.dashboard_url(), 'http://127.0.0.1:8430')


if __name__ == '__main__':
    unittest.main()
