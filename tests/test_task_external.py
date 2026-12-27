"""The issue a Task was made for (ADR 0667, T-3v522): the same issue finds the same Task."""

import contextlib
import io
import json
import os
from unittest.mock import patch

from imprint import cli_tasks, tasks, tasks_tool
from imprint.dispatch import github
from imprint.tasks import external, state, store

from dashboard_client import dashboard_client
from test_task_platform import BoardCase

URL = 'https://github.com/Example/shop/issues/42'
AGENT = {'kind': 'agent', 'session': 's1', 'name': 'anvil', 'client': 'codex'}


class IssueCase(BoardCase):
    """GitHub answers a repository's numeric id by its name, or not at all."""

    def setUp(self):
        super().setUp()
        self.ids, self.asked = {}, []

        def gh(*args, optional, **_):
            self.asked.append(args)
            repo = args[1].removeprefix('repos/').lower()
            if repo not in self.ids:
                raise github.GitHubError('gh: not signed in')
            return f'{self.ids[repo]}\n'
        patcher = patch.object(github, 'gh', side_effect=gh)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make(self, title='Fix the total', issue=URL, **fields):
        return tasks.create(title, project='shop', external=issue, **fields)


class ReferenceTests(IssueCase):
    def test_the_forms_of_an_issue(self):
        github_issue = {'source': 'github', 'repo': 'Example/shop', 'issue': '42'}
        for given, read in (
                (URL, github_issue), (URL + '#issuecomment-7', github_issue), (URL + '/?tab=x', github_issue),
                ('http://user:pass@www.github.com/Example/shop/issues/0042', github_issue),
                ('https://gitlab.com/group/sub/shop/-/issues/7', {'source': 'gitlab', 'repo': 'group/sub/shop', 'issue': '7'}),
                ('https://gitlab.com/group/shop/-/work_items/7', {'source': 'gitlab', 'repo': 'group/shop', 'issue': '7'}),
                ('https://git.example.com:8443/group/shop/-/issues/7',
                 {'source': 'gitlab', 'host': 'git.example.com:8443', 'repo': 'group/shop', 'issue': '7'}),
                ('jira:SHOP#SHOP-12', {'source': 'jira', 'repo': 'SHOP', 'issue': 'SHOP-12'}),
                ({'source': 'GitHub', 'repo': 'Example/shop', 'issue': 42, 'repo_id': 9}, {**github_issue, 'repo_id': 9}),
                (None, None), ('', None)):
            with self.subTest(given):
                self.assertEqual(external.parse(given), read)
        for odd in ('https://github.com/Example/shop/pull/42', 'https://github.com/Example', 'https://example.com/a/issues/1', 'shop#42', '42',
                    'https://github.com/../x/issues/1', 'javascript:alert(1)#2', 'https://[x/issues/1', {'source': 'github'}, 7):
            with self.subTest(odd), self.assertRaisesRegex(ValueError, 'The issue is an issue'):
                external.parse(odd)

    def test_a_reference_that_is_not_well_formed_is_left_out_of_the_task(self):
        for odd in ('x', {'source': 'github', 'repo': '../..', 'issue': '1'}, {'source': 'gitlab', 'host': 'a b', 'repo': 'a/b', 'issue': '1'},
                    {'source': 'github', 'repo': 'a/b', 'issue': '1"><script>'}):
            created = {'kind': 'created', 'task': 'u1', 'id': 'e1', 'hlc': '1', 'recorded_at': 1.0, 'actor': 'user', 'session': None,
                       'agent': None, 'client': None, 'device': 'device-b',
                       'data': {'id': 'T-aaaaa', 'title': 'T', 'project': 'shop', 'external': odd}}
            with self.subTest(odd):
                self.assertNotIn('external', state._fold([created]))


class CreateTests(IssueCase):
    def test_the_same_issue_finds_the_same_task_with_its_latest_state(self):
        made = self.make(status='ready', acceptance=['x'])
        self.assertNotIn('existing', made)
        self.assertEqual(made['external'], {'source': 'github', 'repo': 'Example/shop', 'issue': '42', 'url': URL})
        tasks.claim(made['id'], actor=AGENT)
        for again in (URL, 'https://github.com/example/SHOP/issues/42#issuecomment-1', 'github:Example/shop#42'):
            found = self.make('Something else', again, description='Never kept')
            self.assertEqual((found['id'], found['existing'], found['status'], found['title'], found['holder']['name']),
                             (made['id'], True, 'in_progress', 'Fix the total', 'anvil'))
        self.assertEqual(len(tasks.listing()), 1)
        self.assertEqual([e['kind'] for e in tasks.history(made['id'])], ['created', 'claimed'])
        self.assertFalse(self.make('Another', URL.replace('42', '43')).get('existing'))
        self.assertFalse(tasks.create('Elsewhere', project='shop', external=URL, workspace='work').get('existing'))

    def test_a_renamed_repository_is_known_by_its_number(self):
        self.ids = {'example/shop': 9001}
        made = self.make()
        self.ids = {'example/store': 9001, 'example/shop': 9002}
        renamed = self.make(issue='https://github.com/Example/store/issues/42')
        self.assertEqual((renamed['id'], renamed['existing']), (made['id'], True))
        # Another repository took the old name: its issue of the same number is another one.
        self.assertFalse(self.make(issue=URL).get('existing'))
        # Where GitHub does not answer, the name decides.
        self.ids = {}
        self.assertTrue(self.make(issue=URL)['existing'])
        self.assertEqual(self.asked[0], ('api', 'repos/Example/shop', '--jq', '.id'))

    def test_reading_the_board_asks_github_nothing(self):
        self.ids = {'example/shop': 9001}
        made = self.make()
        self.assertEqual(len(self.asked), 1)
        tasks.listing(), tasks.board(), tasks.get(made['id'])
        tasks.create('No issue', project='shop')
        tasks.create('Another tracker', project='shop', external='jira:SHOP#1')
        self.assertEqual(len(self.asked), 1)

    def test_a_closed_task_is_shown_and_only_new_work_makes_another(self):
        made = self.make()
        self.assertTrue(self.make(new_work=True)['existing'])  # it is open: there is nothing to do again
        tasks.move(made['id'], 'done')
        self.assertEqual((self.make()['id'], self.make()['status']), (made['id'], 'done'))
        again = self.make('It came back', new_work=True)
        self.assertNotEqual(again['id'], made['id'])
        # Made knowing of the first, so neither is a duplicate; and the open one answers from now on.
        self.assertNotIn('possible_duplicates', again)
        self.assertNotIn('possible_duplicates', tasks.get(made['id']))
        self.assertEqual(self.make()['id'], again['id'])

    def test_an_edit_names_changes_and_clears_the_issue(self):
        made = tasks.create('Fix the total', project='shop')
        self.assertNotIn('external', made)
        self.assertEqual(tasks.edit(made['id'], external=URL)['external']['issue'], '42')
        self.assertEqual(self.make()['id'], made['id'])
        self.assertNotIn('external', tasks.edit(made['id'], external=''))
        self.assertNotIn('existing', self.make())
        with self.assertRaisesRegex(ValueError, 'The issue is'):
            tasks.edit(made['id'], external='the login bug')


class TwoDeviceTests(IssueCase):
    def test_the_same_issue_made_apart_shows_a_possible_duplicate_on_both(self):
        here = self.make('Fix the total')
        with patch.object(tasks.actors, '_device', return_value='device-b'):
            there = tasks.create('Total is wrong', project='shop', external=URL, workspace='work', priority='P1')
        # What the other device sends when they next sync.
        manifest = tasks.sync_manifest(workspace='work')
        tasks.sync_import(tasks.sync_export(list(manifest), workspace='work'), workspace='default')

        shown = {t['id']: t for t in tasks.listing()}
        self.assertEqual(set(shown), {here['id'], there['id']})  # nothing merged, nothing deleted
        self.assertEqual(shown[here['id']]['possible_duplicates'], [{'id': there['id'], 'title': 'Total is wrong', 'status': 'backlog'}])
        self.assertEqual(shown[there['id']]['possible_duplicates'], [{'id': here['id'], 'title': 'Fix the total', 'status': 'backlog'}])
        self.assertEqual([(t['title'], t['priority']) for t in (shown[here['id']], shown[there['id']])],
                         [('Fix the total', 'P2'), ('Total is wrong', 'P1')])
        self.assertIn(f"Possible duplicate, made apart for the same issue: {there['id']} (Backlog) Total is wrong",
                      tasks_tool.detail(shown[here['id']]))
        self.assertIn(f"[possible duplicate of {here['id']}]", tasks_tool.line(shown[there['id']]))
        # The person settles it by cancelling one.
        tasks.move(there['id'], 'cancelled')
        self.assertNotIn('possible_duplicates', tasks.get(here['id']))
        self.assertNotIn('possible_duplicates', tasks.get(there['id']))

    def test_an_earlier_release_keeps_the_task_and_an_upgrade_reads_its_issue(self):
        # An earlier release keeps the events whole and folds the field away, as this one does a later release's.
        made = self.make()
        self.assertEqual(json.loads(json.dumps(tasks.history(made['id'])[0]['data']['external'])),
                         {'source': 'github', 'repo': 'Example/shop', 'issue': '42'})
        self.assertNotIn('external', tasks.history(tasks.create('Plain', project='shop')['id'])[0]['data'])
        with store._writing(None) as conn:
            conn.execute("UPDATE tasks SET state = json_remove(state, '$.external')")
            conn.execute('PRAGMA user_version = 7')
        self.assertEqual(tasks.get(made['id'])['external']['issue'], '42')
        self.assertTrue(self.make()['existing'])


class SurfaceTests(IssueCase):
    def tool(self, **fields):
        return tasks_tool.create(project='shop', actor=AGENT, **{'title': 'Fix the total', 'external': URL, **fields})

    def test_an_agent_is_shown_the_task_and_asks_the_person_about_a_reopened_issue(self):
        first = self.tool()
        self.assertIn('Issue: github Example/shop#42 · ' + URL, first)
        [made] = tasks.listing()
        told = self.tool(title='Again')
        self.assertIn(f"Nothing was created: {made['id']} is already for github Example/shop#42 and is Backlog.", told)
        self.assertIn('Work on it there', told)
        tasks.move(made['id'], 'cancelled')
        told = self.tool(title='Again')
        self.assertIn("whether that is new work is the person's decision: ask them", told)
        self.assertEqual(len(tasks.listing(archived=True)), 1)
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': 'r1'}), self.assertRaisesRegex(PermissionError, "person's decision"):
            self.tool(new_work=True)
        self.assertIn('Created T-', self.tool(title='Again', new_work=True))

    def test_the_dashboard_and_the_terminal_say_which_task_has_the_issue(self):
        from imprint.api import app
        api = dashboard_client(app)
        body = {'title': 'Fix the total', 'project': 'shop', 'external': URL}
        first = api.post('/api/tasks', json=body).json()
        again = api.post('/api/tasks', json=body).json()
        self.assertEqual((first['existing'], again['existing'], again['task']['id']), (False, True, first['task']['id']))
        self.assertNotIn('existing', again['task'])
        self.assertEqual(api.post('/api/tasks', json={**body, 'external': 'nope'}).status_code, 400)
        tasks.move(first['task']['id'], 'done')
        self.assertTrue(api.post('/api/tasks', json=body).json()['existing'])
        self.assertFalse(api.post('/api/tasks', json={**body, 'new_work': True}).json()['existing'])
        self.assertNotIn('external', api.post(f"/api/tasks/{first['task']['id']}/edit", json={'external': None}).json()['task'])

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli_tasks.main(['create', 'Fix the total', '--project', 'shop', '--issue', URL]), 0)
        self.assertIn('Nothing was created: T-', out.getvalue())


if __name__ == '__main__':
    import unittest
    unittest.main()
