"""The Decisions page: what the person decided, why, and what was learned from it (ADR 0703)."""
import json
import os
from unittest.mock import patch

from fastapi.testclient import TestClient

from imprint import config, core_memories, decision_diary, decision_records, organize, person_decisions
from imprint import permission_prompts as pp, tasks
from imprint.api import app
from imprint.tasks import decided, questions, settlements

from dashboard_client import dashboard_client
from test_decision_records import MANAGER, SITE, WORKER, Answers, LearnCase
from test_mend_settled import MENDING, SettledCase
from test_permission_prompts import GITHUB_TOKEN, bash_payload

FORMAT = 'Which format should old exports keep?'


class DiaryCase(LearnCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=str(self.data)))
        self.client = dashboard_client(app)

    def keep(self, at, decision='allow', **payload):
        """A decision kept at ``at``, straight into the store; its id."""
        record = pp.describe(bash_payload(**payload))
        person_decisions.keep(self.data, record, {'decision': decision}, at)
        return record['id']

    def page(self, **params):
        answer = self.client.get('/api/agents/decisions', params=params)
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def ids(self, **params):
        return [entry['id'] for entry in self.page(**params)['entries']]

    def explain(self, decision, why):
        return self.client.put(f'/api/agents/decisions/{decision}/why', json={'why': why})

    def board_answer(self, **answer):
        """The person's answer to a Question on the Board; the Task and the decision's id."""
        task = self.ask()
        return task, tasks.answer(task, workspace='default', **answer)['question']


class PageTests(DiaryCase):
    def test_answers_to_prompts_and_decisions_on_the_board_are_in_one_list(self):
        request = self.command('npm install left-pad', 'deny', 'use pnpm here')
        question = self.question(chosen=[1])
        task, board = self.board_answer(option='Keep the old format')
        # What Istaryo assumed is not theirs, on a Task where they answered something else too.
        tasks.claim(task, actor=WORKER, workspace='default')
        tasks.block(task, 'Which cache?', options=['Memory', 'Disk'], recommendation='Disk', category='decision', actor=WORKER,
                    workspace='default')
        self.assertEqual(questions.assume_due('default', hours=1, now=4_000_000_000), [task])
        page = self.page()
        self.assertEqual([entry['id'] for entry in page['entries']], [board, question, request])
        self.assertEqual((page['total'], page['next'], page['projects']), (3, None, ['shop']))
        on_board, chosen, refused = page['entries']
        self.assertEqual((on_board['source'], on_board['task'], on_board['workspace'], on_board['against']),
                         ('board', {'id': task, 'title': 'Change the export format'}, 'default', True))
        self.assertEqual(on_board['questions'], [{
            'question': FORMAT, 'options': [{'label': 'Keep the old format', 'detail': ''}, {'label': 'Migrate on read', 'detail': ''}],
            'recommended': [1], 'chose': [0], 'said': '', 'mend': None}])
        self.assertEqual((chosen['source'], chosen['outcome'], chosen['against']), ('question', 'answer', True))
        [asked] = chosen['questions']
        self.assertEqual((asked['question'], [option['label'] for option in asked['options']], asked['recommended'], asked['chose']),
                         (MANAGER, ['npm', 'pnpm', 'yarn'], [0], [1]))
        self.assertEqual({key: refused[key] for key in ('source', 'outcome', 'command', 'why', 'why_at', 'client', 'project', 'answered_in')},
                         {'source': 'request', 'outcome': 'deny', 'command': 'npm install left-pad', 'why': 'use pnpm here',
                          'why_at': None, 'client': 'claude-code', 'project': 'shop', 'answered_in': 'istaryo'})
        self.assertNotIn('cwd', refused)

    def test_an_answer_in_their_own_words_and_a_declined_question(self):
        self.question(text='We use pnpm everywhere')
        payload = {**bash_payload(), 'tool_name': 'AskUserQuestion', 'permission_suggestions': [], 'tool_input': {'questions': [
            {'question': MANAGER, 'options': [{'label': 'npm (Recommended)'}, {'label': 'pnpm'}]}]}}
        self.answer(payload, {'decision': 'deny'})
        _, board = self.board_answer(text='Neither, drop old exports')
        on_board, declined, typed = self.page()['entries']
        self.assertEqual((on_board['id'], on_board['questions'][0]['chose'], on_board['questions'][0]['said'], on_board['against']),
                         (board, [], 'Neither, drop old exports', False))
        self.assertEqual((declined['source'], declined['outcome'], declined['questions'][0]['question'], declined['questions'][0]['chose']),
                         ('question', 'deny', MANAGER, []))
        self.assertEqual((typed['questions'][0]['said'], typed['routine']), ('We use pnpm everywhere', False))

    def test_each_of_several_decided_at_one_moment_is_on_one_page_once(self):
        kept = [self.keep(at, 'deny') for at in (4.0, 5.0, 5.0, 5.0, 5.0, 6.0)]
        _, board = self.board_answer(option='Migrate on read')
        with patch.object(decision_diary, '_from_board', return_value=[
                {**entry, 'at': 5.0} for entry in decision_diary._from_board('default')]):
            with patch.object(config, 'get_known_workspaces', return_value=['default']):
                everything = self.ids()
                self.assertEqual(sorted(everything), sorted([*kept, board]))
                for lines in (1, 2, 3, 4):
                    with self.subTest(lines=lines), patch.object(decision_diary, 'LINES', lines):
                        read, before = [], ''
                        while before is not None:
                            page = self.page(before=before)
                            self.assertLessEqual(len(page['entries']), lines)
                            read, before = read + [entry['id'] for entry in page['entries']], page['next']
                        self.assertEqual(read, everything)
                # The last one read was deleted meanwhile: the page after it is the same.
                with patch.object(decision_diary, 'LINES', 3):
                    first = self.page()
                    self.client.delete(f"/api/agents/decisions/{first['entries'][-1]['id']}")
                    self.assertEqual(self.ids(before=first['next']), everything[3:6])
        self.assertEqual(self.client.get('/api/agents/decisions?before=yesterday').status_code, 400)

    def test_routine_allows_in_a_row_are_one_line_of_a_page(self):
        for at in range(1, 8):
            self.keep(float(at), command=f'echo {at}')
        denied = [self.keep(float(at), 'deny', command=f'rm {at}') for at in (10, 11)]
        with patch.object(decision_diary, 'LINES', 3):
            page = self.page()
        self.assertEqual((len(page['entries']), page['next']), (9, None))
        self.assertEqual([entry['id'] for entry in page['entries'] if not entry['routine']], denied[::-1])
        with patch.object(decision_diary, 'MAX_ENTRIES', 4):
            self.assertEqual(len(self.ids()), 4)

    def test_the_list_is_narrowed_by_words_project_and_kind_with_its_counts(self):
        plain = self.command('npm test')
        denied = self.command('npm install left-pad', 'deny', 'use PNPM here', cwd=SITE)
        chosen = self.question(chosen=[1])
        self.assertEqual(self.ids(q='pnpm'), [chosen, denied])  # an option's label, and a reason
        self.assertEqual(self.ids(q='install npm'), [denied])
        self.assertEqual(self.ids(project='shop'), [chosen, plain])
        self.assertEqual(self.ids(show='against'), [chosen])
        page = self.page(show='why')
        self.assertEqual([entry['id'] for entry in page['entries']], [denied])
        self.assertEqual((page['counts'], page['total'], page['projects']),
                         ({'all': 3, 'against': 1, 'why': 1, 'learned': 0}, 3, ['shop', 'site']))
        self.assertEqual(self.page(project='site', q='pnpm')['counts'], {'all': 1, 'against': 0, 'why': 1, 'learned': 0})
        self.assertEqual(self.client.get('/api/agents/decisions?show=mine').status_code, 400)

    def test_what_was_learned_stands_under_its_decision_the_furthest_first(self):
        chosen = self.question(chosen=[1])
        refused = self.command('npm install left-pad', 'deny', 'use pnpm here')
        habit = [self.command('npm test') for _ in range(3)]
        once = self.command('ls')
        organize.record_decisions()

        def learned():
            return {entry['id']: entry['learned'] and (entry['learned']['state'], entry['learned']['times'])
                    for entry in self.page()['entries']}

        self.assertEqual(learned(), {chosen: ('recorded', 1), refused: ('recorded', 1), once: None, **dict.fromkeys(habit, ('recorded', 3))})
        self.assertEqual(self.page()['counts']['learned'], 5)
        self.assertEqual([entry['id'] for entry in self.page()['entries'] if entry['routine']], [once])
        self.draft()
        [proposal] = core_memories.list_all('proposed')
        self.assertEqual({learned()[ref] for ref in (chosen, refused)}, {('proposed', 1)})
        core_memories.update(proposal['id'], state='active')
        entry = self.page()['entries'][-1]
        self.assertEqual((entry['learned']['state'], entry['learned']['text']), ('active', 'Use pnpm to install packages'))
        core_memories.update(proposal['id'], state='retired')
        for record in core_memories.list_all('active', 'record'):
            core_memories.update(record['id'], state='retired')
        self.assertEqual(set(learned().values()), {None})


class MendTests(SettledCase, Answers):
    def test_what_the_person_changed_after_mend_decided_is_listed(self):
        self.ask()
        settlements.settle_question(self.task, 'Postgres', **MENDING)
        self.assertEqual(decision_diary.page()['total'], 0)  # Mend's answer is not theirs
        self.change('answer', option='SQLite')
        finished = self.ready('Name the export')
        settlements.correct_task(finished, description='Name it after the date', **MENDING)
        self.work(finished, 'done')
        self.change('follow_up', text='Name it after the customer')
        changed, answered = decision_diary.page()['entries']
        self.assertEqual((changed['source'], changed['outcome'], changed['said'], changed['against'], changed['task']['id']),
                         ('mend', 'follow_up', 'Name it after the customer', True, finished))
        self.assertIn('ADR 12 settles it', changed['asked'])
        [asked] = answered['questions']
        self.assertEqual((answered['source'], answered['against'], asked['options'][asked['mend']]['label'],
                          asked['options'][asked['chose'][0]]['label']), ('board', True, 'Postgres', 'SQLite'))


class ExplainTests(DiaryCase):
    def test_a_reason_is_added_to_either_kind_redacted_and_taken_away(self):
        request = self.command('npm test')
        task, board = self.board_answer(option='Migrate on read')
        for decision in (request, board):
            with self.subTest(decision=decision):
                said = self.explain(decision, f' It is safe, {GITHUB_TOKEN} ').json()
                self.assertRegex(said['why'], r'^It is safe, \[REDACTED:')
                [entry] = [entry for entry in self.page()['entries'] if entry['id'] == decision]
                self.assertEqual((entry['why'], entry['why_at'], entry['routine']), (said['why'], said['why_at'], False))
                self.assertGreaterEqual(entry['why_at'], entry['at'])
                self.assertEqual(self.explain(decision, '').json(), {'id': decision, 'why': '', 'why_at': None})
                self.assertEqual(self.page(show='why')['entries'], [])

    def test_a_reason_that_cannot_be_kept_changes_nothing(self):
        request = self.command('npm test')
        self.explain(request, 'safe')
        for why in ('a' * (pp.ANSWER_CHARS + 1), ['safe'], 5):
            self.assertEqual(self.explain(request, why).status_code, 400)
        self.assertEqual(self.client.put(f'/api/agents/decisions/{request}/why', json={}).status_code, 400)
        for unknown in ('none', self.ask()):
            self.assertEqual(self.explain(unknown, 'safe').status_code, 404)
        self.assertEqual(self.page()['entries'][0]['why'], 'safe')

    def test_the_answer_on_the_board_may_carry_a_reason_that_only_this_device_keeps(self):
        task = self.ask()
        said = self.client.post(f'/api/tasks/{task}/answer', json={'option': 'Keep the old format', 'why': 'customers read them'}).json()
        self.assertTrue(said['why_kept'])
        [entry] = self.page()['entries']
        self.assertEqual((entry['id'], entry['why'], entry['why_at']), (said['decision'], 'customers read them', None))
        self.assertNotIn('customers read them', json.dumps(tasks.history(task, workspace='default')))
        self.assertNotIn('customers read them', json.dumps(tasks.handoff(task, workspace='default')))
        manifest = tasks.sync_manifest(workspace='default')
        self.assertNotIn('customers read them', json.dumps(tasks.sync_export(list(manifest), workspace='default')))

    def test_an_answer_on_the_board_stands_without_its_reason(self):
        self.assertTrue(self.client.post(f'/api/tasks/{self.ask()}/answer', json={'option': 1}).json()['why_kept'])
        long = self.ask()
        self.assertEqual(self.client.post(f'/api/tasks/{long}/answer', json={'option': 1, 'why': 'a' * 3000}).status_code, 400)
        self.assertIsNotNone(tasks.pending_question(tasks.get(long, workspace='default')))
        with patch.object(decided, 'explain', side_effect=OSError('disk full')):
            said = self.client.post(f'/api/tasks/{long}/answer', json={'option': 1, 'why': 'customers read them'})
        self.assertEqual((said.status_code, said.json()['why_kept']), (200, False))
        self.assertIsNone(tasks.pending_question(tasks.get(long, workspace='default')))


class ForgetTests(DiaryCase):
    def forget(self, decision):
        return self.client.delete(f'/api/agents/decisions/{decision}')

    def test_a_deleted_answer_is_gone_from_the_store_and_from_what_learning_reads(self):
        request = self.command('npm install left-pad', 'deny', 'use pnpm here')
        self.assertEqual(self.forget(request).json(), {'deleted': request})
        self.assertEqual((self.page()['total'], decision_records.learn()), (0, 0))
        self.assertNotIn(b'use pnpm here', (self.data / person_decisions.FILE).read_bytes())
        self.assertEqual(self.forget(request).status_code, 404)

    def test_a_deleted_board_answer_leaves_the_page_and_learning_while_the_task_keeps_it(self):
        task, board = self.board_answer(option='Keep the old format')
        self.explain(board, 'customers read them')
        seen = decision_records.signature()
        self.assertEqual(self.forget(board).status_code, 200)
        self.assertNotEqual(decision_records.signature(), seen)
        self.assertEqual((self.page()['total'], decision_records.learn()), (0, 0))
        self.assertEqual(tasks.get(task, workspace='default')['questions'][0]['answer']['text'], 'Keep the old format')
        self.assertEqual([self.forget(board).status_code, self.explain(board, 'again').status_code], [404, 404])
        with decided._reading('default') as conn:
            self.assertEqual([tuple(row) for row in conn.execute('SELECT id, why, deleted FROM decision_notes')], [(board, '', 1)])

    def test_what_was_learned_stays_for_the_person_to_retire(self):
        request = self.command('npm install left-pad', 'deny', 'use pnpm here')
        decision_records.learn()
        self.forget(request)
        self.assertEqual((decision_records.reword(), decision_records.learn()), ([], 0))
        self.assertEqual(self.records(), ['Refused a request, saying “use pnpm here” — in answer to: “Bash: npm install left-pad”'])

    def test_a_deleted_task_takes_the_reasons_for_its_decisions_along(self):
        task, board = self.board_answer(option='Keep the old format')
        self.explain(board, 'customers read them')
        tasks.delete(task, workspace='default')
        self.assertEqual(self.page()['total'], 0)
        with decided._reading('default') as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM decision_notes').fetchone()[0], 0)


class SecretTests(DiaryCase):
    def test_only_the_persons_dashboard_reads_explains_and_deletes(self):
        request = self.command('npm test')
        bare = TestClient(app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))
        self.assertEqual([bare.get('/api/agents/decisions').status_code,
                          bare.put(f'/api/agents/decisions/{request}/why', json={'why': 'safe'}).status_code,
                          bare.delete(f'/api/agents/decisions/{request}').status_code], [403] * 3)
        [entry] = self.page()['entries']
        self.assertEqual((entry['id'], entry['why']), (request, ''))
