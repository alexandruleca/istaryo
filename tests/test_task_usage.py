"""Token use by Task and role (ADR 0661)."""

import json
import time
from contextlib import contextmanager
from datetime import date
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from imprint import agent_activity, agents_live, config, task_usage, tasks, usage_report, usage_store
from imprint.dispatch import store as runs
from imprint.sqlite_rows import fetch
from imprint.tasks import actors
from test_agents_live import answer, prompt, token_count
from test_session_children import UsageCase

FOLDER = '/home/u/code/shop'


def used(tokens):
    """A reply of ``tokens`` tokens in all."""
    return {'input_tokens': tokens - 5, 'output_tokens': 5}


class TaskCase(UsageCase):
    """Work on Tasks at given times: ``ago`` is in minutes before now."""

    def ago(self, minutes):
        return self.now - minutes * 60

    @contextmanager
    def then(self, minutes):
        with patch.object(time, 'time', return_value=self.ago(minutes)):
            yield

    def task(self, title='Fix the total', minutes=600, workspace='default', **more):
        with self.then(minutes):
            return tasks.create(title, project='shop', acceptance=['x'], status='ready', workspace=workspace, **more)['id']

    def claim(self, task, conversation, minutes, *, client='claude-code', workspace='default', token=None, session=None):
        with self.then(minutes):
            return tasks.claim(task, actor=tasks.agent(session or f'conversation:{conversation}', name=conversation, client=client),
                               workspace=workspace, token=token)['token']

    def move(self, task, status, conversation, minutes, *, client='claude-code', workspace='default'):
        with self.then(minutes):
            tasks.move(task, status, actor=tasks.agent(f'conversation:{conversation}', client=client), workspace=workspace)

    def release(self, task, minutes):
        with self.then(minutes):
            tasks.release(task, actor=actors.SYSTEM, workspace='default')

    def replies(self, *found, name='m'):
        """Replies as ``(minutes ago, tokens)``."""
        return [prompt('Go', self.ago(found[0][0])), *(answer(self.ago(minutes), f'{name}{i}', usage=used(tokens))
                                                       for i, (minutes, tokens) in enumerate(found))]

    def run_of(self, name, task, role, started, ended=None, *, client='claude-code', outcome='review', conversation=None, workspace='default', **more):
        return runs.add({'id': name, 'workspace': workspace, 'task': task, 'title': 't', 'project': 'shop', 'client': client, 'role': role,
                         'conversation': conversation, 'session': f'dispatched:{name}', 'started_at': self.ago(started),
                         'ended_at': None if ended is None else self.ago(ended), 'outcome': outcome if ended is not None else None, **more})

    def meter(self):
        agents_live.live(self.now)
        task_usage.meter(self.now)

    def given(self):
        """Each use as ``(tokens, Task id, role, why)``, oldest first."""
        ids = {}
        for workspace in config.get_known_workspaces():
            with tasks.store._reading(workspace) as conn:
                if conn is not None:
                    ids.update({row['uid']: row['id'] for row in fetch(conn, 'SELECT uid, id FROM tasks')})
        with usage_store.reading() as conn:
            return [(row['input'] + row['cache_read'] + row['cache_write'] + row['output'], ids.get(row['task']), row['role'], row['why'])
                    for row in fetch(conn, 'SELECT * FROM increments ORDER BY at, id')]

    def adds_up(self, total, workspace='default', days=7):
        report = usage_report.of_workspace(workspace, days=days, now=self.now)
        self.assertEqual(report['tokens'], total)
        self.assertEqual(report['assigned']['tokens'] + sum(part['tokens'] for part in report['unassigned']), total)
        self.assertEqual(sum(part['tokens'] for part in report['tasks']), report['assigned']['tokens'])
        self.assertEqual(sum(part['tokens'] for part in report['models']), total)
        by_day = usage_report.by_day(workspace, days, self.now)
        self.assertEqual((by_day['tokens'], by_day['estimate']), (total, report['estimate']))
        self.assertEqual([day['date'] for day in by_day['dates']], sorted({day['date'] for day in by_day['dates']}, reverse=True))
        self.assertEqual([sum(part['tokens'] for part in day['used']) for day in by_day['dates']], [day['tokens'] for day in by_day['dates']])
        self.assertEqual(sum(day['tokens'] for day in by_day['dates']), total)
        return report


class DayTests(TaskCase):
    def test_use_is_told_by_local_date_client_and_model_and_never_of_another_workspace(self):
        at = {day: time.mktime((*date(2026, 12, day).timetuple()[:3], 12, 0, 0, 0, 0, -1)) for day in (20, 21, 22)}
        rows = [('claude-code', 'opus', at[22], 'default', 100), ('claude-code', 'opus', at[22] + 60, 'default', 50), ('codex', 'gpt', at[22], 'default', 400),
                ('codex', 'gpt', at[21], 'default', 7), ('codex', 'gpt', at[20], 'default', 1000), ('codex', 'gpt', at[22], 'client', 9)]
        columns = ('client', 'id', 'at', 'conversation', 'model', 'prompt', 'single', 'workspace', 'noted_at', *usage_store.COUNTS)
        with usage_store.writing() as conn:
            present = [row['name'] for row in fetch(conn, "SELECT name FROM pragma_table_info('increments')")]
            columns = [name for name in columns if name in present]
            for n, (client, model, when, workspace, tokens) in enumerate(rows):
                given = {'client': client, 'id': f'u{n}', 'at': when, 'conversation': 'c', 'model': model, 'prompt': tokens, 'single': 1,
                         'workspace': workspace, 'noted_at': when, **dict.fromkeys(usage_store.COUNTS, 0), 'output': tokens}
                conn.execute(f"INSERT INTO increments ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", [given[name] for name in columns])
        found = usage_report.by_day('default', 2, at[22] + 120)
        self.assertEqual([(day['date'], [(part['client'], part['model'], part['tokens']) for part in day['used']]) for day in found['dates']],
                         [('2026-12-22', [('codex', 'gpt', 400), ('claude-code', 'opus', 150)]), ('2026-12-21', [('codex', 'gpt', 7)])])
        self.assertEqual(found['tokens'], 557)


class AttributionTests(TaskCase):
    def test_a_session_that_changed_tasks_gives_each_what_it_used_while_it_held_it(self):
        one, two = self.task('One'), self.task('Two')
        _, path = self.claude('c1', FOLDER, self.replies((100, 10), (80, 100), (75, 200), (50, 300), (30, 1000), (5, 20)))
        self.sub(path, 'a1', [answer(self.ago(78), 's1', usage=used(50)), answer(self.ago(28), 's2', usage=used(60))])
        self.claim(one, 'c1', 90)
        self.release(one, 40)
        self.claim(two, 'c1', 35)
        self.move(two, 'review', 'c1', 10)
        self.meter()
        self.assertEqual(self.given(), [
            (10, None, None, 'no_task'), (100, one, 'work', None), (50, one, 'work', None), (200, one, 'work', None), (300, one, 'work', None),
            (1000, two, 'work', None), (60, two, 'work', None), (20, None, None, 'no_task')])
        report = self.adds_up(1740)
        self.assertEqual([(part['id'], part['tokens']) for part in report['tasks']], [(two, 1060), (one, 650)])
        self.assertEqual(report['unassigned'][0]['why'], 'no_task')

    def test_two_tasks_held_at_once_leave_the_use_unassigned(self):
        one, two = self.task('One'), self.task('Two')
        self.claude('c1', FOLDER, self.replies((80, 100), (60, 200)))
        self.claim(one, 'c1', 90)
        self.claim(two, 'c1', 70)
        self.meter()
        self.assertEqual(self.given(), [(100, one, 'work', None), (200, None, None, 'several_tasks')])
        self.adds_up(300)

    def test_work_review_and_rework_are_told_apart(self):
        task = self.task()
        self.claude('worker', FOLDER, self.replies((95, 100), (45, 400)))
        self.claude('checker', FOLDER, self.replies((65, 30), (58, 40), name='r'))
        self.claim(task, 'worker', 100)
        self.move(task, 'review', 'worker', 80)
        self.claim(task, 'checker', 70)
        self.move(task, 'ready', 'checker', 60)      # still held: what it writes next is of the review
        self.release(task, 55)
        self.claim(task, 'worker', 50)
        self.meter()
        self.assertEqual(self.given(), [(100, task, 'work', None), (30, task, 'review', None), (40, task, 'review', None), (400, task, 'rework', None)])
        report = usage_report.of_task(task, now=self.now)
        self.assertEqual({part['role']: part['tokens'] for part in report['roles']}, {'work': 100, 'rework': 400, 'review': 70})
        self.assertEqual((report['tokens'], report['missing'], report['stale']), (570, [], False))

    def test_a_dispatched_run_covers_its_whole_session_whatever_the_client_calls_it(self):
        task = self.task()
        with patch.dict('os.environ', {'IMPRINT_DISPATCH_RUN': 'r1'}):
            sid, _ = self.codex('t1')
        agent_activity._write('UPDATE agent_sessions SET started_at = ? WHERE id = ?', (self.ago(1), sid))
        self.run_of('r1', task, 'work', 2, client='codex', conversation='another-id')
        cards = {card['id']: card for card in agents_live.live(self.now)['agents']}
        self.meter()
        cards = {card['id']: card for card in agents_live.live(self.now)['agents']}
        self.assertEqual(cards[sid]['parent'], {'state': 'dispatcher', 'run': 'r1'})
        self.assertEqual(self.given(), [(110, task, 'work', None)])

    def test_a_run_whose_client_took_over_its_claim_is_known_by_that(self):
        task = self.task()
        self.run_of('r1', task, 'work', 60, 20, client='grok', outcome='failed')
        self.claude('c9', FOLDER, self.replies((55, 100), (45, 200), (10, 7)))
        token = self.claim(task, None, 60, session='dispatched:r1')
        self.claim(task, 'c9', 50, token=token)
        self.meter()
        # What it used before it called Istaryo is the run's too; what came after the run is not.
        self.assertEqual([row[:3] for row in self.given()], [(100, task, 'work'), (200, task, 'work'), (7, task, 'work')])
        report = usage_report.of_task(task, now=self.now)
        self.assertEqual((report['roles'][0]['tokens'], report['roles'][0]['failed']), (307, 300))

    def test_failed_attempts_and_returned_work_count_apart(self):
        task = self.task()
        self.claude('c1', FOLDER, self.replies((95, 100)))
        self.claude('c2', FOLDER, self.replies((75, 200), name='n'))
        self.claude('c3', FOLDER, self.replies((55, 30), name='o'))
        self.claude('c4', FOLDER, self.replies((35, 500), name='p'))
        self.run_of('r1', task, 'work', 100, 90, conversation='c1', outcome='failed')
        self.run_of('r2', task, 'work', 80, 70, conversation='c2')
        self.run_of('r3', task, 'review', 60, 50, conversation='c3', outcome='returned')
        self.run_of('r4', task, 'work', 40, 30, conversation='c4')
        self.claim(task, 'c2', 80)
        self.move(task, 'review', 'c2', 70)
        self.claim(task, 'c3', 60)
        self.move(task, 'ready', 'c3', 50)
        self.meter()
        roles = {part['role']: (part['tokens'], part['failed']) for part in usage_report.of_task(task, now=self.now)['roles']}
        self.assertEqual(roles, {'work': (300, 100), 'review': (30, 0), 'rework': (500, 0)})

    def test_the_review_of_a_whole_feature_belongs_to_the_feature(self):
        with self.then(600):
            feature = tasks.create('Checkout', project='shop', kind='feature', workspace='default')['id']
        task = self.task(feature=feature)
        self.claude('c1', FOLDER, self.replies((50, 100)))
        self.claude('c2', FOLDER, self.replies((40, 900), name='n'))
        self.claim(task, 'c1', 55)
        self.run_of('r1', task, 'review', 45, 35, conversation='c2', outcome='passed',
                    refs=json.dumps({'combined': {'feature': feature, 'project': 'shop'}}))
        self.meter()
        self.assertEqual(self.given(), [(100, task, 'work', None), (900, feature, 'review', None)])
        self.assertEqual(usage_report.of_task(task, now=self.now)['tokens'], 100)
        whole = usage_report.of_task(feature, now=self.now)
        self.assertEqual((whole['tokens'], [(part['id'], part['tokens']) for part in whole['tasks']]), (1000, [(task, 100)]))
        self.assertEqual({part['role']: part['tokens'] for part in whole['roles']}, {'work': 100, 'review': 900})

    def test_a_server_with_several_conversations_does_not_say_whose_claim_it_made(self):
        task = self.task()
        sid = self.session('opencode', FOLDER)
        self.claude('c1', FOLDER, self.replies((40, 100)))
        self.claude('c2', FOLDER, self.replies((40, 200), name='n'))
        self.claim(task, None, 50, session=f'process:{sid}')
        self.meter()
        served = "INSERT INTO served (session, client, conversation) VALUES (?, 'claude-code', ?)"
        with usage_store.writing() as conn:
            conn.execute('UPDATE increments SET why = NULL, workspace = NULL')
            conn.execute(served, (sid, 'c1'))
        task_usage.assign(self.now)
        self.assertEqual(self.given(), [(100, task, 'work', None), (200, None, None, 'no_task')])
        with usage_store.writing() as conn:
            conn.execute(served, (sid, 'c2'))
            conn.execute('UPDATE increments SET task = NULL, why = NULL')
        task_usage.assign(self.now)
        self.assertEqual({row[3] for row in self.given()}, {'shared_session'})
        self.adds_up(300)

    def test_a_sub_agent_of_an_unknown_session_belongs_to_no_task(self):
        task = self.task()
        self.codex('t1')
        self.claim(task, 't1', 5, client='codex')
        self.rollout('t2', {'cwd': FOLDER, 'source': {'subagent': {'other': 'review'}}}, [token_count(self.ago(0.5), 50, 0, 5, 50)])
        self.meter()
        self.assertEqual(sorted(self.given(), key=str), [(110, task, 'work', None), (55, None, None, 'unknown_parent')])

    def test_repeated_lines_a_reset_and_a_reconnect_count_once(self):
        task = self.task()
        self.claim(task, 't1', 30, client='codex')
        first, path = self.codex('t1')
        counts = [token_count(self.ago(20), 100, 40, 10, 100), token_count(self.ago(19), 100, 40, 10, 100),   # written twice
                  token_count(self.ago(15), 260, 100, 30, 160),
                  token_count(self.ago(10), 80, 0, 5, 80),                                                     # begins again
                  token_count(self.ago(5), 200, 80, 15, 120)]
        begun = counts[3]['payload']['info']
        begun['last_token_usage'] = begun['total_token_usage']
        with open(path, 'a', encoding='utf-8') as file:
            file.write(''.join(json.dumps(record) + '\n' for record in counts[:3]))
        self.meter()
        self.assertEqual(sum(row[0] for row in self.given()), 290)
        self.end(first, self.ago(12))
        self.session('codex', FOLDER, board='conversation:t1')   # the client came back
        with open(path, 'a', encoding='utf-8') as file:
            file.write(''.join(json.dumps(record) + '\n' for record in counts[3:]))
        self.meter()
        self.meter()
        self.assertEqual(sum(row[0] for row in self.given()), 290 + 215)
        self.assertEqual(self.adds_up(505)['assigned']['tokens'], 505)

    def test_each_day_and_each_workspace_has_its_own(self):
        config.register_workspace('other')
        midnight = time.mktime(date.fromtimestamp(self.now).timetuple())
        self.claude('c1', FOLDER, [prompt('Go', midnight - 120), answer(midnight - 60, 'm1', usage=used(100)), answer(midnight, 'm2', usage=used(20))])
        self.claude('c2', '/home/u/code/site', self.replies((0, 7), name='n'), workspace='other')
        here = self.task()
        self.meter()
        self.adds_up(20, days=1)
        self.adds_up(120, days=2)
        report = self.adds_up(7, workspace='other')
        self.assertEqual(report['tasks'], [])
        self.assertIsNone(usage_report.of_task(here, now=self.now)['tokens'])
        with self.assertRaises(LookupError):
            usage_report.of_task(here, 'other', now=self.now)


class MissingTests(TaskCase):
    def test_a_client_without_token_records_is_missing_and_not_zero(self):
        task = self.task()
        self.run_of('r1', task, 'work', 90, 60, client='cursor')
        self.run_of('r2', task, 'review', 50, 40, client='codex', outcome='passed')
        self.run_of('r3', task, 'review', 30, client='codex')
        self.run_of('r4', task, 'work', 25, 24, outcome='refused')   # started no agent
        self.meter()
        report = usage_report.of_task(task, now=self.now)
        self.assertIsNone(report['tokens'])
        self.assertEqual([(part['role'], part['tokens']) for part in report['roles']], [('work', None), ('review', None)])
        self.assertEqual({(item['role'], item['client'], item['why'], item['count']) for item in report['missing']},
                         {('work', 'cursor', 'not_reported', 1), ('review', 'codex', 'not_found', 1), ('review', 'codex', 'running', 1)})

    def test_claims_without_a_record_and_on_another_device_are_named(self):
        task = self.task()
        self.claim(task, 'gone', 60, client='codex')
        self.release(task, 50)
        self.claim(task, 'blink', 49.5)
        self.release(task, 49)               # too short to have used anything
        with patch.object(actors, '_device', return_value='device-b'):
            self.claim(task, 'far', 40)
        self.meter()
        report = usage_report.of_task(task, now=self.now)
        self.assertEqual([(item['client'], item['why']) for item in report['missing']], [('codex', 'not_found')])
        self.assertEqual(report['elsewhere'], 1)

    def test_a_report_says_when_it_was_counted(self):
        task = self.task()
        report = usage_report.of_task(task, now=self.now)
        self.assertEqual((report['counted_at'], report['stale'], report['tokens'], report['roles']), (None, True, None, []))
        self.meter()
        self.assertEqual(usage_report.of_task(task, now=self.now)['stale'], False)
        self.assertTrue(usage_report.of_task(task, now=self.now + 301)['stale'])

    def test_the_dashboard_reads_both_reports(self):
        from imprint.usage_api import router
        app = FastAPI()
        app.include_router(router)
        api = TestClient(app)
        task = self.task()
        self.claude('c1', FOLDER, self.replies((40, 100)))
        self.claim(task, 'c1', 50)
        self.meter()
        self.assertEqual(api.get(f'/api/tasks/{task}/usage').json()['roles'][0]['tokens'], 100)
        self.assertEqual(api.get('/api/agents/usage').json()['tasks'][0]['id'], task)
        self.assertEqual(api.get('/api/tasks/T-zzzzz/usage').status_code, 404)
