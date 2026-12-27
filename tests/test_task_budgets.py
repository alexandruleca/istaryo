"""What the person lets a Task use (ADR 0663)."""

import asyncio
import json
import sqlite3
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from imprint import config_schema, dashboard_auth, task_budgets, tasks, usage_report, usage_store
from test_agents_live import answer
from test_task_usage import FOLDER, TaskCase, used


class BudgetCase(TaskCase):
    def warnings(self, task):
        """The comments to the person that Istaryo wrote on the Task."""
        return [comment['text'] for comment in tasks.get(task, workspace='default')['comments'] if comment['to'] == ['user']]

    def budget(self, task):
        return task_budgets.with_budget(usage_report.of_task(task, now=self.now))['budget']

    def later(self, path, *replies, name):
        """More of a session's transcript, and the meter's next pass."""
        with open(path, 'a', encoding='utf-8') as file:
            for i, (minutes, tokens) in enumerate(replies):
                record = answer(self.ago(minutes), f'{name}{i}', usage=used(tokens))
                file.write(json.dumps({**record, 'sessionId': path.stem}) + '\n')
        self.meter()


class WarningTests(BudgetCase):
    def test_no_task_has_a_budget_until_the_person_sets_one(self):
        task = self.task()
        self.claude('c1', FOLDER, self.replies((40, 10 ** 7)))
        self.claim(task, 'c1', 50)
        self.meter()
        self.assertIsNone(self.budget(task))
        self.assertEqual(self.warnings(task), [])
        self.assertIsNone(task_budgets.held({'id': task}, 'default'))

    def test_a_sub_agent_that_crosses_the_threshold_gives_one_warning(self):
        task = self.task()
        _, path = self.claude('c1', FOLDER, self.replies((40, 500)))
        self.claim(task, 'c1', 50)
        self.meter()
        task_budgets.set_for(task, 'tokens', 1000, now=self.now)
        self.meter()
        self.assertEqual(self.warnings(task), [])
        self.sub(path, 'a1', [answer(self.ago(30), 's1', usage=used(320))])
        self.meter()
        self.assertEqual(self.warnings(task), [
            'This Task used 82% of the budget you set for it on this device: 820 of 1,000 tokens. A session that runs goes on.'])
        self.sub(path, 'a2', [answer(self.ago(20), 's2', usage=used(400))])   # past the limit too
        self.meter()
        self.meter()
        self.assertEqual(len(self.warnings(task)), 1)
        self.assertEqual((self.budget(task)['used'], self.budget(task)['reached'], self.budget(task)['warned_at']), (1220, True, self.now))

    def test_every_run_counts_and_a_higher_budget_warns_again_at_its_own_threshold(self):
        task = self.task()
        self.claude('c1', FOLDER, self.replies((95, 300)))
        _, path = self.claude('c2', FOLDER, self.replies((55, 550), name='n'))
        self.run_of('r1', task, 'work', 100, 90, conversation='c1', outcome='failed')
        self.run_of('r2', task, 'work', 60, conversation='c2')
        task_budgets.set_for(task, 'tokens', 1000, True, now=self.now)
        self.meter()
        self.assertEqual(self.warnings(task), [
            'This Task used 85% of the budget you set for it on this device: 850 of 1,000 tokens. '
            'At the limit, new Dispatched sessions for it wait for you. A session that runs goes on.'])
        task_budgets.set_for(task, 'tokens', 2000, True, now=self.now)
        self.meter()
        self.assertEqual(len(self.warnings(task)), 1)
        self.later(path, (30, 1200), name='o')
        self.assertEqual(self.warnings(task)[1],
                         'This Task used 102% of the budget you set for it on this device: 2,050 of 2,000 tokens. '
                         'New Dispatched sessions for it wait until you raise or remove the budget. A session that runs goes on.')

    def test_a_budget_set_past_its_threshold_shows_it_and_writes_no_comment(self):
        task = self.task()
        self.claude('c1', FOLDER, self.replies((40, 900)))
        self.claim(task, 'c1', 50)
        self.meter()
        self.assertEqual(task_budgets.set_for(task, 'tokens', 1000, now=self.now)['budget'],
                         {'unit': 'tokens', 'amount': 1000, 'pause': False, 'warned_at': self.now, 'used': 900, 'share': 0.9,
                          'reached': False, 'warn_percent': 80})
        self.meter()
        self.assertEqual(self.warnings(task), [])

    def test_the_threshold_is_a_setting(self):
        task = self.task()
        self.claude('c1', FOLDER, self.replies((40, 550)))
        self.claim(task, 'c1', 50)
        task_budgets.set_for(task, 'tokens', 1000, now=self.now)
        self.meter()
        self.assertEqual(self.warnings(task), [])
        for wrong in ('0', '101', 'half'):
            with self.assertRaises(ValueError):
                config_schema.set_value(task_budgets.SETTING, wrong)
        config_schema.set_value(task_budgets.SETTING, '50')
        self.meter()
        self.assertEqual(len(self.warnings(task)), 1)

    def test_dollars_count_the_part_that_has_a_price_and_say_what_has_none(self):
        task = self.task()
        priced, other = (answer(self.ago(40), name, usage={'input_tokens': tokens, 'output_tokens': 0})
                         for name, tokens in (('m1', 1_000_000), ('m2', 50_000)))
        priced['message']['model'], other['message']['model'] = 'claude-opus-5-5', 'some-other-model'
        self.claude('c1', FOLDER, [other])
        self.claim(task, 'c1', 50)
        task_budgets.set_for(task, 'usd', 5, now=self.now)
        self.meter()
        self.assertEqual((self.budget(task)['used'], self.budget(task)['share']), (None, None))   # not zero
        self.claude('c2', FOLDER, [priced])
        self.run_of('r1', task, 'work', 45, conversation='c2')
        self.meter()
        self.assertEqual(self.warnings(task), [
            'This Task used 80% of the budget you set for it on this device: $4.00 of $5.00 at API prices. '
            '50,000 more tokens have no price and are not in this. A session that runs goes on.'])

    def test_a_warning_that_could_not_be_written_is_written_on_the_next_pass(self):
        task = self.task()
        self.claude('c1', FOLDER, self.replies((40, 900)))
        self.claim(task, 'c1', 50)
        task_budgets.set_for(task, 'tokens', 1000, now=self.now)
        with patch.object(tasks, 'comment', side_effect=sqlite3.OperationalError('database is locked')):
            self.meter()
        self.assertIsNone(self.budget(task)['warned_at'])
        self.meter()
        self.assertEqual(len(self.warnings(task)), 1)

    def test_the_budget_of_a_deleted_task_is_forgotten(self):
        task = self.task()
        self.claude('c1', FOLDER, self.replies((40, 900)))
        self.claim(task, 'c1', 50)
        task_budgets.set_for(task, 'tokens', 2000, now=self.now)
        self.meter()
        config_schema.set_value(task_budgets.SETTING, '40')
        tasks.delete(task, workspace='default')
        self.assertEqual(task_budgets.check(self.now), [])
        with usage_store.reading() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM budgets').fetchone()[0], 0)


class HoldTests(BudgetCase):
    def spent(self, amount, pause):
        task = self.task()
        self.claude('c1', FOLDER, self.replies((40, 900)))
        self.claim(task, 'c1', 50)
        task_budgets.set_for(task, 'tokens', amount, pause, now=self.now)
        self.meter()
        return task

    def test_only_a_reached_budget_with_the_pause_holds(self):
        task = self.spent(1000, True)
        self.assertIsNone(task_budgets.held({'id': task}, 'default'))
        task_budgets.set_for(task, 'tokens', 900, now=self.now)
        self.assertIsNone(task_budgets.held({'id': task}, 'default'))
        task_budgets.set_for(task, 'tokens', 900, True, now=self.now)
        self.assertEqual(task_budgets.held({'id': task}, 'default'),
                         'its budget of 900 tokens on this device is used up: raise or remove it in the Task to go on')
        self.assertIsNone(task_budgets.held({'id': task, 'combined': {'feature': 'T-aaaaa'}}, 'default'))
        self.assertIsNone(task_budgets.held({'id': self.task('Another')}, 'default'))
        task_budgets.remove(task)
        self.assertIsNone(task_budgets.held({'id': task}, 'default'))

    def test_a_budget_that_cannot_be_read_holds(self):
        task = self.spent(1000, True)
        with patch.object(usage_report, 'used', side_effect=sqlite3.DatabaseError('malformed')):
            self.assertIn('could not be read (malformed)', task_budgets.held({'id': task}, 'default'))


class PersonTests(BudgetCase):
    def api(self):
        from imprint.usage_api import router
        app = FastAPI()
        app.include_router(router)
        return TestClient(app)

    def test_the_person_sets_changes_and_removes_it_in_the_dashboard(self):
        api, task = self.api(), self.task()
        path = f'/api/tasks/{task}/budget'
        self.assertIsNone(api.get(f'/api/tasks/{task}/usage').json()['budget'])
        said = api.put(path, json={'unit': 'tokens', 'amount': 2_000_000}).json()['budget']
        self.assertEqual((said['amount'], said['pause'], said['used'], said['share']), (2_000_000, False, None, None))
        self.assertEqual(api.put(path, json={'unit': 'usd', 'amount': 2.5, 'pause': True}).json()['budget']['amount'], 2.5)
        self.assertTrue(api.get(f'/api/tasks/{task}/usage').json()['budget']['pause'])
        self.assertIsNone(api.delete(path).json()['budget'])
        for method in ('PUT', 'DELETE'):
            self.assertTrue(dashboard_auth.person_action(method, path))

    def test_a_wrong_budget_is_refused(self):
        api, task = self.api(), self.task()
        with self.then(600):
            feature = tasks.create('Checkout', project='shop', kind='feature', workspace='default')['id']
        for wrong in ({}, {'unit': 'euros', 'amount': 5}, {'unit': 'usd', 'amount': 0}, {'unit': 'usd', 'amount': -1}, {'unit': 'usd', 'amount': True},
                      {'unit': 'usd', 'amount': '5'}, {'unit': 'tokens', 'amount': 1.5}, {'unit': 'tokens', 'amount': 1e13},
                      {'unit': 'usd', 'amount': 5, 'pause': 'yes'}, {'unit': ['usd'], 'amount': 5}):
            with self.subTest(wrong):
                self.assertEqual(api.put(f'/api/tasks/{task}/budget', json=wrong).status_code, 400)
        refused = api.put(f'/api/tasks/{feature}/budget', json={'unit': 'usd', 'amount': 5})
        self.assertEqual((refused.status_code, 'is a Feature' in refused.json()['error']), (400, True))
        self.assertNotIn('budget', api.get(f'/api/tasks/{feature}/usage').json())
        self.assertEqual(api.put('/api/tasks/T-zzzzz/budget', json={'unit': 'usd', 'amount': 5}).status_code, 404)

    def test_no_mcp_tool_takes_a_budget(self):
        from fastmcp import Client
        from imprint import server
        task = self.task()
        task_budgets.set_for(task, 'tokens', 1000, True, now=self.now)

        async def ask():
            async with Client(server.mcp) as client:
                takes = [tool.name for tool in await client.list_tools() if any('budget' in name for name in tool.input_schema['properties'])]
                return takes, str((await client.call_tool('task_edit', {'action': 'edit', 'task': task, 'title': 'Other', 'budget': 9000})).content)
        takes, said = asyncio.run(ask())
        self.assertEqual(takes, [])
        self.assertIn('Ignored arguments task_edit does not take: budget.', said)
        self.assertEqual(self.budget(task)['amount'], 1000)
