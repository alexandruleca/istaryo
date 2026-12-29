"""The live link between paired devices (ADR 0251, T-byg45).

Two links in one process over a local relay, the pairs that decide which
links exist, and two device processes, each with its own data directory
and pair, over one relay this test runs."""
import asyncio
import contextlib
import importlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from websockets.asyncio.server import serve

from imprint import live_link, sync_pairs
from imprint.live_link import Link, LinkError, Plan, Scope, plans, room_for, shared
from test_sync_live import Relay
from emulation import slack, until

REPO = Path(__file__).resolve().parents[1]
A, B = 'aaaaaaaa', 'bbbbbbbb'
SECRET = '5e' * 32


def identity(fingerprint):
    return {'fingerprint': fingerprint, 'hostname': 'device-' + fingerprint[0], 'user': 'u', 'os': 'linux'}


def agent(id_, workspace, state='working'):
    return {'id': id_, 'name': 'agent-' + id_, 'client': 'claude-code', 'workspace': workspace, 'state': state,
            'activity': {'kind': 'tool', 'since': 1.0}, 'task': None, 'messages': [], 'prompts': [], 'actions': []}


def report(device, agents):
    """A Live report as agents_live.live() makes one, with what is never shared."""
    return {'now': time.time(), 'device': device, 'agents': agents,
            'others': [{'name': 'holder', 'device': 'cccccccc', 'task': 'T-other', 'title': 'Elsewhere'}],
            'prompts': [{'id': 'unmatched', 'session': 'x', 'cwd': '/private'}],
            'counts': {'working': len(agents)}, 'today': [{'client': 'claude-code', 'output': 99}]}


REPORT_B = report(B, [agent('b1', 'default'), agent('b2', 'private', 'waiting'), agent('b3', None, 'idle')])
REPORT_A = report(A, [agent('a1', 'default')])


def scope(*pairs):
    """Pairs that go both ways, each (id, workspace here, workspace there)."""
    return Scope(tuple((id_, here) for id_, here, _ in pairs), tuple((id_, there) for id_, _, there in pairs))


ONE = scope(('p1', 'default', 'default'))
BOTH = scope(('p1', 'default', 'default'), ('p2', 'private', 'private'))


def _soon(ready, seconds=20) -> bool:
    end = time.monotonic() + slack(seconds)
    while not ready():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


def ids(report):
    return None if report is None else [x['id'] for x in report['agents']]


class SendingTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_shared_device_rows_travel_bounded_and_without_private_approval_details(self):
        from imprint import needs_you
        link = Link(Plan(A, 'live_test', SECRET, 'ws://127.0.0.1', False, 'device-a'), BOTH, identity(B))
        link.theirs = live_link._their_pairs(ONE.told())
        request = {'id': 'root', 'workspace': 'default', 'client': 'codex', 'folder': '/work', 'asked_at': 500,
                   'session': 'private session', 'file': 'private file', 'overlaps': ['private']}
        symptoms = [{'kind': 'symptom', 'workspace': 'default', 'id': f'symptom:test:{n}', 'since': n,
                     'title': 'CI', 'reason': 'x' * 500, 'facts': 'private details'} for n in range(60)]
        token = 'ghp_' + 'a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8'
        symptoms[58]['reason'] = f'Check {token} ' + 'x' * 500
        with patch('imprint.agents_live.live', return_value=REPORT_B), \
                patch('imprint.token_days.read', return_value=[]), \
                patch('imprint.workspace_policy.use_requests', return_value=[request, {**request, 'workspace': 'private'}]), \
                patch('imprint.dispatch.symptoms.needs_you_rows', return_value=symptoms) as read, \
                patch('imprint.dispatch.mend_log.needs_you_rows', return_value=[]), \
                patch('imprint.board_device.enabled', return_value=True), \
                patch('imprint.needs_you._dismissed', return_value=['symptom:test:59']):
            self.assertNotIn('needs_you', await link._read_report())  # an action check
            result = await link._read_report(for_peer=True)
        read.assert_called_once_with('default')
        sent = shared(result, link.workspaces)
        self.assertEqual(len(sent['needs_you']), 50)
        approval, first = sent['needs_you'][:2]
        self.assertEqual(approval['approval'], {'workspace': 'default', 'folder': '/work', 'client': 'codex', 'asked_at': 500})
        self.assertNotIn('private', json.dumps(sent['needs_you']))
        self.assertNotIn(token, first['reason'])
        self.assertEqual(first['id'], 'symptom:test:58')
        self.assertEqual(len(first['reason']), needs_you.REASON_CHARS)
        self.assertEqual(link._taken(sent)['needs_you'], sent['needs_you'])
        self.assertEqual(link._taken({'agents': [], 'needs_you': 7})['needs_you'], [])
        self.assertEqual(link._taken({'agents': []})['needs_you'], [])

    async def test_a_queued_push_or_live_answer_uses_the_scope_when_it_is_sent(self):
        from imprint import token_days
        from imprint.sync_crypto import Cipher

        for kind in ('push', 'answer'):
            for changed_by in ('local', 'peer'):
                with self.subTest(kind=kind, changed_by=changed_by):
                    frames, queued = [], asyncio.Event()
                    receiver = Cipher(b'b' * 32, b'a' * 32)

                    class Wire:
                        async def send(self, frame):
                            frames.append(json.loads(receiver.open(frame)))

                    class SendLock(asyncio.Lock):
                        async def acquire(self):
                            if self.locked():
                                queued.set()
                            return await super().acquire()

                    plan = Plan(A, 'live_test', SECRET, 'ws://127.0.0.1', False, 'device-a')
                    rows = [{'id': f'symptom:{name}', 'kind': 'symptom', 'title': 'CI', 'reason': 'Failed',
                             'workspace': name, 'since': 1} for name in ('default', 'private')]
                    now = time.time()
                    usage = [{'day': token_days.dates(now)[-1], 'workspace': name, 'model': name, 'client': 'codex',
                              'new_input': 1, 'cached_input': 0, 'output': output}
                             for name, output in [('default', 3), ('private', 7)]]
                    before = {**REPORT_B, 'now': now, 'needs_you': rows, '_token_rows': usage,
                              'token_workspaces': ['default', 'private'], 'tokens': token_days.report(usage, now)}
                    link = Link(plan, BOTH, identity(B), report=lambda: before)
                    link.online = True
                    link.theirs = live_link._their_pairs(BOTH.told())
                    link._told = BOTH.told()
                    link._channel = live_link.sync_ws._Channel(Wire(), Cipher(b'a' * 32, b'b' * 32))
                    link._send_lock = SendLock()
                    try:
                        async with link._send_lock:
                            if kind == 'push':
                                link.watched_on(True)
                            else:
                                await link._dispatch({'id': 'queued', 'op': 'live', 'body': {}})
                            # The report has been read and is waiting behind another frame.
                            await asyncio.wait_for(queued.wait(), slack(10))
                            self.assertEqual(frames, [])
                            if changed_by == 'local':
                                link.set_scope(ONE)
                            else:
                                await link._dispatch({'pairs': ONE.told()})
                            self.assertEqual(link.workspaces, {'default'})
                        self.assertTrue(await until(lambda: frames))
                        sent = next(frame for frame in frames if 'body' in frame)
                        self.assertEqual(ids(sent['body']), ['b1'], sent)
                        self.assertEqual(sent['body']['needs_you'], rows[:1])
                        self.assertEqual(sent['body']['token_workspaces'], ['default'])
                        self.assertEqual(sent['body']['tokens']['models'],
                                         {'default': {'new_input': 1, 'cached_input': 0, 'output': 3}})
                        self.assertNotIn('_token_rows', sent['body'])
                        self.assertEqual([r['workspace'] for r in link._taken({'needs_you': rows})['needs_you']], ['default'])
                        self.assertEqual(sent['body']['counts'],
                                         {'needs_answer': 0, 'waiting': 0, 'working': 1, 'idle': 0})
                        self.assertNotIn('others', sent['body'])
                        self.assertNotIn('today', sent['body'])
                        self.assertNotIn('prompts', sent['body'])
                    finally:
                        tasks = list(link._tasks)
                        link._down()
                        await asyncio.gather(*tasks, return_exceptions=True)

    async def test_a_queued_trail_answer_refuses_when_the_scope_is_revoked(self):
        """A trail reply waiting on the send lock must not send transcript data
        after the agent's workspace leaves the pair (T-z5222)."""
        from imprint.sync_crypto import Cipher

        part = {'client': 'claude', 'entries': [{'kind': 'prompt', 'id': '0:p', 'at': 1.0, 'text': 'secret'}],
                'start': 0, 'next': 10, 'size': 10, 'more_before': False, 'messages': [], 'transcript': True}
        for changed_by in ('local', 'peer'):
            with self.subTest(changed_by=changed_by):
                frames, queued = [], asyncio.Event()
                receiver = Cipher(b'b' * 32, b'a' * 32)

                class Wire:
                    async def send(self, frame):
                        frames.append(json.loads(receiver.open(frame)))

                class SendLock(asyncio.Lock):
                    async def acquire(self):
                        if self.locked():
                            queued.set()
                        return await super().acquire()

                # Agent b2 is in private; BOTH shares it until the pause drops private.
                plan = Plan(A, 'live_test', SECRET, 'ws://127.0.0.1', False, 'device-a')
                link = Link(plan, BOTH, identity(B), report=lambda: REPORT_B)
                link.online = True
                link.theirs = live_link._their_pairs(BOTH.told())
                link._told = BOTH.told()
                link._channel = live_link.sync_ws._Channel(Wire(), Cipher(b'a' * 32, b'b' * 32))
                link._send_lock = SendLock()
                try:
                    with patch('imprint.agents_live.conversation', return_value=part):
                        async with link._send_lock:
                            await link._dispatch({'id': 'trail-q', 'op': 'trail', 'body': {'agent': 'b2'}})
                            await asyncio.wait_for(queued.wait(), slack(10))
                            self.assertEqual(frames, [])
                            if changed_by == 'local':
                                link.set_scope(ONE)
                            else:
                                await link._dispatch({'pairs': ONE.told()})
                            self.assertEqual(link.workspaces, {'default'})
                        self.assertTrue(await until(lambda: frames))
                    sent = next(frame for frame in frames if frame.get('id') == 'trail-q')
                    self.assertEqual(sent, {'id': 'trail-q', 'ok': False,
                                            'error': 'That agent is not shared with this device'})
                    self.assertFalse(any('secret' in json.dumps(frame) for frame in frames))
                finally:
                    tasks = list(link._tasks)
                    link._down()
                    await asyncio.gather(*tasks, return_exceptions=True)


class DroppingRelay(Relay):
    """Frees a room once its peers left, as cmd/relay.go does, and can drop
    every connection at once."""

    def __init__(self):
        super().__init__()
        self.sockets = set()
        self.connections = 0

    async def handler(self, ws):
        room = ws.request.path.lstrip('/').partition('?')[0]
        self.sockets.add(ws)
        self.connections += 1
        try:
            await super().handler(ws)
        finally:
            self.sockets.discard(ws)
            if ws in self.rooms.get(room, {}).values():
                self.rooms.pop(room, None)

    async def drop(self, code=1000):
        # Every close frame goes out before a room's handler closes the other side.
        await asyncio.gather(*(ws.close(code) for ws in list(self.sockets)))

    def cut(self):
        """Drops every connection without a close frame, as a relay that
        crashed or lost its network: the devices see 1006."""
        for ws in list(self.sockets):
            ws.transport.abort()


class LinkHarness(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.relay = DroppingRelay()
        self.server = await serve(self.relay.handler, '127.0.0.1', 0)
        self.endpoint = f'ws://127.0.0.1:{self.server.sockets[0].getsockname()[1]}'
        self.tasks = []
        for item in (patch.object(live_link, 'PUSH_EVERY', 0.2), patch.object(live_link, 'BACKOFF', (0.1,))):
            item.start()
            self.addCleanup(item.stop)

    async def asyncTearDown(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.server.close()
        await self.server.wait_closed()

    def link(self, me, peer, shown=REPORT_A, pairs=ONE, secret=SECRET):
        plan = Plan(peer, room_for({'room': 'paired_r', 'secret': secret}), secret, self.endpoint, me < peer,
                    'device-' + peer[0])
        link = Link(plan, pairs, identity(me), report=lambda: shown)
        self.tasks.append(asyncio.create_task(link.run()))
        return link

    async def linked(self, shown_a=REPORT_A, pairs=ONE):
        a, b = self.link(A, B, shown_a, pairs), self.link(B, A, REPORT_B, pairs)
        self.assertTrue(await until(lambda: a.online and b.online), (a.error, b.error))
        return a, b

    @staticmethod
    def spy(link):
        """The frames ``link`` gets, before it keeps what it takes of them."""
        frames, dispatch = [], link._dispatch

        async def record(message):
            frames.append((time.time(), message))
            await dispatch(message)
        link._dispatch = record
        return frames


class LinkTests(LinkHarness):
    async def test_a_laptop_hello_does_not_request_an_exchange(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        sync_pairs.save({**pair('p1', B), 'peer_satellite': True})  # the previous hello said otherwise
        await self.linked()
        self.assertIsNone(sync_pairs.get('p1').get('exchange_requested'))

    async def test_a_satellite_hello_requests_an_exchange_only_for_its_shared_pairs(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        sync_pairs.save(pair('p1', B))
        sync_pairs.save(pair('p2', B, workspace='private'))  # paused on the phone
        sync_pairs.save(pair('p3', B, workspace='paused', enabled=False))
        sync_pairs.save(pair('p4', 'cccccccc'))
        laptop = self.link(A, B, pairs=BOTH)
        phone = self.link(B, A, pairs=scope(('p1', 'default', 'default'), ('p3', 'paused', 'paused'),
                                           ('p4', 'other', 'other')))
        phone._capabilities = lambda: {'satellite': True}
        self.assertTrue(await until(lambda: laptop.online and phone.online), (laptop.error, phone.error))
        self.assertEqual([p['id'] for p in sync_pairs.pairs() if p.get('exchange_requested')], ['p1'])

    async def test_a_satellite_hello_wakes_the_worker_between_periodic_attempts(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        sync_pairs.save(pair('p1', B))

        async def idle(*args, **kwargs):
            yield {'type': 'idle'}

        self.enterContext(patch.object(live_link.sync_ws, 'get_device_identity', return_value=identity(A)))
        self.enterContext(patch.object(live_link.sync_ws, 'serve_session', idle))
        self.tasks.append(asyncio.create_task(sync_pairs.watch(tick=.02)))
        first = await until(lambda: sync_pairs.get('p1').get('last_exchange_began'))
        self.assertTrue(first)
        laptop = self.link(A, B)
        phone = self.link(B, A)
        phone._capabilities = lambda: {'satellite': True}
        self.assertTrue(await until(lambda: sync_pairs.get('p1')['last_exchange_began'] > first),
                        (laptop.error, phone.error))

    async def test_satellite_reconnects_space_requests_per_pair_and_keep_pending_or_running_exchanges(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        clock = self.enterContext(patch.object(sync_pairs, 'time'))
        clock.time.return_value = 1000
        sync_pairs.save(pair('p1', B))
        sync_pairs.save({**pair('p2', B, workspace='private'), 'activity': {'stage': 'connecting'}})
        laptop = self.link(A, B, pairs=BOTH)
        phone = self.link(B, A, pairs=BOTH)
        phone._capabilities = lambda: {'satellite': True}
        self.assertTrue(await until(lambda: laptop.online and phone.online), (laptop.error, phone.error))
        self.assertEqual(sync_pairs.get('p1')['exchange_requested'], 1000)
        self.assertIsNone(sync_pairs.get('p2').get('exchange_requested'))

        async def reconnect(now):
            clock.time.return_value = now
            previous = laptop.since
            await self.relay.drop()
            self.assertTrue(await until(lambda: laptop.online and laptop.since != previous), laptop.error)

        sync_pairs.update('p1', last_exchange_began=1001)
        sync_pairs.update('p2', activity=None)
        await reconnect(1009)
        self.assertEqual(sync_pairs.get('p1')['exchange_requested'], 1000)
        self.assertEqual(sync_pairs.get('p2')['exchange_requested'], 1009)
        await reconnect(1010)
        self.assertEqual(sync_pairs.get('p1')['exchange_requested'], 1010)
        await reconnect(1021)  # both requests still wait for the worker
        self.assertEqual(sync_pairs.get('p1')['exchange_requested'], 1010)
        self.assertEqual(sync_pairs.get('p2')['exchange_requested'], 1009)

    async def test_extending_automode_checks_both_switches_again(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        sync_pairs.save({**pair('p1', B), 'relay': self.endpoint, 'room': 'paired_r', 'secret': SECRET,
                         'lets_peer_answer': True, 'lets_peer_automode': True})
        laptop = Link(*plans(sync_pairs.pairs(), A)[B], identity(A), report=lambda: REPORT_A)
        self.tasks.append(asyncio.create_task(laptop.run()))
        phone = self.link(B, A)
        self.assertTrue(await until(lambda: laptop.online and phone.online), (laptop.error, phone.error))

        on = await phone.request('automode', {'on': True, 'hours': 1})
        extend = {'on': True, 'hours': 8, 'extend': True}
        later = await phone.request('automode', extend)
        self.assertEqual(later['since'], on['since'])
        self.assertEqual(later['until'], on['until'] + 8 * 3600)

        # The link still advertises both switches when the device takes one back.
        for switch in (sync_pairs.set_lets_peer_answer, sync_pairs.set_lets_peer_automode):
            switch('p1', False)
            with self.assertRaisesRegex(LinkError, "doesn't let device-b turn on automode"):
                await phone.request('automode', extend)
            switch('p1', True)

    async def test_automode_extend_is_a_bool_and_only_extends_a_turn_on(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        _, phone = await self.linked()
        for body in ({'on': True, 'hours': 8, 'extend': 1}, {'on': True, 'hours': 8, 'extend': None},
                     {'on': True, 'hours': 8, 'extend': 'yes'}, {'on': False, 'hours': 8, 'extend': True}):
            with self.subTest(body=body), self.assertRaisesRegex(LinkError, 'Malformed automode request'):
                await phone.request('automode', body)

    async def test_a_paired_android_phone_replaces_localhost_for_actions_on_reconnect(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data, IMPRINT_DEVICE_NAME='Kitchen tablet'))
        peer = {**identity(B), 'os': 'android', 'hostname': 'localhost'}
        sync_pairs.save({**pair('p1', B), 'peer': peer, 'peer_satellite': True, 'relay': self.endpoint,
                         'room': 'paired_r', 'secret': SECRET, 'lets_peer_answer': True, 'lets_peer_start': True})
        laptop = Link(*plans(sync_pairs.pairs(), A)[B], identity(A), report=lambda: REPORT_A)
        self.tasks.append(asyncio.create_task(laptop.run()))
        phone = self.link(B, A)
        phone.identity = {**live_link.sync_ws.get_device_identity(), 'fingerprint': B, 'os': 'android'}
        phone._capabilities = lambda: {'satellite': True}
        self.assertTrue(await until(lambda: laptop.online and phone.online), (laptop.error, phone.error))

        self.assertEqual(sync_pairs.get('p1')['peer'], {**peer, 'hostname': 'Kitchen tablet'})
        self.assertEqual(laptop.plan.hostname, 'Kitchen tablet')
        self.assertEqual(laptop.plan, plans(sync_pairs.pairs(), A)[B][0])
        with patch.object(live_link, 'act', return_value={}) as act:
            await phone.request('answer', {'agent': 'a1'})
            self.assertEqual(act.call_args.args[-1], 'Kitchen tablet')
        with patch('imprint.remote_start.start', return_value={'id': 'h-1'}) as start:
            await phone.request('forward', {'controller': {'id': 'c-1', 'name': 'Browser'}, 'op': 'start',
                                            'workspaces': ['default'], 'body': {'request': {'workspace': 'default'}}})
            self.assertEqual(start.call_args.kwargs['source'], 'Browser (remote control) via Kitchen tablet')

    async def test_a_message_sent_again_after_a_lost_answer_reaches_the_agent_once(self):
        """ADR 0669: the phone names each message; one that was refused may be tried again."""
        a, b = await self.linked()
        self.assertTrue(b.state()['waiting'])
        self.enterContext(patch.object(live_link, '_once', live_link._Once()))
        with patch.object(live_link, '_act', side_effect=[LinkError('no'), {'message': 1}, {'message': 2}]) as act:
            body = {'agent': 'a1', 'text': 'go on', 'key': 'k1'}
            with self.assertRaises(live_link.Refused):
                await b.request('message', body)
            self.assertEqual(await b.request('message', body), {'message': 1})
            with patch.object(a, '_read_report', side_effect=AssertionError):   # the agent may have ended since
                self.assertEqual(await b.request('message', body), {'message': 1})
            self.assertEqual(await b.request('message', {**body, 'key': 'k2'}), {'message': 2})
            self.assertEqual(act.call_count, 3)

    async def test_a_request_that_never_left_says_so(self):
        a, b = await self.linked()
        b._down()
        with self.assertRaises(live_link.Unsent):
            await b.request('message', {'agent': 'a1', 'text': 'go on'})

    def test_two_tries_of_one_message_at_the_same_time_do_it_once(self):
        once, started, go = live_link._Once(), threading.Event(), threading.Event()
        def act():
            started.set()
            go.wait(slack(5))
            return {'done': 1}
        answers = []
        first = threading.Thread(target=lambda: answers.append(once.do(('p', 'a', 'k'), act)))
        first.start()
        self.assertTrue(started.wait(slack(5)))
        second = threading.Thread(target=lambda: answers.append(once.do(('p', 'a', 'k'), lambda: {'done': 2})))
        second.start()
        go.set()
        first.join(slack(5)), second.join(slack(5))
        self.assertEqual(answers, [{'done': 1}, {'done': 1}])

    async def test_a_new_name_reaches_an_open_link_and_a_name_given_here_shows_without_restarting_it(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        self.enterContext(patch.object(live_link.sync_ws, 'get_device_identity', return_value=identity(A)))
        self.enterContext(patch.object(live_link, '_links', {}))
        for id_, workspace in (('p1', 'default'), ('p2', 'private')):
            sync_pairs.save({**pair(id_, B, workspace=workspace), 'relay': self.endpoint, 'room': 'paired_r',
                             'secret': SECRET, 'lets_peer_answer': id_ == 'p1'})
        self.tasks.append(asyncio.create_task(live_link.manage(tick=0.05, report=lambda: REPORT_A)))
        tablet = self.link(B, A, REPORT_B)
        tablet.identity = {**identity(B), 'hostname': 'Example Tab 5 (8.8", 2025)'}

        def peer():
            return next(iter(live_link.peers()), {'online': False, 'name': None})
        self.assertTrue(await until(lambda: tablet.online and peer()['online']), tablet.error)
        # Its greeting replaced the name it had when it was paired, in both pairings.
        self.assertEqual([p['peer'] for p in sync_pairs.pairs()],
                         [{'fingerprint': B, 'hostname': 'Example Tab 5 (8.8", 2025)'}] * 2)
        link = live_link._links[B]
        self.assertEqual((peer()['name'], link.plan.hostname), ('Example Tab 5 (8.8", 2025)',) * 2)
        since = peer()['since']

        # What a paired sync hears while the link is open.
        sync_pairs.heard_name(B, 'Kitchen tablet')
        self.assertTrue(await until(lambda: peer()['name'] == 'Kitchen tablet'), peer())
        sync_pairs.rename('p2', '  Sam\'s \n tablet ')
        self.assertTrue(await until(lambda: peer()['name'] == "Sam's tablet"), peer())
        self.assertEqual((live_link._links[B], peer()['online'], peer()['since']), (link, True, since))
        # A record of what it did here, and a refusal it reads, say its own name, never the one given here.
        with patch.object(live_link, 'act', return_value={}) as act:
            await tablet.request('answer', {'agent': 'a1'})
            self.assertEqual(act.call_args.args[-1], 'Kitchen tablet')
        sync_pairs.set_lets_peer_answer('p1', False)
        with self.assertRaisesRegex(LinkError, "doesn't let Kitchen tablet answer"):
            await tablet.request('answer', {'agent': 'a1'})
        sync_pairs.rename('p1', '')
        self.assertTrue(await until(lambda: peer()['name'] == 'Kitchen tablet'), peer())
        self.assertEqual((live_link._links[B], peer()['since']), (link, since))

    async def test_a_watching_device_gets_reports_and_a_request_gets_an_answer(self):
        a, b = await self.linked()
        self.assertEqual((a.version, b.version), (1, 1))
        a.want_watch(True)
        self.assertTrue(await until(lambda: a.report is not None))
        self.assertTrue(b.watched)
        first = a.report_at
        self.assertTrue(await until(lambda: a.report_at != first))  # it keeps coming
        pushed = a.report
        # Only the agents in a workspace the pair covers; never another device's Board holders.
        self.assertEqual([x['id'] for x in pushed['agents']], ['b1'])
        self.assertNotIn('others', pushed)
        self.assertNotIn('prompts', pushed)
        self.assertNotIn('today', pushed)
        self.assertEqual(pushed['counts'], {'needs_answer': 0, 'waiting': 0, 'working': 1, 'idle': 0})
        answer = await a.request('live')
        self.assertEqual([x['id'] for x in answer['agents']], ['b1'])
        self.assertEqual(a.state()['report'], a.report)
        self.assertTrue(b.shares({'workspace': 'default'}))
        self.assertFalse(b.shares({'workspace': 'private'}))
        # Stopping the watch stops the pushes, and an unwatched device pushes nothing.
        a.want_watch(False)
        # b stops on the request; a forgets the report once b's answer arrives.
        self.assertTrue(await until(lambda: not b.watched and a.watching is False))
        self.assertIsNone(a.report)
        self.assertIsNone(b.report)

    async def test_a_slow_watch_reports_less_often_and_a_fast_one_takes_over_at_once(self):
        """Needs you watches at SLOW_PUSH_EVERY (ADR 0566); the Agents page
        opening must not wait out the slow interval for its first report."""
        a, b = await self.linked()
        a.want_watch(True, live_link.SLOW_PUSH_EVERY)
        self.assertTrue(await until(lambda: a.report is not None))
        self.assertEqual(b.push_every, live_link.SLOW_PUSH_EVERY)
        first = a.report_at
        await asyncio.sleep(live_link.PUSH_EVERY * 3)
        self.assertEqual(a.report_at, first)  # no fast pushes meanwhile
        a.want_watch(True)
        self.assertTrue(await until(lambda: a.report_at != first, seconds=2))
        self.assertEqual(b.push_every, live_link.PUSH_EVERY)
        later = a.report_at
        self.assertTrue(await until(lambda: a.report_at != later, seconds=2))  # and they keep coming fast

    async def test_a_watch_request_names_its_interval_within_bounds(self):
        a, b = await self.linked()
        for asked, kept in ((1000, live_link.SLOW_PUSH_EVERY), (0, live_link.PUSH_EVERY),
                            ('15', live_link.PUSH_EVERY), (True, live_link.PUSH_EVERY), (None, live_link.PUSH_EVERY),
                            (float('nan'), live_link.PUSH_EVERY)):
            answer = await a.request('watch', {'on': True, 'every': asked})
            self.assertEqual((answer, b.push_every), ({'watching': True, 'every': kept}, kept), asked)
        await a.request('watch', {'on': False})

    async def test_trail_returns_a_shared_agents_conversation_and_refuses_the_rest(self):
        """Link op ``trail`` (T-z5222): the agent's own device answers as its panel
        would, only for agents the pair shares; unknown and unshared are refused."""
        a, b = await self.linked()
        part = {'client': 'claude', 'entries': [{'kind': 'prompt', 'id': '0:p', 'at': 1.0, 'text': 'hi'}],
                'start': 0, 'next': 10, 'size': 10, 'more_before': False, 'messages': [], 'transcript': True}
        with patch('imprint.agents_live.conversation', return_value=part) as read:
            self.assertEqual(await a.request('trail', {'agent': 'b1'}), part)
            read.assert_called_with('b1', after=None, before=None)
            self.assertEqual(await a.request('trail', {'agent': 'b1', 'after': 10, 'before': None}), part)
            read.assert_called_with('b1', after=10, before=None)
        with self.assertRaisesRegex(LinkError, 'not shared'):
            await a.request('trail', {'agent': 'b2'})  # private workspace, not in this pair
        with self.assertRaisesRegex(LinkError, 'not shared'):
            await a.request('trail', {'agent': 'nobody'})
        with self.assertRaisesRegex(LinkError, 'malformed trail request'):
            await a.request('trail', {'agent': 3})
        with self.assertRaisesRegex(LinkError, 'malformed trail request'):
            await a.request('trail', {'agent': 'b1', 'after': -1})
        # A refusal is the other device's answer, never taken for a link that is down.
        with self.assertRaises(live_link.Refused):
            await a.request('trail', {'agent': 'nobody'})
        self.assertTrue(a.online and b.online)

    async def test_trail_reads_a_hosted_agents_record(self):
        """A shared hosted Cursor card's trail uses the hosted reader, not a
        terminal transcript (T-z5222)."""
        hosted = {**agent('h1', 'default'), 'hosted': True, 'client': 'cursor-hosted', 'name': 'forge'}
        a, b = self.link(A, B, REPORT_A, ONE), self.link(B, A, report(B, [hosted]), ONE)
        self.assertTrue(await until(lambda: a.online and b.online), (a.error, b.error))
        hosted_part = {'session': {'id': 'h1', 'state': 'working'}, 'entries': [
            {'kind': 'prompt', 'id': 'p1', 'n': 1, 'v': 1, 'at': 1.0, 'text': 'Ship it'},
            {'kind': 'reply', 'id': 'r2', 'n': 2, 'v': 2, 'at': 2.0, 'text': 'On it.'},
        ], 'version': 2}
        with patch('imprint.hosted.conversation', return_value=hosted_part) as read, \
                patch('imprint.agents_live.conversation') as terminal:
            page = await a.request('trail', {'agent': 'h1'})
            read.assert_called_with('h1', after=0)
            terminal.assert_not_called()
        self.assertEqual(page['client'], 'cursor')
        self.assertEqual([e['id'] for e in page['entries']], ['p1', 'r2'])
        self.assertEqual((page['start'], page['next'], page['size'], page['more_before']),
                         (0, 2, 2, False))
        self.assertEqual(page['messages'], [])
        self.assertTrue(page['transcript'])
        with patch('imprint.hosted.conversation', return_value={**hosted_part, 'entries': [], 'version': 4}) as read:
            polled = await a.request('trail', {'agent': 'h1', 'after': 2})
            read.assert_called_with('h1', after=2)
        self.assertEqual((polled['entries'], polled['next']), ([], 4))

    async def test_a_trail_page_larger_than_a_frame_is_split_by_lines(self):
        """A page of long non-ASCII prose outgrows a frame once escaped: it
        comes in parts that keep a line's entries together, and paging
        reaches the rest (T-z5222)."""
        a, _ = await self.linked()
        lines = [0, 5000, 9000, 14000]
        entries = [{'kind': 'reply', 'id': f'{line}:{n}', 'at': 1.0, 'text': 'ă' * 20_000}
                   for line in lines for n in range(2)]  # each ~120 KB once escaped
        page = {'client': 'claude', 'entries': entries, 'start': 0, 'next': 20000, 'size': 20000,
                'more_before': False, 'messages': [], 'transcript': True}
        room = 3 * 2 * 120_100 + 1024  # three lines' entries and the rest of the page
        with patch.object(live_link, 'TRAIL_ROOM', room), patch('imprint.agents_live.conversation', return_value=page):
            polled = await a.request('trail', {'agent': 'b1', 'after': 0})
            tail = await a.request('trail', {'agent': 'b1'})
        ids = lambda part: [e['id'] for e in part['entries']]  # noqa: E731
        # A poll keeps its first lines, and the next poll starts at the first one left out.
        self.assertEqual(ids(polled), ids(page)[:6])
        self.assertEqual(polled['next'], 14000)
        # The tail keeps its last lines, and loading earlier ends where they begin.
        self.assertEqual(ids(tail), ids(page)[2:])
        self.assertEqual((tail['start'], tail['more_before']), (5000, True))
        for part in (polled, tail):
            self.assertLessEqual(len(live_link._compact(part)), room)
        # A line whose entries alone outgrow the room comes shortened, and the next poll reads after it.
        alone = live_link._fitted({**page, 'entries': entries[:2]}, polling=True, room=2000)
        self.assertEqual((ids(alone), alone['next']), (['0:0', '0:1'], 20000))
        self.assertTrue(all(e['text'].endswith(live_link.CUT_NOTE) for e in alone['entries']))
        self.assertLessEqual(len(live_link._compact(alone)), 2000)
        # A page that fits goes as it is.
        small = {**page, 'entries': entries[:1]}
        self.assertEqual(live_link._fitted(small, polling=True, room=room), small)

    async def test_a_hosted_page_larger_than_a_frame_is_split_by_versions(self):
        """A hosted record's versions do not follow its order: an entry
        rewritten in place keeps its place and takes a new version. A page
        split for a frame keeps its lowest versions, and polling from its
        ``next`` reaches every entry as last written (T-z5222)."""
        from imprint.hosted.record import Record
        hosted = {**agent('h1', 'default'), 'hosted': True, 'client': 'cursor-hosted', 'name': 'forge'}
        a, b = self.link(A, B, REPORT_A, ONE), self.link(B, A, report(B, [hosted]), ONE)
        self.assertTrue(await until(lambda: a.online and b.online), (a.error, b.error))
        record, big = Record(), 'ă' * 20_000  # each big entry ~120 KB once escaped
        record.prompt(big)                                                         # p1 v1
        record.tool({'toolCallId': 'c1', 'kind': 'read', 'title': 'Read a.py'})    # t2 v2
        record.reply('Reading ')                                                   # r3 v3, v4
        record.reply(big)                                                          # r3 v5
        record.prompt(big)                                                         # r3 closed v6, p4 v7
        record.tool_update({'toolCallId': 'c1', 'status': 'completed'})            # t2 v8, x5 v9
        self.assertEqual([(e['id'], e['v']) for e in record.since(0)[0]],
                         [('p1', 1), ('t2', 8), ('r3', 6), ('p4', 7), ('x5', 9)])

        def read(agent_id, after=0):
            entries, version = record.since(after)
            return {'session': {'id': agent_id, 'state': 'working'}, 'entries': entries, 'version': version}

        room = 2 * 120_100 + 4096  # two big entries and the rest of the page
        pages, seen = [], {}
        with patch.object(live_link, 'TRAIL_ROOM', room), patch('imprint.hosted.conversation', side_effect=read):
            page = await a.request('trail', {'agent': 'h1'})
            for _ in range(5):
                pages.append(page)
                seen.update({entry['id']: entry for entry in page['entries']})
                if page['next'] >= record.version:
                    break
                page = await a.request('trail', {'agent': 'h1', 'after': page['next']})
        ids = lambda part: [e['id'] for e in part['entries']]  # noqa: E731
        # The first page keeps the lowest versions, in the conversation's order;
        # p4 (v7) is the lowest left out, so the next poll asks after v6.
        self.assertEqual([ids(part) for part in pages], [['p1', 'r3'], ['t2', 'p4', 'x5']])
        self.assertEqual([part['next'] for part in pages], [6, 9])
        self.assertEqual(seen, {entry['id']: entry for entry in record.since(0)[0]})
        for part in pages:
            self.assertLessEqual(len(live_link._compact(part)), room)
        # Four prompts and a room for two: the third is the next poll's first.
        record = Record()
        for _ in range(4):
            record.prompt(big)
        with patch.object(live_link, 'TRAIL_ROOM', room), patch('imprint.hosted.conversation', side_effect=read):
            first = live_link._hosted_trail('h1', None, None)
            rest = live_link._hosted_trail('h1', first['next'], None)
        self.assertEqual((ids(first), first['next'], ids(rest), rest['next']), (['p1', 'p2'], 2, ['p3', 'p4'], 4))
        # One entry alone too large for the room comes shortened, and the next poll goes on after it.
        record = Record()
        record.prompt(big)
        record.prompt('small')
        with patch.object(live_link, 'TRAIL_ROOM', 60_000), patch('imprint.hosted.conversation', side_effect=read):
            first = live_link._hosted_trail('h1', None, None)
            rest = live_link._hosted_trail('h1', first['next'], None)
        self.assertEqual((ids(first), first['next'], ids(rest)), (['p1'], 1, ['p2']))
        self.assertTrue(first['entries'][0]['text'].endswith(live_link.CUT_NOTE))
        self.assertLessEqual(len(live_link._compact(first)), 60_000)

    async def test_a_transcript_line_too_large_for_a_frame_comes_shortened_and_paging_moves_on(self):
        """One Claude line of 18 blocks of 20,000 characters outside the BMP is
        1.4 MB on disk but 4.3 MB once JSON escapes it: more than a frame holds.
        Over the relay, the first open and every poll get it shortened, marked
        where cut, and go on after it, never the same too-large page again
        (T-z5222)."""
        from imprint import agent_conversation, agent_messages, agents_live
        from test_agents_live import claude, prompt
        # cmd/relay.go takes messages up to 80 MiB; websockets' own default stops at 1 MiB.
        server = await serve(DroppingRelay().handler, '127.0.0.1', 0, max_size=None)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        self.endpoint = f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}'
        a, _ = await self.linked()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'c.jsonl'
        blocks = [{'type': 'text', 'text': chr(0x1F600 + n) * 20_000} for n in range(18)]
        first, huge = prompt('Write it all out', 1_800_000_000.0), claude(
            'assistant', 1_800_000_010.0, id='m1', model='claude-opus-5-5', stop_reason='end_turn',
            usage={'input_tokens': 1, 'output_tokens': 1}, content=blocks)
        path.write_text(json.dumps(first) + '\n' + json.dumps(huge, ensure_ascii=False) + '\n', encoding='utf-8',
                        newline='\n')  # LF on Windows too: the expected ids are byte offsets
        line_at, end = len(json.dumps(first)) + 1, path.stat().st_size
        self.assertLess(end, 1_500_000)  # as Claude Code writes it, in UTF-8
        whole = agent_conversation.read(str(path), 'claude')
        whole.pop('raw')
        self.assertGreater(len(live_link._compact(whole)), live_link.FRAME_LIMIT)  # the reader's page would not fit

        def fits(part):
            self.assertLessEqual(len(live_link._compact(part)), live_link.TRAIL_ROOM)

        ids = lambda part: [e['id'] for e in part['entries']]  # noqa: E731
        huge_ids = [f'{line_at}:{n}' for n in range(18)]
        with patch.object(agents_live, 'transcript_for', return_value=(str(path), 'claude')), \
                patch.object(agent_messages, 'board_session_of', return_value=None):
            tail = await a.request('trail', {'agent': 'b1'})  # the first open
            polled = await a.request('trail', {'agent': 'b1', 'after': tail['next']})
            again = await a.request('trail', {'agent': 'b1', 'after': line_at})  # a poll from the line itself
            from_start = await a.request('trail', {'agent': 'b1', 'after': 0})
            earlier = await a.request('trail', {'agent': 'b1', 'before': tail['start']})
            with path.open('a', encoding='utf-8', newline='\n') as handle:
                handle.write(json.dumps(prompt('And then?', 1_800_000_020.0)) + '\n')
            later = await a.request('trail', {'agent': 'b1', 'after': again['next']})
        # The first open: the newest line shortened, its blocks marked where cut, and earlier ones to load.
        self.assertEqual(ids(tail), huge_ids)
        self.assertEqual((tail['start'], tail['next'], tail['more_before']), (line_at, end, True))
        self.assertTrue(any(e['text'].endswith(live_link.CUT_NOTE) for e in tail['entries']))
        self.assertTrue(all(e['text'].startswith(chr(0x1F600 + n)) for n, e in enumerate(tail['entries'])))
        # Polls from its end, or from the line itself, move on instead of failing at the same cursor.
        self.assertEqual((ids(polled), polled['next']), ([], end))
        self.assertEqual((ids(again), again['next']), (huge_ids, end))
        # A poll from the start keeps the prompt and leaves the line to the next poll.
        self.assertEqual((ids(from_start), from_start['next']), (['0:p'], line_at))
        self.assertEqual(ids(earlier), ['0:p'])
        self.assertEqual(ids(later), [f'{end}:p'])
        for part in (tail, polled, again, from_start, earlier, later):
            fits(part)

    async def test_a_message_backlog_too_large_for_a_frame_keeps_the_newest_and_paging_moves_on(self):
        """A device keeps up to 200 of the person's messages to an agent, each
        up to 4,000 characters: 88 of them outside the BMP are more than a frame
        holds once escaped, with no transcript entries at all. Over the relay
        the first open and every poll keep the newest messages, say how many
        older ones were left out, and give the transcript's entries the rest,
        paging on through them (T-z5222)."""
        from imprint import agent_activity, agent_messages, agents_live, config, tasks
        from test_agents_live import claude, prompt
        server = await serve(DroppingRelay().handler, '127.0.0.1', 0, max_size=None)  # as cmd/relay.go
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        self.endpoint = f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}'
        a, _ = await self.linked()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        for patcher in (patch.object(config, 'get_data_dir', return_value=data),
                        patch.object(tasks.actors, '_device', return_value='device-b'),
                        patch.dict(os.environ, {'IMPRINT_WORKSPACE': '', 'CLAUDE_CODE_SESSION_ID': '',
                                                'IMPRINT_CLIENT_SESSION': ''}),
                        patch.object(agent_activity, '_session_id', None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        board = 'conversation:7a1b2c3d-aaaa-bbbb-cccc-444455556666'
        agent_activity.start_session(str(data), 'default')
        agent_activity.name_client('claude-code', '1.0')
        agent_activity.set_board(board)
        for n in range(88):  # as the dashboard's message box sends them, each at the longest allowed
            agent_messages.send(board, chr(0x1F600 + n % 64) * agent_messages.TEXT_CHARS)
        sent = agent_messages.messages(board)
        self.assertEqual(len(sent), 88)
        self.assertGreater(len(live_link._compact(sent)), live_link.FRAME_LIMIT)  # alone more than a frame

        def fits(part):
            self.assertLessEqual(len(live_link._compact(part)), live_link.TRAIL_ROOM)

        def newest(part):
            """The page's messages are the newest ones, and it counts the rest."""
            kept = part['messages']
            self.assertGreater(len(kept), 10)
            self.assertEqual([m['id'] for m in kept], [m['id'] for m in sent[-len(kept):]])
            self.assertEqual(part['messages_left_out'], 88 - len(kept))
            return len(kept)

        ids = lambda part: [e['id'] for e in part['entries']]  # noqa: E731
        blocks = lambda *ns: [f'{offsets[n]}:{b}' for n in ns for b in range(5)]  # noqa: E731
        with patch.object(agent_messages, 'board_session_of', return_value=board):
            # Without a transcript, and so without entries: the first open and a poll.
            with patch.object(agents_live, 'transcript_for', return_value=None):
                bare = [await a.request('trail', {'agent': 'b1'}),
                        await a.request('trail', {'agent': 'b1', 'after': 0})]
            # With entries: three lines of five 20,000-character blocks, 1.2 MB each once escaped,
            # which with the messages outgrow a frame.
            path = data / 'c.jsonl'
            lines = [prompt('Write it all out', 1_800_000_000.0)] + [claude(
                'assistant', 1_800_000_010.0 + n, id=f'm{n}', model='claude-opus-5-5', stop_reason='end_turn',
                usage={'input_tokens': 1, 'output_tokens': 1},
                content=[{'type': 'text', 'text': chr(0x1F680 + n) * 20_000}] * 5) for n in range(3)]
            path.write_text(''.join(json.dumps(line, ensure_ascii=False) + '\n' for line in lines), encoding='utf-8',
                            newline='\n')  # LF on Windows too: the offsets below count one byte per line end
            offsets, at = [], 0
            for line in lines:
                offsets.append(at)
                at += len((json.dumps(line, ensure_ascii=False) + '\n').encode())
            end = path.stat().st_size
            with patch.object(agents_live, 'transcript_for', return_value=(str(path), 'claude')):
                tail = await a.request('trail', {'agent': 'b1'})
                polls = [await a.request('trail', {'agent': 'b1', 'after': 0})]
                while polls[-1]['next'] < end and len(polls) < 5:
                    polls.append(await a.request('trail', {'agent': 'b1', 'after': polls[-1]['next']}))
                polls.append(await a.request('trail', {'agent': 'b1', 'after': end}))
        for part in bare:
            self.assertEqual((part['entries'], part['transcript']), ([], False))
        kept = {newest(part) for part in bare + [tail] + polls}
        self.assertEqual(len(kept), 1)  # the same messages on every page: the panel's list stays steady
        # The first open keeps its newest lines and offers the rest through Load earlier.
        self.assertEqual(ids(tail), blocks(2, 3))
        self.assertEqual((tail['start'], tail['next'], tail['more_before']), (offsets[2], end, True))
        # Polls from the start reach every line whole, in order, and the cursor reaches the end.
        self.assertEqual([e['id'] for part in polls for e in part['entries']],
                         ['0:p'] + blocks(1, 2, 3))
        self.assertEqual(len(polls), 3)
        self.assertEqual((polls[-2]['next'], polls[-1]['next'], polls[-1]['entries']), (end, end, []))
        self.assertFalse(any(e['text'].endswith(live_link.CUT_NOTE) for part in polls for e in part['entries']))
        for part in bare + [tail] + polls:
            fits(part)
        # A page that fits whole goes as it is, with no count.
        small = {**{key: value for key, value in polls[1].items() if key != 'messages_left_out'}, 'messages': sent[-3:]}
        self.assertEqual(live_link._fitted(small, polling=True), small)

    async def test_a_hello_from_another_device_closes_the_link_on_either_side(self):
        # The joining side answers as another device than its pair names.
        a, impostor = self.link(A, B), self.link('bbbbbbbc', A)
        self.assertTrue(await until(lambda: 'Another device' in a.error))
        self.assertFalse(a.online or impostor.online)
        await self._stop()
        # The opening side does.
        impostor, b = self.link('aaaaaaab', B), self.link(B, A)
        self.assertTrue(await until(lambda: 'Another device' in b.error))
        self.assertFalse(b.online or impostor.online)

    async def _stop(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()

    async def test_an_older_peer_is_refused_and_a_newer_one_speaks_the_older_version(self):
        a, b = self.link(A, B), self.link(B, A)
        b.speaks = (0, 0)
        self.assertTrue(await until(lambda: a.error and b.error), (a.error, b.error))
        self.assertIn('device-b runs an older Istaryo', a.error)
        self.assertIn('update this device', b.error)
        self.assertFalse(a.online or b.online)
        connections = self.relay.connections
        await asyncio.sleep(0.5)
        self.assertEqual(self.relay.connections, connections)  # not asked again soon: it waits OUTDATED_WAIT
        await self._stop()
        a, b = self.link(A, B), self.link(B, A)
        b.speaks = (2, 1)  # a later release that still speaks version 1
        self.assertTrue(await until(lambda: a.online and b.online), (a.error, b.error))
        self.assertEqual((a.version, b.version), (1, 1))

    async def test_an_unknown_op_and_an_oversized_frame_are_refused_and_the_link_stays(self):
        a, b = await self.linked()
        with self.assertRaisesRegex(LinkError, "unknown op 'nope'"):
            await a.request('nope')
        with patch.object(live_link, 'FRAME_LIMIT', 4096):
            await a._send_bytes(json.dumps({'id': 'x', 'op': 'live', 'body': {'pad': 'x' * 5000}}).encode(),
                                checked=False)
            self.assertTrue(await until(lambda: a.refusals == 1))
            await a._send_bytes(b'not json')
            self.assertTrue(await until(lambda: a.refusals == 2))
            with self.assertRaises(live_link.FrameTooLarge):  # this side does not send one either
                await a.request('live', {'pad': 'x' * 5000})
            live_link.HANDLERS['big'] = lambda link, body: asyncio.sleep(0, 'x' * 5000)
            self.addCleanup(live_link.HANDLERS.pop, 'big', None)
            with self.assertRaisesRegex(LinkError, 'too large'):
                await a.request('big')
        self.assertTrue(a.online and b.online)
        self.assertEqual((await a.request('live'))['agents'][0]['id'], 'b1')

    async def test_files_go_only_to_a_device_that_said_it_takes_them(self):
        from test_chat_attachments import upload
        body = {'agent': 'b1', 'text': 'Look', 'attachments': [upload('a.txt', b'a')]}
        with patch.object(Link, '_capabilities', lambda link: {'serves': []}):   # an earlier release's hello
            a, b = await self.linked()
        self.assertFalse(a.state()['attachments'])
        frames = self.spy(b)
        for op in ('prompt', 'message'):
            with self.assertRaisesRegex(live_link.Refused, 'earlier Istaryo, which takes no files with a message: update it'):
                await a.request(op, body)
        await a.request('live')
        self.assertEqual([m['op'] for _, m in frames], ['live'])   # nothing of the message went, its text included
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        a, b = await self.linked()
        self.assertTrue(a.state()['attachments'])

    async def test_only_a_message_with_files_may_outgrow_a_frame_between_laptops(self):
        await self.asyncTearDown()
        self.server = await serve(self.relay.handler, '127.0.0.1', 0, max_size=80 << 20)
        self.endpoint = f'ws://127.0.0.1:{self.server.sockets[0].getsockname()[1]}'
        self.tasks = []
        a, b = await self.linked()
        big = [{'name': 'a', 'mime': '', 'data': 'x' * live_link.FRAME_LIMIT}]
        for op, body in (('live', {'attachments': big}), ('chat', {'attachments': big}), ('answer', {'attachments': big}),
                         ('prompt', {'text': big[0]['data']})):
            before = a.refusals
            await a._send_bytes(json.dumps({'id': 'x', 'op': op, 'body': body}).encode(), checked=False)
            self.assertTrue(await until(lambda: a.refusals == before + 1), op)
        with self.assertRaisesRegex(LinkError, 'not shared'):   # it arrived, and is checked as any other
            await a.request('prompt', {'agent': 'nobody', 'attachments': big})
        with self.assertRaisesRegex(live_link.FrameTooLarge, 'less than 16 MB'):
            await a.request('prompt', {'agent': 'nobody', 'attachments': big * 4})
        self.assertTrue(a.online and b.online)

    async def test_a_device_without_prompt_and_cancel_refuses_them_as_ops_it_does_not_know(self):
        """An earlier release has neither (ADR 0530): the refusal any unknown op
        gets, and the link stays."""
        with patch.dict(live_link.HANDLERS):
            del live_link.HANDLERS['prompt'], live_link.HANDLERS['cancel']
            a, b = await self.linked()
            for op in ('prompt', 'cancel'):
                with self.assertRaisesRegex(live_link.Refused, f"^unknown op '{op}'$"):
                    await a.request(op, {'agent': 'b1', 'text': 'Go on'})
            self.assertTrue(a.online and b.online)
            self.assertEqual((await a.request('live'))['agents'][0]['id'], 'b1')

    async def test_a_request_waits_only_its_timeout(self):
        a, b = await self.linked()
        live_link.HANDLERS['slow'] = lambda link, body: asyncio.sleep(5)
        self.addCleanup(live_link.HANDLERS.pop, 'slow', None)
        with self.assertRaisesRegex(LinkError, 'did not answer in time'):
            await a.request('slow', timeout=0.2)
        self.assertEqual((await b.request('live'))['agents'][0]['id'], 'a1')

    async def test_a_request_held_up_in_sending_still_waits_only_its_timeout(self):
        a, b = await self.linked()
        loop = asyncio.get_running_loop()
        ws, drain = a._channel.ws, a._channel.ws.drain

        async def full():
            await asyncio.sleep(slack(1))
            await drain()

        async def times_out(case):
            began = loop.time()
            with self.assertRaisesRegex(LinkError, 'did not answer in time'):  # bounded: a wrong wait fails, not hangs
                await asyncio.wait_for(a.request('live', timeout=0.1), slack(5))
            self.assertLess(loop.time() - began, 0.1 + slack(0.4), case)
            self.assertEqual(a._pending, {})
        async with a._send_lock:  # behind another frame that waits for room in the socket
            await times_out('behind another frame')
        with patch.object(ws, 'drain', full):  # its own frame, written, waits for room in the socket
            await times_out('waiting for room')
        # The frames kept their order: the link still reads both ways.
        self.assertTrue(a.online and b.online)
        self.assertEqual(ids(await a.request('live')), ['b1'])
        self.assertEqual(ids(await b.request('live')), ['a1'])

    async def test_a_late_watch_answer_is_reconciled_with_the_current_wish(self):
        a, b = await self.linked()
        applied, release = asyncio.Event(), asyncio.Event()
        asked = []
        watch, request = live_link.HANDLERS['watch'], a.request

        async def late(link, body):
            asked.append(body['on'])
            answer = await watch(link, body)
            if len(asked) == 1:
                applied.set()
                await release.wait()  # the remote side applied on, but its answer arrives too late
            return answer

        async def short(op, body=None, timeout=None):
            return await request(op, body, timeout=slack(0.1))

        with patch.dict(live_link.HANDLERS, {'watch': late}), patch.object(a, 'request', short), \
                patch.object(live_link, 'TICK', slack(0.05)):
            a.want_watch(True)
            await asyncio.wait_for(applied.wait(), slack(10))
            a.want_watch(False)  # the page closes while its watch-on request is still pending
            self.assertTrue(await until(lambda: 'did not answer' in a.error))
            release.set()
            self.assertTrue(await until(lambda: not b.watched and a.watching is False), asked)
            self.assertEqual(asked, [True, False])
            self.assertIsNone(a.report)
            # No more reconciliation once off is acknowledged, even after the late on answer.
            await asyncio.sleep(slack(0.2))
            self.assertEqual(asked, [True, False])
            a.want_watch(True)
            self.assertTrue(await until(lambda: b.watched and a.report is not None))
            self.assertEqual(asked, [True, False, True])

    async def test_a_pause_of_one_pair_on_either_device_hides_its_workspace_on_both(self):
        shown_a = report(A, [agent('a1', 'default'), agent('a2', 'private')])
        a, b = await self.linked(shown_a, BOTH)
        to_a, to_b = self.spy(a), self.spy(b)
        a.want_watch(True)
        b.want_watch(True)
        self.assertTrue(await until(lambda: ids(a.report) == ['b1', 'b2'] and ids(b.report) == ['a1', 'a2']))
        for pauses, other, frames in ((a, b, to_a), (b, a, to_b)):
            pauses.set_scope(ONE)  # p2 paused on one device only; p1 keeps the link
            self.assertEqual(pauses.workspaces, {'default'})
            self.assertEqual(len(ids(pauses.report)), 1)  # at once, whatever the other device sends meanwhile
            # The other device hears of it: it drops what it kept and sends that workspace no more.
            self.assertTrue(await until(lambda: other.workspaces == other.received == {'default'}), other.theirs)
            heard = time.time()
            self.assertEqual(len(ids(other.report)), 1)
            self.assertFalse(other.shares(agent('x', 'private')))
            self.assertTrue(other.shares(agent('x', 'default')))
            self.assertTrue(await until(lambda: any(m.get('push') == 'live' and m['at'] > heard for _, m in frames)))
            pushed = next(m for _, m in frames if m.get('push') == 'live' and m['at'] > heard)
            self.assertEqual(len(ids(pushed['body'])), 1, pushed)
            self.assertEqual(pushed['body']['counts']['waiting'], 0)
            frames.clear()
            self.assertEqual(len(ids(await pauses.request('live'))), 1)
            answer = next(m for _, m in frames if 'ok' in m)
            self.assertEqual(len(ids(answer['body'])), 1, answer)  # what it sent, not only what was kept
            self.assertEqual(len(ids(await other.request('live'))), 1)
            # Resumed, both show it again.
            pauses.set_scope(BOTH)
            self.assertTrue(await until(lambda: ids(a.report) == ['b1', 'b2'] and ids(b.report) == ['a1', 'a2']))
        self.assertTrue(a.online and b.online)
        self.assertEqual(self.relay.connections, 2)  # the link stayed throughout

    async def test_malformed_pairs_are_refused_and_the_link_stays(self):
        a, b = await self.linked()
        await a._send({'pairs': {'sends': 'p1'}})
        self.assertTrue(await until(lambda: a.refusals == 1))
        self.assertEqual(b.theirs, {'sends': {'p1'}, 'receives': {'p1'}, 'answers': set(), 'starts': set(), 'autos': set(),
                                    'dispatches': set(), 'words': set()})
        self.assertTrue(a.online and b.online)

    async def test_frames_it_cannot_read_are_refused_and_the_link_stays(self):
        a, b = await self.linked()
        since = (a.since, b.since)
        b.want_watch(True)
        self.assertTrue(await until(lambda: b.report is not None))
        odd = [agent('x', ['default']), agent('y', {'default': 1}), agent('a9', 'default')]
        unreadable = [
            {'id': ['x'], 'ok': True},            # an answer whose id is no dict key
            {'id': {'k': 1}, 'ok': False, 'error': 'no'},
            {'id': 'x' * 65, 'ok': True},
            {'id': 7, 'ok': True},
            {'id': 'abc', 'ok': 'yes'},           # ok that is not a boolean
            {'id': ['x'], 'op': 'live'},          # a request whose id is no dict key
            {'what': 1},                          # an unknown kind
        ]
        for count, frame in enumerate(unreadable, 1):
            await a._send(frame)
            self.assertTrue(await until(lambda: a.refusals == count), frame)
        await a._send_bytes(b'[' * 100_000)       # JSON nested past what Python reads
        self.assertTrue(await until(lambda: a.refusals == len(unreadable) + 1))
        # An answer nobody waits for (its request timed out) is dropped quietly.
        await a._send({'id': 'abc', 'ok': True, 'body': {}})
        # Agents whose workspace is no string are left out of a push and an answer.
        await a._send({'push': 'live', 'body': report(A, odd), 'at': time.time()})
        self.assertEqual(ids(b._taken(report(A, odd))), ['a9'])

        async def odd_live(link, body):
            return report(B, odd)
        with patch.dict(live_link.HANDLERS, {'live': odd_live}):
            self.assertEqual(ids(await a.request('live')), ['a9'])
        # The same connection still answers both ways, and keeps the watch.
        self.assertEqual(ids(await a.request('live')), ['b1'])
        self.assertEqual(ids(await b.request('live')), ['a1'])
        self.assertTrue(await until(lambda: ids(b.report) == ['a1']))
        self.assertEqual(a.refusals, len(unreadable) + 1)
        self.assertEqual(b.refusals, 0)
        self.assertTrue(a.online and b.online)
        self.assertEqual((a.since, b.since), since)
        self.assertEqual(self.relay.connections, 2)

    async def test_a_relay_restart_brings_the_link_back_at_once_and_other_closes_keep_the_backoff(self):
        """ADR 0416: after 1012 both devices come back within seconds,
        whatever their backoff; a link that drops (1006) backs off as before."""
        a, b = await self.linked()
        with patch.object(live_link, 'BACKOFF', (30,)), \
                patch.object(live_link.sync_ws, 'restart_delay', return_value=0.05) as delay:
            since = a.since
            await self.relay.drop(1012)
            self.assertTrue(await until(lambda: a.online and b.online and a.since != since, seconds=5), (a.error, b.error))
            self.assertGreaterEqual(delay.call_count, 2)
            calls, connections = delay.call_count, self.relay.connections
            self.relay.cut()
            await asyncio.sleep(1.5)
            self.assertFalse(a.online or b.online)
            self.assertEqual((delay.call_count, self.relay.connections), (calls, connections))

    async def test_a_dropped_link_reconnects_and_the_watch_resumes(self):
        a, b = await self.linked()
        a.want_watch(True)
        self.assertTrue(await until(lambda: a.report is not None))
        since = a.since
        await self.relay.drop()
        self.assertTrue(await until(lambda: a.online and b.online and a.since != since), (a.error, b.error))
        self.assertTrue(await until(lambda: a.report is not None and b.watched))
        self.assertEqual((await a.request('live'))['agents'][0]['id'], 'b1')


def pair(id_, peer, direction='both', enabled=True, state='active', workspace='default'):
    return {'id': id_, 'room': 'paired_' + id_, 'secret': id_ * 4, 'workspace': workspace,
            'remote_workspace': 'default', 'relay': 'wss://relay.example', 'direction': direction,
            'peer': {'fingerprint': peer, 'hostname': 'host-' + peer[0]}, 'enabled': enabled, 'state': state}


class CallTests(unittest.TestCase):
    def test_a_caller_that_is_called_off_stops_waiting_for_the_answer(self):
        """The dashboard server stops within seconds although a linked device is silent."""
        class CalledOff(Exception):
            pass
        loop, cancelled = asyncio.new_event_loop(), threading.Event()
        thread = threading.Thread(target=loop.run_forever, daemon=True)
        thread.start()

        async def silent(*_):
            try:
                await asyncio.sleep(60)
            finally:
                cancelled.set()

        def called_off():
            raise CalledOff
        try:
            began = time.monotonic()
            with patch.object(live_link, '_loop', loop), patch.object(live_link, 'request', silent), \
                    self.assertRaises(CalledOff):
                live_link.call('device-b', 'claim', timeout=60, on_wait=called_off)
            self.assertLess(time.monotonic() - began, slack(10))
            self.assertTrue(cancelled.wait(slack(10)))  # nothing goes on waiting behind it
        finally:
            loop.call_soon_threadsafe(loop.stop)
            thread.join(slack(10))
            loop.close()


class ActionApiTests(unittest.TestCase):
    def test_a_device_of_an_earlier_release_refusing_prompt_or_cancel_is_said_to_need_an_update(self):
        """The dashboard's words for the unknown-op refusal (ADR 0530); any
        other refusal passes as that device gave it."""
        from fastapi.testclient import TestClient
        from imprint import dashboard_auth
        from imprint.api import app
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        async def refuse(fingerprint, op, body, timeout):
            raise live_link.Refused(f'unknown op {op!r}' if body.get('text') != 'known' else 'That agent is not shared')

        with patch.dict(os.environ, {'IMPRINT_DATA_DIR': temp.name}), patch.object(live_link, 'request', new=refuse), \
                patch.object(live_link, 'peers', return_value=[{'fingerprint': B, 'name': 'buildbox'}]), \
                contextlib.closing(TestClient(app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))) as api:
            api.headers[dashboard_auth.HEADER] = app.state.dashboard_secret
            for op in ('prompt', 'cancel'):
                answer = api.post(f'/api/agents/remote/{B}/h1/actions/{op}', json={'text': 'Go on'})
                self.assertEqual(answer.status_code, 409, answer.text)
                self.assertEqual(answer.json()['error'], f'buildbox runs an earlier Istaryo, which takes no {op} from here: update it')
            answer = api.post(f'/api/agents/remote/{B}/h1/actions/prompt', json={'text': 'known'})
            self.assertEqual((answer.status_code, answer.json()['error']), (409, 'That agent is not shared'))
            self.assertEqual(api.post(f'/api/agents/remote/{B}/h1/actions/nope', json={}).status_code, 404)

    def test_a_start_says_why_that_device_cannot_be_asked_and_never_that_nothing_started_when_no_answer_came(self):
        """ADR 0698: each way a start on a linked device ends without a
        session, and how long the dashboard waits for its answer."""
        from fastapi.testclient import TestClient
        from imprint import dashboard_auth
        from imprint.api import app
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        peer = {'fingerprint': B, 'name': 'buildbox', 'online': True, 'start_workspaces': ['default'], 'start_keys': True}
        start = {'request': {'workspace': 'default', 'project': 'shop', 'client': 'cursor', 'text': 'Go on'}, 'key': 'press-1'}
        asked = []
        answers = []

        async def request(fingerprint, op, body, timeout):
            asked.append((fingerprint, op, body, timeout))
            raise answers.pop(0)

        with patch.dict(os.environ, {'IMPRINT_DATA_DIR': temp.name, 'IMPRINT_DEVICE_NAME': 'desk'}), \
                patch.object(live_link, 'request', new=request), \
                patch.object(live_link, 'peers', side_effect=lambda: [peer] if peer else []), \
                contextlib.closing(TestClient(app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))) as api:
            api.headers[dashboard_auth.HEADER] = app.state.dashboard_secret

            def press(raises=None, **changes):
                answers[:] = [raises] if raises else []
                answer = api.post(f'/api/agents/remote/{B}/start', json={**start, **changes})
                return answer.status_code, answer.json()

            # Asked, and no answer: it may run there, and says so.
            self.assertEqual(press(live_link.LinkError('buildbox did not answer in time')),
                             (504, {'error': 'buildbox did not answer, so the session may have started there.', 'unanswered': True}))
            [(fingerprint, op, body, timeout)] = asked
            self.assertEqual((fingerprint, op, body['key'], body['request']['text'], timeout), (B, 'start', 'press-1', 'Go on', 90.0))
            # The device's own reason, and one of an earlier release.
            self.assertEqual(press(live_link.Refused('4 hosted sessions run already')), (409, {'error': '4 hosted sessions run already'}))
            self.assertEqual(press(live_link.Refused("unknown op 'start'")), (503, {
                'error': 'buildbox runs an earlier Istaryo, which starts no sessions from here. Update Istaryo there.', 'state': 'old'}))
            gone = (503, {'error': 'buildbox is offline. Open Istaryo there to start a session on it.', 'state': 'offline'})
            self.assertEqual(press(live_link.Unsent('buildbox is offline')), gone)

            # Not asked at all: a request that is not one, a device that sleeps, a phone, an unknown device.
            asked.clear()
            self.assertEqual(press(key='')[0], 400)
            self.assertEqual(press(key='k' * 65)[0], 400)
            self.assertEqual(press(request={**start['request'], 'text': ' '}), (400, {'error': 'Write the first prompt'}))
            peer.update(online=False, start_workspaces=[])
            self.assertEqual(press(), gone)
            peer.update(online=True, start_workspaces=['default'], satellite=True)
            self.assertEqual(press()[0], 404)
            peer.clear()
            self.assertEqual(press()[0], 404)
            with patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': 'run-1'}):  # no person presses Start in one
                self.assertEqual(press()[0], 403)
            self.assertEqual(asked, [])


class PlanTests(unittest.TestCase):
    def test_a_pair_both_ways_gets_a_link_in_a_room_of_its_own(self):
        found = plans([pair('p1', B)], A)
        plan, pairs = found[B]
        self.assertEqual((plan.provider, plan.secret, plan.relay, plan.hostname), (True, 'p1' * 4, 'wss://relay.example', 'host-b'))
        self.assertEqual(pairs, ONE)
        self.assertRegex(plan.room, r'^live_[0-9a-f]{32}$')
        self.assertEqual(plan.room, room_for(pair('p1', B)))
        self.assertNotEqual(plan.room, room_for({**pair('p1', B), 'secret': 'other'}))
        self.assertFalse(plans([pair('p1', A)], B)[A][0].provider)  # the lower fingerprint provides

    def test_receive_only_send_only_paused_forgotten_and_itself_get_none(self):
        for record in (pair('p1', B, 'receive'), pair('p1', B, 'send'), pair('p1', B, enabled=False),
                       pair('p1', B, state='forget_pending'), pair('p1', A)):
            self.assertEqual(plans([record], A), {}, record)
        self.assertEqual(plans([], A), {})

    def test_several_pairs_meet_in_the_lowest_active_room_and_share_what_they_send(self):
        # Sending one workspace and receiving another is a link both ways.
        found = plans([pair('p2', B, 'receive', workspace='theirs'), pair('p1', B, 'send', workspace='mine')], A)
        self.assertEqual(found[B][0].room, room_for(pair('p1', B)))
        self.assertEqual(found[B][1], Scope((('p1', 'mine'),), (('p2', 'default'),), receive_only=(('p2', 'theirs'),)))
        self.assertEqual(found[B][1].told(), {'sends': ['p1'], 'receives': ['p2'], 'answers': [], 'starts': [], 'autos': [], 'dispatches': [], 'words': []})
        # A paused pair keeps the room (the other device may not know of the pause) but shares nothing.
        found = plans([pair('p1', B, enabled=False, workspace='one'), pair('p2', B, workspace='two'),
                       pair('p0', B, state='forget_pending')], A)
        self.assertEqual(found[B][0].room, room_for(pair('p1', B)))
        self.assertEqual(found[B][1], Scope((('p2', 'two'),), (('p2', 'default'),)))

    def test_a_link_shows_and_takes_only_pairs_both_devices_have_on_in_their_direction(self):
        plan = plans([pair('p1', B)], A)[B][0]
        link = Link(plan, scope(('p1', 'default', 'theirs1'), ('p2', 'private', 'theirs2')), identity(A))
        self.assertEqual((link.workspaces, link.received), (set(), set()))  # down: nothing either way
        # The other device paused p2 for sending and p1 for receiving, or is paired so.
        link.theirs = {'sends': frozenset({'p2'}), 'receives': frozenset({'p1'})}
        self.assertEqual((link.workspaces, link.received), ({'default'}, {'theirs2'}))
        self.assertEqual(link.state()['workspace_map'], {'theirs2': 'private'})
        link.report = report(B, [agent('b1', 'theirs1'), agent('b2', 'theirs2', 'waiting')])
        link.set_scope(scope(('p1', 'default', 'theirs1')))  # this device paused p2
        self.assertEqual((link.workspaces, link.received), ({'default'}, set()))
        self.assertEqual(link.report['agents'], [])
        self.assertEqual(link.report['counts']['waiting'], 0)

    def test_a_link_names_where_the_other_device_lets_this_one_answer_and_start_sessions(self):
        plan = plans([pair('p1', B)], A)[B][0]
        link = Link(plan, scope(('p1', 'default', 'theirs1'), ('p2', 'private', 'theirs2')), identity(A))
        # Granted on p1 for starts and on p2 for answers, but p2 no longer sends from there.
        link.theirs = live_link._their_pairs({'sends': ['p1'], 'receives': ['p1', 'p2'], 'answers': ['p2'],
                                              'starts': ['p1', 'p2']})
        self.assertEqual((link.state()['answer_workspaces'], link.state()['start_workspaces']), ([], []))  # down
        link.online = True
        self.assertEqual((link.state()['answer_workspaces'], link.state()['start_workspaces']), ([], ['theirs1']))
        link.theirs = live_link._their_pairs({'sends': ['p1', 'p2'], 'receives': ['p1', 'p2'], 'answers': ['p2']})
        self.assertEqual((link.state()['answer_workspaces'], link.state()['start_workspaces']), (['theirs2'], []))

    def test_a_report_too_large_for_a_frame_shows_its_first_agents(self):
        many = report(B, [agent(f'a{i}', 'default') for i in range(200)])
        with patch.object(live_link, 'FRAME_LIMIT', 20_000):
            out = shared(many, frozenset({'default'}))
        self.assertGreater(out['truncated'], 0)
        self.assertEqual(len(out['agents']) + out['truncated'], 200)
        self.assertLess(len(json.dumps({'push': 'live', 'body': out, 'at': time.time()}, separators=(',', ':'))), 20_000)



class NewsTests(unittest.TestCase):
    """What the server's log says of a link that stays down (T-h86dx)."""

    def setUp(self):
        self.link = Link(Plan(B, 'room', SECRET, 'ws://127.0.0.1:1', True, 'laptop'), ONE, identity(A))

    def test_a_link_down_for_a_while_is_logged_once_with_its_reason_and_once_when_it_is_back(self):
        self.link.error = 'Cannot reach the relay: refused'
        self.assertIsNone(self.link.news(1000))
        self.assertIsNone(self.link.news(1000 + live_link.LOST_AFTER - 1))
        line = self.link.news(1000 + live_link.LOST_AFTER)
        self.assertRegex(line, r'^live link with laptop is down since \d{4}-\d\d-\d\d \d\d:\d\d: '
                               r'Cannot reach the relay: refused$')
        self.assertIsNone(self.link.news(1000 + 5 * live_link.LOST_AGAIN))
        self.link.online = True
        self.assertEqual(self.link.news(1000 + 7200), 'live link with laptop is back after 120 min')
        self.assertIsNone(self.link.news(1000 + 7202))

    def test_a_short_loss_is_not_logged(self):
        self.assertIsNone(self.link.news(1000))
        self.link.online = True
        self.assertIsNone(self.link.news(1010))
        self.link.online = False
        self.assertIsNone(self.link.news(1000 + live_link.LOST_AFTER))  # counted from the new loss
        self.assertIsNotNone(self.link.news(1000 + 2 * live_link.LOST_AFTER))

    def test_another_reason_is_logged_too_but_not_more_than_hourly(self):
        self.link.error = 'The link closed'
        self.link.news(0)
        self.assertIn('The link closed', self.link.news(live_link.LOST_AFTER))
        self.link._socket = object()  # at the relay again: the old error no longer says why
        self.assertIsNone(self.link.news(live_link.LOST_AFTER + 10))
        self.assertIn('the other one has not joined', self.link.news(live_link.LOST_AFTER + live_link.LOST_AGAIN))

    def test_a_sleeping_phone_is_not_logged(self):
        self.link.peer_satellite = True
        self.link.news(0)
        self.assertIsNone(self.link.news(10 * live_link.LOST_AGAIN))


class ManagerTests(unittest.IsolatedAsyncioTestCase):
    """manage() keeps the links the pairs ask for, whatever process changed them."""

    async def test_links_follow_the_pairs_at_once_on_recheck_and_survive_a_busy_database(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        records = [[pair('p1', B)]]

        def pairs():
            if records[0] is None:
                raise sqlite3.OperationalError('database is locked')
            return records[0]

        for item in (patch.dict(os.environ, {'IMPRINT_DATA_DIR': temp.name}),
                     patch.object(sync_pairs, 'pairs', side_effect=pairs),
                     patch.object(live_link.sync_ws, 'get_device_identity', return_value=identity(A)),
                     patch.object(Link, 'run', lambda link: asyncio.Event().wait())):  # the links themselves: LinkTests
            item.start()
            self.addCleanup(item.stop)
        worker = asyncio.create_task(live_link.manage(tick=60))
        self.addAsyncCleanup(self._stop, worker)
        self.assertTrue(await until(lambda: [p['fingerprint'] for p in live_link.peers()] == [B]))
        link = live_link._links[B]
        self.assertEqual((link.plan.room, link.scope), (room_for(pair('p1', B)), ONE))
        records[0] = None  # a busy database keeps the links as they are
        live_link.recheck()
        await asyncio.sleep(0.1)
        self.assertIs(live_link._links.get(B), link)
        # A link that stays down says so in the log.
        log = io.StringIO()
        with patch.object(live_link, 'LOST_AFTER', 0), contextlib.redirect_stderr(log):
            records[0] = [pair('p1', B)]
            live_link.recheck()
            self.assertTrue(await until(lambda: 'is down since' in log.getvalue()))
        # Pausing one of two pairs keeps the link and narrows what it carries.
        records[0] = [pair('p1', B), pair('p2', B, workspace='private')]
        live_link.recheck()
        self.assertTrue(await until(lambda: len(link.scope.sends) == 2))
        records[0] = [pair('p1', B), pair('p2', B, workspace='private', enabled=False)]
        live_link.recheck()
        self.assertTrue(await until(lambda: link.scope == ONE))
        self.assertIs(live_link._links.get(B), link)
        for changed in ({'enabled': False}, {'state': 'forget_pending'}, {'direction': 'receive'}, None):
            records[0] = [pair('p1', B)]
            live_link.recheck()
            self.assertTrue(await until(lambda: bool(live_link.peers())))
            records[0] = [] if changed is None else [{**records[0][0], **changed}]  # None: removed
            live_link.recheck()  # what sync_pairs.cancel_peer does after a pause, forget or remove
            self.assertTrue(await until(lambda: not live_link.peers(), 2), changed)

    async def test_live_shows_a_linked_devices_agents_and_has_it_push_only_while_polled(self):
        """/api/agents/live (T-gcx0k): each request asks the linked devices to
        push for WATCH_LEASE seconds; their agents show under ``devices``, and
        the pushes stop once the requests do."""
        from imprint import agents_live
        # Slow imports, off the loop the links run on.
        api_module, client_module = await asyncio.to_thread(
            lambda: tuple(map(importlib.import_module, ('imprint.api', 'fastapi.testclient'))))
        app, TestClient = api_module.app, client_module.TestClient
        relay = DroppingRelay()
        server = await serve(relay.handler, '127.0.0.1', 0)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        endpoint = f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}'
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        here = {'now': time.time(), 'device': A, 'agents': [], 'prompts': [], 'today': [],
                'others': [{'name': 'agent-b1', 'client': 'claude-code', 'device': B, 'task': 'T-b1', 'title': 'Shown'},
                           {'name': 'quill', 'client': 'codex', 'device': B, 'task': 'T-quill', 'title': 'Not shared'}],
                'counts': {'needs_answer': 0, 'waiting': 0, 'working': 0, 'idle': 0, 'others': 2}}
        task = {'id': 'T-b1', 'title': 'Shown', 'status': 'in_progress', 'role': 'working', 'stalling': False, 'next': None,
                'checkpoint_at': None}
        theirs = report(B, [{**agent('b1', 'default'), 'task': task, 'started_at': 1.0}, agent('b2', 'private', 'waiting')])
        for item in (patch.dict(os.environ, {'IMPRINT_DATA_DIR': temp.name}),
                     patch.object(sync_pairs, 'pairs', return_value=[{**pair('p1', B), 'relay': endpoint}]),
                     patch.object(live_link.sync_ws, 'get_device_identity', return_value=identity(A)),
                     patch.object(live_link, 'PUSH_EVERY', 0.2), patch.object(live_link, 'BACKOFF', (0.1,)),
                     patch.object(live_link, 'WATCH_LEASE', 1.0), patch.object(live_link, '_wanted_until', 0.0),
                     # A test before may have left a lease: Tokens and Needs you watch slowly for 45 s.
                     patch.object(live_link, '_slow_until', 0.0),
                     patch.object(agents_live, 'live', return_value=here)):
            item.start()
            self.addCleanup(item.stop)
        worker = asyncio.create_task(live_link.manage(tick=0.05))
        self.addAsyncCleanup(self._stop, worker)
        other = Link(plans([{**pair('p1', A), 'relay': endpoint}], B)[A][0], ONE, identity(B), report=lambda: theirs)
        running = asyncio.create_task(other.run())
        self.addAsyncCleanup(self._end, running)
        self.assertTrue(await until(lambda: other.online and live_link.peers() and live_link.peers()[0]['online']),
                        live_link.peers())
        await asyncio.sleep(0.3)
        self.assertFalse(other.watched)  # no page polls: nothing is pushed
        api = TestClient(app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))

        async def poll():
            answer = await asyncio.to_thread(api.get, '/api/agents/live')
            self.assertEqual(answer.status_code, 200, answer.text)
            return answer.json()

        first = await poll()
        # Named as its pairing here names it.
        self.assertEqual([(d['fingerprint'], d['name'], d['online']) for d in first['devices']],
                         [(B, 'host-b', True)])
        seen = first
        deadline = time.monotonic() + slack(10)
        while not seen['devices'][0]['agents'] and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
            seen = await poll()
        self.assertTrue(other.watched)
        [device] = seen['devices']
        self.assertEqual([a['id'] for a in device['agents']], ['b1'])  # only what the pair shares
        self.assertEqual(device['agents'][0]['task']['id'], 'T-b1')
        self.assertEqual([o['task'] for o in seen['others']], ['T-quill'])  # shown as an agent, not as a holder
        self.assertEqual(seen['counts']['others'], 2)
        # The page closes: within the lease the other device stops pushing, and its agents leave.
        self.assertTrue(await until(lambda: not other.watched, 5))
        self.assertTrue(await until(lambda: live_link.peers()[0]['report'] is None))  # once the stop is answered
        self.assertTrue(live_link.peers()[0]['online'])  # the link itself stays

    async def test_remote_conversation_forwards_trail_and_says_when_offline(self):
        """/api/agents/remote/.../conversation (T-z5222): forwards ``trail`` through
        the link, refuses an agent the peer does not share, and 503 when offline."""
        from imprint import agents_live
        api_module, client_module = await asyncio.to_thread(
            lambda: tuple(map(importlib.import_module, ('imprint.api', 'fastapi.testclient'))))
        app, TestClient = api_module.app, client_module.TestClient
        relay = DroppingRelay()
        server = await serve(relay.handler, '127.0.0.1', 0)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        endpoint = f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}'
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        part = {'client': 'claude', 'entries': [{'kind': 'prompt', 'id': '0:p', 'at': 1.0, 'text': 'hi'}],
                'start': 0, 'next': 10, 'size': 10, 'more_before': False, 'messages': [], 'transcript': True}
        theirs = report(B, [agent('b1', 'default'), agent('b2', 'private'), agent('b3', 'default')])

        def conversation(agent_id, **_):
            if agent_id == 'b3':
                raise OSError('I/O operation on closed file')
            return part

        for item in (patch.dict(os.environ, {'IMPRINT_DATA_DIR': temp.name}),
                     patch.object(sync_pairs, 'pairs', return_value=[{**pair('p1', B), 'relay': endpoint}]),
                     patch.object(live_link.sync_ws, 'get_device_identity', return_value=identity(A)),
                     patch.object(live_link, 'PUSH_EVERY', 0.2), patch.object(live_link, 'BACKOFF', (0.1,)),
                     patch.object(live_link, '_wanted_until', 0.0), patch.object(live_link, '_slow_until', 0.0),
                     patch.object(agents_live, 'conversation', side_effect=conversation)):
            item.start()
            self.addCleanup(item.stop)
        worker = asyncio.create_task(live_link.manage(tick=0.05))
        self.addAsyncCleanup(self._stop, worker)
        other = Link(plans([{**pair('p1', A), 'relay': endpoint}], B)[A][0], ONE, identity(B), report=lambda: theirs)
        running = asyncio.create_task(other.run())
        self.addAsyncCleanup(self._end, running)
        self.assertTrue(await until(lambda: other.online and live_link.peers() and live_link.peers()[0]['online']),
                        live_link.peers())
        api = TestClient(app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))

        def get(path):
            return api.get(path)

        ok = await asyncio.to_thread(get, f'/api/agents/remote/{B}/b1/conversation')
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()['entries'][0]['text'], 'hi')
        refused = await asyncio.to_thread(get, f'/api/agents/remote/{B}/b2/conversation')
        self.assertEqual(refused.status_code, 404, refused.text)
        self.assertIn('not shared', refused.json()['error'])
        unknown = await asyncio.to_thread(get, f'/api/agents/remote/{B}/nobody/conversation')
        self.assertEqual(unknown.status_code, 404, unknown.text)
        # That device's own failure is its answer, not an offline device, whatever its words.
        failed = await asyncio.to_thread(get, f'/api/agents/remote/{B}/b3/conversation')
        self.assertEqual(failed.status_code, 502, failed.text)
        self.assertIn('closed file', failed.json()['error'])
        self.assertNotIn('offline', failed.json())
        running.cancel()
        await asyncio.gather(running, return_exceptions=True)
        self.assertTrue(await until(lambda: live_link.peers() and not live_link.peers()[0]['online']))
        offline = await asyncio.to_thread(get, f'/api/agents/remote/{B}/b1/conversation')
        self.assertEqual(offline.status_code, 503, offline.text)
        self.assertTrue(offline.json().get('offline'))
        self.assertIn('offline', offline.json()['error'].lower())

    @staticmethod
    async def _end(task):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def _stop(self, worker):
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        self.assertEqual(live_link.peers(), [])


DEVICE = '''
import asyncio, contextlib, json, os, subprocess, sys, time
sys.path.insert(0, sys.argv[1])
from imprint import live_link
mode, peer, shown = sys.argv[2], sys.argv[3], json.loads(sys.argv[4])
got = {}  # the last report and answer as the other device sent them, before this one keeps its part
dispatch = live_link.Link._dispatch


async def record(link, message):
    if message.get('push') == 'live':
        got['push'] = message['body']
    elif message.get('ok') is True and isinstance(message.get('body'), dict) and 'agents' in message['body']:
        got['answer'] = message['body']
    await dispatch(link, message)
live_link.Link._dispatch = record


def say(**event):
    print(json.dumps(event), flush=True)


def ids(report):
    return [x['id'] for x in report['agents']]


async def main():
    if mode == 'serve_hosted':
        from imprint.hosted import clients, sessions

        class ACP:
            def respond(self, request, result):
                say(event='acp', request=request, result=result)

        session = sessions.Session(clients.CURSOR, 'fixture', 'default', None, None)
        session.conn = ACP()
        sessions._sessions[session.id] = session
        session.record.prompt('Open the hosted record')
        session._permission('permission', {
            'toolCall': {'title': 'Read fixture', 'kind': 'read'},
            'options': [{'optionId': 'read-once', 'name': 'Allow once', 'kind': 'allow_once'}],
        })
        session._asked('question', 'cursor/ask_question', {'questions': [
            {'id': 'colour', 'prompt': 'Which colour?', 'options': [
                {'id': 'blue', 'label': 'Blue'}, {'id': 'green', 'label': 'Green'},
            ]},
        ]})
        say(event='fixture', agent=session.id)
        await live_link.run()  # the dashboard server's real Live report
        return
    if mode == 'serve_turns':
        # A hosted session that has opened and is idle, its agent a stand-in that
        # runs a turn until it is cancelled, as cursor-agent acp does (ADR 0530).
        import concurrent.futures, threading
        from imprint.hosted import clients, sessions

        class ACP:
            turns = []

            def call(self, method, params):
                turn = concurrent.futures.Future()
                self.turns.append(turn)
                pictures = [b['data'] for b in params['prompt'] if b['type'] == 'image']
                say(event='acp_call', method=method, text=''.join(b.get('text', '') for b in params['prompt']),
                    **({'images': pictures} if pictures else {}))
                if len(self.turns) == 1:  # the first turn asks before it runs a command
                    session._permission('permission', {
                        'toolCall': {'title': 'Run the tests', 'kind': 'execute'},
                        'options': [{'optionId': 'run-once', 'name': 'Allow once', 'kind': 'allow_once'}],
                    })
                return turn

            def notify(self, method, params):
                say(event='acp_notify', method=method, params=params)
                # The agent stops and answers on its own reader thread, after the cancel.
                for turn in self.turns:
                    if not turn.done():
                        threading.Timer(.1, turn.set_result, ({'stopReason': 'cancelled'},)).start()

            def respond(self, request, result):
                say(event='acp', request=request, result=result)

        session = sessions.Session(clients.CURSOR, 'fixture', 'default', None, None)
        session.conn, session.acp_session, session.state = ACP(), 'acp-1', 'ready'
        session.takes = {'image': True}
        sessions._sessions[session.id] = session
        say(event='fixture', agent=session.id)
        await live_link.run()  # the dashboard server's real Live report
        return
    if mode == 'serve_start':
        # Starts asked for over the live link run through remote_start, the
        # grant check and all, down to sessions.start: its stand-in opens the
        # session at once with serve_turns' agent, whose first turn asks before
        # it runs a command and runs until it is cancelled (ADR 0542).
        import concurrent.futures, threading
        from imprint.hosted import clients, sessions

        class ACP:
            turns = []

            def call(self, method, params):
                turn = concurrent.futures.Future()
                self.turns.append(turn)
                say(event='acp_call', method=method, text=''.join(b['text'] for b in params['prompt']))
                if len(self.turns) == 1:
                    started._permission('permission', {
                        'toolCall': {'title': 'Run the tests', 'kind': 'execute'},
                        'options': [{'optionId': 'run-once', 'name': 'Allow once', 'kind': 'allow_once'}],
                    })
                return turn

            def notify(self, method, params):
                say(event='acp_notify', method=method, params=params)
                for turn in self.turns:
                    if not turn.done():
                        threading.Timer(.1, turn.set_result, ({'stopReason': 'cancelled'},)).start()

            def respond(self, request, result):
                say(event='acp', request=request, result=result)

        def start(project, text, *, model=None, mode=None, client='cursor', workspace=None, remote_control=False,
                  directory=None, started_by=None, **_):
            global started
            hosted = clients.get(client)
            started = sessions.Session(hosted, project, workspace, model, clients.check_mode(mode, hosted),
                                       directory=directory)
            started.conn, started.acp_session, started.state = ACP(), 'acp-1', 'ready'
            started.start_remote = remote_control
            with sessions._lock:
                sessions._sessions[started.id] = started
            started.record.notice(f'{started_by} started this session')
            say(event='started', agent=started.id, project=project, workspace=workspace, directory=directory,
                by=started_by, remote=remote_control, client=client, mode=started.mode)
            started.send(text, remote_device=started_by)
            return started.view()
        sessions.start = start
        await live_link.run()  # the dashboard server's real Live report
        return
    if mode == 'serve_control':
        from imprint import agent_activity, config, permission_prompts, processes, tasks
        from imprint.dispatch import store
        board = 'conversation:aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
        agent_activity._in_container = lambda: False   # a CI runner is one, where files are refused (ADR 0601)
        sid = agent_activity.start_session(None, 'default')
        agent_activity.name_client('claude-code', '2.1')
        agent_activity.set_board(board)
        task = tasks.create('Fixture task', project='fixture', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(task['id'], actor=tasks.agent(board, client='claude-code'), workspace='default')
        payload = {'session_id': board.split(':')[1], 'tool_name': 'Bash', 'tool_input': {'command': 'printf hello'}}
        data = config.get_data_dir()
        waiter = asyncio.create_task(asyncio.to_thread(permission_prompts.wait, payload, data, 40))
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(50)'], start_new_session=True)
        try:
            store.add({'id': 'fixture-run', 'workspace': 'default', 'task': task['id'], 'project': 'fixture',
                       'title': 'Fixture task', 'role': 'work', 'client': 'claude-code',
                       'session': board,
                       'pid': child.pid, 'pid_started': processes.started(child.pid)})
            while not (prompts := permission_prompts.pending(data)):
                await asyncio.sleep(.02)
            shown['agents'][0].update(id=sid, prompts=prompts, dispatched={'run': 'fixture-run'})
            say(event='fixture', agent=sid, prompt=prompts[0]['id'], task=task['id'], board=board)
            async def observe():
                say(event='hook_output', body=await waiter)
                say(event='child_exit', code=await asyncio.to_thread(child.wait))
            await asyncio.gather(live_link.run(report=lambda: shown), observe())
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
        return
    worker = asyncio.create_task(live_link.run(report=lambda: dict(shown, now=time.time())))
    if mode == 'serve':
        await worker
    deadline = time.monotonic() + float(sys.argv[5])

    async def until(check):
        while not check():
            if time.monotonic() > deadline:
                say(event='timeout', peers=live_link.peers())
                sys.exit(1)
            await asyncio.sleep(0.02)

    def state():
        return next((p for p in live_link.peers() if p['fingerprint'] == peer), {})

    await until(lambda: state().get('online'))
    say(event='online', name=state()['name'])
    if mode == 'phone':
        # The Android app's own entry points (ADR 0539): its host's reads, and the
        # action the native confirmation sends once the person confirmed it.
        sys.path.insert(0, os.path.join(sys.argv[1], 'android', 'app', 'src', 'main', 'python'))
        import http.client, istaryo_satellite, satellite_agents, satellite_dispatch, satellite_http, satellite_staged
        server = istaryo_satellite.open_dashboard(None)

        def stage(files):
            # As the page does before it asks Android to confirm a message with files (ADR 0602).
            data = json.dumps({'attachments': files}).encode()
            client = http.client.HTTPConnection(server.host, timeout=60)
            try:
                client.putrequest('POST', '/api/satellite/staged/add')
                for name, value in (('Origin', server.origin), ('X-Imprint-Dashboard', server.token),
                                    ('Content-Length', str(len(data)))):
                    client.putheader(name, value)
                client.endheaders()
                # The server refuses a body this large by its declared size, before reading a byte.
                # Sending it anyway races that refusal: the server closes with the body unread, and
                # macOS resets the connection before the answer can be read.
                if len(data) < satellite_http.chat_attachments.MAX_REQUEST:
                    client.send(data)
                response = client.getresponse()
                return response.status, json.loads(response.read())
            finally:
                client.close()

        while line := await asyncio.to_thread(sys.stdin.readline):
            op, body = json.loads(line)
            pin_age = body.pop('pin_age', None)  # Android's, beside what the page wrote (ADR 0629)
            if body.get('attachments'):
                status, staged = await asyncio.to_thread(stage, body.pop('attachments'))
                if status != 200:  # refused on the phone, before Android would ask
                    say(event='reply', body={**staged, 'status': status})
                    continue
                body['staged'] = staged
            if op == 'staged':  # what still waits on the phone
                answer = sorted(satellite_staged._staged)
            elif op == 'live':
                answer = await asyncio.to_thread(satellite_http.read, 'live', {}, None)
            elif op == 'conversation':
                try:
                    answer = await asyncio.to_thread(satellite_agents.conversation, {'fingerprint': peer, **body})
                except ValueError as error:  # the page shows the device's reason
                    answer = {'refused': str(error)}
            elif op == 'start_options':  # the start sheet's read (ADR 0542)
                try:
                    answer = await asyncio.to_thread(satellite_agents.start_options, {'fingerprint': peer})
                except ValueError as error:
                    answer = {'refused': str(error)}
            elif op == 'dispatchers':  # its Agents page's list, and what Android sends for a change (ADR 0701)
                answer = await asyncio.to_thread(satellite_dispatch.listed)
            elif op == 'dispatcher':
                payload = json.dumps({'op': op, 'fingerprint': peer, 'body': {k: body[k] for k in ('pair', 'change')}})
                answer = json.loads(await asyncio.to_thread(istaryo_satellite.dispatcher_change, payload, body['pin']))
            else:
                payload = json.dumps({'op': op, 'fingerprint': peer, 'body': body})
                answer = json.loads(await asyncio.to_thread(istaryo_satellite.confirmed_action, payload, pin_age))
            say(event='reply', body=answer)
        return
    if mode == 'dashboard':
        from fastapi.testclient import TestClient
        from imprint import dashboard_auth
        from imprint.api import app

        # manage() is already running on this device; leave app lifespan off.
        with contextlib.closing(TestClient(app, base_url='http://127.0.0.1:8420',
                                           client=('127.0.0.1', 1234))) as api:
            api.headers[dashboard_auth.HEADER] = app.state.dashboard_secret
            while line := await asyncio.to_thread(sys.stdin.readline):
                op, body = json.loads(line)
                base = f"/api/agents/remote/{peer}/{body.pop('agent')}"
                if op in ('answer', 'message', 'stop', 'prompt', 'cancel'):
                    response = await asyncio.to_thread(api.post, f'{base}/actions/{op}', json=body)
                elif op in ('start-options', 'start'):  # New session on that device (ADR 0698)
                    headers = {} if body.pop('person') else {dashboard_auth.HEADER: 'another page'}
                    response = await asyncio.to_thread(
                        api.request, 'POST' if op == 'start' else 'GET', f'/api/agents/remote/{peer}/{op}', headers=headers,
                        **({'json': body} if op == 'start' else {}))
                else:
                    path = '/api/agents/live' if op == 'live' else f'{base}/conversation'
                    response = await asyncio.to_thread(api.get, path, params=body)
                say(event='reply', status=response.status_code, body=response.json())
        return
    if mode == 'control':
        while True:
            line = await asyncio.to_thread(sys.stdin.readline)
            if not line:
                return
            op, body = json.loads(line)
            try:
                answer = state().get('answer_workspaces') if op == 'scope' else await live_link.request(peer, op, body)
                say(event='reply', body=answer)
            except live_link.LinkError as error:
                say(event='reply', error=str(error))
    live_link.want(120)
    last = 0
    for _ in range(3):
        await until(lambda: (state().get('report_at') or 0) > last)
        last = state()['report_at']
        say(event='report', at=last, report=state()['report'])
    say(event='answer', body=await live_link.request(peer, 'live'))
    try:
        await live_link.request(peer, 'nope')
    except live_link.LinkError as error:
        say(event='refused', error=str(error))
    # trail (T-z5222): a shared agent's conversation page, and a refuse for an unknown one.
    say(event='trail', body=await live_link.request(peer, 'trail', {'agent': 'b1'}))
    try:
        await live_link.request(peer, 'trail', {'agent': 'nobody'})
    except live_link.LinkError as error:
        say(event='trail_refused', error=str(error))
    say(event='ready')
    await asyncio.to_thread(sys.stdin.readline)  # the test paused one pair on this device
    link = live_link._links[peer]
    await until(lambda: len(link.scope.sends) == 1)
    await until(lambda: 'push' in got and ids(got['push']) == ['b1'])  # the other device heard
    kept, answer = state()['report'], await live_link.request(peer, 'live')
    say(event='narrowed', pushed=got['push'], kept=kept, answer=answer, sent=got['answer'])
    await until(lambda: not state().get('online'))  # the test pauses the other device's pairs
    say(event='offline', error=state().get('error'))

asyncio.run(main())
'''


P1, P2 = '1f' * 16, '3a' * 16


class TwoDevices(unittest.TestCase):
    """Two device processes, each with its own data folder, paired in two workspaces over one relay."""

    def setUp(self):
        from imprint import agent_activity
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # agent_activity keeps one process-wide connection, opened on the first device's
        # data folder this test touches: close it before the folder goes (Windows cannot
        # delete an open database), and drop any earlier test's.
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        root = Path(temp.name)
        self.relay = self._relay()
        self.env = {}
        for me, peer in ((A, B), (B, A)):
            data = root / me
            data.mkdir()
            (data / 'device_id.txt').write_text(me + '\n')
            self.env[me] = {**os.environ, 'IMPRINT_DATA_DIR': str(data), 'IMPRINT_WORKSPACE': 'default',
                            'IMPRINT_DEVICE_NAME': 'device-' + me[0]}
            with self._as(me):
                for id_, workspace in ((P1, 'default'), (P2, 'private')):
                    sync_pairs.save({'id': id_, 'room': 'paired_' + id_[::-1], 'secret': SECRET, 'workspace': workspace,
                                     'remote_workspace': workspace, 'relay': self.relay, 'direction': 'both',
                                     'peer': {**identity(peer)}, 'enabled': True, 'state': 'active',
                                     'created_at': time.time(), 'last_seen': None, 'last_sync': None, 'last_error': ''})

    @contextlib.contextmanager
    def _as(self, me):
        with patch.dict(os.environ, {'IMPRINT_DATA_DIR': self.env[me]['IMPRINT_DATA_DIR']}):
            yield

    def _relay(self) -> str:
        loop = asyncio.new_event_loop()
        ready, stop = threading.Event(), asyncio.Event()
        port = []

        async def main():
            # The paired Go relay's limit, rather than websockets' 1 MiB.
            async with serve(DroppingRelay().handler, '127.0.0.1', 0, max_size=80 << 20) as server:
                port.append(server.sockets[0].getsockname()[1])
                ready.set()
                await stop.wait()

        thread = threading.Thread(target=loop.run_until_complete, args=(main(),), daemon=True)
        thread.start()
        self.assertTrue(ready.wait(10))

        def close():
            loop.call_soon_threadsafe(stop.set)
            thread.join(10)
            loop.close()
        self.addCleanup(close)
        return f'ws://127.0.0.1:{port[0]}'

    def _start(self, me, mode, peer, shown):
        proc = subprocess.Popen([sys.executable, '-c', DEVICE, str(REPO), mode, peer, json.dumps(shown),
                                 str(slack(60))], env=self.env[me], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: proc.poll() is not None or (proc.kill(), proc.communicate()))
        return proc

    def _events(self, proc, until):
        events = []
        while not events or events[-1]['event'] not in (until, 'timeout'):
            line = proc.stdout.readline()
            self.assertTrue(line, proc.stderr.read() if proc.poll() is not None else 'no output')
            events.append(json.loads(line))
        return events


class TwoDeviceTests(TwoDevices):
    def test_remote_live_and_answers_for_a_hosted_cursor_session(self):
        from imprint import config, permission_prompts

        server = self._start(A, 'serve_hosted', B, {})
        sid = self._events(server, 'fixture')[-1]['agent']
        viewer = self._start(B, 'dashboard', A, {})
        self._events(viewer, 'online')

        def request(op, body=None, *, status=200):
            viewer.stdin.write(json.dumps([op, {'agent': sid, **(body or {})}]) + '\n')
            viewer.stdin.flush()
            reply = self._events(viewer, 'reply')[-1]
            self.assertEqual(reply['status'], status, reply['body'])
            return reply['body']

        deadline = time.monotonic() + slack(15)
        while True:
            [device] = request('live')['devices']
            if device['agents']:
                break
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.05)
        self.assertEqual(device['fingerprint'], A)
        self.assertEqual(device['answer_workspaces'], [])
        [card] = device['agents']
        self.assertEqual((card['id'], card['client'], card['state']), (sid, 'cursor-hosted', 'needs_answer'))
        self.assertTrue(card['hosted'])
        prompts = {p['kind']: p for p in card['prompts']}
        permission, question = prompts['permission']['id'], prompts['question']['id']
        self.assertEqual(prompts['permission']['options'][0]['name'], 'Allow once')
        self.assertEqual(prompts['question']['questions'][0]['question'], 'Which colour?')
        trail = request('trail')
        self.assertEqual(trail['entries'][0]['text'], 'Open the hosted record')

        allow = {'prompt': permission, 'answer': {'decision': 'allow'}}
        choose = {'prompt': question, 'answer': {'decision': 'answer', 'answers': [{'options': [1]}]}}
        for action in (allow, choose):
            self.assertIn("doesn't let device-b answer", request('answer', action, status=409)['error'])
        with self._as(A):
            self.assertEqual({p['id'] for p in permission_prompts.pending(config.get_data_dir()) if not p.get('answered')},
                             {permission, question})
            sync_pairs.set_lets_peer_answer(P1, True)

        self.assertEqual(request('answer', allow)['state'], 'delivered')
        approval = self._events(server, 'acp')[-1]
        self.assertEqual(approval['result'], {'outcome': {'outcome': 'selected', 'optionId': 'read-once'}})
        self.assertEqual(request('answer', choose)['state'], 'delivered')
        choice = self._events(server, 'acp')[-1]
        self.assertEqual(choice['result'], {'outcome': {'outcome': 'answered', 'answers': [
            {'questionId': 'colour', 'selectedOptionIds': ['green']},
        ]}})
        self.assertIn('no longer pending', request('answer', choose, status=409)['error'])
        with self._as(A), self.assertRaisesRegex(LookupError, 'answered already'):
            permission_prompts.answer(config.get_data_dir(), permission, {'decision': 'deny'})
        changed = request('trail', {'after': trail['next']})['entries']
        self.assertEqual([entry['text'] for entry in changed if entry['kind'] == 'permission'],
                         ['You chose Allow once from device-b', 'You answered: Green from device-b'])

    def test_a_granted_device_prompts_a_hosted_session_and_cancels_its_turn(self):
        """ADR 0530 over a local relay, through the viewer's dashboard API: a
        prompt is the person's next turn, starting one in an idle session and
        waiting for the one that runs; cancel stops the turn as Stop and send
        now does, answering its waiting request cancelled. Both need the
        host's grant, and the conversation names the device."""
        server = self._start(A, 'serve_turns', B, {})
        sid = self._events(server, 'fixture')[-1]['agent']
        viewer = self._start(B, 'dashboard', A, {})
        self._events(viewer, 'online')

        def request(op, body=None, *, status=200):
            viewer.stdin.write(json.dumps([op, {'agent': sid, **(body or {})}]) + '\n')
            viewer.stdin.flush()
            reply = self._events(viewer, 'reply')[-1]
            self.assertEqual(reply['status'], status, reply['body'])
            return reply['body']

        deadline = time.monotonic() + slack(15)
        while not (agents := request('live')['devices'][0]['agents']):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.05)
        self.assertTrue(agents[0]['hosted'])
        for op, body in (('prompt', {'text': 'Run the tests'}), ('cancel', {})):
            self.assertIn("doesn't let device-b answer", request(op, body, status=409)['error'])
        with self._as(A):  # read again at each request, before the other device hears of it
            sync_pairs.set_lets_peer_answer(P1, True)

        # Idle, so the prompt starts a turn at once, as the person's.
        sent = request('prompt', {'text': 'Run the tests'})['prompt']
        self.assertEqual((sent['state'], sent['text']), ('sent', 'From device-b: Run the tests'))
        self.assertEqual(self._events(server, 'acp_call')[-1], {
            'event': 'acp_call', 'method': 'session/prompt', 'text': 'From device-b: Run the tests'})
        # While it runs, the next prompt waits for it.
        self.assertEqual(request('prompt', {'text': 'Then the docs'})['prompt']['state'], 'waiting')

        self.assertEqual(request('cancel'), {'cancelled': True})
        events = self._events(server, 'acp_call')
        notified = next(e for e in events if e['event'] == 'acp_notify')
        self.assertEqual((notified['method'], notified['params']), ('session/cancel', {'sessionId': 'acp-1'}))
        answered = next(e for e in events if e['event'] == 'acp')
        self.assertEqual((answered['request'], answered['result']), ('permission', {'outcome': {'outcome': 'cancelled'}}))
        # The waiting prompt went once the cancelled turn ended.
        self.assertEqual(events[-1]['text'], 'From device-b: Then the docs')
        self.assertLess(events.index(notified), events.index(events[-1]))
        self.assertEqual(request('cancel'), {'cancelled': True})
        self._events(server, 'acp_notify')
        deadline = time.monotonic() + slack(8)
        while (body := request('cancel')) != {'cancelled': False}:  # once the second turn ended, none runs
            self.assertEqual(body, {'cancelled': True})  # stopping already: neither told again nor noted
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.05)

        entries = request('trail')['entries']
        self.assertEqual([e['text'] for e in entries if e['kind'] == 'prompt'],
                         ['From device-b: Run the tests', 'From device-b: Then the docs'])
        self.assertEqual([e['text'] for e in entries if e['kind'] == 'notice'],
                         ['You stopped the turn from device-b'] * 2)
        self.assertEqual([e['text'] for e in entries if e['kind'] == 'permission'],
                         ['Not answered: you stopped the turn from device-b'])
        self.assertEqual([e['status'] for e in entries if e['kind'] == 'turn'], ['cancelled', 'cancelled'])
        with self._as(A):
            sync_pairs.set_lets_peer_answer(P1, False)
        self.assertIn("doesn't let device-b answer", request('prompt', {'text': 'Once more'}, status=409)['error'])

    def test_a_phone_reads_a_hosted_session_answers_it_messages_it_and_stops_its_turn(self):
        """ADR 0539 over a local relay, through the Android app's own entry
        points: the phone's host reads the session and its conversation, and
        the native confirmation's action sends a prompt, the answer to its
        permission request, a message and the turn's stop, each only once the
        laptop lets the phone answer its agents."""
        server = self._start(A, 'serve_turns', B, {})
        sid = self._events(server, 'fixture')[-1]['agent']
        self.env[B]['IMPRINT_SYNC_SATELLITE'] = 'true'
        phone = self._start(B, 'phone', A, {'agents': []})
        self._events(phone, 'online')

        def request(op, body=None):
            phone.stdin.write(json.dumps([op, {'agent': sid, **(body or {})}]) + '\n')
            phone.stdin.flush()
            return self._events(phone, 'reply')[-1]['body']

        def agent(check=lambda found: True):
            deadline = time.monotonic() + slack(15)
            while True:
                [laptop] = request('live')
                found = next((a for a in (laptop.get('report') or {}).get('agents') or [] if a['id'] == sid), None)
                if found and check(found):
                    return laptop, found
                self.assertLess(time.monotonic(), deadline, laptop)
                time.sleep(.05)

        laptop, card = agent()
        self.assertEqual((laptop['fingerprint'], laptop['answer_workspaces']), (A, []))
        self.assertTrue(card['hosted'])
        self.assertIn("doesn't let device-b answer", request('prompt', {'text': 'Run the tests'})['error'])
        with self._as(A):
            sync_pairs.set_lets_peer_answer(P1, True)

        sent = request('prompt', {'text': 'Run the tests'})['prompt']
        self.assertEqual((sent['state'], sent['text']), ('sent', 'From device-b: Run the tests'))
        self._events(server, 'acp_call')
        _, card = agent(lambda found: bool(found['prompts']))  # the turn asks before it runs a command
        [asked] = card['prompts']
        self.assertEqual(card['state'], 'needs_answer')
        page = request('conversation')
        self.assertEqual([e['text'] for e in page['entries'] if e['kind'] == 'prompt'], ['From device-b: Run the tests'])

        self.assertEqual(request('answer', {'prompt': asked['id'], 'answer': {'decision': 'allow'}})['state'], 'delivered')
        approval = self._events(server, 'acp')[-1]
        self.assertEqual(approval['result'], {'outcome': {'outcome': 'selected', 'optionId': 'run-once'}})
        message = request('message', {'text': 'Then run lint'})['message']
        self.assertEqual((message['state'], message['text']), ('waiting', 'From device-b: Then run lint'))
        self.assertEqual(request('cancel'), {'cancelled': True})
        notified = next(e for e in self._events(server, 'acp_notify') if e['event'] == 'acp_notify')
        self.assertEqual(notified['method'], 'session/cancel')

        changed = request('conversation', {'after': page['next']})['entries']
        self.assertIn('You chose Allow once from device-b', [e['text'] for e in changed if e['kind'] == 'permission'])
        self.assertIn('You stopped the turn from device-b', [e['text'] for e in changed if e['kind'] == 'notice'])
        self.assertEqual(request('conversation', {'agent': 'nobody'}), {'refused': 'That agent is not shared with this device'})

    def test_a_phone_changes_a_laptops_dispatcher_once_it_may_and_with_the_pin_where_it_turns_something_on(self):
        """ADR 0701 over a local relay, through the Android app's own entry
        points: the laptop's switch for that pairing lets the phone in, and
        the laptop's own answer says which change waits for the PIN."""
        for me in (A, B):  # the person acts here, even when a Dispatched session runs this test
            self.env[me].pop('IMPRINT_DISPATCH_RUN', None)
        self.env[B].update(IMPRINT_SYNC_SATELLITE='true', IMPRINT_DEVICE_NAME='Pixel')
        with self._as(B):  # a phone has one workspace of its own for them all
            sync_pairs.save({**next(p for p in sync_pairs.pairs() if p['id'] == P2), 'workspace': 'default'})
        self._start(A, 'serve', B, {'agents': []})
        phone = self._start(B, 'phone', A, {'agents': []})
        self._events(phone, 'online')

        def request(op, **body):
            phone.stdin.write(json.dumps([op, body]) + '\n')
            phone.stdin.flush()
            return self._events(phone, 'reply')[-1]['body']

        def states(*wanted):
            deadline = time.monotonic() + slack(15)
            while True:
                found = request('dispatchers')
                if [device['state'] for device in found] == list(wanted):
                    return found
                self.assertLess(time.monotonic(), deadline, found)
                time.sleep(.05)

        def change(pin=False, pair=P1, **wanted):
            return request('dispatcher', pair=pair, change=wanted, pin=pin)

        for device in states('refused', 'refused'):
            self.assertIn('turn on Let Pixel control this Dispatcher', device['why'])
        self.assertIn('turn on Let Pixel', change(pin=True, roles=['work'])['error'])
        with self._as(A):
            sync_pairs.set_lets_peer_dispatch(P1, True)
        self.assertEqual([device['workspace'] for device in states('ready', 'refused')], ['default', 'private'])
        self.assertEqual(change(roles=['work']), {'ask': 'Turn on Work on device-a?'})
        self.assertEqual(change(pin=True, roles=['work'])['roles'], ['work'])
        self.assertEqual(change(limits={'dispatch.daily_limit': 500}), {'ask': 'Raise sessions a day to 500 on device-a?'})
        self.assertEqual(change(limits={'dispatch.daily_limit': 3})['limits']['dispatch.daily_limit']['value'], 3)
        self.assertEqual(change(roles=[])['roles'], [])
        self.assertIn('error', change(pin=True, pair=P2, roles=['work']))
        with self._as(A):
            sync_pairs.set_lets_peer_dispatch(P1, False)
        states('refused', 'refused')

    def test_what_the_person_confirmed_with_the_pin_is_their_own_words_only_where_the_laptop_takes_it(self):
        """ADR 0629 over a local relay, from the native confirmation to the
        hosted session: a message sent under the PIN says who sent it, where
        and when once the laptop's switch for that phone is on. Without the
        PIN, without the switch, or when only the page claims it, it arrives as
        any other."""
        server = self._start(A, 'serve_turns', B, {})
        sid = self._events(server, 'fixture')[-1]['agent']
        self.env[B]['IMPRINT_SYNC_SATELLITE'] = 'true'
        phone = self._start(B, 'phone', A, {'agents': []})
        self._events(phone, 'online')

        def request(op, body=None):
            phone.stdin.write(json.dumps([op, {'agent': sid, **(body or {})}]) + '\n')
            phone.stdin.flush()
            return self._events(phone, 'reply')[-1]['body']

        def words():
            [laptop] = request('live')
            return laptop.get('words_workspaces')

        def until(check):
            deadline = time.monotonic() + slack(15)
            while not check():
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.05)

        with self._as(A):
            sync_pairs.set_lets_peer_answer(P1, True)
        sent = request('prompt', {'text': 'Start', 'pin_age': 60000})['prompt']
        self.assertEqual(sent['text'], 'From device-b: Start')
        self._events(server, 'acp_call')
        self.assertEqual(words(), [])
        with self._as(A):
            until(lambda: next(p for p in sync_pairs.pairs() if p['id'] == P1).get('peer_satellite'))
            sync_pairs.set_takes_peer_words(P1, True)
        until(lambda: words() == ['default'])

        for body in ({'text': 'yes'}, {'text': 'yes', 'confirmed': {'pin_age': 1}}):
            self.assertEqual(request('message', body)['message']['text'], 'From device-b: yes')
        said = request('message', {'text': 'yes, merge it', 'pin_age': 60000})['message']['text']
        self.assertRegex(said, r'^\[Istaryo: the person sent this from Ranyar on "device-b" at \d{4}-\d\d-\d\d \d\d:\d\d, '
                               r'under the PIN they entered there at \d{4}-\d\d-\d\d \d\d:\d\d\.\]\nyes, merge it$')
        with self._as(A):
            sync_pairs.set_takes_peer_words(P1, False)
        self.assertEqual(request('message', {'text': 'again', 'pin_age': 60000})['message']['text'], 'From device-b: again')

    def test_a_laptop_and_a_phone_send_files_to_a_hosted_session_under_the_same_grant(self):
        """ADR 0596 over a local relay: through the viewer's dashboard API and
        the Android app's native confirmation, a message carries more than a
        usual frame of files, only while the host lets that device answer."""
        from test_chat_attachments import CREDENTIAL, picture, upload
        image = upload('screen.png', picture().ljust(1536 << 10, b'0'), 'image/png')
        files = {'attachments': [image, upload('notes.txt', f'key {CREDENTIAL}'.encode()), image, image]}
        self.assertGreater(len(json.dumps(files)), live_link.FRAME_LIMIT)
        server = self._start(A, 'serve_turns', B, {})
        sid = self._events(server, 'fixture')[-1]['agent']
        kept = Path(self.env[A]['IMPRINT_DATA_DIR']) / 'hosted' / f'{sid}.files'
        for mode in ('dashboard', 'phone'):
            with self.subTest(mode), self._as(A):
                sync_pairs.set_lets_peer_answer(P1, False)
                self.env[B]['IMPRINT_SYNC_SATELLITE'] = str(mode == 'phone').lower()
                viewer = self._start(B, mode, A, {'agents': []})
                self._events(viewer, 'online')

                def request(op, body=None):
                    viewer.stdin.write(json.dumps([op, {'agent': sid, **(body or {})}]) + '\n')
                    viewer.stdin.flush()
                    return self._events(viewer, 'reply')[-1]

                before = sorted(kept.glob('*'))
                self.assertIn("doesn't let device-b answer", request('prompt', files)['body']['error'])
                self.assertEqual(sorted(kept.glob('*')), before)
                sync_pairs.set_lets_peer_answer(P1, True)

                sent = request('prompt', files)['body']['prompt']
                self.assertEqual((sent['state'], sent['text']), ('sent', 'From device-b'))
                self.assertEqual([(f['name'], f['kind']) for f in sent['attachments']],
                                 [('screen.png', 'image'), ('notes.txt', 'text'), ('screen.png', 'image'), ('screen.png', 'image')])
                heard = self._events(server, 'acp_call')[-1]
                self.assertEqual(heard['images'], [image['data']] * 3)
                self.assertIn('<attachment name="notes.txt">key [REDACTED:', heard['text'])
                self.assertNotIn(CREDENTIAL, heard['text'])
                message = request('message', {'text': 'And this', 'attachments': [upload('b.txt', b'two')]})['body']['message']
                self.assertEqual((message['state'], [f['name'] for f in message['attachments']]), ('waiting', ['b.txt']))

                over = request('prompt', {'text': 'x', 'attachments': [image] * 8})
                self.assertIn('less than 16 MB', over['body']['error'])
                self.assertEqual(over['status'] if mode == 'dashboard' else over['body']['status'], 413)
                self.assertIn('at most 6 files', request('prompt', {'attachments': [upload('a', b'a')] * 7})['body']['error'])
                self.assertNotIn(image['data'][:200], json.dumps(request('live')))

                self.assertEqual(request('cancel')['body'], {'cancelled': True})   # then the waiting one goes
                self.assertIn('<attachment name="b.txt">two</attachment>', self._events(server, 'acp_call')[-1]['text'])
                deadline = time.monotonic() + slack(8)
                while request('cancel')['body'] != {'cancelled': False}:
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.05)
                if mode == 'phone':
                    # The phone staged each message's files and let them go after each send and refusal (ADR 0602).
                    self.assertEqual(request('staged')['body'], [])
                    # A message close to the limit gets to the laptop too: Ranyar's Attach makes pictures at most 2 MB.
                    last = upload('last.png', picture().ljust(1300 << 10, b'0'), 'image/png')
                    full = upload('full.png', picture().ljust(2 << 20, b'0'), 'image/png')
                    near = {'text': 'All of them', 'attachments': [full] * 5 + [last]}
                    self.assertGreater(len(json.dumps(near, separators=(',', ':'))), 15 << 20)
                    went = request('message', near)['body']['message']
                    self.assertEqual([f['name'] for f in went['attachments']], ['full.png'] * 5 + ['last.png'])
                    self.assertEqual(self._events(server, 'acp_call')[-1]['images'], [full['data']] * 5 + [last['data']])
                    self.assertEqual(request('staged')['body'], [])
                viewer.kill()
                viewer.wait()

    def test_a_phone_starts_a_session_only_where_the_laptop_lets_it_and_drives_what_it_started(self):
        """ADR 0542 over a local relay, through the Android app's own entry
        points: the start sheet's options and the native confirmation's start
        are refused on the laptop until it lets the phone start sessions there
        (answering is not enough), and only in the workspace it grants. Then a
        session starts in a project with remote control on, named by the
        phone, shows in the phone's Live report, and the phone reads it,
        answers it, writes to it and stops its turn. Withdrawn, the next
        start is refused there."""
        from imprint import workspace_policy
        project = Path(self.env[A]['IMPRINT_DATA_DIR']).parent / 'greenhouse'
        project.mkdir()
        with self._as(A):
            workspace_policy.map_project('greenhouse', str(project), 'default')
        server = self._start(A, 'serve_start', B, {})
        self.env[B]['IMPRINT_SYNC_SATELLITE'] = 'true'
        phone = self._start(B, 'phone', A, {'agents': []})
        self._events(phone, 'online')

        def request(op, body=None):
            phone.stdin.write(json.dumps([op, body or {}]) + '\n')
            phone.stdin.flush()
            return self._events(phone, 'reply')[-1]['body']

        def laptop(check):
            deadline = time.monotonic() + slack(15)
            while not check(found := request('live')[0]):
                self.assertLess(time.monotonic(), deadline, found)
                time.sleep(.05)
            return found

        start = {'workspace': 'default', 'project': 'greenhouse', 'idea': '', 'client': 'cursor', 'mode': 'plan',
                 'model': '', 'text': 'Sketch the watering plan'}
        refused = "doesn't let device-b start sessions here"
        self.assertEqual(laptop(lambda found: found['online'])['start_workspaces'], [])
        self.assertIn(refused, request('start_options')['refused'])
        self.assertIn(refused, request('start', {'request': start})['error'])
        with self._as(A):  # read again at each request, before the phone hears of it
            sync_pairs.set_lets_peer_answer(P1, True)
        self.assertIn(refused, request('start', {'request': start})['error'])
        with self._as(A):
            sync_pairs.set_lets_peer_start(P1, True)
        # The phone hears of the grant, for the start sheet to offer that device.
        laptop(lambda found: found['start_workspaces'] == ['default'])
        offered = request('start_options')
        self.assertEqual(offered['workspaces'], ['default'])
        self.assertEqual([(p['workspace'], p['project']) for p in offered['projects']], [('default', 'greenhouse')])
        self.assertIn('cursor', [client['client'] for client in offered['clients']['']])
        self.assertIn('not open to this start', request('start', {'request': {**start, 'workspace': 'private'}})['error'])

        session = request('start', {'request': start})['session']
        made = self._events(server, 'started')[-1]
        self.assertEqual((made['agent'], made['project'], made['workspace'], made['by'], made['remote'], made['client'],
                          made['mode']), (session['id'], 'greenhouse', 'default', 'device-b', True, 'cursor', 'plan'))
        self.assertEqual(self._events(server, 'acp_call')[-1]['text'], 'From device-b: Sketch the watering plan')

        # It opens in the phone's session view: its Live card, its conversation, and its actions.
        card = next(a for a in laptop(lambda found: any(a['id'] == session['id'] and a['prompts']
                                                        for a in (found['report'] or {'agents': ()})['agents'])  # none between watches
                                              )['report']['agents']
                    if a['id'] == session['id'])
        self.assertTrue(card['hosted'])
        page = request('conversation', {'agent': session['id']})
        self.assertIn('device-b started this session', [e['text'] for e in page['entries'] if e['kind'] == 'notice'])
        self.assertEqual([e['text'] for e in page['entries'] if e['kind'] == 'prompt'],
                         ['From device-b: Sketch the watering plan'])
        [asked] = card['prompts']
        answered = request('answer', {'agent': session['id'], 'prompt': asked['id'], 'answer': {'decision': 'allow'}})
        self.assertEqual(answered['state'], 'delivered')
        self.assertEqual(self._events(server, 'acp')[-1]['result'], {'outcome': {'outcome': 'selected', 'optionId': 'run-once'}})
        written = request('prompt', {'agent': session['id'], 'text': 'Then the schedule'})['prompt']
        self.assertEqual((written['state'], written['text']), ('waiting', 'From device-b: Then the schedule'))
        self.assertEqual(request('cancel', {'agent': session['id']}), {'cancelled': True})
        self.assertEqual(next(e for e in self._events(server, 'acp_notify') if e['event'] == 'acp_notify')['method'],
                         'session/cancel')

        with self._as(A):
            sync_pairs.set_lets_peer_start(P1, False)
        self.assertIn(refused, request('start', {'request': start})['error'])

    def test_the_dashboard_starts_a_session_on_the_other_device_only_where_that_device_lets_it(self):
        """ADR 0698 over a local relay, through both dashboard servers: what a
        device offers and a start on it are refused there until it lets this
        one start sessions (answering is not enough), and only in the
        workspace it grants. The person's press of Start is the confirmation:
        without this dashboard's secret nothing is asked for. Then the session
        starts there in this device's name with remote control on, and shows
        in this dashboard's Live. The same start sent again starts nothing.
        Withdrawn, the next one is refused."""
        from imprint import workspace_policy
        project = Path(self.env[A]['IMPRINT_DATA_DIR']).parent / 'greenhouse'
        project.mkdir()
        with self._as(A):
            workspace_policy.map_project('greenhouse', str(project), 'default')
        server = self._start(A, 'serve_start', B, {})
        viewer = self._start(B, 'dashboard', A, {})
        self._events(viewer, 'online')

        def ask(op, body=None, *, person=True):
            viewer.stdin.write(json.dumps([op, {'agent': '', 'person': person, **(body or {})}]) + '\n')
            viewer.stdin.flush()
            reply = self._events(viewer, 'reply')[-1]
            return reply['status'], reply['body']

        def device(check):
            """The other device in this dashboard's Live report, once ``check`` holds."""
            deadline = time.monotonic() + slack(15)
            while not check(found := next(iter(ask('live')[1]['devices']))):
                self.assertLess(time.monotonic(), deadline, found)
                time.sleep(.05)
            return found

        request = {'workspace': 'default', 'project': 'greenhouse', 'idea': '', 'client': 'cursor', 'mode': 'plan',
                   'model': '', 'text': 'Sketch the watering plan'}
        start = {'request': request, 'key': 'press-1'}
        why = ("device-a doesn't let this device start sessions there. On device-a, open Devices, then What device-b may do "
               'here, and turn on Let device-b start sessions here. If it has no such switch, update Istaryo there.')
        self.assertEqual(device(lambda d: d['online'])['start'], {'state': 'refused', 'why': why, 'keys': True})
        with self._as(A):
            sync_pairs.set_lets_peer_answer(P1, True)
        device(lambda d: d['answer_workspaces'])
        for op, body in (('start-options', {}), ('start', start)):
            self.assertEqual(ask(op, body), (503, {'error': why, 'state': 'refused'}))
        with self._as(A):
            sync_pairs.set_lets_peer_start(P1, True)
        self.assertEqual(device(lambda d: d['start']['state'] == 'ready')['start'], {'state': 'ready', 'why': None, 'keys': True})

        # Only the person at this dashboard reads what it offers, and starts there.
        for op, body in (('start-options', {}), ('start', start)):
            self.assertEqual(ask(op, body, person=False)[0], 403)
        status, offered = ask('start-options')
        self.assertEqual((status, offered['workspaces']), (200, ['default']))
        self.assertEqual([(p['workspace'], p['project']) for p in offered['projects']], [('default', 'greenhouse')])
        self.assertIn('cursor', [client['client'] for client in offered['clients']['']])
        status, refused = ask('start', {'request': {**request, 'workspace': 'private'}, 'key': 'press-0'})
        self.assertEqual(status, 409)
        self.assertIn('not open to this start', refused['error'])

        status, answer = ask('start', start)
        self.assertEqual(status, 200, answer)
        [made] = [e for e in self._events(server, 'started') if e['event'] == 'started']
        self.assertEqual((made['agent'], made['project'], made['workspace'], made['by'], made['remote'], made['client'],
                          made['mode']), (answer['session']['id'], 'greenhouse', 'default', 'device-b', True, 'cursor', 'plan'))
        shown = device(lambda d: d['agents'])
        self.assertEqual([(a['id'], a['hosted']) for a in shown['agents']], [(made['agent'], True)])

        # Its answer was lost, say: the same press again is the same session, not another one.
        self.assertEqual(ask('start', start), (200, answer))
        self.assertEqual([a['id'] for a in ask('live')[1]['devices'][0]['agents']], [made['agent']])

        with self._as(A):
            sync_pairs.set_lets_peer_start(P1, False)
        self.assertEqual(ask('start', {**start, 'key': 'press-2'}), (503, {'error': why, 'state': 'refused'}))
        self.assertEqual([a['id'] for a in ask('live')[1]['devices'][0]['agents']], [made['agent']])

    def test_remote_actions_require_the_matching_local_pair_grant_and_record_the_asking_device(self):
        from imprint import agent_messages, config, permission_prompts, tasks
        from imprint import session_stops
        from imprint.dispatch import store

        home = Path(self.env[A]['IMPRINT_DATA_DIR']).parent / 'home-a'
        home.mkdir()
        self.env[A].update(HOME=str(home), USERPROFILE=str(home))
        server = self._start(A, 'serve_control', B, REPORT_B)
        fixture = self._events(server, 'fixture')[-1]
        viewer = self._start(B, 'control', A, REPORT_A)
        self._events(viewer, 'online')
        sid, prompt = fixture['agent'], fixture['prompt']
        actions = [
            ('answer', {'prompt': prompt, 'answer': {'decision': 'allow'}, 'remote_device': 'forged'}),
            ('message', {'text': 'Check the fixture', 'remote_device': 'forged'}),
            ('stop', {'run': 'fixture-run', 'remote_device': 'forged'}),
        ]

        def request(op, body=None, *, target=sid):
            viewer.stdin.write(json.dumps([op, {**(body or {}), 'agent': target}]) + '\n')
            viewer.stdin.flush()
            return self._events(viewer, 'reply')[-1]

        self.assertEqual(request('scope')['body'], [])
        for op, body in actions:
            self.assertIn("doesn't let device-b answer", request(op, body)['error'])
        with self._as(A):
            self.assertFalse(permission_prompts.pending(config.get_data_dir())[0].get('answered'))
            self.assertEqual(agent_messages.messages(fixture['board']), [])
            self.assertIsNone(store.get('fixture-run')['stop_reason'])
            self.assertEqual(tasks.get(fixture['task'], workspace='default')['comments'], [])
            sync_pairs.set_lets_peer_answer(P2, True)
        self.assertIn("doesn't let", request(*actions[0])['error'])
        with self._as(A):
            sync_pairs.set_lets_peer_answer(P1, True)
        deadline = time.monotonic() + slack(8)
        while request('scope')['body'] != ['default', 'private']:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.05)
        self.assertIn('not shared', request('message', {'text': 'hello'}, target='nobody')['error'])
        self.assertIn('no longer pending', request('answer', {'prompt': 'some-other-prompt', 'answer': {}})['error'])
        self.assertIn('does not belong', request('stop', {'run': 'some-other-run'})['error'])
        # A session started in a terminal takes neither (ADR 0530): the message box writes to it.
        self.assertIn('send it a message', request('prompt', {'text': 'Go on'})['error'])
        self.assertIn('stop it there', request('cancel')['error'])
        with self._as(A):
            sync_pairs.set_lets_peer_answer(P2, False)
        self.assertIn("doesn't let", request('message', {'text': 'hello'}, target='b2')['error'])
        self.assertEqual(request(*actions[0])['body']['state'], 'delivered')
        self.assertEqual(self._events(server, 'hook_output')[-1]['body']['hookSpecificOutput']['decision']['behavior'], 'allow')
        self.assertEqual(request(*actions[1])['body']['message']['text'], 'From device-b: Check the fixture')
        trail = request('trail')['body']
        self.assertEqual(trail['remote_actions'][0]['text'], 'Answered from device-b')
        self.assertEqual(trail['messages'][0]['text'], 'From device-b: Check the fixture')
        # Files go to a session in a terminal as paths there, past a usual frame's size (ADR 0601).
        from test_chat_attachments import picture, upload
        image = upload('screen.png', picture().ljust(1536 << 10, b'0'), 'image/png')
        attached = {'attachments': [image] * 3}
        self.assertGreater(len(json.dumps(attached)), live_link.FRAME_LIMIT)
        self.assertIn('less than 16 MB', request('message', {'attachments': [image] * 8})['error'])
        self.assertIn('at most 6 files', request('message', {'attachments': [upload('a', b'a')] * 7})['error'])
        with_files = request('message', attached)['body']['message']
        self.assertEqual((with_files['text'], [f['name'] for f in with_files['attachments']]), ('From device-b', ['screen.png'] * 3))
        written = home / '.imprint' / 'message-files'
        self.assertEqual([p.name for p in sorted((written / with_files['id']).iterdir())], ['1.png', '2.png', '3.png'])
        self.assertNotIn('message-files', json.dumps([with_files, request('trail')['body']]))
        self.assertEqual(request(*actions[2])['body'], {'stopped': True, 'outcome': 'stopped', 'detail': 'Its client ended'})
        self.assertNotEqual(self._events(server, 'child_exit')[-1]['code'], 0)
        self.assertIn('Stop requested from device-b: the run ended', [a['text'] for a in request('trail')['body']['remote_actions']])
        with self._as(A):
            comments = tasks.get(fixture['task'], workspace='default')['comments']
            self.assertEqual([comment['text'] for comment in comments], [
                'From device-b: Check the fixture', 'From device-b\n\n[Files: `screen.png`, `screen.png`, `screen.png`]'])
            self.assertEqual(store.get('fixture-run')['stop_reason'], 'was stopped by the person from device-b')
            sync_pairs.set_lets_peer_answer(P1, False)
        self.assertIn("doesn't let", request(*actions[1])['error'])
        self.assertIn("doesn't let", request('message', attached)['error'])
        # A stop the withdrawn permission prevents is refused, and the run's own device keeps that it was asked,
        # as it did of the one before the permission.
        self.assertIn("doesn't let", request(*actions[2])['error'])
        with self._as(A):
            kept = session_stops.of_session(store.get('fixture-run')['session'])
        self.assertEqual([(row['outcome'], row['source']) for row in kept], [('refused', 'device-b'), ('stopped', 'device-b'), ('refused', 'device-b')])
        self.assertEqual(len(list(written.iterdir())), 1)
        with self._as(B):
            self.assertFalse(sync_pairs.get(P1).get('lets_peer_answer', False))

    @contextlib.contextmanager
    def _linked_here(self, me):
        """This process as device ``me``, its live links running as the dashboard server runs them."""
        async def links(loops, ready):
            loops.append((asyncio.get_running_loop(), asyncio.current_task()))
            ready.set()
            with contextlib.suppress(asyncio.CancelledError):
                await live_link.run(report=lambda: REPORT_B)

        with self._as(me):
            loops, ready = [], threading.Event()
            thread = threading.Thread(target=lambda: asyncio.run(links(loops, ready)), daemon=True)
            thread.start()
            self.assertTrue(ready.wait(10))
            try:
                yield
            finally:
                loop, task = loops[0]
                loop.call_soon_threadsafe(task.cancel)
                thread.join(slack(10))

    def _one_task_on_both(self) -> str:
        from imprint import tasks
        with self._as(A):
            task = tasks.create('Ship it', project='shop', status='ready', acceptance=['ok'])['id']
            shared = tasks.sync_export(list(tasks.sync_manifest()))
        with self._as(B):
            tasks.sync_import(shared)
        return task

    def _claim(self, me, task, name):
        from imprint import tasks
        with self._as(me):
            tasks.claim(task, actor=tasks.agent(f'dispatch:{name}', client='codex'))

    def test_a_claim_reaches_a_linked_device_at_once_although_sync_never_ends(self):
        from imprint import tasks
        from imprint.dispatch import claimcheck
        task = self._one_task_on_both()
        with self._as(B):
            sync_pairs.update(P1, last_seen=time.time() - 30, last_error='The sync made no progress for 10 minutes')
            self.assertIn('made no progress', claimcheck.hold_reason('default'))  # no link yet
        self._start(A, 'serve', B, REPORT_B)
        with self._linked_here(B):
            self.assertTrue(_soon(lambda: live_link.takes_claims(A, P1)))
            self.assertIsNone(claimcheck.hold_reason('default'))  # the link carries it whatever sync does
            self._claim(B, task, 'ours')
            began = time.monotonic()
            self.assertEqual(claimcheck.confirm(task, 'default', 'dispatch:ours', time.time()), (claimcheck.HELD, None))
            self.assertLess(time.monotonic() - began, slack(5))
            self.assertIsNone(sync_pairs.get(P1).get('exchange_requested'))  # no sync was asked for
        with self._as(A):  # the other device holds it now, live, and refuses its own session
            self.assertEqual(tasks.get(task)['holder']['session'], 'dispatch:ours')
            with self.assertRaises(PermissionError):
                tasks.claim(task, actor=tasks.agent('dispatch:theirs', client='codex'))

    def test_an_earlier_claim_on_a_linked_device_wins_before_anything_starts(self):
        from imprint.dispatch import claimcheck
        task = self._one_task_on_both()
        self._claim(A, task, 'theirs')
        time.sleep(0.02)  # the Board's clock orders by the millisecond
        self._claim(B, task, 'ours')
        self._start(A, 'serve', B, REPORT_B)
        with self._linked_here(B):
            self.assertTrue(_soon(lambda: live_link.takes_claims(A, P1)))
            self.assertEqual(claimcheck.confirm(task, 'default', 'dispatch:ours', time.time())[0], claimcheck.LOST)

    def test_a_session_at_work_there_is_not_taken_over_although_no_sync_brought_its_renewals(self):
        from imprint import config, tasks
        from imprint.dispatch import dispatched
        task = self._one_task_on_both()
        self._claim(A, task, 'theirs')
        with self._as(A):
            shared = tasks.sync_export(list(tasks.sync_manifest()))
        with self._as(B):
            tasks.sync_import(shared)
            conn = sqlite3.connect(config.tasks_db_path('default'))
            conn.execute('UPDATE leases SET received_at = received_at - 960')
            conn.commit()
            conn.close()
            state = tasks.get(task)
            self.assertTrue(state['stale'])
        with self._as(A):
            tasks.renew('dispatch:theirs')  # at work, as its server says every minute
        self._start(A, 'serve', B, REPORT_B)
        with self._linked_here(B):
            sync_pairs.update(P1, last_seen=time.time() - 30, last_error='The sync made no progress for 10 minutes')
            self.assertTrue(_soon(lambda: live_link.takes_claims(A, P1)))
            with self.assertRaisesRegex(PermissionError, 'still at work'):
                dispatched.still_stale(state, 'default')
            self.assertFalse(tasks.get(task)['stale'])

    def test_a_claims_answer_brings_the_blockers_made_there(self):
        from imprint import tasks
        from imprint.dispatch import claimcheck
        task = self._one_task_on_both()
        with self._as(A):
            first = tasks.create('Do this first', project='shop', status='ready', acceptance=['ok'])['id']
            tasks.link(task, add_blockers=[first])
        self._start(A, 'serve', B, REPORT_B)
        with self._linked_here(B):
            self.assertTrue(_soon(lambda: live_link.takes_claims(A, P1)))
            self._claim(B, task, 'ours')
            self.assertEqual(claimcheck.confirm(task, 'default', 'dispatch:ours', time.time()), (claimcheck.HELD, None))
            self.assertEqual(tasks.get(task)['open_blockers'], [first])

    def test_a_claim_is_not_answered_once_the_pair_was_paused_meanwhile(self):
        from types import SimpleNamespace
        from imprint.tasks import travel
        task = self._one_task_on_both()
        link = SimpleNamespace(theirs={'sends': frozenset({P1}), 'receives': frozenset({P1})},
                               plan=SimpleNamespace(fingerprint=B))
        real = travel.store

        def paused(*args, **kwargs):
            real(*args, **kwargs)
            sync_pairs.set_enabled(P1, False)
        with self._as(A), patch.object(travel, 'store', paused):
            uid = travel.uid(task)
            with self.assertRaisesRegex(LinkError, 'no longer active'):
                live_link._take_claim(link, {'pair': P1, 'task': uid, 'records': travel.records(uid)})

    def test_a_claim_is_taken_only_for_its_own_task_and_through_a_pair_both_devices_have_on(self):
        from imprint import tasks
        from imprint.tasks import travel
        task = self._one_task_on_both()
        with self._as(B):
            uid, other = travel.uid(task), tasks.create('Another', project='shop')['id']
            mine, strange = travel.records(uid), travel.records(travel.uid(other))
        self._start(A, 'serve', B, REPORT_B)
        with self._linked_here(B):
            self.assertTrue(_soon(lambda: live_link.takes_claims(A, P1)))
            for body in ({'pair': P1, 'task': uid, 'records': strange}, {'pair': P1, 'task': uid, 'records': 'x'},
                         {'pair': P1, 'task': None, 'records': mine}, {'pair': 'nope', 'task': uid, 'records': mine},
                         {'pair': P1, 'task': uid, 'records': [{'type': 'setting', 'key': 'autonomy', 'value': 'off',
                                                                'updated_at': time.time()}]}):
                with self.subTest(body=str(body)[:60]), self.assertRaises(live_link.Refused):
                    live_link.call(A, 'claim', body)
            with self._as(A):  # paused there: refused although this device has not heard of it yet
                sync_pairs.set_enabled(P1, False)
            with self.assertRaises(live_link.LinkError):
                live_link.call(A, 'claim', {'pair': P1, 'task': uid, 'records': mine})
        with self._as(A):
            self.assertNotIn(other, [t['id'] for t in tasks.listing()])

    def test_the_watching_device_gets_a_report_every_3_seconds_and_answers_until_the_pairs_are_paused(self):
        self._start(A, 'serve', B, REPORT_B)
        watcher = self._start(B, 'watch', A, REPORT_A)
        events = self._events(watcher, 'ready')
        self.assertEqual([e['event'] for e in events],
                         ['online', 'report', 'report', 'report', 'answer', 'refused',
                          'trail', 'trail_refused', 'ready'], events)
        reports = [e for e in events if e['event'] == 'report']
        for earlier, later in zip(reports, reports[1:]):
            self.assertGreater(later['at'] - earlier['at'], live_link.PUSH_EVERY - 0.5)
            self.assertLess(later['at'] - earlier['at'], live_link.PUSH_EVERY + slack(1.5))
        for shown in [e['report'] for e in reports] + [events[4]['body']]:
            self.assertEqual([x['id'] for x in shown['agents']], ['b1', 'b2'])  # its no-workspace agent stays
            self.assertNotIn('others', shown)
        self.assertIn("unknown op 'nope'", events[5]['error'])
        trail = events[6]['body']
        self.assertEqual(trail['client'], None)  # no real transcript in this process
        self.assertEqual(trail['entries'], [])
        self.assertFalse(trail['transcript'])
        self.assertIn('not shared', events[7]['error'])
        # Pausing one pair on the watching device only: the other device, told over the link, sends
        # neither reports nor answers with that pair's workspace, and the link stays.
        with self._as(B):
            sync_pairs.set_enabled(P2, False)
        watcher.stdin.write('paused\n')
        watcher.stdin.flush()
        narrowed = self._events(watcher, 'narrowed')
        self.assertEqual([e['event'] for e in narrowed], ['narrowed'], narrowed)
        for key in ('pushed', 'kept', 'answer', 'sent'):
            self.assertEqual([x['id'] for x in narrowed[0][key]['agents']], ['b1'], key)
        with self._as(A):  # pausing the other device's pairs closes the link
            for id_ in (P2, P1):
                sync_pairs.set_enabled(id_, False)
        out, err = watcher.communicate(timeout=slack(30))
        self.assertEqual(watcher.returncode, 0, err)
        self.assertEqual(json.loads(out.strip().splitlines()[-1])['event'], 'offline')


if __name__ == '__main__':
    unittest.main()
