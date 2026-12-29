"""What Istaryo itself publishes for a Task from another project's work leaves the title out (ADR 0682)."""
import os
import unittest
from unittest.mock import patch

from imprint import tasks
from imprint.dispatch import dispatched, feature_ci, feature_pr, folders, git, guards, pr_landing, prs, worktrees
from imprint.hosted import task_tree
from imprint.tasks.actors import SYSTEM

from test_dispatch_deploy import DeployCase, _out
from test_dispatch_feature_review import CombinedCase
from test_dispatch_pull_requests import PullRequestCase
from test_dispatch_run import _git


def from_elsewhere(task):
    """Make ``task`` one that comes from work in the project till."""
    other = tasks.create('Fix the till', project='till')['id']
    tasks.append(task, f'Found in {other}.')


class BranchTests(DeployCase):
    """``self.task`` belongs to the project shop."""

    def setUp(self):
        super().setUp()
        self.titled = worktrees.branch_name(self.task, tasks.get(self.task)['title'])
        self.neutral = f'task/{self.task[2:]}-work'

    def pushed(self):
        return _out('--git-dir', str(self.bare), 'for-each-ref', '--format=%(refname:lstrip=2)', 'refs/heads/task').split()

    def test_a_dispatched_session_works_on_a_branch_without_the_title(self):
        from_elsewhere(self.task)
        with patch.dict(os.environ, {'FAKE_MODE': 'commit'}):
            run = dispatched.run(self.task)
        self.assertEqual((run['outcome'], run['branch'], self.pushed()), ('review', self.neutral, [self.neutral]), run)

    def test_a_branch_that_exists_keeps_its_name(self):
        with patch.dict(os.environ, {'FAKE_MODE': 'commit'}):
            self.assertEqual(dispatched.run(self.task)['branch'], self.titled)
        from_elsewhere(self.task)
        self.assertEqual(dispatched.run(self.task, role='review')['branch'], self.titled)
        self.assertEqual(self.pushed(), [self.titled])

    def test_a_hosted_session_works_on_a_branch_without_the_title(self):
        from_elsewhere(self.task)
        place = {'project': 'shop', 'distro': folders.resolve('shop', 'default')['distro']}
        self.assertEqual(task_tree.open_tree(place, tasks.get(self.task), 'default', 'one', None)[1]['branch'], self.neutral)

    def test_lands_own_branch_leaves_the_title_out_unless_its_pull_request_has_it(self):
        titled = f'land/{self.task}-{self.titled.partition("-")[2]}'

        def name(branch=None):
            return pr_landing.land_branch(tasks.get(self.task), branch, 'default')
        self.assertEqual((name(), name('agent/retry')), (titled, titled))
        from_elsewhere(self.task)
        self.assertEqual((name(), name('agent/retry'), name(self.neutral)), (f'land/{self.task}-work',) * 3)
        self.assertEqual(name(self.titled), titled)  # its own branch is public already
        tasks.comment(self.task, f'Imprint opened pull request #1 for this Task into origin/main (head {titled}). '
                      f'It {pr_landing.WAITS}: https://example.com/1', actor=SYSTEM)
        self.assertEqual(name(), titled)


class MergeTests(DeployCase):
    def test_lands_merge_names_the_task_alone(self):
        work = self.passed()  # on a branch named after the title, before the Task's origin was known
        from_elsewhere(self.task)
        moved = self.move_base('NOTES.md', 'moved')
        self.assertEqual(self.dispatcher.land()['outcome'], 'deployed')
        self.assertEqual(_out('--git-dir', str(self.bare), 'log', '-1', '--format=%P %B', 'dev'),
                         f"{moved} {work['commit']} Land {self.task}")
        _git(self.repo, 'fetch', '-q', 'origin')
        self.assertEqual(guards._merge_evidence(str(self.repo), self.task, 'origin/dev', branch=None, created_at=None,
                                                remote_url=None)[0], self.remote('dev'))


class PullRequestTests(PullRequestCase):
    """``self.task`` is "Work from main", and its review said "Checked both criteria: they hold"."""

    def assertNeutral(self, pr):
        for private in ('Work from main', 'work-from-main', '## Review', 'Checked both criteria'):
            self.assertNotIn(private, pr['body'])
        self.assertIn(f'**{self.task}**, a Task of the project shop', pr['body'])
        self.assertIn('Its details are on the Board.', pr['body'])
        self.assertIn(f'/agents/?task={self.task}#board', pr['body'])

    def test_a_new_one_leaves_the_title_and_the_review_on_the_board(self):
        from_elsewhere(self.task)
        work = self.passed()
        self.assertEqual(self.dispatcher.land()['outcome'], 'pull-request')
        [pr] = self.github.prs
        self.assertEqual((pr['title'], pr['headRefName']), (f'{self.task}: details on the Board', f'task/{self.task[2:]}-work'))
        self.assertNeutral(pr)
        self.assertIn(f"`{work['commit'][:12]}` Add done.txt", pr['body'])
        # GitHub's squash takes the title for its subject. Land knows the Task by the id in it.
        squash = git.run(str(self.repo), 'commit-tree', f"{work['commit']}^{{tree}}", '-p', 'origin/main', '-m', f"{pr['title']} (#1)")
        _git(self.repo, 'push', '-q', 'origin', f'{squash}:refs/heads/main')
        _git(self.repo, 'fetch', '-q', 'origin')
        self.assertEqual(guards._merge_evidence(str(self.repo), self.task, 'origin/main', branch=None, created_at=None,
                                                remote_url=None), [squash])

    def test_an_open_one_keeps_its_title(self):
        self.passed()
        self.dispatcher.land()
        self.assertIn('Checked both criteria', self.github.prs[0]['body'])
        from_elsewhere(self.task)
        commit = self.round_again()
        self.assertIn('updated pull request #1', self.dispatcher.land()['detail'])
        [pr] = self.github.prs
        self.assertEqual(pr['title'], f'{self.task}: Work from main')
        self.assertFalse(any('--title' in call for call in self.github.calls if call[:2] == ('pr', 'edit')))
        self.assertNeutral(pr)
        self.assertIn(f'`{commit[:12]}`', pr['body'])


class FeaturePullRequestTests(CombinedCase):
    def test_a_features_one_names_such_a_task_and_feature_by_id(self):
        own = tasks.create('Its own work', project='shop', feature=self.feature)['id']
        states = [tasks.get(ref) for ref in (self.feature, self.task, own)]
        self.assertEqual([state['title'] for state in feature_pr.shown(states, 'default')],
                         ['Shop launch', 'Add a done file', 'Its own work'])
        from_elsewhere(self.task)
        self.assertEqual([state['title'] for state in feature_pr.shown(states, 'default')], ['Shop launch', '', 'Its own work'])
        from_elsewhere(self.feature)
        feature, *group = feature_pr.shown(states, 'default')
        with patch.object(prs, 'find', return_value=None), patch.object(prs, 'create', side_effect=LookupError) as create, \
                self.assertRaises(LookupError):
            feature_pr.ensure('url', 'shop', 'feature/x', 'dev', 'a' * 40, feature, group, ready=True)
        self.assertEqual(create.call_args.kwargs['title'], f'Feature ({self.feature})')
        self.assertIn(f'- {self.task}\n- {own} · Its own work\n', create.call_args.kwargs['body'])

    def test_both_places_that_open_it_leave_the_title_out(self):
        from_elsewhere(self.task)
        with patch.object(feature_ci, 'check', return_value={'ci': 'green'}) as draft:
            self.merged()
            self.assertEqual(self.review()['outcome'], 'passed')
        self.assertEqual([state['title'] for state in draft.call_args.kwargs['group']], [''])
        self.enterContext(patch.object(prs, 'github_repo', return_value='example/shop'))
        self.enterContext(patch.object(prs, 'available', return_value=True))
        _git(self.repo, '--git-dir', str(self.bare), 'symbolic-ref', 'HEAD', 'refs/heads/dev')
        with patch.object(feature_ci, 'check', return_value={'ci': 'green'}), \
                patch.object(feature_pr, 'ensure', return_value={'pull': ''}) as final:
            self.dispatcher.land()
        self.assertEqual([state['title'] for state in final.call_args.args[-1]], [''])


if __name__ == '__main__':
    unittest.main()
