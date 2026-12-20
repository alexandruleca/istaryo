"""Remote control 11 (ADR 0531): what a start from a controller or a paired
device checks, and the idea folders it makes under ``remote.ideas_dir``.

The start over the relay is in tests/test_remote_host.py (on the device the
controller paired with) and tests/test_remote_forwarding.py (on a linked
device that grants it)."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import config_schema, remote_start
from imprint.hosted import sessions

HOSTILE = ['../../etc/passwd', '..', '.', '/abs/olute', 'C:\\Windows\\System32', '\\\\server\\share',
           '~/.ssh/id_rsa', 'con', 'NUL.txt', 'a/../../b', '$(rm -rf ~)', '`touch x`', '; rm -rf /',
           '-rf', '--upload-pack=evil', '.git', '..\\..\\x', 'é' * 50, '日本語のアイデア', '🚀🚀🚀', ' ',
           'x' * 5000, 'line\nbreak', 'tab\there', 'quote"s and \'apostrophes\'', '%2e%2e%2f']


def git_root(folder: Path) -> Path:
    found = subprocess.run(['git', '-C', str(folder), 'rev-parse', '--show-toplevel'], capture_output=True,
                           text=True, check=True).stdout.strip()
    return Path(found).resolve()


class SlugTests(unittest.TestCase):
    def test_a_slug_is_a_few_safe_words_of_the_idea(self):
        self.assertEqual(remote_start.slug('A to-do app for my Plants!'), 'a-to-do-app-for-my-plants')
        self.assertEqual(remote_start.slug('Café crème: brûlée'), 'cafe-creme-brulee')
        self.assertEqual(remote_start.slug('A really long idea about a garden planner that waters itself'),
                         'a-really-long-idea-about-a-garden')
        self.assertEqual(remote_start.slug('日本語'), 'idea')
        self.assertEqual(remote_start.slug(''), 'idea')

    def test_hostile_text_leaves_only_letters_digits_and_single_hyphens(self):
        for text in HOSTILE:
            with self.subTest(text=text[:30]):
                slug = remote_start.slug(text)
                self.assertRegex(slug, r'^[a-z0-9]+(-[a-z0-9]+)*$')
                self.assertLessEqual(len(slug), remote_start.SLUG_CHARS)


# The real check, for the test that wants Windows to refuse a folder outside WSL.
REAL_IDEAS_PLACE = remote_start.ideas_place


def on_this_runtime(test: unittest.TestCase, root: Path) -> None:
    """Idea folders in ``root``, a folder of this runtime. On Windows hosted
    sessions run inside WSL and such a folder is refused (WindowsIdeasTests
    covers that), so these checks of what a start does take it as given."""
    if sys.platform == 'win32':
        test.enterContext(patch.object(remote_start, 'ideas_place', return_value=('', str(root))))


class IdeaFolderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.root = self.base / 'ideas'
        self.now = time.mktime((2026, 12, 19, 9, 0, 0, 0, 0, -1))

    def test_an_idea_is_a_fresh_git_repository_named_by_the_date_and_its_words(self):
        folder = remote_start.new_idea('Plant watering app', now=self.now, root=self.root)
        self.assertEqual(folder, self.root / '2026-12-19-plant-watering-app')
        self.assertEqual(git_root(folder), folder)
        self.assertEqual([p.name for p in folder.iterdir()], ['.git'])
        again = remote_start.new_idea('plant: watering app?', now=self.now, root=self.root)
        self.assertEqual(again.name, '2026-12-19-plant-watering-app-2')
        self.assertEqual(git_root(again), again)

    def test_hostile_names_never_reach_outside_the_ideas_folder(self):
        before = sorted(p.name for p in self.base.iterdir())
        for text in HOSTILE:
            with self.subTest(text=text[:30]):
                folder = remote_start.new_idea(text, now=self.now, root=self.root)
                self.assertEqual(folder.parent, self.root)
                self.assertTrue(folder.name.startswith('2026-12-19-'))
                self.assertEqual(git_root(folder), folder)
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), sorted({*before, 'ideas'}))

    def test_a_folder_git_cannot_make_a_repository_of_goes_again(self):
        from imprint.dispatch import git
        with patch.object(git, 'run', side_effect=git.GitError('no git')), \
                self.assertRaisesRegex(remote_start.Refused, 'could not be made a git repository'):
            remote_start.new_idea('Plants', now=self.now, root=self.root)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_the_ideas_folder_setting_is_an_absolute_folder(self):
        self.assertEqual(config_schema.ideas_dir('~/istaryo-ideas'), '~/istaryo-ideas')
        self.assertEqual(config_schema.ideas_dir(str(self.root)), str(self.root))
        for bad in ('', 'relative/ideas', 'a\0b'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                config_schema.ideas_dir(bad)
        with patch.dict(os.environ, {'IMPRINT_REMOTE_IDEAS_DIR': str(self.root)}):
            if sys.platform == 'win32':   # a folder of Windows itself, where no hosted client runs (WindowsIdeasTests)
                with self.assertRaisesRegex(remote_start.Refused, 'run inside WSL'):
                    remote_start.ideas_place()
                return
            self.assertEqual(remote_start.ideas_root(), self.root)
            self.assertEqual(remote_start.ideas_place(), ('', str(self.root)))


class WindowsIdeasTests(unittest.TestCase):
    """On Windows hosted sessions run inside WSL, so idea folders are made there."""

    def setUp(self):
        self.enterContext(patch.object(remote_start.sys, 'platform', 'win32'))
        self.home = self.enterContext(patch('imprint.dispatch.wsl.home', return_value='/home/alex'))
        self.default = self.enterContext(patch.object(remote_start, '_default_distribution',
                                                      return_value='Ubuntu-26.04'))

    def setting(self, value):
        return patch.object(config_schema, 'resolve', return_value=(value, 'config'))

    def test_home_is_the_default_distributions_and_its_place_is_offered(self):
        with self.setting('~/istaryo-ideas'):
            self.assertEqual(remote_start.ideas_place(), ('Ubuntu-26.04', '~/istaryo-ideas'))
            self.home.assert_not_called()   # listing what a start may choose starts no distribution
            self.assertEqual(str(remote_start.ideas_root()), r'\\wsl.localhost\Ubuntu-26.04\home\alex\istaryo-ideas')
        self.home.assert_called_once_with('Ubuntu-26.04')
        with self.setting('~'):
            self.assertEqual(str(remote_start.ideas_root()), r'\\wsl.localhost\Ubuntu-26.04\home\alex')
        with self.setting(r'\\wsl.localhost\Debian\srv\ideas'):
            self.assertEqual(remote_start.ideas_place(), ('Debian', '/srv/ideas'))
            self.assertEqual(str(remote_start.ideas_root()), r'\\wsl.localhost\Debian\srv\ideas')

    def test_a_folder_of_windows_itself_is_refused(self):
        for value in (r'C:\Users\alex\istaryo-ideas', r'\\server\share\ideas', '~alex/ideas', 'D:/ideas'):
            with self.subTest(value=value), self.setting(value), \
                    self.assertRaisesRegex(remote_start.Refused, 'run inside WSL'):
                remote_start.ideas_place()
        self.default.return_value = None
        with self.setting('~/istaryo-ideas'), self.assertRaisesRegex(remote_start.Refused, 'No WSL distribution'):
            remote_start.ideas_place()

    def test_a_start_offers_ideas_where_they_are_made_or_says_why_not(self):
        from imprint.hosted import clients, sessions
        self.enterContext(patch.object(clients, 'projects', return_value=[]))
        self.enterContext(patch.object(sessions, 'running', return_value=[]))
        at = self.enterContext(patch.object(remote_start, '_clients_at', side_effect=lambda place: [place]))
        with self.setting('~/istaryo-ideas'):
            offered = remote_start.options(['default'])
        self.assertEqual(offered['ideas'], {'dir': '~/istaryo-ideas', 'place': 'Ubuntu-26.04'})
        self.assertEqual(offered['clients'], {'': [''], 'Ubuntu-26.04': ['Ubuntu-26.04']})
        at.reset_mock()
        with self.setting(r'C:\ideas'):
            offered = remote_start.options(['default'])
        self.assertEqual((offered['ideas']['dir'], offered['ideas']['place']), ('', ''))
        self.assertIn('run inside WSL', offered['ideas']['reason'])
        self.assertEqual(list(offered['clients']), [''])


class DefaultDistributionTests(unittest.TestCase):
    def test_the_default_distribution_comes_from_the_registry_else_the_only_one(self):
        import sys
        import types

        class Key:
            def __init__(self, values):
                self.values = values

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False
        keys = {'{guid}': Key({'DistributionName': 'Ubuntu-26.04'})}
        lxss = Key({'DefaultDistribution': '{guid}'})
        winreg = types.SimpleNamespace(
            HKEY_CURRENT_USER=object(),
            OpenKey=lambda parent, name: lxss if name.endswith('Lxss') else keys[name],
            QueryValueEx=lambda key, name: (key.values[name], 1))
        with patch.dict(sys.modules, {'winreg': winreg}), \
                patch('imprint.wsl_paths.distributions', return_value=[]) as listed:
            self.assertEqual(remote_start._default_distribution(), 'Ubuntu-26.04')
            listed.assert_not_called()
            keys['{guid}'].values['DistributionName'] = 'docker-desktop'
            self.assertIsNone(remote_start._default_distribution())
        with patch.dict(sys.modules, {'winreg': None}):   # no registry: the only registered one, else none
            with patch('imprint.wsl_paths.distributions', return_value=['Debian']):
                self.assertEqual(remote_start._default_distribution(), 'Debian')
            with patch('imprint.wsl_paths.distributions', return_value=['Debian', 'Ubuntu']):
                self.assertIsNone(remote_start._default_distribution())


class RequestTests(unittest.TestCase):
    GOOD = {'workspace': 'default', 'idea': 'Plants', 'client': 'cursor', 'text': 'Sketch it'}

    def test_a_request_names_a_project_or_an_idea_a_client_and_a_first_prompt(self):
        self.assertEqual(remote_start.check(self.GOOD), {'workspace': 'default', 'project': '', 'idea': 'Plants',
                                                         'client': 'cursor', 'model': '', 'mode': '',
                                                         'text': 'Sketch it'})
        for bad, why in (({**self.GOOD, 'project': 'shop'}, 'not both'), ({**self.GOOD, 'idea': ''}, 'not both'),
                         ({**self.GOOD, 'text': '  '}, 'first prompt'), ({**self.GOOD, 'client': ''}, 'client'),
                         ({**self.GOOD, 'workspace': ''}, 'workspace'), ({**self.GOOD, 'text': 'a\0b'}, 'Malformed'),
                         ({**self.GOOD, 'model': 3}, 'Malformed'), ({**self.GOOD, 'idea': 'x' * 2001}, 'too long'),
                         ({**self.GOOD, 'project': 'p' * 201, 'idea': ''}, 'too long'), ([], 'Malformed')):
            with self.subTest(why=why), self.assertRaisesRegex(remote_start.Refused, why):
                remote_start.check(bad)

    def test_the_passkey_signs_every_field_the_nonce_and_both_devices(self):
        request = remote_start.check(self.GOOD)
        signed = remote_start.challenge('device', 'nonce', '', request)
        self.assertEqual(signed, remote_start.challenge('device', 'nonce', '', dict(request)))
        changed = [remote_start.challenge('other', 'nonce', '', request),
                   remote_start.challenge('device', 'nonce2', '', request),
                   remote_start.challenge('device', 'nonce', 'bbbbbbbb', request)]
        changed += [remote_start.challenge('device', 'nonce', '', {**request, field: request[field] + 'x'})
                    for field in remote_start.FIELDS]
        self.assertNotIn(signed, changed)
        self.assertEqual(len(set(changed)), len(changed))

    def test_a_nonce_starts_one_session_of_its_controller_in_time(self):
        nonce = remote_start.issue_nonce('c-1', now=100)
        with self.assertRaisesRegex(remote_start.Refused, 'not confirmed in time'):
            remote_start.take_nonce('c-2', nonce, now=101)
        nonce = remote_start.issue_nonce('c-1', now=100)
        self.assertEqual(remote_start.take_nonce('c-1', nonce, now=101), nonce)
        with self.assertRaisesRegex(remote_start.Refused, 'not confirmed in time'):
            remote_start.take_nonce('c-1', nonce, now=102)
        late = remote_start.issue_nonce('c-1', now=100)
        with self.assertRaisesRegex(remote_start.Refused, 'not confirmed in time'):
            remote_start.take_nonce('c-1', late, now=100 + remote_start.NONCE_SECONDS + 1)
        for bad in (None, 3, 'made-up'):
            with self.assertRaises(remote_start.Refused):
                remote_start.take_nonce('c-1', bad)


class OptionsTests(unittest.TestCase):
    def test_it_offers_known_projects_and_never_wakes_a_stopped_distribution_to_look_for_clients(self):
        from imprint.dispatch import folders
        from imprint.hosted import clients
        projects = {'default': [{'project': 'shop', 'distro': None, 'available': True, 'reason': None},
                                {'project': 'api', 'distro': 'Ubuntu', 'available': True, 'reason': None},
                                {'project': 'web', 'distro': 'Debian', 'available': True, 'reason': None}],
                    'private': [{'project': 'diary', 'distro': None, 'available': True, 'reason': None}]}
        looked = []

        def found_at(distro):
            looked.append(distro)
            return [{'client': 'cursor', 'label': 'Cursor', 'modes': ['agent'], 'available': True, 'reason': None,
                     'notice': 'x'}]
        with patch.object(clients, 'projects', side_effect=lambda workspace: projects[workspace]), \
                patch.object(clients, 'found_at', side_effect=found_at), \
                patch.object(folders, '_running_distributions', return_value=['Debian']), \
                patch.object(sessions, 'running', return_value=[]), patch.object(sessions, 'limit', return_value=4):
            offered = remote_start.options(['default'])
        self.assertEqual([(p['project'], p['place']) for p in offered['projects']],
                         [('shop', ''), ('api', 'Ubuntu'), ('web', 'Debian')])
        self.assertEqual(sorted(looked, key=str), sorted([None, 'Debian'], key=str))
        self.assertEqual(offered['clients'][''], [{'client': 'cursor', 'label': 'Cursor', 'modes': ['agent'],
                                                   'available': True, 'reason': None}])
        self.assertTrue(offered['clients']['Ubuntu'])
        self.assertTrue(all(c['reason'].startswith('Not checked: Ubuntu is not running') for c in offered['clients']['Ubuntu']))
        self.assertEqual((offered['workspaces'], offered['max'], offered['running']), (['default'], 4, 0))


class StartTests(unittest.TestCase):
    """What the device that runs the session checks before anything is made."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / 'ideas'
        self.enterContext(patch.dict(os.environ, {'IMPRINT_REMOTE_IDEAS_DIR': str(self.root)}))
        on_this_runtime(self, self.root)
        self.enterContext(patch.object(sessions, 'running', return_value=[]))
        self.started = []

        def start(project, text, **kwargs):
            self.started.append({'project': project, 'text': text, **kwargs})
            return {'id': 'h-1', 'project': project}
        self.start = self.enterContext(patch.object(sessions, 'start', side_effect=start))

    def request(self, **changes):
        return {'workspace': 'default', 'idea': 'Plant app', 'client': 'cursor', 'text': 'Sketch it', **changes}

    def made(self):
        return sorted(p.name for p in self.root.iterdir()) if self.root.exists() else []

    def test_an_idea_starts_in_its_new_folder_with_remote_control_on(self):
        session = remote_start.start(self.request(mode='plan'), workspaces=['default'], source='Alex phone')
        self.assertEqual(session, {'id': 'h-1', 'project': self.made()[0]})
        started = self.started[0]
        self.assertEqual(Path(started['directory']).parent, self.root)
        self.assertEqual((started['remote_control'], started['started_by'], started['workspace'], started['mode'],
                          started['client'], started['text']),
                         (True, 'Alex phone', 'default', 'plan', 'cursor', 'Sketch it'))
        self.assertEqual(git_root(Path(started['directory'])), Path(started['directory']))

    def test_a_project_starts_where_this_device_knows_its_folder(self):
        with patch('imprint.hosted.clients.place', return_value={'path': '/x'}) as place:
            remote_start.start(self.request(idea='', project='shop'), workspaces=['default'], source='Alex phone')
        place.assert_called_once_with('shop', 'default')
        self.assertEqual((self.started[0]['project'], self.started[0]['directory']), ('shop', None))
        with patch('imprint.hosted.clients.place', side_effect=LookupError('No folder is known for shop')), \
                self.assertRaisesRegex(LookupError, 'No folder'):
            remote_start.start(self.request(idea='', project='shop'), workspaces=['default'], source='Alex phone')
        self.assertEqual(len(self.started), 1)
        self.assertEqual(self.made(), [])

    def test_a_refused_start_runs_nothing_and_makes_no_folder(self):
        def withdrawn(workspace):
            raise remote_start.Refused("doesn't let device-a start sessions")
        asked = []

        def elsewhere(workspace):   # the grant now opens only another workspace
            asked.append(workspace)
            return frozenset({'private'})
        cases = [
            (dict(request=self.request(), workspaces=['private']), 'not open to this start'),
            (dict(request=self.request(client='notepad'), workspaces=['default']), 'does not host'),
            (dict(request=self.request(mode='yolo'), workspaces=['default']), ''),
            (dict(request=self.request(), workspaces=['default'], still_allowed=withdrawn), 'start sessions'),
            (dict(request=self.request(), workspaces=['default', 'private'], still_allowed=elsewhere),
             'not open to this start'),
        ]
        for kwargs, why in cases:
            with self.subTest(why=why or 'mode'), self.assertRaisesRegex(Exception, why):
                remote_start.start(source='Alex phone', **kwargs)
        with patch.object(sessions, 'running', return_value=[object()] * 4), \
                patch.object(sessions, 'limit', return_value=4), \
                self.assertRaisesRegex(remote_start.Refused, 'agents.hosted_max'):
            remote_start.start(self.request(), workspaces=['default'], source='Alex phone')
        self.assertEqual(self.started, [])
        self.assertEqual(self.made(), [])
        self.assertEqual(asked, ['default'])

    def test_on_windows_an_idea_outside_wsl_starts_nothing_and_makes_no_folder(self):
        # The real check, not on_this_runtime's stand-in, which takes the folder on Windows.
        with patch.object(remote_start, 'ideas_place', REAL_IDEAS_PLACE), \
                patch.object(remote_start.sys, 'platform', 'win32'), \
                patch.object(config_schema, 'resolve', return_value=(str(self.root), 'config')), \
                self.assertRaisesRegex(remote_start.Refused, 'run inside WSL'):
            remote_start.start(self.request(), workspaces=['default'], source='Alex phone')
        self.assertEqual(self.started, [])
        self.assertEqual(self.made(), [])

    def test_a_start_that_fails_takes_its_idea_folder_away(self):
        self.start.side_effect = sessions.Full('4 hosted sessions run already')
        with self.assertRaisesRegex(remote_start.Refused, 'already'):
            remote_start.start(self.request(), workspaces=['default'], source='Alex phone')
        self.start.side_effect = OSError('cursor-agent vanished')
        with self.assertRaisesRegex(remote_start.Refused, 'could not start'):
            remote_start.start(self.request(), workspaces=['default'], source='Alex phone')
        self.assertEqual(self.made(), [])


if __name__ == '__main__':
    unittest.main()
