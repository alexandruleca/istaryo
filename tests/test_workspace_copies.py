"""Copies to another workspace that an agent prepares and the person approves (ADR 0678)."""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from qdrant_client import models as qm

import test_indexing_retrieval as indexing
import test_live_link as live
from imprint import (cli_migrate, config, dashboard_auth, imprint_graph as kg, live_link, needs_you, person_notes, queue,
                     vectorstore as vs, workspace_copies as copies, workspace_copy_tool as tool)
from imprint.artifacts import changes as artifact_changes, search as artifact_search, store as artifact_store

AGENT = {'session': 'session:1', 'client': 'claude-code'}


class CopyTests(unittest.TestCase):
    records = indexing.StorageTests.records
    cleanup = indexing.StorageTests.cleanup

    def setUp(self):
        indexing.StorageTests.setUp(self)
        self.addCleanup(kg._close_all)
        env = patch.dict(os.environ, {'IMPRINT_WORKSPACE': '', 'IMPRINT_DISPATCH_RUN': ''})
        env.start()
        self.addCleanup(env.stop)
        # The vectors are all alike here, so what a search finds is told by its words.
        cut = patch('imprint.read_api.RELEVANCE_THRESHOLD', 2.0), patch('imprint.read_api.RELEVANCE_LEXICAL_MIN', 0.01)
        for one in cut:
            one.start()
            self.addCleanup(one.stop)
        jobs = patch.object(queue, '_notify_dispatcher')
        jobs.start()
        self.addCleanup(jobs.stop)
        vs.store_batch(self.records(['checkout widget one', 'checkout widget two'], project='payment-gateway',
                                    source='payment-gateway/app.py'))
        vs.store_batch(self.records(['the payment gateway retries', 'unrelated part'], project='shop', source='shop/pay.py'))
        vs.store_batch(self.records(['orders are blue', 'stock is red'], project='shop', source='shop/stock.py'))
        vs.store_batch([{**record, 'tags': {'lang': 'conversation'}} for record in self.records(
            ['we chose the payment gateway', 'another client was mentioned here'], project='talks', source='conversation/1')])
        self.decision = vs.store('Decision: the payment gateway signs webhooks', project='shop')
        kg.add('gateway', 'uses', 'webhooks', source='payment-gateway/app.py')
        kg.add('talk', 'names', 'another client', source='conversation/1')

    def held(self, workspace):
        client, coll = vs._ensure_collection(workspace)
        return sorted(row.payload['content'] for row in client.scroll(coll, with_payload=True, limit=100)[0])

    def found(self, subject='payment gateway', **more):
        return copies.find(subject, workspace='default', **AGENT, **more)

    def item(self, held, kind, key=None):
        return next(item for item in held['items'] if item['kind'] == kind and key in (None, item['key']))

    def asked(self, items=None, to='gateway', **more):
        return copies.ask(self.found()['id'], to, items, workspace='default', **AGENT, **more)

    def approved(self, held, leave_out=None):
        copies.approve(held['id'], copies.seal(held), leave_out)
        return copies.run(held['id'])

    def api(self):
        from imprint.api import app
        return TestClient(app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))

    # ── Finding ──

    def test_what_fits_is_listed_by_what_it_belongs_to(self):
        held = self.found()
        project = self.item(held, 'project')
        self.assertEqual((project['key'], project['memories'], project['wider']), ('payment-gateway', 2, False))
        self.assertEqual(self.item(held, 'source')['key'], 'shop/pay.py')
        self.assertEqual(self.item(held, 'memory')['key'], self.decision)
        talk = self.item(held, 'passages')
        self.assertEqual((talk['key'], len(talk['ids']), talk['memories']), ('conversation/1', 1, 2))
        self.assertNotIn('shop/stock.py', {item['key'] for item in held['items']})
        self.assertNotIn('payment-gateway/app.py', {item['key'] for item in held['items']}, 'its project is listed')

    def test_a_project_with_only_a_shared_word_is_wider_and_goes_only_when_named(self):
        vs.store_batch(self.records(['tea'], project='payment', source='payment/tea.md'))
        held = self.found('payment gateway for shops abroad')
        wide = self.item(held, 'project', 'payment')
        self.assertTrue(wide['wider'])
        asked = copies.ask(held['id'], 'gateway', workspace='default')
        self.assertFalse(self.item(asked, 'project', 'payment')['asked'])
        inside = self.item(held, 'source', 'payment/tea.md')['n']
        with self.assertRaisesRegex(copies.CopyError, f'but items {inside}, which you left out'):
            copies.ask(held['id'], 'gateway', [wide['n']], workspace='default')
        asked = copies.ask(held['id'], 'gateway', [wide['n'], inside], workspace='default')
        self.assertEqual([item['n'] for item in asked['items'] if item['asked']], [inside], 'the project adds nothing to its source')
        self.assertEqual(asked['counts']['empty'], [wide['n']])

    def test_another_name_adds_to_the_same_copy(self):
        held = self.found()
        more = copies.find('stock', workspace='default', copy=held['id'])
        self.assertEqual(more['id'], held['id'])
        self.assertEqual([self.item(more, 'source', 'shop/stock.py')['n']], more['added'])
        self.assertEqual(copies.find('stock', workspace='default', copy=held['id'])['added'], [])

    def test_a_copy_is_only_its_own_workspaces(self):
        held = self.found()
        config.register_workspace('other')
        for call in (lambda: copies.get(held['id'], 'other'), lambda: copies.ask(held['id'], 'x', workspace='other'),
                     lambda: copies.find('stock', workspace='other', copy=held['id'])):
            with self.assertRaises(LookupError):
                call()

    # ── Asking ──

    def test_asking_creates_and_copies_nothing(self):
        held = self.asked()
        self.assertEqual(held['state'], copies.WAITING)
        self.assertNotIn('gateway', config.get_known_workspaces())
        # The project's two, the source's two, one passage and the decision.
        self.assertEqual({key: held['counts'][key] for key in ('memories', 'sources', 'existing', 'facts', 'target_exists')},
                         {'memories': 6, 'sources': 3, 'existing': 0, 'facts': 1, 'target_exists': False})
        with self.assertRaises(copies.CopyError):
            copies.run(held['id'])
        self.assertNotIn('gateway', config.get_known_workspaces())

    def test_what_cannot_be_asked_for(self):
        held = self.found()
        for to, items in (('default', None), ('../x', None), ('', None), ('gateway', [99])):
            with self.subTest(to=to, items=items), self.assertRaises(copies.CopyError):
                copies.ask(held['id'], to, items, workspace='default')

    # ── Approving ──

    def test_an_approved_copy_takes_the_list_and_leaves_the_originals(self):
        before = self.held('default')
        result = self.approved(self.asked())
        self.assertEqual(self.held('gateway'), [
            'Decision: the payment gateway signs webhooks', 'checkout widget one', 'checkout widget two',
            'the payment gateway retries', 'unrelated part', 'we chose the payment gateway'])
        self.assertEqual(self.held('default'), before)
        self.assertEqual((result['memories'], result['facts']), (6, 1))
        self.assertEqual([fact['object'] for fact in kg.query(workspace='gateway')], ['webhooks'],
                         'a conversation of which only a passage goes keeps its facts')
        self.assertEqual(config.get_active_workspace(), 'default')

    def test_a_whole_conversation_goes_only_when_it_is_named(self):
        held = self.found()
        talk = self.item(held, 'passages')['n']
        self.approved(copies.ask(held['id'], 'gateway', [talk], [talk], workspace='default'))
        self.assertEqual(self.held('gateway'), ['another client was mentioned here', 'we chose the payment gateway'])
        self.assertEqual([fact['object'] for fact in kg.query(workspace='gateway')], ['another client'])

    def test_the_person_can_leave_items_out(self):
        held = self.asked()
        self.approved(held, [item['n'] for item in held['items'] if item['kind'] != 'memory'])
        self.assertEqual(self.held('gateway'), ['Decision: the payment gateway signs webhooks'])
        again = self.asked(to='second')
        with self.assertRaises(copies.CopyError):
            copies.approve(again['id'], copies.seal(again), [item['n'] for item in again['items']])

    def test_an_item_left_out_stays_out_also_where_a_topic_or_a_project_holds_it(self):
        vs.store_batch([{**record, 'tags': {'lang': 'conversation', 'topics': ['gateway']}} for record in self.records(
            ['the payment gateway key', 'what another client earns'], project='talks', source='conversation/2')])
        vs.store_batch([{**record, 'tags': {'topics': ['gateway']}} for record in self.records(['tagged alone'], source='other.md')])
        held = self.found()
        topic, talk = self.item(held, 'topic')['n'], self.item(held, 'passages', 'conversation/2')['n']
        listed = copies.ask(held['id'], 'first', [topic, talk], workspace='default')
        self.assertEqual((self.item(listed, 'topic')['memories'], listed['counts']['memories'], listed['counts']['out']), (1, 2, []))
        self.approved(listed)
        self.assertEqual(self.held('first'), ['tagged alone', 'the payment gateway key'], 'the topic brings no other passage of it')
        held = self.found()
        self.approved(copies.ask(held['id'], 'second', [topic, talk], workspace='default'), [talk])
        self.assertEqual(self.held('second'), ['tagged alone'])
        held = self.found()
        asked = tool.answer('ask', copy=held['id'], to='third', items=[topic], workspace='default')
        self.assertIn(f'Left out, although a project or topic you took holds them: {talk}.', asked)
        self.approved(copies.get(held['id']))
        self.assertEqual(self.held('third'), ['tagged alone'])

    def test_what_two_ticked_items_hold_goes_only_with_both(self):
        vs.store_batch([{**record, 'tags': {'topics': ['gateway']}} for record in self.records(
            ['in both'], project='payment-gateway', source='payment-gateway/both.py')])
        for leave_out, copied in (('topic', ['checkout widget one', 'checkout widget two']), ('project', []), (None, 3)):
            held = self.found()
            both = [self.item(held, kind)['n'] for kind in ('project', 'topic')]
            to = f'without-{leave_out}'.lower()
            held = copies.ask(held['id'], to, both, workspace='default')
            self.approved(held, [self.item(held, leave_out)['n']] if leave_out else None)
            self.assertEqual(self.held(to) if leave_out else len(self.held(to)), copied)

    def test_what_came_after_the_question_is_not_copied(self):
        note, artifact = self.written()
        held = self.found()
        held = copies.ask(held['id'], 'gateway', workspace='default')
        shown = held['counts']
        vs.store_batch(self.records(['a contract of another client'], project='payment-gateway', source='payment-gateway/later.md'))
        vs.store_batch(self.records(['said later'], project='shop', source='shop/pay.py'))
        kg.add('another client', 'pays', 'monthly', source='payment-gateway/app.py')
        person_notes.index(person_notes.create('Written later', 'Later', project='payment-gateway', workspace='default')['id'], 'default')
        artifact_changes.publish(artifact['id'], base=artifact['versions'][-1]['id'], files={'index.html': '<h1>Another client</h1>'},
                                 note='Another client', workspace='default')
        result = self.approved(held)
        self.assertEqual([result[key] for key in ('memories', 'facts', 'notes', 'artifacts')],
                         [shown[key] for key in ('memories', 'facts', 'notes', 'artifacts')])
        self.assertFalse({'a contract of another client', 'said later'} & set(self.held('gateway')))
        with artifact_store.reading('gateway') as conn:
            [state] = artifact_store.states(conn)
        self.assertEqual(artifact_store.get_file('gateway', state['versions'][-1]['files'][0]['sha256']), b'<h1>Payment gateway</h1>')
        # Asked again, the same items are another list.
        again = copies.ask(self.found()['id'], 'gateway', workspace='default')
        self.assertGreater(again['counts']['memories'], shown['memories'])

    def test_a_note_that_changed_and_an_artifact_that_went_are_left_out_by_name(self):
        note, artifact = self.written()
        held = copies.ask(self.found()['id'], 'gateway', workspace='default')
        person_notes.update(note['id'], revision=note['revision'], body='Call them about another client', workspace='default')
        artifact_changes.delete(artifact['id'], workspace='default')
        result = self.approved(held)
        self.assertEqual((result['notes'], result['artifacts'], len(result['left'])), (0, 0, 2), result)
        self.assertTrue(any('changed after the list was made' in line for line in result['left']), result)
        self.assertTrue(any('no longer here' in line for line in result['left']), result)
        self.assertIn('Left out: ', tool.answer('status', copy=held['id'], workspace='default'))

    def test_memories_and_facts_that_went_before_the_copy_are_counted_as_left_out(self):
        held = self.asked()
        vs.delete_by_source('payment-gateway/app.py', workspace='default')
        with kg._connection('default') as conn:
            conn.execute('DELETE FROM facts')
            conn.commit()
        result = self.approved(held)
        self.assertEqual(result['memories'] + int(result['left'][0].split()[0]), held['counts']['memories'])
        self.assertIn('changed or removed after the list was made', result['left'][0])
        self.assertTrue(result['left'][1].startswith('1 fact changed or removed'), result)
        self.assertIn('Left out: ', tool.answer('status', copy=held['id'], workspace='default'))

    def test_what_is_gone_when_the_person_is_asked_is_not_on_the_list(self):
        note, artifact = self.written()
        found = self.found()
        numbers = sorted([self.item(found, 'note')['n'], self.item(found, 'artifact')['n']])
        with patch.object(person_notes, '_unindex'):
            person_notes.trash(note['id'], 'default')
        artifact_changes.delete(artifact['id'], workspace='default')
        said = tool.answer('ask', copy=found['id'], to='gateway', workspace='default')
        self.assertIn(f'gone or has a number of its own: {numbers[0]}, {numbers[1]}.', said)
        shown = copies.public(copies.get(found['id']))
        self.assertFalse({'note', 'artifact'} & {item['kind'] for item in shown['items']})
        with self.assertRaisesRegex(copies.CopyError, 'hold nothing any more'):
            copies.ask(found['id'], 'gateway', numbers, workspace='default')

    def test_the_same_items_that_hold_more_are_another_list(self):
        held = self.asked([1])
        vs.store_batch(self.records(['later'], project='payment-gateway', source='payment-gateway/later.md'))
        now = copies.ask(held['id'], 'gateway', [1], workspace='default')
        with self.assertRaises(copies.Changed):
            copies.approve(held['id'], copies.seal(held))
        self.assertEqual(self.approved(now)['memories'], 3)

    def test_an_agent_that_goes_on_does_not_undo_the_persons_answer(self):
        for step, call in (('_found', lambda copy: self.found('stock', copy=copy)),
                           ('_measured', lambda copy: copies.ask(copy, 'gateway', workspace='default'))):
            for decide, state in ((lambda held: copies.approve(held['id'], copies.seal(held)), copies.COPYING),
                                  (lambda held: copies.decline(held['id']), copies.DECLINED)):
                if (step, state) == ('_measured', copies.DECLINED):
                    continue  # asking again after a decline is allowed
                held, real = self.asked(), getattr(copies, step)

                def meanwhile(*args, **more):
                    decide(held)
                    return real(*args, **more)
                with self.subTest(step=step, state=state), patch.object(copies, step, meanwhile), self.assertRaises(copies.CopyError):
                    call(held['id'])
                self.assertEqual(copies._read(held['id'])['state'], state)

    def test_a_note_in_the_trash_goes_neither_as_a_note_nor_as_its_text(self):
        note, _ = self.written()
        with patch.object(person_notes, 'index'):
            person_notes.trash(note['id'], 'default')
        held = self.found()
        self.assertNotIn('note', {item['kind'] for item in held['items']})
        self.approved(copies.ask(held['id'], 'gateway', workspace='default'))
        self.assertFalse(any('Call them' in content for content in self.held('gateway')))

    def test_contents_are_forgotten_once_nobody_can_approve_them(self):
        def kept():
            with copies._db() as conn:
                return conn.execute('SELECT count(*) FROM contents').fetchone()[0]
        held = self.asked()
        self.assertEqual(kept(), 7)  # six memories and a fact
        copies.decline(held['id'])
        self.assertEqual(kept(), 0)
        self.approved(self.asked())
        self.assertEqual(kept(), 0)

    def test_only_the_list_that_was_shown_can_be_approved(self):
        held = self.asked([1])
        shown = copies.seal(held)
        copies.ask(held['id'], 'gateway', workspace='default')
        for seal in (shown, '', None):
            with self.subTest(seal=seal), self.assertRaises(copies.Changed):
                copies.approve(held['id'], seal)
        now = copies.ask(held['id'], 'elsewhere', [1], workspace='default')
        self.assertNotEqual(copies.seal(now), shown, 'another target is another list')
        copies.find('stock', workspace='default', copy=held['id'])
        with self.assertRaises(LookupError):  # searching on takes the question back
            copies.approve(held['id'], copies.seal(now))

    def test_a_declined_copy_copies_nothing(self):
        held = self.asked()
        copies.decline(held['id'])
        for call in (lambda: copies.approve(held['id'], copies.seal(held)), lambda: copies.decline(held['id'])):
            with self.assertRaises(LookupError):
                call()
        with self.assertRaises(copies.CopyError):
            copies.run(held['id'])
        self.assertNotIn('gateway', config.get_known_workspaces())

    def test_a_copy_that_stopped_can_be_tried_again(self):
        held = self.asked()
        with patch.object(cli_migrate, 'transfer', side_effect=RuntimeError('disk full')), self.assertRaises(RuntimeError):
            self.approved(held)
        stopped = copies.get(held['id'])
        self.assertEqual((stopped['state'], stopped['result']), (copies.FAILED, {'error': 'disk full'}))
        self.assertEqual([waiting['id'] for waiting in copies.waiting()], [held['id']])
        self.assertEqual(self.approved(stopped)['memories'], 6)
        self.assertEqual(copies.waiting(), [])

    def test_a_copy_whose_job_is_gone_has_stopped(self):
        held = self.asked()
        copies.approve(held['id'], copies.seal(held))
        self.assertEqual(copies.get(held['id'])['state'], copies.COPYING)
        with patch.object(queue, 'get_job', return_value={'status': 'failed'}):
            self.assertEqual(copies.get(held['id'])['state'], copies.FAILED)

    # ── Notes and Artifacts ──

    def written(self):
        note = person_notes.create('Call them about the payment gateway', 'Gateway call', workspace='default')
        person_notes.index(note['id'], 'default')
        artifact = artifact_changes.create(title='Payment gateway plan', description='How the payment gateway is built.',
                                           files={'index.html': '<h1>Payment gateway</h1>'}, workspace='default')
        artifact_search.index('default', artifact['id'])
        return note, artifact

    def test_notes_and_artifacts_are_copied_as_such_and_once(self):
        note, artifact = self.written()
        held = self.asked()
        self.assertEqual((held['counts']['notes'], held['counts']['artifacts'], held['counts']['memories']), (1, 1, 6))
        result = self.approved(held)
        self.assertEqual((result['notes'], result['artifacts'], result['left']), (1, 1, []))
        copied = person_notes.list_notes('gateway')['notes']
        self.assertEqual([(one['title'], one['made_by']) for one in copied], [('Gateway call', 'person')])
        self.assertNotEqual(copied[0]['id'], note['id'])
        with artifact_store.reading('gateway') as conn:
            [state] = artifact_store.states(conn)
        self.assertEqual((state['title'], state['versions'][-1]['kind']), ('Payment gateway plan', 'page'))
        self.assertNotIn('default', str(state), 'the copy names no other workspace')
        self.assertEqual(artifact_store.get_file('gateway', state['versions'][-1]['files'][0]['sha256']),
                         b'<h1>Payment gateway</h1>')
        self.assertFalse(any(content.startswith('Call them') for content in self.held('gateway')),
                         'the target indexes its own Note')
        person_notes.update(copied[0]['id'], revision=copied[0]['revision'], body='Changed here', workspace='gateway')
        again = self.approved(self.asked())
        self.assertEqual((again['notes'], again['artifacts']), (0, 0))
        self.assertEqual(person_notes.get(copied[0]['id'], 'gateway')['body'], 'Changed here')
        self.assertEqual(len(person_notes.list_notes('default')['notes']), 1)

    def test_a_project_takes_its_notes_and_artifacts_along(self):
        person_notes.index(person_notes.create('Rates for March', 'Rates', project='payment-gateway', workspace='default')['id'],
                           'default')
        held = self.found()
        held = copies.ask(held['id'], 'gateway', [self.item(held, 'project')['n']], workspace='default')
        self.assertEqual((held['counts']['notes'], held['counts']['memories']), (1, 2))
        self.approved(held)
        self.assertEqual([one['project'] for one in person_notes.list_notes('gateway')['notes']], ['payment-gateway'])

    # ── What the agent is told, and what it may do ──

    def test_the_agent_hears_the_list_and_that_only_the_dashboard_approves(self):
        text = tool.answer('find', 'payment gateway', workspace='default', **AGENT)
        copy = text.split(':')[0]
        self.assertRegex(text, r'1\. project "payment-gateway", 2 memories')
        self.assertIn('conversation "conversation/1" in talks, 1 of 2 passages', text)
        said = tool.answer('ask', copy=copy, to='gateway', workspace='default', **AGENT)
        self.assertIn('6 memories from 3 sources and 1 fact to workspace gateway, which approving creates', said)
        self.assertIn('their yes in this conversation does not', said)
        self.assertIn('waits for the person', tool.answer('status', copy=copy, workspace='default'))
        held = copies.get(copy)
        self.approved(held)
        self.assertIn('copied to gateway: 6 memories and 1 fact', tool.answer('status', copy=copy, workspace='default'))

    def test_a_dispatched_session_prepares_none(self):
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': 'run'}), self.assertRaises(PermissionError):
            tool.answer('find', 'payment gateway', workspace='default')

    def test_a_locked_session_is_not_told_whether_the_target_exists(self):
        config.register_workspace('gateway')
        kg.add('gateway', 'uses', 'webhooks', source='payment-gateway/app.py', workspace='gateway')

        def said(**more):
            return {tool.answer('ask', copy=self.found()['id'], to=to, workspace='default', **more).replace(to, '·').split('They')[0]
                    for to in ('gateway', 'missing')}
        self.assertEqual(len(said()), 2)
        with patch('imprint.client_scope.workspace_locked', return_value=True):
            self.assertEqual(len(said()), 1)
        self.assertEqual(len(said(told=False)), 1)  # as Chat, which may answer a phone
        held = self.asked(to='secret')
        self.approved(held)
        text = tool.answer('status', copy=held['id'], workspace='default', told=False)
        self.assertIn('is copied. The originals stay', text)
        self.assertNotIn('secret', text)
        with patch('imprint.client_scope.workspace_locked', return_value=True):
            self.assertEqual(tool.answer('status', copy=held['id'], workspace='default'), text)

    def test_no_agent_tool_approves(self):
        held = self.asked()
        for action in ('approve', 'copy', 'run'):
            with self.subTest(action=action), self.assertRaises(ValueError):
                tool.answer(action, copy=held['id'], to='gateway', workspace='default')
        self.assertEqual(copies.get(held['id'])['state'], copies.WAITING)

    # ── The dashboard ──

    def test_needs_you_shows_the_list_and_dismissing_declines(self):
        held = self.asked()
        [row] = [row for row in needs_you.rows('default', live={'devices': []})['rows'] if row['kind'] == 'copy']
        self.assertEqual(row['id'], f'copy:{held["id"]}')
        self.assertEqual(row['title'], 'Copy “payment gateway” to a new workspace gateway')
        self.assertIn('Claude Code asks to copy 6 memories', row['reason'])
        self.assertEqual(len(row['copy']['items']), len([item for item in held['items'] if item['asked']]))
        self.assertTrue(needs_you.dismiss(row['id']))
        self.assertEqual(copies.get(held['id'])['state'], copies.DECLINED)

    def test_the_devices_a_target_syncs_with_are_named(self):
        config.register_workspace('gateway')
        pairs = [{'workspace': 'gateway', 'state': 'active', 'enabled': True, 'peer': {'hostname': 'Laptop'}},
                 {'workspace': 'gateway', 'state': 'active', 'enabled': False, 'peer': {'hostname': 'Paused'}},
                 {'workspace': 'default', 'state': 'active', 'enabled': True, 'peer': {'hostname': 'Other'}}]
        with patch('imprint.sync_pairs.pairs', return_value=pairs):
            self.assertEqual(copies.public(self.asked())['reaches'], ['Laptop'])

    def test_the_api_approves_the_shown_list_only_for_the_person(self):
        held = self.asked()
        url = f'/api/workspace/copies/{held["id"]}'
        api = self.api()
        for decision in ('approve', 'decline'):
            self.assertEqual(api.post(f'{url}/{decision}', json={'seal': copies.seal(held)}).status_code, 403)
        self.assertEqual(copies.get(held['id'])['state'], copies.WAITING)
        api.headers[dashboard_auth.HEADER] = api.app.state.dashboard_secret
        shown = api.get(url).json()
        self.assertEqual(api.post(f'{url}/approve', json={'seal': 'x' * 32}).status_code, 409)
        answer = api.post(f'{url}/approve', json={'seal': shown['seal'], 'leave_out': [shown['items'][0]['n']]})
        self.assertEqual((answer.status_code, answer.json()['state']), (200, 'copying'))
        self.assertEqual(len(answer.json()['items']), len(shown['items']) - 1)
        self.assertEqual(api.post(f'{url}/decline').status_code, 404)
        [job] = [job for job in queue.list_queue()['queued'] if job['command'] == copies.COMMAND]
        self.assertEqual(queue._build_argv(job['command'], job['body'])[-2:], ['imprint.workspace_copies', held['id']])

    # ── A paired phone ──

    def phone(self, *shared, answers=True):
        """The live link of a phone that shares these workspaces of this device."""
        pairs = [{**live.pair(f'p{n}', live.B, workspace=name), 'lets_peer_answer': answers} for n, name in enumerate(shared)]
        link = live_link.Link(*live_link.plans(pairs, live.A)[live.B], live.identity(live.A))
        ids = [pair['id'] for pair in pairs]
        link.theirs, link.online, link._channel = live_link._their_pairs({'sends': ids, 'receives': ids}), True, object()
        now = patch('imprint.sync_pairs.pairs', side_effect=lambda **_: pairs)
        now.start()
        self.addCleanup(now.stop)
        return link

    def decide(self, link, held, **body):
        return live_link._decide_copy(link, link._channel, {'copy': held['id'], 'seal': copies.seal(held), 'approve': True, **body})

    def rows(self, *shared):
        return [row for row in needs_you.device_rows(frozenset(shared)) if row['kind'] == 'copy']

    def test_a_phone_that_shares_the_workspace_sees_the_list_and_decides(self):
        config.register_workspace('other')
        held = self.asked()
        self.assertEqual(self.rows('other'), [])
        [row] = self.rows('default')
        shown, seen = row['copy'], copies.public(held)
        self.assertEqual((row['workspace'], shown['seal'], shown['to'], shown['items']), ('default', seen['seal'], 'gateway', seen['items']))
        self.assertTrue({'session', 'job', 'result'}.isdisjoint(shown))
        link = self.phone('default')
        with self.assertRaises(copies.Changed):
            self.decide(link, held, seal='0' * 32)
        first = shown['items'][0]['n']
        self.assertEqual(self.decide(link, held, leave_out=[first]), {'state': 'copying'})
        self.assertIn('approved ' + held['id'] + ' on host-b;', tool.answer('status', copy=held['id'], workspace='default'))
        self.assertNotIn(first, [item['n'] for item in copies.public(copies.get(held['id']))['items']])
        self.assertEqual(self.rows('default'), [])
        with self.assertRaises(LookupError):
            self.decide(link, held, approve=False)

    def test_a_phone_decides_only_where_it_may_answer_agents(self):
        held = self.asked()
        for shared, answers, error in (('default', False, live_link.LinkError), ('other', True, LookupError)):
            link = self.phone(shared, answers=answers)
            for approve in (True, False):
                with self.assertRaises(error):
                    self.decide(link, held, approve=approve)
        with self.assertRaises(live_link.LinkError):
            self.decide(self.phone('default'), held, approve='yes')
        self.assertEqual(copies.get(held['id'])['state'], copies.WAITING)
        self.assertEqual(self.decide(self.phone('default'), held, approve=False), {'state': 'declined'})

    def test_a_phone_is_not_told_of_a_workspace_it_does_not_share(self):
        config.register_workspace('gateway')
        held = self.asked()
        [row] = self.rows('default')
        self.assertNotIn('copy', row)
        self.assertNotIn('gateway', (row['title'] + row['reason']).replace('payment gateway', ''))
        self.assertNotIn('fact', row['reason'], 'how many are new says what is there')
        with self.assertRaisesRegex(live_link.LinkError, 'Decide on this copy on'):
            self.decide(self.phone('default'), held)
        self.assertEqual(self.rows('default', 'gateway')[0]['copy']['to'], 'gateway')
        self.assertEqual(self.decide(self.phone('default', 'gateway'), held), {'state': 'copying'})

    def test_a_list_that_arrives_in_part_cannot_be_approved(self):
        self.asked()
        [row] = self.rows('default')
        for broken in ({'items': [*row['copy']['items'], {'n': 9}]}, {'items': []}, {'seal': None}, {'state': 'copying'}):
            with self.subTest(broken=broken):
                [read] = needs_you.link_rows([{**row, 'copy': {**row['copy'], **broken}}], frozenset({'default'}))
                self.assertNotIn('copy', read)

    def test_a_deleted_workspace_takes_its_copies_along(self):
        from imprint import workspace_policy
        held = self.asked()
        workspace_policy.remove_workspace('gateway')
        with self.assertRaises(LookupError):
            copies.get(held['id'])


if __name__ == '__main__':
    unittest.main()
