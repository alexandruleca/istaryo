"""How many Tasks were new, started, reviewed and landed lately (task_flow)."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import cli_tasks, config, landing, task_flow, tasks
from dashboard_client import dashboard_client
from test_dispatch_deploy import DeployCase, _git

DAY = 86400
NOW = 1_800_000_000.0


class TaskFlowTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.clock = NOW
        self.answers = {}
        for patcher in (patch.object(config, 'get_data_dir', return_value=Path(directory.name)),
                        patch.object(tasks.actors, '_device', return_value='device-a'),
                        patch.dict(os.environ, {'IMPRINT_WORKSPACE': '', 'IMPRINT_DISPATCH_FEATURE_BRANCHES': 'true'}),
                        patch('time.time', lambda: self.clock),
                        patch.object(landing, 'refresh', lambda *a, **k: self.answers)):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop('IMPRINT_DISPATCH_RUN', None)

    def at(self, days_ago):
        self.clock = NOW - days_ago * DAY

    def create(self, project='shop', **fields):
        return tasks.create('Fix the total', project=project, **fields)['id']

    def counts(self, stage, **filters):
        self.clock = NOW
        return [period[stage] for period in task_flow.flow(**filters)['periods']]

    def test_an_empty_board_counts_nothing(self):
        self.assertEqual([self.counts(stage) for stage in task_flow.STAGES], [[0, 0, 0]] * 4)
        for stage in task_flow.STAGES:
            self.assertEqual(task_flow.flow()['daily'][stage], [0] * 30)

    def test_bars_cover_rolling_days_oldest_first_with_inclusive_period_edges(self):
        for days in (31, 30, 7.01, 7, 1.01, 1, 0):
            self.at(days)
            self.create()
        report = task_flow.flow()
        daily = report['daily']['new']
        self.assertEqual(daily, [1] + [0] * 21 + [1, 1, 0, 0, 0, 0, 1, 2])
        self.assertEqual([p['new'] for p in report['periods']], [2, 4, 6])

    def test_the_latest_visit_supplies_the_bar_and_the_totals(self):
        self.at(20)
        task = self.create(acceptance=['Tax included'])
        tasks.move(task, 'review')
        tasks.move(task, 'ready')
        self.at(2.5)
        tasks.move(task, 'review')
        self.at(0)
        report = task_flow.flow()
        self.assertEqual(report['daily']['review'], [0] * 27 + [1, 0, 0])
        self.assertEqual([p['review'] for p in report['periods']], [0, 1, 1])

    def test_each_stage_counts_in_the_periods_it_was_reached_in(self):
        self.at(20)
        task = self.create()
        self.at(5)
        tasks.move(task, 'in_progress')
        self.at(0.5)
        tasks.move(task, 'review')
        self.assertEqual(self.counts('new'), [0, 0, 1])
        self.assertEqual(self.counts('started'), [0, 1, 1])
        self.assertEqual(self.counts('review'), [1, 1, 1])

    def test_a_claim_starts_a_task(self):
        self.at(0.5)
        tasks.claim(self.create(), actor=tasks.agent('conversation:c1', name='grimforge', client='claude-code'))
        self.assertEqual(self.counts('started'), [1, 1, 1])

    def test_a_task_returned_and_reviewed_again_counts_once(self):
        self.at(3)
        task = self.create(acceptance=['Tax included'])
        for status in ('in_progress', 'review', 'ready', 'in_progress', 'review'):
            tasks.move(task, status)
        self.assertEqual(self.counts('review'), [0, 1, 1])
        self.assertEqual(self.counts('started'), [0, 1, 1])

    def test_features_deleted_tasks_and_other_projects_do_not_count(self):
        self.at(0.5)
        self.create(kind='feature')
        tasks.delete(self.create())
        self.create(project='bakery')
        self.create()
        self.assertEqual(self.counts('new', project='shop'), [1, 1, 1])
        self.assertEqual(self.counts('new'), [2, 2, 2])

    def test_what_land_merged_counts_when_it_merged_it(self):
        self.at(6)
        task = self.create()
        tasks.move(task, 'done')
        self.at(0.5)
        tasks.comment(task, 'Deployed.', actor=tasks.actors.SYSTEM,
                      dispatch={'run': 'r1', 'role': 'land', 'outcome': 'deployed', 'started': True})
        self.assertEqual(self.counts('landed'), [1, 1, 1])
        self.assertEqual(self.counts('unknown'), [0, 0, 0])

    def deploy_task(self, feature, base, *, deployed_days_ago=None):
        task = self.create(feature=feature)
        agent = tasks.agent('dispatch:worker')
        tasks.claim(task, actor=agent)
        tasks.checkpoint(task, text=f'Start, made from {base} at fffffff.', branch=f'task/{task[2:]}-tax',
                         commit='a' * 40, actor=agent)
        tasks.move(task, 'review')
        tasks.move(task, 'done')
        if deployed_days_ago is not None:
            self.at(deployed_days_ago)
        tasks.comment(task, f'Merged into {base}.', actor=tasks.actors.SYSTEM,
                      dispatch={'run': task, 'role': 'land', 'outcome': 'deployed', 'started': False,
                                'landing': {'reviewed': 'a' * 40, 'commit': 'b' * 40}})
        return task

    def merge_into_feature(self):
        self.at(10)
        feature = self.create(kind='feature')
        branch = f'feature/{feature[2:]}-tax'
        tasks.feature_branches.record(feature, 'shop', branch=branch, base='dev', actor=tasks.USER)
        return feature, self.deploy_task(feature, branch)

    def test_a_task_on_an_open_or_cancelled_feature_branch_is_neither_landed_nor_unchecked(self):
        feature, task = self.merge_into_feature()
        self.answers[task] = {'landed': False, 'reason': landing.ON_FEATURE}
        self.assertEqual(self.counts('review'), [0, 0, 1])
        for status in ('open', 'cancelled'):
            if status == 'cancelled':
                tasks.move(feature, 'cancelled')
            for synced_only in (False, True):
                with self.subTest(status=status, synced_only=synced_only):
                    report = task_flow.flow(synced_only=synced_only)
                    self.assertEqual(report['daily']['landed'], [0] * 30)
                    self.assertEqual(report['daily']['unknown'], [0] * 30)

    def test_a_deployment_without_a_recorded_base_follows_the_feature_mode(self):
        feature, _ = self.merge_into_feature()
        task = self.create(feature=feature)
        tasks.move(task, 'done')
        tasks.comment(task, 'Deployed.', actor=tasks.actors.SYSTEM,
                      dispatch={'run': 'r1', 'role': 'land', 'outcome': 'deployed', 'started': False})
        self.assertEqual(self.counts('landed', synced_only=True), [0, 0, 0])

    def test_a_feature_merged_by_hand_counts_each_task_at_done_even_if_land_merged_it_to_the_branch(self):
        feature, _ = self.merge_into_feature()
        self.at(4.5)
        task = self.deploy_task(feature, f'feature/{feature[2:]}-tax', deployed_days_ago=0.5)
        self.answers[task] = {'landed': True}
        tasks.sync_import([{'type': 'setting', 'key': f'landing:{task}', 'updated_at': self.clock,
                            'value': json.dumps({'landed': True, 'device': 'laptop'})}])
        self.at(0)
        for synced_only in (False, True):
            with self.subTest(synced_only=synced_only):
                report = task_flow.flow(synced_only=synced_only)
                self.assertEqual(report['daily']['landed'], [0] * 25 + [1, 0, 0, 0, 0])
                self.assertEqual([p['landed'] for p in report['periods']], [0, 1, 1])

    def test_a_feature_task_with_an_unknown_landing_counts_as_unchecked(self):
        feature, _ = self.merge_into_feature()
        self.at(0.5)
        task = self.create(feature=feature)
        tasks.move(task, 'done')
        self.answers[task] = {'landed': False, 'unknown': True}
        for synced_only in (False, True):
            self.assertEqual(self.counts('unknown', synced_only=synced_only)[:2], [1, 1])
            self.assertEqual(self.counts('landed', synced_only=synced_only), [0, 0, 0])

    def test_after_opt_out_only_the_task_merged_directly_into_dev_counts(self):
        feature, _ = self.merge_into_feature()
        self.at(0.5)
        tasks.feature_branches.opt_out(feature, 'shop')
        self.deploy_task(feature, 'dev')
        self.assertEqual(self.counts('landed', synced_only=True), [1, 1, 1])

    def test_a_feature_task_counts_once_on_the_day_the_feature_reaches_the_project_base(self):
        feature, task = self.merge_into_feature()
        self.at(2.5)
        tasks.dispatch_feature(feature, True)
        proof = {'head': 'b' * 40, 'review': 'passed', 'members': {task: 'b' * 40}}
        tasks.feature_branches.verification(tasks.get(feature), 'shop', 'queued', proof, workspace='default')
        tasks.feature_branches.landed(tasks.get(feature), 'shop', 'c' * 40, 'r2', 'default')
        self.assertEqual(self.counts('landed'), [0, 1, 1])
        self.assertEqual(task_flow.flow(synced_only=True)['daily']['landed'], [0] * 27 + [1, 0, 0])

    def test_work_merged_by_hand_counts_when_its_task_became_done(self):
        self.at(6)
        task = self.create()
        tasks.move(task, 'done')
        self.answers = {task: {'landed': True}}
        self.assertEqual(self.counts('landed'), [0, 1, 1])
        self.assertEqual(task_flow.flow()['daily']['landed'][-7:], [0, 1, 0, 0, 0, 0, 0])

    def test_a_project_only_in_the_archive_and_its_landing_still_count(self):
        self.at(21.5)
        task = self.create()
        tasks.move(task, 'done')
        tasks.sync_import([{'type': 'setting', 'key': f'landing:{task}', 'updated_at': self.clock,
                            'value': json.dumps({'landed': True, 'device': 'laptop'})}])
        self.at(0)
        self.create(project='bakery')
        report = task_flow.flow()
        self.assertEqual(report['projects'], ['bakery', 'shop'])
        self.assertEqual(report['daily']['landed'][8], 1)
        self.assertEqual(self.counts('landed', project='shop'), [0, 0, 1])
        self.assertEqual(self.counts('landed', project='bakery'), [0, 0, 0])

    def test_work_that_waits_to_land_is_not_landed_and_work_nobody_checked_says_so(self):
        self.at(0.5)
        waiting, unchecked = self.create(), self.create()
        tasks.move(waiting, 'done')
        tasks.move(unchecked, 'done')
        self.answers = {waiting: {'landed': False, 'reason': landing.WAITING_DEPLOY}}
        self.assertEqual(self.counts('landed'), [0, 0, 0])
        self.assertEqual(self.counts('unknown'), [1, 1, 1])
        self.assertIn('Not in Landed: 1 Done', task_flow.flow_text(task_flow.flow()))

    def test_the_api_and_the_command_give_the_same_numbers(self):
        self.at(3.5)
        task = self.create()
        tasks.move(task, 'in_progress')
        self.at(0.5)
        tasks.move(task, 'review')
        tasks.move(task, 'done')
        self.answers = {task: {'landed': True}}
        tasks.move(self.create(), 'done')
        self.create(project='bakery')
        self.clock = NOW
        from imprint.api import app
        api = dashboard_client(app)
        self.addCleanup(api.close)
        answered = api.get('/api/tasks/stats', params={'project': 'shop'}).json()
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(cli_tasks.main(['stats', '--project', 'shop', '--json']), 0)
        self.assertEqual(json.loads(printed.getvalue()), answered)
        self.assertEqual(answered['periods'][0], {'days': 1, 'new': 1, 'started': 0, 'review': 1, 'landed': 1, 'unknown': 1})
        self.assertEqual(answered['daily']['new'], [0] * 26 + [1, 0, 0, 1])
        for days, period in zip(task_flow.PERIODS, answered['periods']):
            for stage in (*task_flow.STAGES, 'unknown'):
                self.assertEqual(sum(answered['daily'][stage][-days:]), period[stage])
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(cli_tasks.main(['stats', '--project', 'shop']), 0)
        lines = printed.getvalue().splitlines()
        self.assertEqual(lines[-4].split(), ['3', '1', '1', '0', '0', '0'])
        self.assertEqual(lines[-1].split(), ['0', '1', '0', '1', '1', '1'])


class TaskFlowLandingTests(DeployCase):
    """A desktop with a checkout and another device's landing answers."""

    def setUp(self):
        super().setUp()
        landing.reset()
        self.addCleanup(landing.reset)
        self.enterContext(patch.object(landing, '_refresh_later'))

    def peer_answer(self, **answer):
        state = tasks.get(self.task)
        landing._write_setting(self.task, {'device': 'other-desktop', **answer}, 'default',
                               inputs=landing._inputs(state))

    def assert_reports_match(self, *, landed, unknown):
        from imprint.api import app
        api = dashboard_client(app)
        self.addCleanup(api.close)
        warm = api.get('/api/tasks/stats', params={'project': 'shop'}).json()
        landing.reset()  # A separate CLI process starts without the desktop cache.
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(cli_tasks.main(['stats', '--project', 'shop', '--json']), 0)
        cold = json.loads(printed.getvalue())
        self.assertEqual(warm, cold)
        self.assertEqual(warm, task_flow.flow(project='shop', synced_only=True))
        for period in warm['periods']:
            self.assertEqual((period['landed'], period['unknown']), (landed, unknown))

    def test_an_unknown_refresh_keeps_a_manual_merge_confirmed_elsewhere(self):
        commit = self.move_base('tax.txt', 'merged elsewhere')
        tasks.system_checkpoint(self.task, 'Merged by hand', branch='task/tax', commit=commit)
        tasks.move(self.task, 'done')
        self.peer_answer(landed=True)
        self.assertTrue(landing.refresh(force=True)[self.task]['unknown'])
        self.assert_reports_match(landed=1, unknown=0)

    def test_a_paired_device_can_confirm_a_merge_after_the_last_local_fetch(self):
        work = self.person_done()
        _git(self.other, 'fetch', 'origin', work['branch'])
        _git(self.other, 'push', 'origin', 'FETCH_HEAD:refs/heads/dev')
        self.peer_answer(landed=True)
        self.assertTrue(landing.waits(landing.refresh(force=True)[self.task]))
        self.assert_reports_match(landed=1, unknown=0)

    def test_a_reopened_task_cannot_reuse_a_cached_landing_for_other_work(self):
        tasks.system_checkpoint(self.task, 'Initial merge', branch='task/tax', commit=self.remote('dev'))
        tasks.move(self.task, 'done')
        self.assertTrue(landing.refresh(force=True)[self.task]['landed'])
        tasks.move(self.task, 'ready')
        tasks.system_checkpoint(self.task, 'New work', branch='task/tax', commit='a' * 40)
        tasks.move(self.task, 'done')
        self.assert_reports_match(landed=0, unknown=1)

    def test_a_feature_hold_without_a_checkpoint_commit_survives_a_restart(self):
        self.enterContext(patch.dict(os.environ, {'IMPRINT_DISPATCH_FEATURE_BRANCHES': 'true'}))
        feature = tasks.create('Shop launch', project='shop', kind='feature')['id']
        shared = f'feature/{feature[2:]}-shop-launch'
        tasks.link(self.task, feature=feature)
        tasks.feature_branches.record(feature, 'shop', branch=shared, base='dev', actor=tasks.USER)
        branch = f'task/{self.task[2:]}-prototype'
        _git(self.repo, 'checkout', '-qb', branch)
        _git(self.repo, 'commit', '--allow-empty', '-qm', 'Prototype')
        _git(self.repo, 'push', 'origin', f'HEAD:refs/heads/{shared}')
        agent = tasks.agent('dispatch:worker')
        tasks.claim(self.task, actor=agent)
        tasks.checkpoint(self.task, f'Start, made from {shared} at {self.remote("dev")}.',
                         branch=branch, actor=agent)
        tasks.move(self.task, 'review')
        tasks.move(self.task, 'done')

        # Older devices stored the hold without the project base's fetch time.
        self.peer_answer(landed=False, reason=landing.ON_FEATURE)
        answer = landing.refresh(force=True)[self.task]
        self.assertEqual(answer['reason'], landing.ON_FEATURE)
        self.assert_reports_match(landed=0, unknown=0)

        # A desktop upgrading its own old answer must also repair it for peers.
        landing._write_setting(self.task, {**answer, 'fetched': None}, 'default',
                               inputs=landing._inputs(tasks.get(self.task)))
        landing.refresh(force=True)
        self.assert_reports_match(landed=0, unknown=0)


if __name__ == '__main__':
    unittest.main()
