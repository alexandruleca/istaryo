"""What Istaryo itself publishes for a Task from another project's work leaves the title out (ADR 0682)."""
import os
import unittest
from unittest.mock import patch

from imprint import tasks
from imprint.dispatch import dispatched, folders, pr_landing, worktrees
from imprint.hosted import task_tree
from imprint.tasks.actors import SYSTEM

from test_dispatch_deploy import DeployCase, _out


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


if __name__ == '__main__':
    unittest.main()
