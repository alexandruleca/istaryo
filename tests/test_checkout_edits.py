"""Two sessions that plan to change the same files in one checkout (ADR 0666, T-3v522)."""

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import agent_activity, agents_live, checkout_edits, tasks, tasks_tool

from test_agents_live import LiveCase


def git(folder, *args):
    subprocess.run(['git', '-C', str(folder), *args], check=True, capture_output=True,
                   env={**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'})


class EditsCase(LiveCase):
    def setUp(self):
        super().setUp()
        self.repo = Path(self.data).parent / 'shop'
        self.repo.mkdir()
        git(self.repo, 'init', '-q', '-b', 'dev')
        (self.repo / 'src').mkdir()
        (self.repo / 'src' / 'cart.py').write_text('total = 0\n', encoding='utf-8')
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-q', '-m', 'Start')
        self.sids = {}
        for name in ('anvil', 'bellows'):
            self.join(name)

    def join(self, name, workspace='default'):
        self.sids[name] = self.session('claude-code', str(self.repo), board=f'conversation:{name}', name=name, workspace=workspace)
        tasks.choose_name(f'conversation:{name}', name, client='claude-code', workspace='default')

    def edit(self, name, files, folder=None, task='', workspace=''):
        actor = {'kind': 'agent', 'session': f'conversation:{name}', 'client': 'claude-code', 'name': name}
        with patch.object(agent_activity, '_session_id', self.sids[name]):
            return tasks_tool.editing(files, task, actor=actor, folder=str(folder or self.repo), workspace=workspace)


class AnnouncementTests(EditsCase):
    def test_the_later_session_is_told_who_holds_a_file_and_for_which_task(self):
        made = tasks.create('Fix the total', project='shop', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(made['id'], actor=tasks.agent('conversation:anvil', name='anvil', client='claude-code'), workspace='default')
        self.assertNotIn('Warning', self.edit('anvil', ['src/cart.py']))

        told = self.edit('bellows', [str(self.repo / 'src')])
        self.assertIn(f"Warning: anvil (claude-code) already plans to change src/cart.py in this checkout for {made['id']}.", told)
        self.assertIn('Nothing blocks you', told)
        self.assertIn('Announced for an hour: src.', told)  # a warning only: its own announcement stands
        # The first one keeps its place when it renews, and hears of the other without a warning.
        renewed = self.edit('anvil', ['src/cart.py'])
        self.assertNotIn('Warning', renewed)
        self.assertIn('bellows (claude-code) announced src/cart.py after you', renewed)

    def test_files_beside_each_other_do_not_meet(self):
        self.edit('anvil', ['src/cart.py', 'docs'])
        self.assertNotIn('Warning', self.edit('bellows', ['src/cart.py.bak', 'src/cart', 'docs2/index.html']))
        self.assertEqual(checkout_edits.overlap('src', 'src/a/b.py'), 'src/a/b.py')
        self.assertEqual(checkout_edits.overlap('', 'src/a.py'), 'src/a.py')
        self.assertIsNone(checkout_edits.overlap('src/a', 'src/ab'))

    def test_another_worktree_of_the_repository_is_independent(self):
        other = self.repo.parent / 'shop-second'
        git(self.repo, 'worktree', 'add', '-q', '-b', 'second', str(other))
        self.edit('anvil', ['src/cart.py'])
        self.assertNotIn('Warning', self.edit('bellows', ['src/cart.py'], folder=other))
        # The checkout is where the file really lies, not the folder the session started in or a link's place.
        link = self.repo.parent / 'link'
        try:
            link.symlink_to(self.repo, target_is_directory=True)
        except OSError:
            self.skipTest('no symbolic links here')
        self.assertIn('Warning: anvil', self.edit('bellows', [str(link / 'src' / 'cart.py')], folder=other))

    def test_a_release_the_end_of_the_session_and_the_hour_each_end_it(self):
        self.edit('anvil', ['src/cart.py'])
        self.assertIn('Released', self.edit('anvil', []))
        self.assertNotIn('Warning', self.edit('bellows', ['src/cart.py']))
        self.edit('bellows', [])

        self.edit('anvil', ['src/cart.py'])
        with patch.object(checkout_edits.time, 'time', return_value=time.time() + checkout_edits.LASTS + 1):
            self.assertNotIn('Warning', self.edit('bellows', ['src/cart.py']))
        self.edit('bellows', [])

        self.edit('anvil', ['src/cart.py'])
        self.end(self.sids['anvil'], time.time())
        self.assertNotIn('Warning', self.edit('bellows', ['src/cart.py']))

    def test_a_session_whose_process_was_killed_holds_nothing(self):
        self.edit('anvil', ['src/cart.py'])
        with patch.object(checkout_edits, 'is_alive', return_value=False):
            self.assertNotIn('Warning', self.edit('bellows', ['src/cart.py']))

    def test_letting_the_task_go_ends_what_was_announced_for_it(self):
        made = tasks.create('Fix the total', project='shop', acceptance=['x'], status='ready', workspace='default')
        actor = tasks.agent('conversation:anvil', name='anvil', client='claude-code')
        tasks.claim(made['id'], actor=actor, workspace='default')
        self.edit('anvil', ['src/cart.py'])
        tasks_tool.change('release', made['id'], actor=actor)
        self.assertEqual(checkout_edits.shown(time.time()), {})

    def test_numbered_records_indexes_locks_and_generated_files_stay_outside(self):
        routine = ['docs/adr/README.md', 'docs/adr/0700-a-choice.md', 'db/migrations/0012_carts.sql', 'package-lock.json', 'uv.lock',
                   'node_modules/x/index.js']
        told = self.edit('anvil', [*routine, 'README.md'])
        self.assertIn('Announced for an hour: README.md.', told)
        self.assertIn('Left out, since every session changes such files: docs/adr/README.md', told)
        again = self.edit('bellows', routine)
        self.assertNotIn('Warning', again)

    def test_what_cannot_be_placed_is_said_and_never_announced(self):
        outside = self.repo.parent / 'loose.txt'
        self.assertIn('Not in a Git checkout', self.edit('anvil', [str(outside)]))
        self.assertEqual(checkout_edits.shown(time.time()), {})
        with self.assertRaisesRegex(ValueError, 'Name the files'):
            self.edit('anvil', None)
        with self.assertRaisesRegex(ValueError, 'Announce a folder'):
            self.edit('anvil', [f'src/{n}.py' for n in range(checkout_edits.MOST + 1)])
        with self.assertRaisesRegex(ValueError, 'absolute path'):
            checkout_edits.located('src/cart.py', None)

    def test_a_session_in_another_workspace_is_not_named(self):
        from imprint import config
        self.edit('anvil', ['src/cart.py'])
        actor = {'kind': 'agent', 'session': 'conversation:bellows', 'client': 'codex', 'name': 'bellows'}
        self.assertIn('default', config.get_known_workspaces())
        with patch.object(agent_activity, '_session_id', self.sids['bellows']):
            result = checkout_edits.announce(['src/cart.py'], actor=actor, folder=str(self.repo), workspace='private')
        self.assertEqual([(o['name'], o['task'], o['first']) for o in result['overlaps']], [(None, None, True)])
        self.assertIn('Warning: A session in another workspace (claude-code) already', checkout_edits.said(result))


class LiveDisplayTests(EditsCase):
    def test_live_shows_both_sessions_what_they_share(self):
        self.edit('anvil', ['src/cart.py', 'README.md'])
        self.edit('bellows', ['src'])
        cards = {a['name']: a['editing'] for a in agents_live.live()['agents']}
        self.assertEqual(cards['anvil']['files'], ['README.md', 'src/cart.py'])
        self.assertEqual(cards['anvil']['overlaps'], [{'name': 'bellows', 'client': 'claude-code', 'task': None, 'first': False,
                                                      'files': ['src/cart.py']}])
        self.assertEqual([(o['name'], o['first']) for o in cards['bellows']['overlaps']], [('anvil', True)])
        self.edit('anvil', [])
        cards = {a['name']: a['editing'] for a in agents_live.live()['agents']}
        self.assertIsNone(cards['anvil'])
        self.assertEqual(cards['bellows']['overlaps'], [])

    def test_a_linked_devices_card_is_read_as_far_as_it_is_well_formed(self):
        sent = {'files': ['src/cart.py', 5], 'until': 'soon', 'overlaps': [{'name': 7, 'client': 'codex', 'first': 1, 'files': ['src/cart.py']}, 'x']}
        self.assertEqual(checkout_edits.remote_shown(sent), {'files': ['src/cart.py'], 'until': None, 'overlaps': [
            {'name': None, 'client': 'codex', 'task': None, 'first': False, 'files': ['src/cart.py']}]})
        for odd in (None, 'x', {}, {'files': 'src'}, {'files': []}):
            self.assertIsNone(checkout_edits.remote_shown(odd))


if __name__ == '__main__':
    unittest.main()
