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
                        patch.dict(os.environ, {'IMPRINT_WORKSPACE': ''}),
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

    def test_work_merged_by_hand_counts_when_its_task_became_done(self):
        self.at(6)
        task = self.create()
        tasks.move(task, 'done')
        self.answers = {task: {'landed': True}}
        self.assertEqual(self.counts('landed'), [0, 1, 1])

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
        self.at(0.5)
        self.create()
        self.create(project='bakery')
        self.clock = NOW
        from imprint.api import app
        with dashboard_client(app) as api:
            answered = api.get('/api/tasks/stats', params={'project': 'shop'}).json()
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(cli_tasks.main(['stats', '--project', 'shop', '--json']), 0)
        self.assertEqual(json.loads(printed.getvalue()), answered)
        self.assertEqual(answered['periods'][0], {'days': 1, 'new': 1, 'started': 0, 'review': 0, 'landed': 0, 'unknown': 0})


if __name__ == '__main__':
    unittest.main()
