"""What waits for the person, one row per reason (ADR 0241)."""

import os
import time
import unittest
from unittest.mock import patch

from imprint import agents_live, device, needs_you, tasks
from imprint.dispatch import dispatched, guards, mend_log, mending, status, store, waiting
from imprint.tasks.actors import SYSTEM

from test_dispatch_api import DispatchApiCase
from wall_clock import next_tick


class NeedsYouCase(DispatchApiCase):
    def setUp(self):
        super().setUp()
        patcher = patch('imprint.agents_live.answer_report', return_value={'agents': []})
        patcher.start()
        self.addCleanup(patcher.stop)

    def rows(self, kind=None):
        found = self.api.get('/api/tasks/needs-you').json()['rows']
        return [r for r in found if kind is None or r['kind'] == kind]

    def dismiss(self, row):
        return self.api.post('/api/tasks/needs-you/dismiss', json={'id': row['id'], 'workspace': row['workspace']}).json()


class MendDevicesTests(NeedsYouCase):
    def test_local_switches_win_over_this_devices_announcement(self):
        here = device.current()
        tasks.announce_dispatching(here['id'], 'Old name', True, roles=['mend'], decides=True)
        store.set_mend_decides('default', True)
        self.assertEqual(needs_you.mend_devices('default'), [])  # Mend itself is off
        store.set_roles('default', {'mend'})
        self.assertEqual(needs_you.mend_devices('default'), [{'name': here['name'], 'here': True}])
        with patch('imprint.board_device.enabled', return_value=False):
            self.assertEqual(needs_you.mend_devices('default'), [])
        store.set_mend_decides('default', False)
        self.assertEqual(needs_you.mend_devices('default'), [])

    def test_the_list_names_only_devices_deciding_in_the_active_workspace(self):
        from imprint import config
        config.register_workspace('other')
        tasks.assign(self.task, add=['user'], actor=SYSTEM)
        tasks.announce_dispatching('disabled', 'Offline', False, roles=['mend'], decides=True)
        tasks.announce_dispatching('worker', 'Worker', True, roles=['work'], decides=True)
        tasks.announce_dispatching('repair', 'Repair', True, roles=['mend'])
        tasks.announce_dispatching('elsewhere', 'Elsewhere', True, workspace='other', roles=['mend'], decides=True)
        self.assertEqual(self.api.get('/api/tasks/needs-you').json()['mend'], {'devices': []})

        tasks.announce_dispatching('north', 'Northgate', True, roles=['mend'], decides=True)
        shown = self.api.get('/api/tasks/needs-you').json()
        north = {'name': 'Northgate', 'here': False}
        self.assertEqual(shown['mend'], {'devices': [north]})
        self.assertEqual(shown['rows'][0]['mend']['state'], 'looking')
        status.set_roles('default', {'mend'})
        status.set_mend_decides('default', True)
        here = {'name': device.current()['name'], 'here': True}
        self.assertEqual(self.api.get('/api/tasks/needs-you').json()['mend'], {'devices': [here, north]})


class ReasonTests(NeedsYouCase):
    def test_nothing_waits_on_a_quiet_board(self):
        status.set_roles('default', {'review'})  # a Task in Review would be reviewed
        self.assertEqual(self.rows(), [])

    def test_a_comment_to_the_person_is_a_row_until_read(self):
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        tasks.comment(self.task, 'Which tax table applies?', to=['user'], actor=agent)
        [row] = self.rows('comment')
        self.assertEqual((row['task'], row['workspace']), (self.task, 'default'))
        self.assertIn('anvil (codex) wrote to you: Which tax table applies?', row['reason'])
        self.assertTrue(self.dismiss(row)['dismissed'])
        self.assertEqual(self.rows('comment'), [])
        self.assertEqual(tasks.user_inbox(mark=False), [])  # dismissing read it

    def test_replying_on_the_task_reads_what_was_written_to_the_person(self):
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        tasks.comment(self.task, 'Which tax table applies?', to=['user'], actor=agent)
        self.api.post(f'/api/tasks/{self.task}/comment', json={'text': 'The 2026 one.'})
        self.assertEqual(self.rows('comment'), [])

    def test_a_dismissed_assignment_stays_dismissed_until_the_person_is_assigned_again(self):
        tasks.assign(self.task, add=['user'], actor=SYSTEM)
        [row] = self.rows('assigned')
        self.dismiss(row)
        self.assertEqual(self.rows('assigned'), [])
        next_tick()
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        tasks.comment(self.task, 'Still looking', actor=agent)  # the Task changes: the reason does not (ADR 0265)
        tasks.tag(self.task, add=['tax'], actor=agent)
        self.assertEqual(self.rows('assigned'), [])
        tasks.assign(self.task, remove=['user'])
        next_tick()
        tasks.assign(self.task, add=['user'], actor=SYSTEM)  # assigned again: a new reason
        self.assertEqual(len(self.rows('assigned')), 1)

    def test_assigned_rows_use_projected_assignment_time_without_history(self):
        """Needs you versions assigned rows from user_assigned_at (ADR 0370)."""
        created = tasks.create('Assigned at create', project='shop', assignees=['user'],
                               acceptance=['done'], status='ready')['id']
        state = tasks.get(created)
        self.assertEqual(state['user_assigned_at'], state['created_at'])
        with patch.object(tasks, 'history', side_effect=AssertionError('history must not run')):
            [row] = [r for r in needs_you.rows('default', live={'agents': []})['rows']
                    if r['kind'] == 'assigned' and r['task'] == created]
        self.assertEqual(row['id'], f"assigned:{created}:{state['user_assigned_at']:.3f}")
        self.assertEqual(row['since'], state['user_assigned_at'])

        other = tasks.create('Assigned later', project='shop', acceptance=['done'], status='ready')['id']
        next_tick()
        tasks.assign(other, add=['user'], actor=SYSTEM)
        later = tasks.get(other)
        self.assertGreater(later['user_assigned_at'], later['created_at'])
        tasks.assign(other, remove=['user'])
        self.assertNotIn('user_assigned_at', tasks.get(other))

    def test_a_dismissed_review_returns_only_when_the_task_reaches_review_again(self):
        dispatched.run(self.task)  # worked: now in Review, and no device reviews
        [row] = self.rows('review')
        self.dismiss(row)
        tasks.comment(self.task, 'Looks fine to me', actor=tasks.agent('conversation:x', client='codex'))
        self.assertEqual(self.rows('review'), [])
        tasks.move(self.task, 'ready')
        next_tick()
        tasks.move(self.task, 'review')
        self.assertEqual(len(self.rows('review')), 1)

    def test_review_waits_for_the_person_only_when_no_device_reviews(self):
        dispatched.run(self.task)  # worked: now in Review
        self.assertEqual([r['task'] for r in self.rows('review')], [self.task])
        status.set_roles('default', {'review'})
        self.assertEqual(self.rows('review'), [])
        status.set_roles('default', set())
        tasks.announce_dispatching('other', 'buildbox', True, workspace='default', roles=['review', 'deploy'])
        self.assertEqual(self.rows('review'), [])
        tasks.announce_dispatching('other', 'buildbox', True, workspace='default', roles=['work'])
        self.assertEqual(len(self.rows('review')), 1)
        tasks.announce_dispatching('other', 'buildbox', True, workspace='default')  # an earlier release: on
        self.assertEqual(self.rows('review'), [])

    def test_a_follow_up_of_a_follow_up_waits_for_the_persons_move(self):
        from test_dispatch_generations import dispatched_on
        first = dispatched_on(self.task)
        follow_up = tasks.create('Found while working', project='shop', acceptance=['ok'], status='ready',
                                 actor=first)['id']
        self.assertNotIn(follow_up, [r['task'] for r in self.rows('fed')])  # Generation 1: the Dispatcher takes it
        second = dispatched_on(follow_up)
        made = tasks.create('Found by the follow-up', project='shop', acceptance=['ok'], status='ready',
                            actor=second)['id']
        grouping = tasks.create('Grouped by the follow-up', project='shop', kind='feature', actor=second)['id']
        [row] = [r for r in self.rows('fed') if r['task'] == made]
        self.assertIn('until you move or edit it', row['reason'])
        self.assertNotIn(grouping, [r['task'] for r in self.rows('fed')])  # a Feature is never moved by the person
        tasks.move(made, 'backlog', actor=tasks.USER)
        self.assertNotIn(made, [r['task'] for r in self.rows('fed')])

    def test_a_stale_task_whose_work_is_elsewhere_is_a_row(self):
        agent = tasks.agent('conversation:gone', name='wanderer', client='codex')
        tasks.claim(self.task, actor=agent)
        commit = '0123456789abcdef0123456789abcdef01234567'
        tasks.checkpoint(self.task, 'Half done', branch='task/x', commit=commit, actor=agent)
        with patch('imprint.tasks.view._View.claim', return_value=(False, True)):  # Stale
            tasks.comment(self.task, f'did not take it over: its last commit {commit[:12]} {guards.MISSING_WORK}',
                          actor=SYSTEM)
            [row] = self.rows('stale')
        self.assertEqual(row['task'], self.task)

    def _failed_runs(self):
        now = time.time() + 1
        for number in range(3):
            store.add({'id': f'f{number}', 'workspace': 'default', 'task': self.task, 'title': 'x', 'project': 'shop',
                       'client': 'claude-code', 'role': 'work', 'started_at': now + number,
                       'ended_at': now + number + 0.5, 'outcome': 'failed', 'pid': 4242})
        return store.get('f2')

    def switch_off_rows(self, workspace='default'):
        return [r for r in needs_you.rows(workspace, live={'agents': []})['rows']
                if r.get('symptom') == 'switch_off' or r['id'].startswith('dispatcher:')]

    def test_an_automatic_switch_off_is_one_symptom_until_a_role_is_on(self):
        status.set_roles('default', {'work'})
        self.assertTrue(guards.switch_off_after_failures(self._failed_runs()))
        rows = self.switch_off_rows()
        [row] = rows
        self.assertEqual((row['kind'], row['symptom']), ('symptom', 'switch_off'))
        self.assertEqual(needs_you.entries(rows), 1)
        self.assertEqual(needs_you.beyond(rows, []), [row])
        status.set_roles('default', {'work'})
        self.assertEqual(self.switch_off_rows(), [])

    def test_manually_switching_off_after_failures_shows_no_switch_off(self):
        status.set_roles('default', {'work'})
        self._failed_runs()
        status.set_roles('default', set())
        self.assertEqual(self.switch_off_rows(), [])

    def test_a_workspace_that_was_never_on_shows_no_switch_off(self):
        from imprint import config

        config.register_workspace('other')
        status.set_roles('default', {'work'})
        self.assertTrue(guards.switch_off_after_failures(self._failed_runs()))
        self.assertEqual(self.switch_off_rows('other'), [])

    def test_disabling_the_switch_off_symptom_leaves_the_task_comment(self):
        status.set_roles('default', {'work'})
        self.assertTrue(guards.switch_off_after_failures(self._failed_runs()))
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_MEND_SWITCH_OFF': 'false'}):
            self.assertEqual(self.switch_off_rows(), [])
            [comment] = self.rows('comment')
        self.assertEqual(comment['task'], self.task)
        self.assertIn('switched itself off', comment['reason'])

    def test_an_agent_waiting_for_an_answer_is_a_row(self):
        agent = {'id': 'sess-1', 'name': 'grimforge', 'client': 'claude-code', 'state': 'needs_answer',
                 'question': 'Ship it to main too?', 'since': 1795800000.0, 'workspace': 'default',
                 'task': {'id': self.task, 'title': 'Add a done file'}, 'activity': {}}
        with patch('imprint.agents_live.answer_report', return_value={'agents': [agent, {**agent, 'id': 'b', 'state': 'working'}]}):
            [row] = self.rows('answer')
        self.assertEqual(row['task'], self.task)
        self.assertIn('grimforge asks: Ship it to main too?', row['reason'])

    def test_a_hosted_session_waiting_for_an_answer_names_its_client(self):
        for client, name in (('claude-code-hosted', 'Claude Code'), ('codex-hosted', 'Codex'),
                             ('cursor-hosted', 'Cursor')):
            with self.subTest(client=client):
                agent = {'id': f'hosted-{client}', 'client': client, 'hosted': True, 'state': 'needs_answer',
                         'question': 'Run npm test?', 'since': 1795800000.0, 'workspace': 'default',
                         'project': 'shop', 'activity': {}}
                with patch('imprint.agents_live.answer_report', return_value={'agents': [agent]}):
                    [row] = self.rows('answer')
                self.assertEqual(row['title'], f'{name} (hosted) in shop')
                self.assertEqual(row['reason'], f'{name} asks: Run npm test?')

    def test_nothing_of_a_done_or_cancelled_task_waits(self):
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        other = tasks.create('Second', project='shop', acceptance=['ok'], status='ready')['id']
        for task in (self.task, other):
            tasks.comment(task, 'Review passed; nothing left.', to=['user'], actor=agent)
            tasks.assign(task, add=['user'], actor=SYSTEM)
        tasks.move(self.task, 'done')
        tasks.move(other, 'cancelled')
        # Comments and assignments of Done/Cancelled do not wait (ADR 0265), and a Done
        # Task with no commit of its own has nothing to land either (ADR 0306).
        self.assertEqual(self.rows(), [])
        self.assertEqual(tasks.user_inbox(mark=False), [])
        self.assertEqual(self.api.get('/api/tasks/inbox').json()['comments'], [])  # the toasts and the drawer
        tasks.move(other, 'ready')  # reopened: what was written to the person waits again
        self.assertEqual({r['kind'] for r in self.rows() if r['kind'] != 'landing'},
                         {'comment', 'assigned'})

    def test_every_unread_comment_waits_not_only_the_newest(self):
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        for number in range(25):
            tasks.comment(self.task, f'Finding {number}', to=['user'], actor=agent)
        found = self.rows('comment')
        self.assertEqual(len(found), 25)
        self.api.post('/api/tasks/needs-you/dismiss', json={'ids': [r['id'] for r in found[:20]], 'workspace': 'default'})
        self.assertEqual(len(self.rows('comment')), 5)  # dismissing twenty brings back no older ones
        self.api.post('/api/tasks/needs-you/dismiss', json={'ids': [r['id'] for r in self.rows('comment')]})
        self.assertEqual(self.rows('comment'), [])

    def test_a_dismissal_is_a_read_mark_paired_devices_receive(self):
        tasks.assign(self.task, add=['user'], actor=SYSTEM)
        [row] = self.rows('assigned')
        self.dismiss(row)
        self.assertEqual(tasks.unseen('user', [needs_you.DISMISSED + row['id']]), [])

    def test_rows_name_their_tasks_project(self):
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        tasks.comment(self.task, 'Which tax table applies?', to=['user'], actor=agent)
        tasks.assign(self.task, add=['user'], actor=SYSTEM)
        project = tasks.get(self.task)['project']
        self.assertTrue(project)
        self.assertEqual({(r['kind'], r['project']) for r in self.rows()}, {('comment', project), ('assigned', project)})

    def test_several_rows_are_dismissed_in_one_call(self):
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        tasks.comment(self.task, 'Which tax table applies?', to=['user'], actor=agent)
        tasks.comment(self.task, 'And the rounding?', to=['user'], actor=agent)
        tasks.assign(self.task, add=['user'], actor=SYSTEM)
        found = self.rows()
        self.assertEqual(len(found), 3)
        answer = self.api.post('/api/tasks/needs-you/dismiss', json={'ids': [r['id'] for r in found], 'workspace': 'default'})
        self.assertEqual(answer.json(), {'dismissed': 3})
        self.assertEqual(self.rows(), [])
        self.assertEqual(tasks.user_inbox(mark=False), [])

    def test_dismiss_all_takes_every_row_the_list_shows_in_one_call(self):
        # More rows than the 500 the endpoint once capped: rows from Tasks have no cap, so a dismissal has none.
        for number in range(501):
            tasks.create(f'Decide {number}', project='shop', assignees=['user'])
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        tasks.comment(self.task, 'Which tax table applies?', to=['user'], actor=agent)
        found = self.rows()
        self.assertEqual(len(found), 502)
        answer = self.api.post('/api/tasks/needs-you/dismiss', json={'ids': [r['id'] for r in found], 'workspace': 'default'})
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json(), {'dismissed': 502})
        self.assertEqual(self.rows(), [])
        self.assertEqual(tasks.user_inbox(mark=False), [])

    def test_a_bulk_dismissal_checks_every_id_first(self):
        tasks.assign(self.task, add=['user'], actor=SYSTEM)
        [row] = self.rows()
        refused = self.api.post('/api/tasks/needs-you/dismiss', json={'ids': [row['id'], 'x' * 300]})
        self.assertIn('error', refused.json())
        self.assertEqual(len(self.rows()), 1)  # nothing was dismissed
        self.assertIn('error', self.api.post('/api/tasks/needs-you/dismiss', json={'ids': 'not a list'}).json())

    def test_dismiss_all_takes_rows_of_several_workspaces_in_one_call(self):
        from imprint import config
        config.register_workspace('research')
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        tasks.comment(self.task, 'Which tax table applies?', to=['user'], actor=agent)
        tasks.assign(self.task, add=['user'], actor=SYSTEM)
        elsewhere = tasks.create('Read the paper', project='lab', workspace='research')['id']
        tasks.comment(elsewhere, 'Which section?', to=['user'], actor=agent, workspace='research')
        found = self.rows()
        self.assertEqual(sorted(r['workspace'] for r in found), ['default', 'default', 'research'])
        answer = self.api.post('/api/tasks/needs-you/dismiss',
                               json={'rows': [{'id': r['id'], 'workspace': r['workspace']} for r in found]})
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json(), {'dismissed': 3})
        self.assertEqual(self.rows(), [])
        self.assertEqual(tasks.user_inbox(mark=False, workspace='research'), [])  # read in its own workspace

    def test_a_dismissal_across_workspaces_checks_every_row_first(self):
        tasks.assign(self.task, add=['user'], actor=SYSTEM)
        [row] = self.rows()
        mine = {'id': row['id'], 'workspace': row['workspace']}
        for refused in ([mine, {'id': 'c1', 'workspace': 'nowhere'}], [mine, {'id': 'x' * 300, 'workspace': 'default'}],
                        [mine, 'c1'], [mine, {'id': 'c1', 'workspace': ['default']}], 'not a list'):
            answer = self.api.post('/api/tasks/needs-you/dismiss', json={'rows': refused})
            self.assertEqual(answer.status_code, 400, refused)
            self.assertIn('error', answer.json())
        self.assertEqual(len(self.rows()), 1)  # nothing was dismissed

    def test_a_row_id_must_be_short_text(self):
        self.assertEqual(self.api.post('/api/tasks/needs-you/dismiss', json={'id': ''}).status_code, 400)
        self.assertEqual(self.api.post('/api/tasks/needs-you/dismiss', json={'id': 'x' * 300}).status_code, 400)


class DeviceTests(NeedsYouCase):
    def setUp(self):
        super().setUp()
        self.device = {'fingerprint': 'bbbbbbbb', 'name': 'Outpost'}
        self.asking = {'id': 'session', 'workspace': 'team', 'name': 'Anvil', 'client': 'codex',
                       'state': 'needs_answer', 'question': 'Ship it?', 'activity': {'since': 12.5},
                       'prompts': [{'id': 'choice', 'kind': 'question', 'questions': [], 'suggestions': []}]}
        self.symptom = {'id': 'symptom:ci_failed:org/shop:main:abcd', 'kind': 'symptom', 'workspace': 'default',
                        'title': 'CI', 'reason': 'Tests failed', 'task': None, 'since': 100.0, 'project': 'shop'}
        self.report = {'agents': [self.asking]}
        self.peer = {**self.device, 'online': True, 'report_at': time.time(), 'report': self.report,
                     'answer_workspaces': ['team'], 'workspace_map': {'team': 'default'}}
        self.peers = self.enterContext(patch('imprint.live_link.peers', return_value=[self.peer]))

    def test_questions_use_the_grant_on_the_agents_device_and_the_local_board_name(self):
        self.report['agents'] += [{**self.asking, 'id': 'other', 'workspace': 'default'},
                                  {**self.asking, 'id': 'quiet', 'state': 'waiting'}]
        with patch('imprint.live_link.want') as watch:
            allowed, refused = self.rows()
        watch.assert_called_once_with(45, slow=True)  # never the Agents page's 3-second pushes
        self.peers.assert_called_once()
        self.assertEqual(allowed['device'], self.device)
        self.assertEqual(allowed['id'], 'remote:bbbbbbbb:answer:session:12.5')
        self.assertEqual((allowed['agent'], allowed['workspace'], allowed['reason']), ('session', 'default', 'Anvil asks: Ship it?'))
        self.assertTrue(allowed['answerable'])
        self.assertFalse(refused['answerable'])
        self.assertEqual(allowed['prompt'], self.asking['prompts'][0])
        self.assertEqual(refused['prompt'], allowed['prompt'])
        self.assertTrue(self.dismiss(allowed)['dismissed'])
        self.assertEqual(self.rows(), [refused])

    def test_a_supplied_live_report_is_reused_and_stale_or_offline_devices_drop_out(self):
        self.report['needs_you'] = [self.symptom]
        live = agents_live.with_devices({'agents': []}, [self.peer])
        self.assertEqual(len(needs_you.rows(live=live)['rows']), 2)
        self.peers.assert_not_called()
        self.peer['online'] = False
        self.assertEqual(self.rows(), [])
        self.peer.update(online=True, report_at=time.time() - agents_live.REPORT_FRESH - 1)
        self.assertEqual(self.rows(), [])

    def test_a_malformed_choice_leaves_the_question_without_answer_controls(self):
        self.asking['prompts'][0]['questions'] = [{'question': 'Ship it?', 'options': [None, {'label': 'No'}]}]
        [row] = self.rows()
        self.assertIn('Ship it?', row['reason'])
        self.assertNotIn('prompt', row)

    def test_a_folder_request_is_for_the_device_that_asked(self):
        approval = {'folder': '/work', 'workspace': 'team', 'client': 'codex', 'asked_at': 1}
        folder = {'id': 'workspace:root', 'kind': 'workspace', 'title': 'Use team for /work', 'reason': 'Approve?',
                  'workspace': 'team', 'since': 1, 'approval': {**approval, 'file': 'private', 'session': 'private'}}
        self.report.update(agents=[], needs_you=[folder])
        [row] = self.rows()
        self.assertEqual((row['workspace'], row['device'], row['remote']), ('default', self.device, True))
        self.assertEqual(row['approval'], approval)

    def test_a_local_row_wins_and_two_devices_report_one_dismissible_symptom(self):
        self.report.update(agents=[], needs_you=[self.symptom])
        self.peers.return_value.append({**self.peer, 'fingerprint': 'cccccccc', 'name': 'Stormwind'})
        local = {**self.symptom, 'reason': 'The local reason'}
        with patch('imprint.dispatch.symptoms.needs_you_rows', return_value=[local]):
            self.assertEqual(self.rows(), [local])
        [row] = self.rows()
        self.assertEqual((row['id'], row['device'], row['remote']), (self.symptom['id'], self.device, True))
        self.assertTrue(self.dismiss(row)['dismissed'])
        self.assertEqual(self.rows(), [])
        with patch('imprint.dispatch.symptoms.needs_you_rows', return_value=[local]):
            self.assertEqual(needs_you.device_rows(frozenset({'default'})), [])

    def test_remote_digests_and_symptoms_hide_when_the_boards_read_marks_arrive(self):
        digest = {**self.symptom, 'id': 'mend-digest:bbbbbbbb:2026-12-21', 'kind': 'digest',
                  'digest': {'entries': [{'id': 'event', 'at': 10, 'diagnosis': 'Fixed'}], 'filed': ['bad']}}
        failed = {**self.symptom, 'id': 'mend-failed:T-task:abcd'}
        self.report.update(agents=[], needs_you=[digest, self.symptom, failed])
        rows = self.rows()
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]['digest']['entries'][0]['diagnosis'], 'Fixed')
        self.assertEqual(rows[0]['digest']['filed'], [])
        marks = [{'type': 'read', 'id': 'dismissed:' + row['id']} for row in rows]
        self.assertEqual(tasks.sync_import(marks)['inserted'], 3)
        self.assertEqual(self.rows(), [])

    def test_a_local_digest_is_shared_until_dismissed_and_never_relays_another_devices_rows(self):
        with patch('imprint.dispatch.mending.time.time', return_value=time.time() - 86400):
            mending.add_log(workspace='default', symptom=None, diagnosis='Fixed', run_id='run', outcome='mended')
        [digest] = mend_log.needs_you_rows('default')
        [shared] = needs_you.device_rows(frozenset({'default'}))
        self.assertEqual(shared['id'], digest['id'])
        self.assertEqual(shared['digest']['entries'][0]['diagnosis'], 'Fixed')
        needs_you.dismiss(digest['id'])
        self.assertEqual(needs_you.device_rows(frozenset({'default'})), [])
        self.peers.assert_not_called()

    def test_a_malformed_device_row_cannot_add_a_local_action_or_break_the_page(self):
        bad = [None, 42, [], {}, {**self.symptom, 'since': 'yesterday'}, {**self.symptom, 'workspace': []},
               {**self.symptom, 'kind': 'assigned'}, {**self.symptom, 'id': 'workspace:secret'},
               {**self.symptom, 'title': {}}, {**self.symptom, 'reason': []}, {**self.symptom, 'id': None}]
        good = {**self.symptom, 'project': [], 'task': {}, 'approval': {}, 'prompt': {}, 'links': [None]}
        self.report.update(agents=[], needs_you=bad + [good])
        [row] = self.rows()
        self.assertEqual((row['task'], row['project'], row['links']), (None, None, []))
        self.assertNotIn('prompt', row)
        self.assertNotIn('approval', row)
        self.report['needs_you'] = 1
        self.assertEqual(self.rows(), [])

    def test_orb_counts_remote_answers_once_even_when_a_local_agent_has_the_same_id(self):
        self.report['needs_you'] = [self.symptom, self.symptom]
        local = {**self.asking, 'workspace': 'default', 'project': 'shop', 'task': None}
        with patch('imprint.agents_live.live', return_value={'agents': [local]}):
            counts = self.api.get('/api/agents/waiting').json()
        self.assertEqual((counts['count'], counts['needs_you'], counts['needs_you_listed']), (1, 2, 3))
        self.peers.assert_called_once()

    def test_the_orb_does_not_count_a_task_twice_when_its_agents_ask_on_two_devices(self):
        self.asking['task'] = {'id': self.task, 'role': 'working', 'title': 'Ship it'}
        local = {**self.asking, 'id': 'here', 'workspace': 'default', 'project': 'shop'}
        with patch('imprint.agents_live.live', return_value={'agents': [local]}):
            counts = self.api.get('/api/agents/waiting').json()
        self.assertEqual((counts['count'], counts['needs_you'], counts['needs_you_listed']), (1, 0, 1))

    def test_mend_still_reads_only_this_devices_board_reasons(self):
        tasks.assign(self.task, add=['user'], actor=SYSTEM)
        self.report['needs_you'] = [{**self.symptom, 'task': self.task}]
        with patch('imprint.dispatch.waiting._for_mend', return_value=True):
            [row] = waiting.look('default')
        self.assertEqual((row['kind'], row['task']), ('assigned', self.task))
        self.peers.assert_not_called()
        self.assertEqual({r['kind'] for r in self.rows()}, {'assigned', 'answer', 'symptom'})


class CountTests(NeedsYouCase):
    def test_the_orb_counts_waiting_agents_and_the_rows_beyond_them_once(self):
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        tasks.comment(self.task, 'Which tax table applies?', to=['user'], actor=agent)
        asking = {'id': 'sess-1', 'name': 'grimforge', 'client': 'claude-code', 'state': 'needs_answer',
                  'question': 'Ship it to main too?', 'since': 1795800000.0, 'workspace': 'default', 'project': 'shop',
                  'task': None, 'activity': {'since': 1795800000.0}}
        idle = {**asking, 'id': 'sess-2', 'name': 'quill', 'state': 'waiting', 'question': None}
        with patch('imprint.agents_live.live', return_value={'agents': [asking, idle]}):
            found = self.api.get('/api/agents/waiting').json()
        self.assertEqual(found['count'], 2)  # the asking agent and the one whose turn ended
        self.assertEqual(found['needs_you'], 1)  # the comment; the asking agent is not counted twice
        self.assertEqual(found['needs_you_listed'], 2)  # the tab lists both: the comment and the question

    def test_an_asking_agent_alone_is_listed_though_it_counts_as_an_agent(self):
        asking = {'id': 'sess-1', 'name': 'grimforge', 'client': 'claude-code', 'state': 'needs_answer',
                  'question': 'Ship it to main too?', 'since': 1795800000.0, 'workspace': 'default', 'project': 'shop',
                  'task': None, 'activity': {'since': 1795800000.0}}
        with patch('imprint.agents_live.live', return_value={'agents': [asking]}):
            found = self.api.get('/api/agents/waiting').json()
        # The count stays one, and the desktop app learns the Needs-you tab has an entry to open.
        self.assertEqual((found['count'], found['needs_you'], found['needs_you_listed']), (1, 0, 1))

    def test_the_orb_reads_live_once_for_both_counts_without_todays_tokens(self):
        report = {'agents': []}
        with patch('imprint.agents_live.live', return_value=report) as live, \
                patch('imprint.agents_live.answer_report', return_value=report) as answers:
            self.api.get('/api/agents/waiting')
            live.assert_called_once_with(tokens=False)
            answers.assert_not_called()
            self.rows()
            answers.assert_called_once_with()

    def test_nothing_listed_on_a_quiet_board(self):
        found = self.api.get('/api/agents/waiting').json()
        self.assertEqual((found['count'], found['needs_you'], found['needs_you_listed']), (0, 0, 0))

    def test_the_orb_counts_one_entry_per_task(self):
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        tasks.comment(self.task, 'Which tax table applies?', to=['user'], actor=agent)
        tasks.comment(self.task, 'And the rounding?', to=['user'], actor=agent)
        tasks.assign(self.task, add=['user'], actor=SYSTEM)
        self.assertEqual(len(self.rows()), 3)
        self.assertEqual(self.api.get('/api/agents/waiting').json()['needs_you'], 1)

    def test_entries_count_rows_without_a_task_apart(self):
        rows = [{'id': 'a', 'task': 'T-1', 'workspace': 'w'}, {'id': 'b', 'task': 'T-1', 'workspace': 'w'},
                {'id': 'c', 'task': 'T-1', 'workspace': 'other'}, {'id': 'dispatcher:w:1', 'task': None, 'workspace': 'w'}]
        self.assertEqual(needs_you.entries(rows), 3)

    def test_beyond_leaves_out_only_answers_of_waiting_agents(self):
        rows = [{'kind': 'answer', 'id': 'answer:sess-1:5'}, {'kind': 'answer', 'id': 'answer:sess-9:5'},
                {'kind': 'comment', 'id': 'abc'}]
        self.assertEqual([r['id'] for r in needs_you.beyond(rows, ['sess-1'])], ['answer:sess-9:5', 'abc'])


class QuestionTests(NeedsYouCase):
    """A Question on a Task is answered in the list (ADR 0256)."""

    def ask(self, category='decision'):
        agent = tasks.agent('conversation:worker', name='anvil', client='codex')
        return tasks.block(self.task, 'Which tax table applies?', options=['2025', '2026'], recommendation='2026',
                           category=category, actor=agent)

    def test_a_question_is_a_row_with_its_options_and_recommendation(self):
        store.set_roles('default', {'work'})  # this device would assume it
        self.ask()
        [row] = self.rows('question')
        self.assertEqual(row['task'], self.task)
        self.assertIn('anvil (codex) asks: Which tax table applies?', row['reason'])
        question = row['question']
        self.assertEqual((question['options'], question['recommendation'], question['category'], question['assumed']),
                         (['2025', '2026'], 1, 'decision', None))
        self.assertGreater(question['until'], time.time())

    def test_a_decision_has_a_deadline_only_while_a_device_with_work_on_would_assume_it(self):
        # Only a Dispatcher with the Work role assumes a recommendation (ADR 0256):
        # Review or Land, or no Dispatcher at all, leaves a plain decision to the person.
        self.ask()
        store.set_roles('default', {'review', 'land'})
        tasks.announce_dispatching('device-b', 'Buildbox', True, workspace='default', roles=['review'])
        [row] = self.rows('question')
        self.assertIsNone(row['question']['until'])
        tasks.announce_dispatching('device-b', 'Buildbox', True, workspace='default', roles=['work'])
        [row] = self.rows('question')
        self.assertAlmostEqual(row['question']['until'], row['since'] + 12 * 3600, delta=1)
        tasks.announce_dispatching('device-b', 'Buildbox', False, workspace='default', roles=[])
        store.set_roles('default', {'work'})
        [row] = self.rows('question')
        self.assertIsNotNone(row['question']['until'])

    def test_land_alone_promises_a_deadline_only_for_a_landing_question(self):
        # Land assumes only a landing session's Questions; Work assumes every decision's.
        self.ask()
        other = tasks.create('Land the tax table', project='shop', acceptance=['ok'], status='ready')['id']
        tasks.move(other, 'done')
        lander = tasks.agent('conversation:lander', name='lander', client='claude-code')
        tasks.claim(other, actor=lander, landing=True)
        tasks.block(other, 'Keep both tables?', options=['Keep', 'Drop'], recommendation='Keep',
                    category='decision', actor=lander)
        store.set_roles('default', {'land'})
        rows = {r['task']: r['question'] for r in self.rows('question')}
        self.assertIsNone(rows[self.task]['until'])
        self.assertIsNotNone(rows[other]['until'])
        store.set_roles('default', set())
        rows = {r['task']: r['question'] for r in self.rows('question')}
        self.assertIsNone(rows[other]['until'])

    def test_a_question_the_person_asked_says_so(self):
        tasks.block(self.task, 'Which?', options=['a', 'b'], recommendation='a', category='decision')
        [row] = self.rows('question')
        self.assertTrue(row['reason'].startswith('You ask: Which?'))

    def test_a_question_that_never_times_out_has_no_deadline(self):
        self.ask('security')
        [row] = self.rows('question')
        self.assertIsNone(row['question']['until'])

    def test_tapping_an_option_answers_it_unblocks_the_task_and_ends_the_row(self):
        self.ask()
        [row] = self.rows('question')
        answered = self.api.post(f'/api/tasks/{self.task}/answer',
                                 json={'option': 1, 'question': row['question']['id'], 'workspace': 'default'}).json()
        self.assertIsNone(answered['task']['blocked'])
        self.assertEqual(answered['task']['questions'][0]['answer']['text'], '2025')
        self.assertEqual(self.rows('question'), [])

    def test_the_person_may_write_their_own_answer(self):
        self.ask()
        answered = self.api.post(f'/api/tasks/{self.task}/answer', json={'text': 'Ask the accountant'}).json()
        self.assertEqual(answered['task']['questions'][0]['answer']['text'], 'Ask the accountant')
        refused = self.api.post(f'/api/tasks/{self.task}/answer', json={'text': 'again'})
        self.assertEqual(refused.status_code, 400)

    def test_an_assumed_question_stays_a_row_the_person_can_still_answer(self):
        with patch.object(time, 'time', return_value=time.time() - 13 * 3600):
            self.ask()
        self.assertEqual(tasks.assume_due('default', hours=12), [self.task])
        [row] = self.rows('question')
        self.assertTrue(row['id'].startswith('assumed:'))
        self.assertEqual(row['question']['assumed'], '2026')
        self.assertIn('Istaryo assumed "2026"', row['reason'])
        self.api.post(f'/api/tasks/{self.task}/answer', json={'option': 2})
        self.assertEqual(self.rows('question'), [])

    def test_a_question_can_be_asked_through_the_api(self):
        asked = self.api.post(f'/api/tasks/{self.task}/block', json={
            'reason': 'Which?', 'options': ['a', 'b'], 'recommendation': 2, 'category': 'access'}).json()
        self.assertEqual(asked['task']['questions'][0]['recommendation'], 1)


class WorkspaceRequestTests(NeedsYouCase):
    """An agent's use_workspace for a folder this device has not approved
    waits for the person in the list (ADR 0386)."""

    def ask(self, name='beta'):
        from imprint import workspace_policy as policy
        repo = self.root / 'clones' / 'app'  # outside the shop project's approved root
        (repo / '.git').mkdir(parents=True, exist_ok=True)
        (repo / '.git' / 'HEAD').write_text('ref: refs/heads/main\n')
        return repo, policy.request_workspace(name, repo, session='conversation:worker', client='claude-code')

    def test_a_request_is_a_row_the_person_approves_there(self):
        from imprint import workspace_policy as policy
        repo, asked = self.ask()
        # The policy keeps a folder by its real path: macOS's temp folder is under the /var symlink.
        folder = str(repo.resolve())
        self.assertTrue(asked['pending'])
        [row] = self.rows('workspace')
        self.assertEqual((row['id'], row['task'], row['workspace']), (f"workspace:{asked['request']}", None, 'default'))
        self.assertIn('claude-code asks to approve this folder as a root of workspace', row['reason'])
        self.assertEqual((row['approval']['workspace'], row['approval']['folder']), ('beta', folder))
        self.assertEqual(self.api.get('/api/agents/waiting').json()['needs_you'], 1)  # the orb counts it
        approved = self.api.post(f"/api/workspace/requests/{asked['request']}/approve", json={})
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual((approved.json()['workspace'], approved.json()['root_added']), ('beta', True))
        self.assertEqual(policy.roots('beta'), [folder])
        self.assertTrue((repo / '.imprint' / 'workspace.json').is_file())
        self.assertEqual(self.rows('workspace'), [])
        self.assertEqual(self.api.post(f"/api/workspace/requests/{asked['request']}/approve", json={}).status_code, 404)

    @unittest.skipIf(os.name == 'nt', 'symbolic links need privileges on Windows')
    def test_approving_a_folder_whose_project_file_is_a_link_says_so_and_approves_nothing(self):
        from imprint import workspace_policy as policy
        repo, asked = self.ask()
        outside = self.root / 'precious'
        outside.write_text('precious', encoding='utf-8')
        (repo / '.imprint').mkdir()
        (repo / '.imprint' / 'workspace.json').symlink_to(outside)
        refused = self.api.post(f"/api/workspace/requests/{asked['request']}/approve", json={})
        self.assertEqual(refused.status_code, 400)
        self.assertIn('workspace.json is a link', refused.json()['error'])
        self.assertEqual((outside.read_text(encoding='utf-8'), policy.roots('beta')), ('precious', []))
        self.assertEqual(len(self.rows('workspace')), 1)

    def test_declining_or_dismissing_forgets_it_and_approves_nothing(self):
        from imprint import workspace_policy as policy
        repo, asked = self.ask()
        declined = self.api.post(f"/api/workspace/requests/{asked['request']}/decline")
        self.assertEqual((declined.status_code, declined.json()['declined']), (200, True))
        self.assertEqual(self.rows('workspace'), [])
        self.ask('gamma')
        [row] = self.rows('workspace')
        self.assertTrue(self.dismiss(row)['dismissed'])
        self.assertEqual(self.rows('workspace'), [])
        self.assertEqual((policy.roots('beta'), policy.roots('gamma')), ([], []))
        self.assertFalse((repo / '.imprint').exists())

    def test_sharing_is_confirmed_with_the_approval(self):
        from imprint import workspace_policy as policy
        repo, _ = self.ask()
        policy.add_root(str(repo.parent), 'default')
        [row] = self.rows('workspace')
        self.assertEqual(row['approval']['overlaps'], ['default'])
        self.assertIn('It would share the folder with default.', row['reason'])
        refused = self.api.post(f"/api/workspace/requests/{row['approval']['id']}/approve", json={})
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(policy.roots('beta'), [])
        self.assertEqual(self.api.post(f"/api/workspace/requests/{row['approval']['id']}/approve",
                                       json={'allow_overlap': 'yes'}).status_code, 400)
        approved = self.api.post(f"/api/workspace/requests/{row['approval']['id']}/approve", json={'allow_overlap': True})
        self.assertEqual((approved.status_code, approved.json()['overlaps']), (200, ['default']))
