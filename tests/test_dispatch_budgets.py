"""A Task at the budget the person paused it at gets no new Dispatched session (ADR 0663)."""

import os
import time
from unittest.mock import patch

from imprint import task_budgets, task_usage, tasks, usage_store
from imprint.dispatch import dispatched, loop, mending, store, symptoms

from test_dispatch_loop import LoopCase

HELD = 'its budget of 1,000 tokens on this device is used up: raise or remove it in the Task to go on'


class BudgetHoldTests(LoopCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(symptoms.reset)
        store.set_roles('default', {'work'})

    def use(self, task, tokens, name='m1'):
        """Tokens given to the Task, as the meter records them."""
        with tasks.store._reading('default') as board:
            uid = tasks.store._uid(board, task)
        row = {'id': name, 'at': time.time(), 'conversation': 'c1', 'model': None, 'provider': None, 'tier': None, 'prompt': tokens, 'single': 1,
               **dict.fromkeys(usage_store.COUNTS, 0), 'input': tokens}
        with usage_store.writing() as conn:
            usage_store.save_increments(conn, 'claude-code', [row])
            conn.execute("UPDATE increments SET workspace = 'default', task = ?, role = 'work' WHERE id = ?", (uid, name))

    def test_the_task_is_passed_over_until_the_person_raises_the_budget(self):
        other = tasks.create('Second', project='shop', status='ready', acceptance=['ok'], priority='P3')['id']
        task_budgets.set_for(self.task, 'tokens', 1000, True)
        self.use(self.task, 1000)

        self.assertEqual(self.dispatcher.dispatch()['task'], other)   # only this Task waits
        self.settle()
        entry = next(entry for entry in loop.pass_overs('default') if entry['task'] == self.task)
        self.assertEqual((entry['reason'], entry['check']), (HELD, 'budget'))
        self.assertIsNone(tasks.get(self.task)['holder'])

        task_budgets.set_for(self.task, 'tokens', 5000, True)
        self.assertEqual(self.dispatcher.dispatch()['task'], self.task)
        self.settle()
        self.assertEqual(loop.pass_overs('default'), [])

    def test_a_budget_without_the_pause_holds_nothing(self):
        task_budgets.set_for(self.task, 'tokens', 1000)
        self.use(self.task, 9000)
        self.assertEqual(self.dispatcher.dispatch()['task'], self.task)
        self.settle()

    def test_a_start_by_hand_waits_too_and_claims_nothing(self):
        task_budgets.set_for(self.task, 'tokens', 1000, True)
        self.use(self.task, 1000)
        with self.assertRaisesRegex(LookupError, 'its budget of 1,000 tokens on this device is used up'):
            dispatched.start(self.task, workspace='default', client='claude-code')
        self.assertIsNone(tasks.get(self.task)['holder'])
        self.assertFalse(self.record.exists())

    def test_a_running_session_goes_on_when_the_budget_is_reached(self):
        task_budgets.set_for(self.task, 'tokens', 1000, True)
        with patch.dict(os.environ, {'FAKE_MODE': 'hang'}):
            run = self.dispatcher.dispatch()
            self.use(self.task, 5000)
            task_usage.meter()
            for _ in range(3):
                self.dispatcher.watch()
                self.assertIsNone(self.dispatcher.dispatch())
            self.assertIn(run['id'], self.dispatcher.sessions)
            self.assertIsNone(store.get(run['id'])['ended_at'])
            self.dispatcher.sessions[run['id']].stop('was stopped because the test ended')
            self.settle()
        self.assertEqual(sum(comment['to'] == ['user'] and 'of the budget' in comment['text'] for comment in tasks.get(self.task)['comments']), 1)

    def test_no_mending_is_started_for_a_task_that_waits_for_its_budget(self):
        task_budgets.set_for(self.task, 'tokens', 1000, True)
        self.use(self.task, 1000)
        self.assertIsNone(self.dispatcher.dispatch())
        later = time.time() + 86400
        self.assertEqual(symptoms._pass_overs('default', now=later), [])
        # Nor for anything else about it, which would cost it more tokens.
        store.set_roles('default', {'work', 'mend'})
        store.remember_pass_over('default', self.task, 'work', 'its branch is checked out elsewhere', time.time() - 86400)
        with patch.object(symptoms.pr_ci, 'check'), patch.object(symptoms.releases, 'check'):
            self.assertEqual([found['task'] for found in symptoms._pass_overs('default', now=time.time())], [self.task])
            self.assertEqual(mending.due('default', choices=['claude-code']), [])
            task_budgets.remove(self.task)
            self.assertEqual([found['id'] for found in mending.due('default', choices=['claude-code'])], [self.task])
