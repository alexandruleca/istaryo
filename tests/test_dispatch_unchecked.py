"""Reviews that could not run the tests covering the change (ADR 0683, T-zknpa)."""

import os
import time
from unittest.mock import patch

from imprint import tasks
from imprint.dispatch import clients, dispatched, guards, loop, status, store, unchecked, waiting
from imprint.tasks.actors import SYSTEM

from test_dispatch_clients import ClientsCase
from test_dispatch_guards import _from_another_device

ELSEWHERE = 'device-b'


def cannot(client='claude-code', system='linux', more=False, run='b-1'):
    """The tag of a review on a paired device whose client could not run the tests."""
    return {'run': run, 'role': 'review', 'outcome': 'unchecked', 'started': True,
            'unchecked': {'client': client, 'os': system, 'more': more}}


class UncheckedCase(ClientsCase):
    def setUp(self):
        super().setUp()
        dispatched.run(self.task, client='claude-code')  # worked: in Review
        status.switch('default', True)

    def review(self, how='unchecked', **how_else):
        with patch.dict(os.environ, {'FAKE_REVIEW': how}):
            return dispatched.run(self.task, role='review', **how_else)

    def reviewers(self):
        return [(state['id'], state['client']) for state in loop.reviews('default')]

    def notes(self):
        return [event['data'] for event in tasks.history(self.task) if event['kind'] == 'comment' and event['actor'] == 'system']

    def with_person(self):
        return 'user' in tasks.get(self.task)['assignees']


class NextReviewTests(UncheckedCase):
    def test_the_next_review_goes_to_another_client_and_no_work_starts(self):
        self.assertEqual(self.reviewers(), [(self.task, 'codex')])
        ended = self.review()

        self.assertEqual((ended['client'], ended['outcome']), ('codex', 'unchecked'), ended)
        state = tasks.get(self.task)
        self.assertEqual((state['status'], state['holder'], state['assignees']), ('review', None, []))
        self.assertEqual(self.notes()[-1]['dispatch']['unchecked']['client'], 'codex')
        # Codex did not do the work, yet the one client left is the worker's: a fresh session of it.
        self.assertEqual(self.reviewers(), [(self.task, 'claude-code')])
        self.assertEqual(loop.candidates('default'), [])
        self.assertEqual(dispatched.run(self.task, role='review')['client'], 'claude-code')
        self.assertEqual(tasks.get(self.task)['status'], 'done')

    def test_a_pin_on_the_client_that_could_not_yields(self):
        store.set_role_client('default', 'review', 'codex')
        self.review()
        self.assertEqual(self.reviewers(), [(self.task, 'claude-code')])

    def test_a_task_the_session_moved_to_ready_for_it_goes_back_to_review(self):
        # An older copy of the instructions says to return it (T-bmz46).
        ended = self.review('unchecked-ready', client='claude-code')
        self.assertEqual(ended['outcome'], 'unchecked', ended)
        state = tasks.get(self.task)
        self.assertEqual((state['status'], state['holder']), ('review', None))
        self.assertEqual(loop.candidates('default'), [])
        self.assertEqual(self.reviewers(), [(self.task, 'codex')])
        self.assertEqual(guards.worker_client(state, 'default'), 'claude-code')  # who did the work stays known

    def test_a_finding_beside_it_still_returns_the_task(self):
        ended = self.review('unchecked-finding', client='claude-code')
        self.assertEqual(ended['outcome'], 'returned', ended)
        self.assertEqual(tasks.get(self.task)['status'], 'ready')
        self.assertEqual([state['id'] for state in loop.candidates('default')], [self.task])
        # Once fixed, its review does not go to the client that cannot run the tests.
        dispatched.run(self.task, client='codex')
        self.assertEqual(self.reviewers(), [(self.task, 'codex')])

    def test_it_is_no_failure_and_no_round(self):
        self.enterContext(patch.dict(os.environ, {'IMPRINT_DISPATCH_REVIEW_ROUNDS': '2'}))
        self.review(client='codex')
        self.review('return', client='claude-code')
        self.assertEqual(tasks.get(self.task)['status'], 'ready')
        self.assertFalse(self.with_person())
        self.assertEqual(guards.failures_in_a_row(), 0)

    def test_words_that_only_mention_it_are_a_finding(self):
        for text, says in (('checks could not run here: x', True), ('> "Checks could not run here." x', True),
                           ('The checks could not run here', False), ('', False)):
            with self.subTest(text):
                self.assertIs(unchecked.said(text), says)


class PersonTests(UncheckedCase):
    def test_with_no_client_left_the_person_gets_it_with_the_reason(self):
        self.review()
        self.assertFalse(self.with_person())
        self.review()

        state = tasks.get(self.task)
        self.assertEqual((state['status'], state['assignees']), ('review', ['user']))
        [comment] = [c for c in tasks.user_inbox(mark=False) if c['task'] == self.task]
        self.assertIn('No client that may review this Task could run the tests', comment['text'])
        self.assertIn('Codex on ', comment['text'])
        self.assertIn('Claude Code on ', comment['text'])
        self.assertEqual((self.reviewers(), loop.candidates('default')), ([], []))
        self.assertIsNone(self.dispatcher().dispatch())
        # Taking themselves off it lets every client try again.
        tasks.ready_for_pickup(self.task, actor=tasks.USER)
        self.assertEqual(self.reviewers(), [(self.task, 'codex')])

    def dispatcher(self):
        dispatcher = loop.Dispatcher(interval=0, poll=0.05)
        self.addCleanup(dispatcher.stop, 'was stopped because the test ended')
        return dispatcher

    def test_mend_is_not_asked_to_send_it_round_again(self):
        self.review()
        self.review()
        events, state = tasks.history(self.task), tasks.get(self.task)
        for kind in ('assigned', 'comment'):
            row = {'id': f'{kind}:{self.task}', 'kind': kind, 'task': self.task}
            self.assertIn('its review is yours', waiting._persons(row, state, events))
        # Given for another reason, it is Mend's to look at again.
        tasks.assign(self.task, remove=['user'], actor=SYSTEM)
        tasks.assign(self.task, add=['user'], actor=SYSTEM)
        self.assertIsNone(waiting._persons(row, state, tasks.history(self.task)))

    def test_a_hand_back_by_mend_does_not_try_the_same_clients_again(self):
        self.review()
        self.review()
        tasks.assign(self.task, remove=['user'], actor=SYSTEM)
        self.assertEqual(self.reviewers(), [])
        self.dispatcher().dispatch()
        self.assertTrue(self.with_person())

    def test_the_round_limit_ends_it_while_clients_are_left(self):
        self.enterContext(patch.dict(os.environ, {'IMPRINT_DISPATCH_REVIEW_ROUNDS': '1'}))
        self.review()
        self.assertTrue(self.with_person())


class OtherDevicesTests(UncheckedCase):
    def reviews_there(self, on=True):
        tasks.announce_dispatching(ELSEWHERE, 'buildbox', on, workspace='default', roles=['review'] if on else [])

    def exhaust(self):
        self.review()
        self.review()

    def test_a_device_with_review_on_gets_its_turn_first(self):
        self.reviews_there()
        self.exhaust()
        self.assertFalse(self.with_person())
        self.assertEqual((tasks.get(self.task)['status'], self.reviewers()), ('review', []))
        where = loop._Places('default')
        self.assertEqual(unchecked.leave_all('default', where), [])
        with patch.object(unchecked.time, 'time', return_value=time.time() + unchecked.OTHERS_WAIT + 1):
            self.assertEqual(unchecked.leave_all('default', where), [self.task])
        self.assertTrue(self.with_person())

    def test_a_device_whose_clients_all_failed_is_not_waited_for(self):
        self.reviews_there()
        _from_another_device(self.task, cannot())
        self.exhaust()
        self.assertTrue(self.with_person())
        self.assertIn('Claude Code on buildbox', self.notes()[-1]['text'])

    def test_a_device_with_review_off_is_not_waited_for(self):
        self.reviews_there(on=False)
        self.exhaust()
        self.assertTrue(self.with_person())

    def test_a_client_that_failed_elsewhere_on_the_same_system_comes_last(self):
        here = unchecked._os(None)
        seen = [{'client': 'codex', 'os': here, 'more': True, 'device': ELSEWHERE, 'at': 1.0}]
        both = ['claude-code', 'codex']
        self.assertEqual(unchecked.able(both, seen, None), ['claude-code'])
        self.assertEqual(unchecked.able(['codex'], seen, None), ['codex'])  # a tool may be missing only there
        self.assertEqual(unchecked.able(both, [{**seen[0], 'os': 'plan9'}], None), both)
        self.assertEqual(unchecked.able(both, [], None), both)

    def test_a_malformed_tag_from_another_device_counts_for_nothing(self):
        for refused in ('codex', None, ['codex']):
            _from_another_device(self.task, {**cannot(), 'unchecked': refused})
        self.assertEqual(unchecked.of(tasks.get(self.task), 'default'), [])
        for wrong in ({'client': 'codex'}, {'client': 'Codex CLI', 'os': 'linux', 'more': True},
                      {'client': 'codex', 'os': 'linux', 'more': 1}):
            with self.assertRaises(ValueError):
                tasks.comment(self.task, 'x', actor=SYSTEM, dispatch={**cannot(), 'unchecked': wrong})


del ClientsCase  # imported for its fixtures: its own tests run in their module
