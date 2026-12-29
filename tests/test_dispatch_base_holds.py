"""Work that reached the base before its Task was Done (ADR 0604, T-8eqj8)."""

import io
import json
import os
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from imprint import tasks
from imprint.dispatch import base_holds, dispatched, git, mend_work, store

from test_dispatch_remote import RemoteCase
from test_dispatch_run import _git


class BaseHoldsCase(RemoteCase):
    def setUp(self):
        super().setUp()
        for kept in (base_holds._fetched, base_holds._held):
            kept.clear()
            self.addCleanup(kept.clear)
        store.switch('default', True)

    def land(self, branch, *, squash=False, message=None):
        """Another device lands ``branch`` on the remote's dev by hand."""
        _git(self.other, 'fetch', '-q', 'origin')
        if squash:
            _git(self.other, 'merge', '-q', '--squash', f'origin/{branch}')
            _git(self.other, 'commit', '-qm', message or f'Add done.txt ({self.task})')
        else:
            _git(self.other, 'merge', '-q', '--no-ff', '-m', message or f'Merge {branch} ({self.task})',
                 f'origin/{branch}')
        _git(self.other, 'push', '-q', 'origin', 'dev')
        return git.run(str(self.other), 'rev-parse', 'HEAD')

    def sent_back(self):
        """The Task was worked here, and a review returned it to Ready."""
        worked = self.worked_here()
        with patch.dict(os.environ, {'FAKE_REVIEW': 'return'}):
            self.assertEqual(dispatched.run(self.task, role='review')['outcome'], 'returned')
        return worked

    def told(self):
        return [c for c in tasks.get(self.task)['comments'] if base_holds.SKIPPED in c['text']]

    def fetches(self):
        """The branches fetched from here on, one entry a fetch."""
        fetched, fetch = [], git.fetch_branch

        def counted(path, remote, branch, *args, **kwargs):
            fetched.append(branch)
            return fetch(path, remote, branch, *args, **kwargs)

        self.enterContext(patch.object(git, 'fetch_branch', counted))
        return fetched

    def a_while_later(self):
        for there in base_holds._fetched:
            base_holds._fetched[there] -= base_holds.guards.FETCH_EVERY

    def assertStarts(self):
        run = self.dispatcher.dispatch()
        self.assertIsNotNone(run)
        self.assertEqual((run['task'], run['role']), (self.task, 'work'))
        self.settle()
        self.assertEqual(self.told(), [])


class SkippedWorkTests(BaseHoldsCase):
    def assertSkipped(self, landing):
        for _ in range(3):
            self.assertIsNone(self.dispatcher.dispatch())
        state = tasks.get(self.task)
        self.assertEqual((state['status'], state['holder']), ('ready', None))
        [told] = self.told()
        self.assertEqual(told['to'], ['user'])
        self.assertIn(f'origin/dev holds it through {landing[:12]}', told['text'])
        self.assertIn('move the Task to Done', told['text'])
        [passed] = store.list_pass_overs('default')
        self.assertEqual(passed['reason'], 'its work is already in origin/dev')

    def test_a_landed_task_is_not_started_and_the_person_is_told_once(self):
        worked = self.sent_back()
        self.assertSkipped(self.land(worked['branch']))

    def test_a_skipped_task_has_its_base_fetched_once_an_interval(self):
        self.land(self.sent_back()['branch'])
        first = self.task
        self.task = tasks.create('Also landed', project='shop', status='ready', acceptance=['ok'])['id']
        with patch.dict(os.environ, {'FAKE_WRITE': json.dumps({'also.txt': 'also'})}):
            self.land(self.sent_back()['branch'])
        self.task = first
        fetched = self.fetches()
        for _ in range(5):
            self.assertIsNone(self.dispatcher.dispatch())
        before = fetched.count('dev')
        self.assertLessEqual(before, 2)  # each Task's work is looked for once in a base fetched then
        self.a_while_later()
        for _ in range(5):
            self.assertIsNone(self.dispatcher.dispatch())
        self.assertEqual(fetched.count('dev') - before, 1)
        self.assertEqual(len(store.list_pass_overs('default')), 2)

    def test_a_task_that_may_start_has_its_base_fetched_each_time(self):
        """Work landed a moment after another check fetched the base must not start a session."""
        worked = self.sent_back()
        fetched = self.fetches()
        state = tasks.get(self.task)
        self.assertIsNone(base_holds.landed(state, 'default'))
        self.land(worked['branch'])
        self.assertIsNotNone(base_holds.landed(state, 'default'))
        self.assertEqual(fetched.count('dev'), 2)
        self.assertSkipped(git.run(str(self.other), 'rev-parse', 'HEAD'))
        self.assertEqual(fetched.count('dev'), 2)

    def test_a_squash_that_names_the_task_counts(self):
        worked = self.sent_back()
        self.assertSkipped(self.land(worked['branch'], squash=True))

    def test_a_landing_the_task_branch_took_in_since_counts(self):
        # T-90vqp: the redundant session merged the base that held the work into the branch.
        worked = self.sent_back()
        landing = self.land(worked['branch'])
        self.advance('later.txt', 'later')
        dispatched.run(self.task)
        with patch.dict(os.environ, {'FAKE_REVIEW': 'return'}):
            dispatched.run(self.task, role='review')
        self.assertSkipped(landing)

    def test_the_next_ready_task_starts_in_its_place(self):
        self.land(self.sent_back()['branch'])
        following = tasks.create('Next', project='shop', status='ready', acceptance=['ok'], priority='P3')['id']
        run = self.dispatcher.dispatch()
        self.assertEqual(run['task'], following)
        self.settle()

    def test_a_second_return_to_ready_is_told_again(self):
        self.land(self.sent_back()['branch'])
        self.assertIsNone(self.dispatcher.dispatch())
        tasks.move(self.task, 'review', actor=tasks.USER)
        with patch.dict(os.environ, {'FAKE_REVIEW': 'return'}):
            self.assertEqual(dispatched.run(self.task, role='review')['outcome'], 'returned')
        self.assertIsNone(self.dispatcher.dispatch())
        self.assertIsNone(self.dispatcher.dispatch())
        self.assertEqual(len(self.told()), 2)

    def test_work_starts_again_once_the_landing_is_reverted(self):
        landing = self.land(self.sent_back()['branch'])
        self.assertIsNone(self.dispatcher.dispatch())
        _git(self.other, 'revert', '--no-edit', '-m', '1', landing)
        _git(self.other, 'push', '-q', 'origin', 'dev')
        self.a_while_later()
        run = self.dispatcher.dispatch()
        self.assertEqual((run['task'], run['role']), (self.task, 'work'))
        self.settle()

    def test_mend_is_refused_a_work_session_that_would_not_start(self):
        self.assertIsNone(mend_work.refusal(tasks.get(self.task), 'default'))
        self.land(self.sent_back()['branch'])
        self.assertIn("origin/dev already holds", mend_work.refusal(tasks.get(self.task), 'default'))


class StartedWorkTests(BaseHoldsCase):
    def test_work_not_in_the_base_starts(self):
        self.sent_back()
        self.advance('unrelated.txt', 'unrelated')
        self.assertStarts()

    def test_landed_work_the_person_moves_back_to_ready_starts(self):
        self.land(self.sent_back()['branch'])
        tasks.move(self.task, 'done', actor=tasks.USER)
        tasks.move(self.task, 'ready', actor=tasks.USER)
        self.assertIsNone(mend_work.refusal(tasks.get(self.task), 'default'))
        self.assertStarts()

    def test_a_commit_that_only_mentions_the_task_is_no_landing(self):
        self.sent_back()
        (self.other / 'notes.txt').write_text('notes')
        _git(self.other, 'add', 'notes.txt')
        _git(self.other, 'commit', '-qm', f'Prepare for {self.task}')
        _git(self.other, 'push', '-q', 'origin', 'dev')
        self.assertStarts()

    def test_a_task_whose_sessions_committed_nothing_starts(self):
        # Every start checkpoints the base commit it starts from, which the base holds.
        dispatched.run(self.task)
        with patch.dict(os.environ, {'FAKE_REVIEW': 'return'}):
            dispatched.run(self.task, role='review')
        self.assertEqual(tasks.handoff(self.task)['commit'], git.run(str(self.repo), 'rev-parse', 'origin/dev'))
        self.assertStarts()

    def test_a_landed_part_of_a_task_never_in_review_starts(self):
        with patch.dict(os.environ, {'FAKE_MODE': 'commit-then-fail'}):
            worked = dispatched.run(self.task)
        self.land(worked['branch'])
        self.assertStarts()

    def test_newer_work_on_the_branch_starts(self):
        worked = self.sent_back()
        self.land(worked['branch'])
        where = Path(worked['worktree'])
        (where / 'more.txt').write_text('more')
        _git(where, 'add', 'more.txt')
        _git(where, 'commit', '-qm', 'More')
        self.assertStarts()

    def test_a_failed_fetch_starts_work(self):
        self.land(self.sent_back()['branch'])
        _git(self.repo, 'fetch', '-q', 'origin')  # what it last fetched shows the landing; the fetch now fails
        _git(self.repo, 'remote', 'set-url', 'origin', str(self.root / 'gone.git'))
        said = io.StringIO()
        with redirect_stderr(said):
            self.assertStarts()
        self.assertIn('could not check whether the base holds', said.getvalue())

    def test_a_check_that_breaks_starts_work(self):
        self.land(self.sent_back()['branch'])
        with patch.object(base_holds.guards, 'landing', side_effect=RuntimeError('broken')), \
                redirect_stderr(io.StringIO()):
            self.assertIsNone(base_holds.skip(tasks.get(self.task), 'default'))

    def test_a_project_without_a_remote_starts_work(self):
        worked = self.sent_back()
        _git(self.repo, 'merge', '-q', '--no-ff', '-m', f'Merge {self.task}', worked['branch'])
        _git(self.repo, 'remote', 'remove', 'origin')
        self.assertStarts()


class UncleanReviewPromptTests(BaseHoldsCase):
    """A review whose base merge conflicts with the Task's own landing."""

    def review_prompt(self):
        with patch.dict(os.environ, {'FAKE_REVIEW': 'nothing'}):
            dispatched.run(self.task, role='review')
        return json.loads(self.record.read_text())['prompt'].split('Follow these instructions:')[0]

    def squash_then_change(self):
        """The Task's work landed as a squash, and a later commit changed the same lines."""
        worked = self.worked_here()
        landing = self.land(worked['branch'], squash=True)
        self.advance('done.txt', 'changed after it landed')
        return landing

    def test_a_conflict_with_the_landed_work_is_no_finding(self):
        landing = self.squash_then_change()
        prompt = self.review_prompt()
        self.assertIn(f"already holds this Task's work, through {landing}", prompt)
        self.assertIn('Never return the Task to Ready to redo this merge', prompt)
        self.assertIn('Leave the merge as it is', prompt)
        self.assertNotIn('That is a finding once settled', prompt)
        self.assertNotIn('resolve and commit this merge', prompt)

        # The base moves again while that merge is still in progress.
        self.advance('later.txt', 'later')
        prompt = self.review_prompt()
        self.assertIn('Never return the Task to Ready to redo this merge', prompt)
        self.assertNotIn('return this Task to Ready for another run', prompt)

    def test_a_conflict_with_other_work_stays_a_finding(self):
        self.worked_here()
        self.advance('done.txt', 'also added in dev')
        prompt = self.review_prompt()
        self.assertIn('That is a finding once settled', prompt)
        self.assertIn('unless the remote base holds this Task\'s work', prompt)
        self.assertIn('resolve and commit this merge', prompt)
        self.assertNotIn("already holds this Task's work", prompt)

    def test_edits_left_over_from_landed_work_do_not_ask_for_the_merge(self):
        worked = self.worked_here()
        self.land(worked['branch'], squash=True)
        (Path(worked['worktree']) / 'README.md').write_text('left over')
        prompt = self.review_prompt()
        self.assertIn('Uncommitted work deferred merging', prompt)
        self.assertIn('Never return the Task to Ready to redo this merge', prompt)
        self.assertNotIn('Return this Task to Ready', prompt)

    def test_the_instructions_check_the_base_before_a_return(self):
        reviewing = dispatched.instructions().split('## Reviewing\n')[1].split('\n## ')[0]
        for told in ('git fetch <remote> <base>', 'git merge-base --is-ancestor <commit> FETCH_HEAD',
                     'git log --first-parent', 'git diff <landing>^1 <landing>',
                     'Never return it to Ready to redo a merge whose result is already in the base'):
            self.assertIn(told, reviewing)
