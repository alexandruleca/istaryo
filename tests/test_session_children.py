"""Who started a session, as its client reports it (ADR 0661)."""

import json
import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import agents_live, live_stores, opencode_sessions, session_children, session_stops, token_days, usage_collect
from test_agents_live import LiveCase, answer, codex, iso, prompt, token_count
from test_opencode_sessions import _v2

USED = {'input_tokens': 10, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 100, 'output_tokens': 5}


def sub_agent(record, parent, agent):
    return {**record, 'sessionId': parent, 'agentId': agent, 'isSidechain': True}


class UsageCase(LiveCase):
    """Live's folders, with the reader of token use started afresh."""

    def setUp(self):
        super().setUp()
        usage_collect.forget()
        self.addCleanup(usage_collect.forget)
        self.enterContext(patch.object(token_days, 'rates', token_days.Rates()))
        self.now = time.time()

    def claude(self, conversation, folder, records, *, name=None, workspace='default'):
        """A Claude Code session with its transcript."""
        sid = self.session('claude-code', folder, board=f'conversation:{conversation}', name=name, workspace=workspace)
        path = self.home / '.claude' / 'projects' / folder.replace('/', '-') / f'{conversation}.jsonl'
        return sid, self.transcript(path, [{**record, 'sessionId': conversation} for record in records])

    def sub(self, path, agent, records, *, parent=None, kind='Explore', nested=()):
        """A sub-agent's transcript beside its session's; ``parent`` as its lines name it."""
        folder = path.with_suffix('').joinpath('subagents', *nested)
        file = self.transcript(folder / f'agent-{agent}.jsonl', [sub_agent(record, parent or path.stem, agent) for record in records])
        file.with_suffix('.meta.json').write_text(json.dumps({'agentType': kind, 'description': 'Look at the private thing'}), encoding='utf-8')
        return file

    def rollout(self, name, meta, records=(), *, at=None):
        day = time.strftime('%Y/%m/%d', time.localtime(at or self.now))
        first = codex('session_meta', at or self.now - 60, {'id': name, 'timestamp': iso(at or self.now - 60), **meta})
        return self.transcript(self.home / '.codex' / 'sessions' / day / f'rollout-{name}.jsonl', [first, *records])

    def codex(self, name, folder='/home/u/code/shop', **meta):
        sid = self.session('codex', folder, board=f'conversation:{name}')
        path = self.rollout(name, {'cwd': folder, **meta}, [token_count(self.now - 50, 100, 40, 10, 100)])
        agents_live.agent_activity.record_transcript(name, 'codex', folder, str(path))
        return sid, path

    def cards(self):
        """Live once it has seen the sessions and their use was read."""
        agents_live.live(self.now)
        usage_collect.collect(self.now)
        return {card['id']: card for card in agents_live.live(self.now)['agents']}


class ChildrenTests(UsageCase):
    def test_a_claude_sub_agent_names_the_session_its_lines_name(self):
        folder = '/home/u/code/shop'
        records = [prompt('Fix it', self.now - 60), answer(self.now - 50, 'm1', usage=USED)]
        one, path = self.claude('c1', folder, records)
        two, other = self.claude('c2', folder, [prompt('More', self.now - 60), answer(self.now - 50, 'm2', usage=USED)])
        self.sub(path, 'a1', [answer(self.now - 40, 's1', usage=USED)])
        self.sub(path, 'a2', [answer(self.now - 30, 's2', usage=USED)], nested=('workflows', 'w1'))
        # It lies beside the first session, but its lines name the second one.
        self.sub(path, 'a3', [answer(self.now - 20, 's3', usage=USED)], parent='c2')
        cards = self.cards()
        self.assertEqual(cards[one]['parent'], {'state': 'person'})
        self.assertEqual((cards[one]['children']['count'], cards[one]['children']['tokens']), (2, 230))
        self.assertEqual([child['id'] for child in cards[two]['children']['recent']], ['c2/a3'])
        self.assertEqual({child['label'] for child in cards[one]['children']['recent']}, {'Explore'})
        self.assertNotIn('private', json.dumps(cards))
        # By Live's id, the Board's name and the client's own id.
        for name in (one, 'conversation:c1', 'c1'):
            self.assertEqual([child['id'] for child in session_children.children_of(name)], ['c1/a2', 'c1/a1'])

    def test_a_sub_agent_whose_client_names_no_parent_is_unknown_and_belongs_to_none(self):
        parent, _ = self.codex('t1')
        self.rollout('t2', {'cwd': '/home/u/code/shop', 'source': {'subagent': {'thread_spawn': {'parent_thread_id': 't1', 'agent_role': 'explorer'}}}},
                     [token_count(self.now - 40, 50, 0, 5, 50)])
        self.rollout('t3', {'cwd': '/home/u/code/shop', 'parent_thread_id': 't2'}, [token_count(self.now - 30, 60, 0, 5, 60)])
        lost, _ = self.codex('t4', source={'subagent': {'other': 'review'}})
        forked, _ = self.codex('t5', forked_from_id='t1')
        cards = self.cards()
        self.assertEqual(cards[lost]['parent'], {'state': 'unknown'})
        self.assertEqual([(child['id'], child['label']) for child in cards[parent]['children']['recent']], [('t3', None), ('t2', 'explorer')])
        self.assertEqual((cards[forked]['parent']['relation'], cards[forked]['parent']['session']), ('fork', parent))
        self.assertEqual(session_children.children_of('t2')[0]['id'], 't3')
        self.assertEqual(session_children.children_of(lost), [])

    def test_stopping_a_run_names_the_sub_agents_it_used_lately_and_reads_no_transcript(self):
        folder = '/home/u/code/shop'
        _, path = self.claude('c1', folder, [prompt('Go', self.now - 3000), answer(self.now - 50, 'm1', usage=USED)])
        self.sub(path, 'a1', [answer(self.now - session_stops.IN_USE - 60, 's1', usage=USED)])   # it finished long ago
        self.sub(path, 'a2', [answer(self.now - 30, 's2', usage=USED)])
        run = {'id': 'run1', 'role': 'work', 'conversation': 'c1', 'session': None}
        self.assertIsNone(session_stops.shown(run)['children'])   # nothing was read yet
        self.cards()
        with patch.object(usage_collect, 'refresh', side_effect=AssertionError('a polled page reads no transcript')):
            self.assertEqual(session_stops.shown(run)['children'],
                             [{'id': 'c1/a2', 'name': 'Explore', 'client': 'claude-code', 'task': None}])
            self.assertIsNone(session_stops.children({**run, 'conversation': None}))   # its client is still starting

    def test_a_child_with_a_card_of_its_own_names_the_card_that_started_it(self):
        parent, _ = self.codex('t1')
        child, _ = self.codex('t2', parent_thread_id='t1')
        cards = self.cards()
        self.assertEqual(cards[child]['parent']['session'], parent)
        self.assertEqual([c['session'] for c in cards[parent]['children']['recent']], [child])
        self.assertEqual(len(cards), 2)

    def test_two_conversations_of_one_host_and_a_child_stay_as_they_were_after_a_reconnect(self):
        folder = '/home/u/code/shop'
        one, path = self.claude('c1', folder, [prompt('One', self.now - 60), answer(self.now - 50, 'm1', usage=USED)])
        two, _ = self.claude('c2', folder, [prompt('Two', self.now - 60), answer(self.now - 50, 'm2', usage=USED)])
        self.sub(path, 'a1', [answer(self.now - 40, 's1', usage=USED)])
        before = self.cards()
        self.end(one, self.now - 5)
        again = self.session('claude-code', folder, board='conversation:c1')
        usage_collect.forget()   # and the dashboard restarted
        after = self.cards()
        self.assertEqual(after[again]['children'], before[one]['children'])
        self.assertEqual((after[again]['children']['count'], after[two]['children']['count']), (1, 0))

    def test_a_dispatched_session_was_started_by_its_run_and_clients_without_a_word_say_so(self):
        sid, _ = self.claude('c1', '/home/u/code/shop', [prompt('Go', self.now - 60), answer(self.now - 50, 'm1', usage=USED)])
        silent = self.session('cursor', '/home/u/code/shop')
        with patch.object(agents_live, '_runs', return_value=[{'id': 'run1', 'role': 'work', 'conversation': 'c1', 'session': None}]):
            cards = self.cards()
        self.assertEqual(cards[sid]['parent'], {'state': 'dispatcher', 'run': 'run1'})
        self.assertEqual((cards[silent]['parent'], cards[silent]['children']), ({'state': 'unreported'}, None))
        self.assertIsNone(session_children.children_of(silent))
        self.assertIsNone(session_children.children_of('conversation:nobody'))

    def test_history_names_them_too_and_another_workspaces_parent_only_by_its_id(self):
        parent, _ = self.codex('t1')
        child, _ = self.codex('t2', parent_thread_id='t1')
        self.cards()
        found = {session['id']: session for session in agents_live.history(agents_live.agent_activity.connected_sessions(), self.now)}
        self.assertEqual((found[parent]['children']['count'], found[child]['parent']['session']), (1, parent))
        agents_live.agent_activity._write("UPDATE agent_sessions SET workspace = 'other' WHERE id = ?", (parent,))
        self.assertEqual(self.cards()[child]['parent'], {'state': 'known', 'relation': 'child', 'conversation': 't1'})

    def test_a_relation_moves_no_claim(self):
        from imprint import tasks
        parent, _ = self.codex('t1')
        child, _ = self.codex('t2', parent_thread_id='t1')
        made = tasks.create('Fix the total', project='shop', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(made['id'], actor=tasks.agent('conversation:t1', 'grimforge', 'codex'), workspace='default')
        cards = self.cards()
        self.assertEqual((cards[parent]['task']['id'], cards[child]['task']), (made['id'], None))

    def test_a_paired_devices_card_shows_only_what_this_release_can_show(self):
        good = {'parent': {'state': 'known', 'relation': 'child', 'conversation': 'c1', 'name': 'x' * 500, 'more': 1},
                'children': {'count': 1, 'tokens': 5, 'last_at': 1.0, 'recent': [{'id': 'a', 'label': {}, 'tokens': -1}, 'no', {'id': 3}]}}
        card = session_children.validated(good)
        self.assertEqual(len(card['parent']['name']), 200)
        self.assertNotIn('more', card['parent'])
        self.assertEqual(card['children']['recent'], [{'id': 'a', 'label': None, 'last_at': None, 'tokens': 0, 'session': None}])
        for wrong in ({'parent': 'c1', 'children': 3}, {'parent': {'state': 'boss'}, 'children': {'count': 'two'}}):
            self.assertEqual(session_children.validated(wrong), {'parent': None, 'children': None})
        self.assertEqual(session_children.validated({'id': 'x'}), {})   # an older release sends neither


class OpenCodeChildrenTests(UsageCase):
    def test_what_a_sub_agent_used_is_exported_with_its_parent_and_nothing_it_said(self):
        now = int(self.now * 1000)
        reply = {'time': {'completed': now}, 'model': {'id': 'gpt-6-sol', 'providerID': 'openai'},
                 'tokens': {'input': 100, 'output': 20, 'reasoning': 5, 'cache': {'read': 300, 'write': 40}}}
        store = self.home / 'opencode'
        store.mkdir()
        _v2(store / 'opencode.db', [
            {'id': 'ses_top', 'cwd': '/w', 'updated': now, 'messages': [('msg_1', 'assistant', reply, [])]},
            {'id': 'ses_sub', 'cwd': '/w', 'parent': 'ses_top', 'updated': now,
             'messages': [('msg_2', 'user', {'text': 'secret words'}, []), ('msg_3', 'assistant', reply, [{'type': 'text', 'text': 'said'}])]}])
        source = live_stores._OpenCode(store / 'opencode.db')
        source.want(live_stores._folder('/w'), 0)
        self.assertTrue(source.take())
        path = source.path_of('ses_top')
        exported = Path(path).parent / opencode_sessions.CHILDREN / 'ses_sub.jsonl'
        said = exported.read_text(encoding='utf-8')
        self.assertNotIn('secret', said)
        self.assertNotIn('"said"', said)
        usage_collect.note(path, 'opencode', {'id': 's1', 'workspace': 'default'})
        usage_collect.collect(self.now)
        [child] = session_children.children_of('s1')
        self.assertEqual((child['id'], child['parent'], child['tokens']), ('ses_sub', 'ses_top', 460))
        # Learning still sees the conversation alone.
        self.assertEqual([p.name for p in opencode_sessions.export(store)], ['ses_top.jsonl'])
        self.assertTrue(exported.exists())


if __name__ == '__main__':
    unittest.main()
