"""A reviewed Task joins the shared branch before the Feature lands (ADR 0453)."""
from contextlib import redirect_stdout
from io import StringIO
import os
import time
from unittest.mock import Mock, patch

from imprint import cli_tasks, config_schema, landing, task_flow, tasks, tasks_tool
from imprint.dispatch import deploy, dispatched, git, guards, pr_landing, store
from imprint.tasks.actors import SYSTEM
from test_dispatch_deploy import DeployCase, _git


class FeatureLandingTests(DeployCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {'IMPRINT_DISPATCH_FEATURE_BRANCHES': 'true'}))
        self.feature = tasks.create('Shop launch', project='shop', kind='feature')['id']
        self.branch = f'feature/{self.feature[2:]}-shop-launch'
        tasks.link(self.task, feature=self.feature)
        _git(self.other, 'config', 'user.name', 'Device B')
        _git(self.other, 'config', 'user.email', 'b@example.test')
        landing.reset()
        self.addCleanup(landing.reset)

    def test_passed_review_lands_on_feature_even_when_base_takes_pull_requests(self):
        work = self.passed()
        base = self.remote('dev')
        _git(self.repo, '--git-dir', str(self.bare), 'symbolic-ref', 'HEAD', 'refs/heads/dev')
        self.decline_pushes_to_dev()
        with patch.object(pr_landing, 'land') as opened:
            run = self.dispatcher.land()
            opened.assert_not_called()
        self.assertIsNotNone(run)
        self.assertEqual((run['base'], run['outcome']), (self.branch, 'deployed'))
        self.assertEqual(self.remote(self.branch), work['commit'])
        self.assertEqual(self.remote('dev'), base)
        self.assertEqual(self.ids(), [])

    def test_person_done_clears_only_siblings_until_the_feature_reaches_dev(self):
        sibling = tasks.create('Sibling', project='shop', status='ready', feature=self.feature,
                               blockers=[self.task], acceptance=['ok'])['id']
        other = tasks.create('Other', project='shop', kind='feature')['id']
        outside = tasks.create('Outside', project='shop', status='ready', feature=other,
                               blockers=[self.task], acceptance=['ok'])['id']
        solo = tasks.create('Standalone', project='shop', status='ready', blockers=[self.task],
                            acceptance=['ok'])['id']
        work = self.person_done()
        self.assertEqual(tasks.frontier(self.feature), [])
        self.assertIsNotNone(self.dispatcher.land())
        self.assertEqual([s['id'] for s in tasks.frontier(self.feature)], [sibling])
        self.assertEqual(deploy.unlanded(tasks.get(sibling), 'default'), [])
        for task in (outside, solo):
            self.assertEqual(guards.unlanded_blockers(tasks.get(task), 'default'), [self.task])
            self.assertEqual(deploy.unlanded(tasks.get(task), 'default'), [self.task])
        self.assertEqual(dispatched.run(sibling)['outcome'], 'review')
        self.assertEqual(guards.branch_origin(sibling, 'default'), (self.branch, work['commit']))
        _git(self.repo, 'push', 'origin', f'{work["commit"]}:refs/heads/dev')
        tasks.feature_branches.record(self.feature, 'shop', landing='landed')
        for task in (outside, solo):
            self.assertEqual(guards.unlanded_blockers(tasks.get(task), 'default'), [])
            self.assertEqual(deploy.unlanded(tasks.get(task), 'default'), [])

    def test_board_waits_for_the_feature_once_and_does_not_escalate_its_children(self):
        self.person_done()
        self.assertIsNotNone(self.dispatcher.land())
        first = self.task
        self.task = tasks.create('Sibling', project='shop', status='ready', feature=self.feature,
                                 acceptance=['ok'])['id']
        self.assertEqual(landing.unlanded_counts(), {})  # unfinished Feature
        with patch.dict(os.environ, {'FAKE_WRITE': '{"another":"sibling"}'}):
            self.person_done()
        self.assertIsNotNone(self.dispatcher.land())
        for task in (first, self.task):
            answer = landing.of(tasks.get(task))
            self.assertFalse(answer['landed'])
            self.assertIn('Feature branch', answer['label'])
            self.assertFalse(landing.waits(answer))
            state = landing.attach([tasks.get(task)])[0]
            self.assertIn('Feature branch', tasks_tool.detail(state))
            self.assertIn(self.branch, tasks_tool.read('get', task=task, workspace='default'))
        for command in (['show', first], ['list', '--status', 'done'], ['board']):
            output = StringIO()
            with redirect_stdout(output):
                self.assertEqual(cli_tasks.main(command), 0)
            self.assertIn('on the Feature branch', output.getvalue())
        self.assertEqual(landing.rows('default'), [])
        self.assertEqual(landing.unlanded_counts()['shop']['count'], 1)
        _git(self.repo, 'push', 'origin', f'{self.remote(self.branch)}:refs/heads/dev')
        tasks.feature_branches.record(self.feature, 'shop', landing='landed')
        self.assertTrue(landing.of(tasks.get(first))['landed'])
        self.assertEqual(landing.unlanded_counts(), {})

    def test_feature_merged_by_hand_reaches_the_remote_base_with_and_without_a_land_note(self):
        first = self.task
        self.person_done()
        self.assertEqual(self.dispatcher.land()['outcome'], 'deployed')
        self.task = tasks.create('Sibling', project='shop', status='ready', feature=self.feature,
                                 acceptance=['ok'])['id']
        with patch.dict(os.environ, {'FAKE_WRITE': '{"another":"sibling"}'}):
            work = self.person_done()
        _git(self.repo, 'push', 'origin', f'{work["commit"]}:refs/heads/{self.branch}')
        self.assertIn('landing_commit', tasks.get(first))
        self.assertNotIn('landing_commit', tasks.get(self.task))

        # A local merge alone is not publication.
        _git(self.repo, 'merge', '--no-ff', '-m', 'Merge the Feature by hand', work['commit'])
        answers = landing.refresh('default', force=True)
        for task in (first, self.task):
            self.assertEqual(answers[task]['reason'], landing.ON_FEATURE)
        for synced_only in (False, True):
            period = task_flow.flow(synced_only=synced_only)['periods'][0]
            self.assertEqual((period['landed'], period['unknown']), (0, 0))

        _git(self.repo, 'push', 'origin', 'dev')
        _git(self.repo, 'push', 'origin', '--delete', self.branch)
        self.assertEqual(tasks.get(first)['feature_branch']['landing'], 'open')
        answers = landing.refresh('default', force=True)
        for task in (first, self.task):
            with self.subTest(task=task):
                self.assertTrue(answers[task]['landed'], answers[task])
        for synced_only in (False, True):
            with self.subTest(synced_only=synced_only):
                period = task_flow.flow(synced_only=synced_only)['periods'][0]
                self.assertEqual((period['landed'], period['unknown']), (2, 0))

        # A background refresh must recheck the upstream before reusing a
        # confirmation, even with origin/dev and the original commits here.
        with patch.object(git, 'upstream_remote', side_effect=git.GitError('Git timed out')):
            answers = landing._refresh('default', memo={}, fresh_ok=False, reuse=True, budget=None)
        for task in (first, self.task):
            self.assertEqual(answers[task]['reason'], landing.UNKNOWN)
            self.assertEqual(answers[task]['action'], landing.UPSTREAM_UNREADABLE)

        _git(self.repo, 'branch', '--unset-upstream', 'dev')
        answers = landing._refresh('default', memo={}, fresh_ok=False, reuse=True, budget=None)
        for task in (first, self.task):
            self.assertEqual(answers[task]['reason'], landing.NO_FOLDER)
        self.assertEqual(task_flow.flow()['periods'][0]['landed'], 0)
        _git(self.repo, 'branch', '--set-upstream-to=origin/dev', 'dev')
        answers = landing.refresh('default', force=True)
        for task in (first, self.task):
            self.assertTrue(answers[task]['landed'], answers[task])

        # A new revision cannot borrow the previous one's persisted answer
        # while the desktop waits for its background check.
        tasks.move(self.task, 'ready')
        worker = tasks.agent('dispatch:again')
        tasks.claim(self.task, actor=worker)
        tasks.checkpoint(self.task, 'More work', actor=worker, branch=work['branch'], commit='e' * 40)
        tasks.move(self.task, 'review')
        tasks.move(self.task, 'done')
        with patch.object(landing, '_refresh_later'):
            for synced_only in (False, True):
                period = task_flow.flow(synced_only=synced_only)['periods'][0]
                self.assertEqual((period['landed'], period['unknown']), (1, 1))

    def test_feature_landing_checks_the_project_upstream_and_the_recorded_merge(self):
        work = self.person_done()
        # A squash on the shared branch has its own commit, without the reviewed parent.
        _git(self.repo, 'merge', '--squash', work['commit'])
        _git(self.repo, 'commit', '-m', 'Squash the Task')
        _git(self.repo, 'push', 'origin', f'HEAD:refs/heads/{self.branch}')
        merged = self.remote(self.branch)
        tasks.comment(self.task, 'Merged to the shared branch.', actor=tasks.actors.SYSTEM,
                      dispatch={'run': 'run1', 'role': 'land', 'outcome': 'deployed', 'started': False,
                                'landing': {'reviewed': work['commit'], 'commit': merged}})
        _git(self.repo, 'push', 'origin', 'origin/dev:refs/heads/integration')
        _git(self.repo, 'branch', '--set-upstream-to=origin/integration', 'dev')
        _git(self.repo, 'push', 'origin', 'dev')
        self.assertEqual(landing.refresh(force=True)[self.task]['reason'], landing.ON_FEATURE)
        _git(self.repo, 'push', 'origin', 'dev:integration')
        self.assertTrue(landing.refresh(force=True)[self.task]['landed'])

    def test_feature_hold_survives_a_restart_and_cancellation_without_git_on_a_report_read(self):
        self.person_done()
        self.assertEqual(self.dispatcher.land()['outcome'], 'deployed')
        landing.reset()
        with patch.object(landing, '_refresh_later') as refresh, \
                patch.object(git, 'result', side_effect=AssertionError('Git on the report thread')):
            for reason in (landing.ON_FEATURE, landing.CANCELLED_FEATURE):
                if reason == landing.CANCELLED_FEATURE:
                    tasks.move(self.feature, 'cancelled')
                for synced_only in (False, True):
                    period = task_flow.flow(synced_only=synced_only)['periods'][0]
                    self.assertEqual((period['landed'], period['unknown']), (0, 0))
                self.assertEqual(landing.of(tasks.get(self.task))['reason'], reason)
            self.assertEqual(refresh.call_count, 2)

    def test_a_later_commit_on_the_task_branch_is_neither_merged_nor_deleted(self):
        work = self.person_done()
        _git(self.other, 'fetch', 'origin', work['branch'])
        _git(self.other, 'checkout', '-qb', 'late', 'FETCH_HEAD')
        _git(self.other, 'commit', '--allow-empty', '-qm', 'After review')
        _git(self.other, 'push', 'origin', f"HEAD:refs/heads/{work['branch']}")
        later = self.remote(work['branch'])
        self.assertNotEqual(later, work['commit'])
        self.assertEqual(self.dispatcher.land()['outcome'], 'deployed')
        self.assertEqual(self.remote(self.branch), work['commit'])
        self.assertEqual(self.remote(work['branch']), later)

    def test_a_task_branch_another_device_removed_first_is_not_called_kept(self):
        """Both devices land the Task at once: the other one merged it and removed its branch."""
        work = self.passed()
        _git(self.other, 'fetch', 'origin')
        _git(self.other, 'push', 'origin', f"{work['commit']}:refs/heads/{self.branch}")
        _git(self.other, 'push', 'origin', '--delete', work['branch'])
        run = self.dispatcher.land()
        self.assertEqual(run['outcome'], 'deployed')
        self.assertIn('already in', run['detail'])
        self.assertNotIn('Kept', run['detail'])

    def test_a_different_feature_cannot_use_its_own_copy_of_the_blocker(self):
        reviewed = self.person_done()['commit']
        self.assertEqual(self.dispatcher.land()['outcome'], 'deployed')
        other = tasks.create('Other', project='shop', kind='feature')['id']
        branch = f'feature/{other[2:]}-other'
        tasks.feature_branches.set_mode(other, 'shop', 'branch')
        tasks.feature_branches.record(other, 'shop', branch=branch, base='dev')
        _git(self.repo, 'push', 'origin', f'{reviewed}:refs/heads/{branch}')
        child = tasks.create('Another Task', project='shop', status='ready', feature=other,
                             blockers=[self.task], acceptance=['ok'])['id']
        self.assertEqual(tasks.frontier(other), [])
        self.assertEqual(deploy.unlanded(tasks.get(child), 'default', probe=True), [self.task])
        _git(self.repo, 'push', 'origin', f'{reviewed}:refs/heads/dev')
        self.assertEqual([s['id'] for s in tasks.frontier(other)], [child])

    def test_disabled_then_enabled_rechecks_the_hold_and_never_opens_a_task_pr(self):
        work = self.person_done()
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_FEATURE_BRANCHES': 'false'}):
            self.assertIsNone(self.dispatcher.land())
            self.assertEqual(self.ids(), [])
        self.assertEqual(self.ids(), [self.task])
        with patch.object(pr_landing, 'possible', return_value=True), patch.object(pr_landing, 'land') as opened:
            self.assertIsNone(deploy.deploy(tasks.get(self.task), 'default', pr_only=True))
            opened.assert_not_called()
        self.assertEqual(self.remote(self.branch), self.remote('dev'))
        self.assertEqual(self.dispatcher.land()['outcome'], 'deployed')
        self.assertEqual(self.remote(self.branch), work['commit'])

    def test_conflict_returns_a_pushed_task_branch_to_review_before_merging(self):
        work = self.passed()
        base = self.remote('dev')
        _git(self.other, 'fetch', 'origin', self.branch)
        _git(self.other, 'checkout', '-qb', 'sibling', 'FETCH_HEAD')
        (self.other / 'done.txt').write_text('someone else\n')
        _git(self.other, 'add', 'done.txt')
        _git(self.other, 'commit', '-qm', 'Sibling')
        _git(self.other, 'push', 'origin', f'HEAD:refs/heads/{self.branch}')
        before = self.remote(self.branch)
        run = self.dispatcher.land()
        self.assertIsNotNone(run)
        self.assertEqual(run['role'], 'landing')
        self.settle()
        result = store.get(run['id'])
        handoff = tasks.handoff(self.task)
        self.assertEqual(handoff['task']['status'], 'review', result)
        self.assertEqual(handoff['branch'], work['branch'])
        self.assertEqual(self.remote(work['branch']), handoff['commit'])
        self.assertTrue(git.is_ancestor(str(self.repo), work['commit'], handoff['commit']))
        self.assertTrue(git.is_ancestor(str(self.repo), before, handoff['commit']))
        self.assertIsNone(self.dispatcher.land())
        self.assertEqual(self.remote(self.branch), before)
        self.assertEqual(dispatched.run(self.task, role='review')['outcome'], 'passed')
        self.assertEqual(self.dispatcher.land()['outcome'], 'deployed')
        self.assertEqual(self.remote(self.branch), handoff['commit'])
        self.assertEqual(self.remote('dev'), base)

    def _head_answer(self, code, out, err=''):
        """Answer ``ls-remote --symref <remote> HEAD`` with a controlled result."""
        real = git.result

        def answered(path, *args, **given):
            if args[:2] == ('ls-remote', '--symref') and args[-1:] == ('HEAD',):
                return code, out, err
            return real(path, *args, **given)

        return patch.object(git, 'result', side_effect=answered)

    def _unknown_notes(self):
        return [e['data']['text'] for e in tasks.history(self.task)
                if deploy.DEFAULT_UNKNOWN in e['data'].get('text', '')]

    def _default_notes(self):
        return [e['data']['text'] for e in tasks.history(self.task)
                if deploy.DEFAULT_REFUSED in e['data'].get('text', '')]

    def _pr_only_notes(self):
        return [e['data']['text'] for e in tasks.history(self.task)
                if deploy.PR_ONLY_REFUSED in e['data'].get('text', '')]

    def test_a_failed_head_check_does_not_label_the_feature_branch_as_the_default(self):
        work = self.passed()
        before = self.remote(self.branch)
        with self._head_answer(128, '', 'fatal: Could not read from remote repository.'):
            self.assertIsNone(self.dispatcher.land())
            self.assertIsNone(self.dispatcher.land())
        self.assertEqual(self.remote(self.branch), before)
        self.assertEqual(self._default_notes(), [])
        self.assertEqual(len(self._unknown_notes()), 1)
        self.assertNotEqual(self.remote(self.branch), work['commit'])
        answer = landing.of(tasks.get(self.task))
        self.assertEqual(answer['reason'], landing.WAITING_DEPLOY)
        self.assertIn(deploy.DEFAULT_UNKNOWN, answer['action'])
        self.assertEqual(self.ids(), [])  # a Board read never asks the remote
        self.assertEqual(self.ids(probe=True), [])  # not asked again before PROBE_EVERY

    def test_a_missing_head_symref_does_not_label_the_feature_branch_as_the_default(self):
        self.passed()
        before = self.remote(self.branch)
        tip = self.remote('dev')
        with self._head_answer(0, f'{tip}\tHEAD\n'):
            self.assertIsNone(self.dispatcher.land())
        self.assertEqual(self.remote(self.branch), before)
        self.assertEqual(self._default_notes(), [])
        self.assertEqual(len(self._unknown_notes()), 1)
        answer = landing.of(tasks.get(self.task))
        self.assertEqual(answer['reason'], landing.WAITING_DEPLOY)
        self.assertIn(deploy.DEFAULT_UNKNOWN, answer['action'])
        self.assertEqual(self.ids(), [])  # a Board read never asks the remote
        self.assertEqual(self.ids(probe=True), [])  # not asked again before PROBE_EVERY

    def test_an_unchanged_feature_tip_lands_once_head_names_another_default(self):
        work = self.passed()
        with self._head_answer(128, '', 'fatal: Could not read from remote repository.'):
            self.assertIsNone(self.dispatcher.land())
        later = time.time() + deploy.PROBE_EVERY + 1
        with patch.object(deploy, 'time', Mock(time=lambda: later)):
            self.assertEqual(self.ids(probe=True), [self.task])
            self.assertEqual(self.dispatcher.land()['outcome'], 'deployed')
        self.assertEqual(self.remote(self.branch), work['commit'])

    def test_a_prior_default_refusal_lands_once_head_names_another_default(self):
        work = self.passed()
        tasks.comment(self.task,
                      f'The Dispatcher on this device {deploy.DEFAULT_REFUSED} '
                      f'(origin/{self.branch}). List it in dispatch.deploy_branches to let Land push there, '
                      'or merge it yourself.',
                      to=['user'], actor=SYSTEM)
        self.assertEqual(self.ids(), [])
        self.assertEqual(self.dispatcher.land()['outcome'], 'deployed')
        self.assertEqual(self.remote(self.branch), work['commit'])

    def test_a_cached_default_does_not_grant_a_push_when_the_fresh_check_fails(self):
        self.passed()
        before = self.remote(self.branch)
        git._defaults[(str(self.repo), 'origin')] = 'main'
        self.addCleanup(git._defaults.clear)
        with self._head_answer(128, '', 'fatal: Could not read from remote repository.'):
            self.assertIsNone(self.dispatcher.land())
        self.assertEqual(self.remote(self.branch), before)
        self.assertEqual(self._default_notes(), [])

    def test_listing_the_feature_branch_still_lands_when_head_cannot_be_read(self):
        work = self.passed()
        config_schema.set_value('dispatch.deploy_branches', self.branch)
        with self._head_answer(128, '', 'fatal: Could not read from remote repository.'):
            self.assertEqual(self.dispatcher.land()['outcome'], 'deployed')
        self.assertEqual(self.remote(self.branch), work['commit'])

    def test_listing_after_an_unknown_head_lets_land_retry_at_once(self):
        work = self.passed()
        with self._head_answer(128, '', 'fatal: Could not read from remote repository.'):
            self.assertIsNone(self.dispatcher.land())
            self.assertEqual(len(self._unknown_notes()), 1)
            config_schema.set_value('dispatch.deploy_branches', self.branch)
            answer = landing.of(tasks.get(self.task), refresh_cache=True)
            self.assertEqual(answer['reason'], landing.WAITING_DEPLOY)
            self.assertNotIn(deploy.DEFAULT_UNKNOWN, answer.get('action') or '')
            self.assertEqual(self.ids(), [self.task])  # listing clears the hold without waiting for PROBE_EVERY
            self.assertEqual(self.dispatcher.land()['outcome'], 'deployed')
        self.assertEqual(self.remote(self.branch), work['commit'])

    def test_pr_only_still_refuses_a_feature_push_when_head_cannot_be_read(self):
        self.passed()
        before = self.remote(self.branch)
        with self._head_answer(128, '', 'fatal: Could not read from remote repository.'):
            self.assertIsNone(deploy.deploy(tasks.get(self.task), 'default', pr_only=True))
        self.assertEqual(self.remote(self.branch), before)
        self.assertEqual(self._default_notes(), [])
        self.assertEqual(self._unknown_notes(), [])
        self.assertEqual(len(self._pr_only_notes()), 1)
        answer = landing.of(tasks.get(self.task), refresh_cache=True)
        self.assertIn(deploy.PR_ONLY_REFUSED, answer['action'])
        self.assertNotIn('try again once a fresh check', answer['action'])
