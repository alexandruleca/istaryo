"""A Feature branch a person or session merged into the project base by hand."""
import os
from unittest.mock import patch

from imprint import landing, tasks
from imprint.dispatch import dispatched, feature_review, git, pr_landing, symptoms
from test_dispatch_deploy import _git
from test_dispatch_feature_review import CombinedCase


class HandMergeCase(CombinedCase):
    def setUp(self):
        super().setUp()
        landing.reset()
        self.addCleanup(landing.reset)

    def there(self, *args) -> str:
        return git.run(str(self.other), *args)

    def merge(self, source: str, into: str, message: str, *options) -> str:
        """Another clone merges ``source`` into ``into`` and pushes it."""
        _git(self.other, 'fetch', '-q', 'origin')
        _git(self.other, 'switch', '-q', '--detach', f'origin/{into}')
        _git(self.other, 'merge', '-q', *(options or ('--no-ff',)), '-m', message, source)
        _git(self.other, 'push', '-q', 'origin', f'HEAD:refs/heads/{into}')
        return self.there('rev-parse', 'HEAD')

    def move_base(self, name: str, text: str) -> str:
        _git(self.other, 'switch', '-q', 'dev')
        return super().move_base(name, text)

    def onto_the_feature(self) -> str:
        """The Task's branch merged into the Feature branch by hand."""
        work = tasks.handoff(self.task)
        return self.merge(work['commit'], self.branch, f"Merge {work['branch']} ({self.task})")

    def sibling(self, **fields) -> str:
        return tasks.create('Sibling', project='shop', feature=self.feature, acceptance=['ok'],
                            **{'status': 'ready', **fields})['id']

    def hand_merged(self) -> str:
        """T-61pka: its commit is on the Feature branch, that branch is in dev as a merge, and the
        last checkpoint names the merge on dev, which also holds another Task's work."""
        with patch.dict(os.environ, {'FAKE_MODE': 'commit'}):
            self.dispatcher_run()
        self.onto_the_feature()
        self.another_tasks_work()
        merge = self.merge(f'origin/{self.branch}', 'dev', f'Merge {self.feature}: Shop launch')
        self.checkpointed('Merged the Feature into dev', branch='dev', commit=merge)
        return merge

    def checkpointed(self, text: str, **work):
        """A session's last checkpoint of the Task, which the person then moves to Done."""
        tasks.move(self.task, 'ready')
        worker = tasks.agent('conversation:lander')
        tasks.claim(self.task, actor=worker)
        tasks.checkpoint(self.task, text, actor=worker, **work)
        tasks.move(self.task, 'review', actor=worker)
        tasks.move(self.task, 'done', actor=tasks.USER)

    def dispatcher_run(self):
        self.assertEqual(dispatched.run(self.task)['outcome'], 'review')

    def another_tasks_work(self):
        other = tasks.create('Unrelated', project='shop', status='ready', acceptance=['ok'])['id']
        commit = self.move_base('unrelated.txt', 'unrelated')
        worker = tasks.agent('conversation:other')
        tasks.claim(other, actor=worker)
        tasks.checkpoint(other, 'On dev', branch='dev', commit=commit, actor=worker)

    def notices(self) -> list[str]:
        return [c['text'] for c in tasks.user_inbox(mark=False) if pr_landing.UNNAMED in c['text']]

    def not_landed(self) -> list[dict]:
        landing.refresh('default', force=True)
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_MEND_NOT_LANDED_HOURS': '0.0001'}):
            found = symptoms.compute('default', now=tasks.get(self.task)['status_at'] + 86400)
        return [row for row in found if row['kind'] == symptoms.NOT_LANDED]


class HandMergedTaskTests(HandMergeCase):
    def test_a_task_whose_checkpoint_is_the_merge_into_dev_is_recorded_as_landed(self):
        sibling = self.sibling(status='backlog')  # the Feature goes on
        merge = self.hand_merged()
        self.dispatcher.land()
        self.assertEqual(self.notices(), [])
        self.assertEqual(tasks.get(self.task)['landing_commit'], {'reviewed': merge, 'commit': merge})
        self.assertEqual(self.not_landed(), [])
        self.assertNotEqual(self.entry()['landing'], 'landed')
        self.assertNotIn('landing_commit', tasks.get(sibling))
        self.assertTrue(self.remote(self.branch))
        # The Feature's next passes neither repeat the record nor trip over a landing outside its branch.
        with patch('sys.stderr') as errors:
            self.assertIsNone(self.dispatcher.land())
        self.assertNotIn('could not verify', ''.join(str(c) for c in errors.write.call_args_list))

    def test_a_task_told_it_has_no_commits_of_its_own_is_looked_at_again(self):
        self.sibling(status='backlog')
        merge = self.hand_merged()
        tasks.comment(self.task, f'{pr_landing.UNNAMED} {self.task} in its stacked branch dev.', to=['user'],
                      actor=tasks.actors.SYSTEM)
        _git(self.repo, 'fetch', '-q', 'origin')
        self.dispatcher.land()
        self.assertEqual(tasks.get(self.task)['landing_commit']['commit'], merge)

    def test_a_dev_checkpoint_does_not_land_a_task_whose_feature_branch_is_not_in_dev(self):
        self.sibling(status='backlog')
        self.hand_merged()
        _git(self.other, 'fetch', '-q', 'origin')
        _git(self.other, 'switch', '-q', '--detach', f'origin/{self.branch}')
        _git(self.other, 'commit', '-q', '--allow-empty', '-m', 'More work')
        _git(self.other, 'push', '-q', 'origin', f'HEAD:refs/heads/{self.branch}')
        self.dispatcher.land()
        self.assertNotIn('landing_commit', tasks.get(self.task))


class HandMergedFeatureTests(HandMergeCase):
    def assert_landed_at(self, merge: str, *members):
        entry = self.entry()
        self.assertEqual((entry['landing'], entry['verification']['landed']), ('landed', merge))
        self.assertNotEqual(entry['verification']['review'], 'passed')
        for uid in (self.feature, *members):
            self.assertEqual(tasks.get(uid)['landing_commit']['commit'], merge)
        self.assertTrue(git.remote_tip(str(self.repo), 'origin', self.branch))

    def test_the_61pka_shape_lands_the_whole_feature_at_the_merge(self):
        merge = self.hand_merged()
        branch = f'task/{self.task[2:]}-'
        self.dispatcher.land()
        self.assert_landed_at(merge, self.task)
        self.assertEqual(self.not_landed(), [])
        self.assertIn(branch, git.run(str(self.bare), 'for-each-ref', 'refs/heads/task/'))
        self.assertIsNone(self.dispatcher.land())

    def test_tasks_land_merged_and_a_task_merged_by_hand_are_recorded_together(self):
        first = self.task
        self.merged()  # Land's own note on the Feature branch
        self.task = self.sibling()
        with patch.dict(os.environ, {'FAKE_WRITE': '{"second.txt":"second"}'}):
            work = self.person_done()
        self.onto_the_feature()
        self.move_base('unrelated.txt', 'unrelated')
        merge = self.merge(f'origin/{self.branch}', 'dev', 'Merge the Feature by hand')
        feature_review.refresh('default')
        self.assert_landed_at(merge, first, self.task)
        self.assertEqual(tasks.get(self.task)['landing_commit']['reviewed'], work['commit'])

    def test_a_feature_without_dispatch_and_a_fast_forward_count_too(self):
        tasks.dispatch_feature(self.feature, False)
        self.person_done()
        tip = self.onto_the_feature()
        self.merge(f'origin/{self.branch}', 'dev', 'unused', '--ff-only')
        self.assertEqual(self.remote('dev'), tip)
        _git(self.repo, 'fetch', '-q', 'origin')
        feature_review.refresh('default')
        self.assert_landed_at(tip, self.task)

    def test_a_branch_deleted_after_the_merge_still_counts(self):
        self.person_done()
        self.onto_the_feature()
        self.move_base('unrelated.txt', 'unrelated')
        merge = self.merge(f'origin/{self.branch}', 'dev', 'Merge the Feature by hand')
        _git(self.repo, 'fetch', '-q', 'origin')
        _git(self.other, 'push', '-q', 'origin', '--delete', self.branch)
        feature_review.refresh('default')
        self.assertEqual(self.entry()['verification']['landed'], merge)


class NotLandedTests(HandMergeCase):
    """What a false "landed" would hide."""

    def refused(self):
        for _ in range(2):
            feature_review.refresh('default')
        self.assertNotEqual(self.entry().get('landing'), 'landed')
        self.assertNotIn('landing_commit', tasks.get(self.feature))

    def done_on_dev(self, commit: str):
        """The Task ends Done with a commit already on dev and nothing on its Feature branch."""
        with patch.dict(os.environ, {'FAKE_MODE': 'commit'}):
            self.dispatcher_run()
        self.checkpointed('Nothing to change', branch='dev', commit=commit)

    def test_a_new_branch_with_no_work_is_not_landed(self):
        start = self.remote('dev')
        self.done_on_dev(start)
        self.assertEqual(self.remote(self.branch), start)
        self.refused()

    def test_an_empty_branch_reached_through_a_merges_second_parent_is_not_landed(self):
        """Land moves dev to a Task branch that took dev in: the old dev, where the empty
        branch still points, is then a second parent, like a merged branch."""
        start = self.move_base('landed.txt', 'landed before the Feature began')
        self.done_on_dev(start)
        _git(self.other, 'switch', '-q', '--detach', f'{start}^')
        (self.other / 'side.txt').write_text('side')
        _git(self.other, 'add', 'side.txt')
        _git(self.other, 'commit', '-qm', 'Side work')
        _git(self.other, 'merge', '-q', '--no-ff', '-m', 'Merge base dev', start)
        _git(self.other, 'push', '-q', 'origin', 'HEAD:refs/heads/dev')
        _git(self.repo, 'fetch', '-q', 'origin')
        self.assertIsNotNone(git.landing_merge(str(self.repo), start, self.remote('dev')))
        self.refused()

    def test_an_empty_branch_moved_to_a_newer_dev_is_not_landed(self):
        self.done_on_dev(self.remote('dev'))
        self.move_base('unrelated.txt', 'unrelated')
        _git(self.other, 'push', '-q', 'origin', f'HEAD:refs/heads/{self.branch}')
        self.refused()

    def test_an_unmerged_branch_and_work_added_after_the_merge_are_not_landed(self):
        self.person_done()
        self.onto_the_feature()
        self.refused()
        self.merge(f'origin/{self.branch}', 'dev', 'Merge the Feature by hand')
        _git(self.other, 'fetch', '-q', 'origin')
        _git(self.other, 'switch', '-q', '--detach', f'origin/{self.branch}')
        (self.other / 'late.txt').write_text('late')
        _git(self.other, 'add', 'late.txt')
        _git(self.other, 'commit', '-qm', 'Late work')
        _git(self.other, 'push', '-q', 'origin', f'HEAD:refs/heads/{self.branch}')
        self.refused()

    def test_an_open_task_keeps_the_feature_open(self):
        self.person_done()
        self.onto_the_feature()
        self.sibling(status='backlog')
        self.merge(f'origin/{self.branch}', 'dev', 'Merge the Feature by hand')
        self.refused()

    def test_a_done_task_whose_commit_is_not_in_dev_keeps_the_feature_open(self):
        self.person_done()
        self.onto_the_feature()
        self.task = self.sibling()
        with patch.dict(os.environ, {'FAKE_WRITE': '{"second.txt":"second"}'}):
            self.person_done()  # its commit is only on its own branch
        self.move_base('unrelated.txt', 'unrelated')
        self.merge(f'origin/{self.branch}', 'dev', 'Merge the Feature by hand')
        self.refused()
        self.checkpointed('A note with no commit')  # does not hide that commit
        self.refused()

    def test_a_merge_that_kept_none_of_the_work_or_was_reverted_is_not_landed(self):
        self.person_done()
        self.onto_the_feature()
        self.move_base('unrelated.txt', 'unrelated')
        before = self.remote('dev')
        self.merge(f'origin/{self.branch}', 'dev', 'Drop it', '--no-ff', '-s', 'ours')
        self.refused()
        _git(self.other, 'push', '-q', '--force', 'origin', f'{before}:refs/heads/dev')
        self.merge(f'origin/{self.branch}', 'dev', 'Merge the Feature by hand')
        _git(self.other, 'revert', '--no-edit', '-m', '1', 'HEAD')
        _git(self.other, 'push', '-q', 'origin', 'HEAD:refs/heads/dev')
        self.refused()
