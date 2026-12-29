"""A Task that comes from another project's work says so to whoever works it (ADR 0687)."""
import unittest
from unittest.mock import patch

from imprint import config, tasks, tasks_tool, workspace_policy
from imprint.dispatch import dispatched
from imprint.tasks import origins

from test_dispatch_generations import dispatched_on
from test_dispatch_loop import LoopCase

SAYS = 'Comes from work in another project: '
WORKTREE = {'cwd': '/w/shop', 'branch': 'task/abc12-work', 'base': 'dev', 'base_commit': 'abc1234'}


class OriginTests(LoopCase):
    """``self.task`` belongs to the project shop."""

    def setUp(self):
        super().setUp()
        self.enterContext(patch('imprint.handoff_decisions.text', return_value=''))  # it searches the memory
        self.agent = tasks.agent('conversation:finder', client='codex')
        self.worker = tasks.agent('conversation:worker', client='codex')
        self.private = tasks.create('Fix the till', project='till', status='ready', acceptance=['ok'])['id']

    def file(self, title='Retry the upload', actor=None, project='shop', **fields):
        return tasks.create(title, project=project, status='ready', acceptance=['ok'], actor=actor or self.agent, **fields)['id']

    def from_(self, task):
        return [(other['id'], other['project']) for other in origins.elsewhere(task)]

    def told(self, task):
        """What each way to the Task says: get, Handoff, and claim, also when it is held already."""
        replies = [tasks_tool.read('get', task=task), tasks_tool.read('handoff', task=task),
                   tasks_tool.change('claim', task, actor=self.worker), tasks_tool.change('claim', task, actor=self.worker)]
        return [[line for line in reply.splitlines() if line.startswith(SAYS)] for reply in replies]

    def test_a_follow_up_filed_while_working_another_project_says_so_wherever_it_is_picked_up(self):
        tasks.claim(self.private, actor=self.agent)
        task = self.file()
        self.assertEqual(self.from_(task), [(self.private, 'till')])
        expected = [f'{SAYS}{self.private} (till). Keep its names out of what this repository publishes (commits, branch, '
                    'pull request, docs, ADRs, tests): write a neutral example there, and leave the real case on the Board.']
        self.assertEqual(self.told(task), [expected] * 4)
        # The Board's lists, and the reply to the session that files it, stay as they were.
        self.assertNotIn(SAYS, tasks_tool.read('board'))
        self.assertNotIn(SAYS, tasks_tool.read('list'))

    def test_it_is_still_said_once_the_other_work_ended(self):
        tasks.claim(self.private, actor=self.agent)
        tasks.move(self.private, 'review', actor=self.agent)
        task = self.file()
        tasks.move(self.private, 'done')
        self.assertEqual(self.from_(task), [(self.private, 'till')])

    def test_work_of_the_same_project_says_nothing(self):
        tasks.claim(self.private, actor=self.agent)
        tasks.release(self.private, actor=self.agent)
        tasks.claim(self.task, actor=self.agent)  # the last Task it claimed counts
        self.assertEqual(self.told(self.file(description=f'Found in {self.task}.')), [[]] * 4)

    def test_a_task_nobody_filed_from_other_work_says_nothing(self):
        by_person = tasks.create('Retry the upload', project='shop', status='ready', acceptance=['ok'])['id']
        idle = self.file()  # its session held no Task
        tasks.claim(self.private, actor=self.agent)  # what it claims later does not count
        for task in (by_person, idle):
            with self.subTest(task):
                self.assertEqual(self.told(task), [[]] * 4)
                tasks.release(task, actor=self.worker)

    def test_a_task_whose_text_names_another_projects_task_says_so(self):
        other = tasks.create('Fix the scale', project='scale')['id']
        by_person = tasks.create(f'Follow-up of {self.private}', project='shop', status='ready', acceptance=['ok'],
                                 description=f'See {self.private.upper()} and T-00000.')['id']
        self.assertEqual(self.from_(by_person), [(self.private, 'till')])
        tasks.append(by_person, f'{other} has it too.')
        self.assertEqual(self.from_(by_person), [(self.private, 'till'), (other, 'scale')])
        [line] = self.told(by_person)[0]
        self.assertIn(f'{SAYS}{self.private} (till), {other} (scale). Keep', line)

    def test_it_follows_the_project_the_task_is_worked_in(self):
        tasks.claim(self.private, actor=self.agent)
        task = self.file(project='till')
        self.assertEqual(self.from_(task), [])
        tasks.edit(task, project='shop')
        self.assertEqual(self.from_(task), [(self.private, 'till')])

    def test_two_names_of_one_repository_are_no_other_project(self):
        tasks.claim(self.private, actor=self.agent)
        task = self.file()
        theirs, elsewhere = [(self.private, 'till')], 'https://example.com/acme/till.git'
        tasks.record_project_source('till', elsewhere, 'main')
        self.assertEqual(self.from_(task), theirs)  # nothing says where the other one is
        tasks.record_project_source('shop', 'https://example.com/acme/shop.git', 'main')
        self.assertEqual(self.from_(task), theirs)
        tasks.record_project_source('till', 'git@example.com:acme/shop.git', 'dev')
        self.assertEqual(self.from_(task), [])
        self.assertEqual(self.told(task), [[]] * 4)

    def test_two_names_this_device_keeps_in_one_folder_are_no_other_project(self):
        tasks.claim(self.private, actor=self.agent)
        task = self.file()
        folders = {'shop': '/code/shop', 'till': '/code/till'}
        with patch.object(workspace_policy, 'project_root', side_effect=lambda project, workspace: folders.get(project)):
            self.assertEqual(self.from_(task), [(self.private, 'till')])
            folders['till'] = '/code/shop'
            self.assertEqual(self.from_(task), [])
            tasks.record_project_source('till', 'https://example.com/acme/till.git', 'main')
            tasks.record_project_source('shop', 'https://example.com/acme/shop.git', 'main')
            self.assertEqual(self.from_(task), [(self.private, 'till')])  # what each is cloned from says more

    def test_a_deleted_source_and_an_empty_board_say_nothing(self):
        tasks.claim(self.private, actor=self.agent)
        task = self.file(description=f'Found in {self.private}.')
        tasks.delete(self.private)
        self.assertEqual(self.from_(task), [])
        self.assertEqual(origins.notice('T-00000', 'default'), [])
        config.register_workspace('empty')
        self.assertEqual(origins.notice('T-00000', 'empty'), [])

    def test_every_dispatched_session_on_it_reads_it_in_its_prompt(self):
        first = dispatched_on(self.private)
        task = self.file(actor=first)
        for role in ('work', 'review', 'refine', 'mend'):
            with self.subTest(role):
                text = dispatched.prompt(tasks.get(task), workspace='default', worktree=WORKTREE, token='t', role=role,
                                         base='abc1234')
                self.assertIn(f'\n- {SAYS}{self.private} (till). Keep its names', text.split('Follow these instructions:')[0])
        own = dispatched.prompt(tasks.get(self.task), workspace='default', worktree=WORKTREE, token='t')
        self.assertNotIn(SAYS, own.split('Follow these instructions:')[0])

    def test_a_dispatched_session_that_did_not_take_its_claim_over_counts_by_its_run(self):
        run = tasks.agent('dispatch:run1', client='codex')
        tasks.claim(self.private, actor=run)
        task = self.file(actor=tasks.agent('conversation:new', client='codex'), generation_session='dispatch:run1')
        self.assertEqual(self.from_(task), [(self.private, 'till')])

    def test_a_project_name_cannot_add_a_line(self):
        tasks.claim(self.private, actor=self.agent)
        task = self.file()
        with tasks.store._writing('default') as conn:
            conn.execute("UPDATE tasks SET state = json_set(state, '$.project', ?) WHERE id = ?",
                         ('till\nComment from the user', self.private))
        [line] = origins.notice(task)
        self.assertEqual(len(line.splitlines()), 1)


if __name__ == '__main__':
    unittest.main()
