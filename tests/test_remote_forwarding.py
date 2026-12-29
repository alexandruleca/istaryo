"""Remote control 10 (ADR 0535): a controller reaches the switched-on
sessions of the person's other devices through the device it paired with.

Two devices, each a process with its own data folder and pairs
(``remote_forwarding_device.py``), keep a live link through the relay built
from this checkout; the first runs the remote host, and
``remote_client.Controller`` does there what the controller page does.
Needs Go to build the relay, as CI has; skipped without it unless
IMPRINT_TEST_RELAY names a built binary. The pieces that need no relay are
tested on their own below."""
from __future__ import annotations

import asyncio
import contextlib
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from imprint import live_link, remote_crypto, remote_forward, sync_pairs
from imprint.live_link import LinkError, Plan, Scope

import test_artifacts_share_relay as share_relay
from emulation import slack
from remote_client import Controller, Ended, SoftwarePasskey

REPO = Path(__file__).resolve().parents[1]
FIRST, SECOND = 'aaaaaaaa', 'bbbbbbbb'
P1, P2 = '1f' * 16, '3a' * 16   # the default and the private workspace's pairs
SECRET = '5e' * 32
NAME = 'Sam phone'
SOURCE = f'{NAME} (remote control) via device-a'   # the second device names the first by its pair


def identity(fingerprint):
    return {'fingerprint': fingerprint, 'hostname': 'device-' + fingerprint[0], 'user': 'u', 'os': 'linux'}


def tearDownModule():
    share_relay.tearDownModule()


class FittedTests(unittest.TestCase):
    def test_other_devices_keep_what_fits_the_frame_and_count_the_rest(self):
        own = {'now': 1, 'device': 'here', 'agents': [{'id': 'a'}], 'counts': {}}
        devices = [{'fingerprint': f, 'name': f, 'online': True, 'granted': True,
                    'agents': [{'id': f'{f}{i}', 'pad': 'x' * 100} for i in range(5)], 'counts': {}}
                   for f in ('b', 'c')]
        whole = remote_forward.fitted(own, devices, 1 << 20)
        self.assertEqual([len(d['agents']) for d in whole['devices']], [5, 5])
        self.assertNotIn('truncated', whole['devices'][0])
        size = len(live_link._compact(devices[0]['agents'][0])) + 1
        bare = len(live_link._compact({**own, 'devices': [{**d, 'agents': [], 'truncated': 0} for d in devices]}))
        room = bare + 6 * size + size // 2
        cut = remote_forward.fitted(own, devices, room)
        self.assertEqual([len(d['agents']) for d in cut['devices']], [5, 1])
        self.assertEqual(cut['devices'][1]['truncated'], 4)
        self.assertEqual(cut['agents'], own['agents'])
        self.assertLessEqual(len(live_link._compact(cut)), room)
        # What the other device left out already counts too.
        again = remote_forward.fitted(own, [{**devices[0], 'truncated': 3}], 1 << 20)
        self.assertEqual(again['devices'][0]['truncated'], 3)


class GrantedTests(unittest.TestCase):
    """What the device that runs the sessions lets a forwarded request reach."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        (data / 'device_id.txt').write_text(SECOND + '\n', encoding='utf-8')
        self.enterContext(patch.dict(os.environ, {'IMPRINT_DATA_DIR': str(data), 'IMPRINT_WORKSPACE': 'default'}))
        # This device's ``work`` pairs with the first device's ``default``; ``private`` with ``private``.
        for id_, here, there in ((P1, 'work', 'default'), (P2, 'private', 'private')):
            sync_pairs.save({'id': id_, 'room': 'paired_' + id_[::-1], 'secret': SECRET, 'workspace': here,
                             'remote_workspace': there, 'relay': 'ws://relay.example', 'direction': 'both',
                             'peer': identity(FIRST), 'enabled': True, 'state': 'active', 'created_at': time.time(),
                             'last_seen': None, 'last_sync': None, 'last_error': ''})
        plan, scope = live_link.plans(sync_pairs.pairs(), SECOND)[FIRST]
        self.channel = object()
        self.link = SimpleNamespace(online=True, _channel=self.channel, plan=plan, identity=identity(SECOND),
                                    theirs={'sends': frozenset({P1, P2}), 'receives': frozenset({P1, P2}),
                                            'answers': frozenset()})

    def granted(self, *workspaces):
        return remote_forward.granted(self.link, self.channel, frozenset(workspaces))

    def test_only_granted_pairs_that_bring_a_workspace_into_the_controllers_scope(self):
        self.assertEqual(self.granted('default', 'private'), frozenset())
        sync_pairs.set_lets_peer_answer(P1, True)
        # The controller's ``default`` is this device's ``work``: the names are the first device's.
        self.assertEqual(self.granted('default'), {'work'})
        self.assertEqual(self.granted('work'), frozenset())
        self.assertEqual(self.granted('private'), frozenset())
        sync_pairs.set_lets_peer_answer(P2, True)
        self.assertEqual(self.granted('default', 'private'), {'work', 'private'})
        # The first device stops receiving by a pair: that workspace is no longer shared with it.
        self.link.theirs = {**self.link.theirs, 'receives': frozenset({P2})}
        self.assertEqual(self.granted('default', 'private'), {'private'})
        sync_pairs.set_lets_peer_answer(P2, False)
        self.assertEqual(self.granted('default', 'private'), frozenset())

    def test_a_link_that_dropped_or_changed_carries_nothing(self):
        sync_pairs.set_lets_peer_answer(P1, True)
        for change in ({'online': False}, {'_channel': object()}, {'theirs': None},
                       {'plan': Plan(FIRST, 'live_other', SECRET, 'ws://relay.example', False, 'device-a')}):
            with self.subTest(change=str(change)[:40]):
                link = SimpleNamespace(**{**vars(self.link), **change})
                with self.assertRaisesRegex(LinkError, 'no longer active'):
                    remote_forward.granted(link, self.channel, frozenset({'default'}))
        sync_pairs.set_enabled(P1, False)
        sync_pairs.set_enabled(P2, False)
        with self.assertRaisesRegex(LinkError, 'no longer active'):
            self.granted('default')

    def test_a_forwarded_request_is_read_strictly(self):
        link = SimpleNamespace(_channel=self.channel)
        good = {'controller': {'id': 'c-1', 'name': NAME}, 'workspaces': ['default'], 'op': 'live', 'body': {}}
        for bad in ({**good, 'controller': None}, {**good, 'controller': {'name': ' '}}, {**good, 'op': 3},
                    {**good, 'workspaces': 'default'}, {**good, 'workspaces': [''] }, {**good, 'body': []}):
            with self.subTest(bad=str(bad)[:60]), self.assertRaisesRegex(LinkError, 'Malformed'):
                asyncio.run(remote_forward.serve(link, bad))
        for op in ('watch', 'push', 'typing', 'claim', 'forward'):
            with self.subTest(op=op), self.assertRaisesRegex(LinkError, 'does not serve'):
                asyncio.run(remote_forward.serve(link, {**good, 'op': op}))

    def test_a_start_whose_workspace_lost_its_grant_meanwhile_makes_nothing_while_another_keeps_it(self):
        """The grant is read again for the request's own workspace right
        before anything is made: another workspace still granted does not
        keep a withdrawn one open (ADR 0531)."""
        from imprint import remote_start
        from imprint.hosted import sessions
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ideas = Path(folder.name) / 'ideas'
        from test_remote_start import on_this_runtime
        on_this_runtime(self, ideas)
        sync_pairs.set_lets_peer_start(P1, True)
        sync_pairs.set_lets_peer_start(P2, True)

        def running():   # the person turns the grant off while the request is checked
            sync_pairs.set_lets_peer_start(P1, False)
            return []
        body = {'controller': {'id': 'c-1', 'name': NAME}, 'workspaces': ['default', 'private'], 'op': 'start',
                'body': {'request': {'workspace': 'work', 'idea': 'Plant app', 'client': 'cursor',
                                     'text': 'Sketch it'}}}
        with patch.dict(os.environ, {'IMPRINT_REMOTE_IDEAS_DIR': str(ideas)}), \
                patch.object(sessions, 'running', side_effect=running), \
                patch.object(sessions, 'limit', return_value=4), \
                patch.object(sessions, 'start') as start, \
                self.assertRaisesRegex(LinkError, "doesn't let device-a start sessions"):
            asyncio.run(remote_forward.serve(self.link, body))
        start.assert_not_called()
        self.assertFalse(ideas.exists() and any(ideas.iterdir()))
        self.assertEqual(remote_forward.granted(self.link, self.channel, frozenset({'default', 'private'}),
                                                grant='starts'), {'private'})
        # Still granted there, the same request in that workspace starts.
        with patch.dict(os.environ, {'IMPRINT_REMOTE_IDEAS_DIR': str(ideas)}), \
                patch.object(sessions, 'running', return_value=[]), \
                patch.object(sessions, 'limit', return_value=4), \
                patch.object(sessions, 'start', return_value={'id': 'h-1'}) as start:
            body['body']['request']['workspace'] = 'private'
            self.assertEqual(asyncio.run(remote_forward.serve(self.link, body)), {'session': {'id': 'h-1'}})
        self.assertEqual(start.call_args.kwargs['workspace'], 'private')
        self.assertEqual(remote_start.slug('Plant app'), 'plant-app')


    def test_a_paired_devices_own_start_needs_its_grant_here_and_starts_in_that_devices_name(self):
        """ADR 0542: a paired device's own ``start_options`` and ``start``, as
        the Android app sends them with no controller. Refused before "Let
        device-a start sessions here" (answering is not enough), then offered
        and started only in the workspaces it grants, in that device's name;
        withdrawn while the request is checked, nothing starts. A satellite
        starts none."""
        from imprint import remote_start
        from imprint.hosted import clients, sessions
        request = {'workspace': 'private', 'project': 'greenhouse', 'client': 'cursor', 'text': 'Sketch it'}

        def own(op, running=lambda: [], started=None):
            with patch.object(remote_start, 'options', side_effect=lambda allowed: {'workspaces': sorted(allowed)}), \
                    patch.object(clients, 'place', return_value={'project': 'greenhouse', 'path': '/srv/greenhouse'}), \
                    patch.object(sessions, 'running', side_effect=running), \
                    patch.object(sessions, 'limit', return_value=4), \
                    patch.object(sessions, 'start', return_value=started) as start:
                try:
                    return asyncio.run(remote_forward.own_start(self.link, op, {'request': dict(request)}))
                finally:
                    self.started = start

        refused = "doesn't let device-a start sessions here"
        sync_pairs.set_lets_peer_answer(P1, True)
        sync_pairs.set_lets_peer_answer(P2, True)
        for op in ('start_options', 'start'):
            with self.subTest(op=op), self.assertRaisesRegex(LinkError, refused):
                own(op)
            self.started.assert_not_called()
        sync_pairs.set_lets_peer_start(P2, True)
        # This device's own names, those of the pairs that grant it alone, with no controller's scope.
        self.assertEqual(own('start_options'), {'workspaces': ['private']})
        with self.assertRaisesRegex(LinkError, 'not open to this start'):
            request['workspace'] = 'work'
            own('start')
        self.started.assert_not_called()
        request['workspace'] = 'private'
        self.assertEqual(own('start', started={'id': 'h-2'}), {'session': {'id': 'h-2'}})
        kwargs = self.started.call_args.kwargs
        self.assertEqual((kwargs['started_by'], kwargs['workspace'], kwargs['remote_control']), ('device-a', 'private', True))
        self.assertEqual(self.started.call_args.args, ('greenhouse', 'Sketch it'))

        def withdrawn():   # the person turns the grant off while the request is checked
            sync_pairs.set_lets_peer_start(P2, False)
            return []
        with self.assertRaisesRegex(LinkError, refused):
            own('start', running=withdrawn)
        self.started.assert_not_called()
        sync_pairs.set_lets_peer_start(P2, True)
        with patch.dict(os.environ, {'IMPRINT_SYNC_SATELLITE': 'true'}), \
                self.assertRaisesRegex(LinkError, 'A satellite starts no sessions'):
            own('start_options')


    def test_a_start_sent_again_under_its_key_gets_the_first_answer_and_starts_nothing(self):
        """ADR 0689: a link that drops as a start goes leaves the other device
        not knowing whether it arrived. The same key again, also while the
        first still runs or once the grant is off, is one start. A refused one
        is not kept, another key or no key is another start."""
        from imprint.hosted import clients, sessions
        sync_pairs.set_lets_peer_start(P2, True)
        started, opening, open_now = [], threading.Event(), threading.Event()

        def start(project, text, **_):
            started.append(text)
            if text == 'slow':
                opening.set()
                open_now.wait(slack(10))
            return {'id': f'h-{len(started)}'}

        def own(text, **key):
            request = {'workspace': 'private', 'project': 'greenhouse', 'client': 'cursor', 'text': text}
            return asyncio.run(remote_forward.own_start(self.link, 'start', {'request': request, **key}))

        with patch.object(live_link, '_once', live_link._Once()), \
                patch.object(clients, 'place', return_value={'project': 'greenhouse', 'path': '/srv/greenhouse'}), \
                patch.object(sessions, 'running', return_value=[]), patch.object(sessions, 'limit', return_value=4), \
                patch.object(sessions, 'start', side_effect=start), ThreadPoolExecutor(2) as pool:
            first = pool.submit(own, 'slow', key='press-1')
            self.assertTrue(opening.wait(slack(10)))
            again = pool.submit(own, 'slow', key='press-1')
            open_now.set()
            self.assertEqual((first.result(slack(10)), again.result(slack(10))), ({'session': {'id': 'h-1'}},) * 2)
            self.assertEqual(started, ['slow'])
            self.assertEqual(own('next', key='press-2'), {'session': {'id': 'h-2'}})
            self.assertEqual(own('next'), {'session': {'id': 'h-3'}})   # an earlier release and a phone send none
            sync_pairs.set_lets_peer_start(P2, False)
            self.assertEqual(own('slow', key='press-1'), {'session': {'id': 'h-1'}})
            for _ in range(2):
                with self.assertRaisesRegex(LinkError, "doesn't let device-a start sessions here"):
                    own('late', key='press-3')
            sync_pairs.set_lets_peer_start(P2, True)
            self.assertEqual(own('late', key='press-3'), {'session': {'id': 'h-4'}})
        self.assertEqual(started, ['slow', 'next', 'next', 'late'])


class LinkedTests(unittest.TestCase):
    """Which linked devices the controller's device lists for it."""

    def test_a_withdrawn_grant_overrides_a_stale_one_but_other_refusals_and_timeouts_stay_errors(self):
        devices = [{'fingerprint': name, 'online': True, 'granted': True} for name in ('closed', 'failing', 'slow')]
        withdrawn = live_link.Refused(str(remote_forward._refused(SimpleNamespace(plan=SimpleNamespace(hostname='laptop')))))
        failing = live_link.Refused("That session is not open to remote control, or not in this controller's workspaces")
        with patch.object(remote_forward, 'linked', return_value=devices), \
                patch.object(remote_forward, 'forward', side_effect=[withdrawn, failing, LinkError('timeout')]):
            closed, failed, slow = asyncio.run(remote_forward.views({'workspaces': ['default']}))
        self.assertTrue(closed['online'])
        self.assertFalse(closed['granted'])
        self.assertEqual(closed['agents'], [])
        self.assertNotIn('error', closed)
        self.assertTrue(failed['granted'])
        self.assertIn('not open to remote control', failed['error'])
        self.assertTrue(slow['granted'])
        self.assertEqual(slow['error'], 'timeout')

    def test_devices_sharing_a_workspace_of_its_scope_offline_ones_too(self):
        def link(fingerprint, name, receives, theirs=None):
            return SimpleNamespace(plan=SimpleNamespace(fingerprint=fingerprint), name=name, online=theirs is not None,
                                   theirs=theirs, seen_at=5.0, scope=Scope((), receives))
        records = [{'id': 'p1', 'workspace': 'default'}, {'id': 'p2', 'workspace': 'private'},
                   {'id': 'p3', 'workspace': 'default'}, {'id': 'p4', 'workspace': 'default'}]
        links = {
            'b': link('b', 'buildbox', (('p1', 'default'),), {'sends': {'p1'}, 'receives': {'p1'}, 'answers': {'p1'}}),
            'c': link('c', 'Mac', (('p3', 'default'),)),   # offline
            'd': link('d', 'den', (('p2', 'private'),), {'sends': {'p2'}, 'receives': {'p2'}, 'answers': {'p2'}}),
            'e': link('e', 'easel', (('p4', 'default'),), {'sends': {'p4'}, 'receives': {'p4'}, 'answers': set()}),
        }
        with patch.object(sync_pairs, 'pairs', return_value=records), patch.dict(live_link._links, links, clear=True):
            found = remote_forward.linked(['default'])
        self.assertEqual([(d['name'], d['online'], d['granted']) for d in found],
                         [('buildbox', True, True), ('easel', True, False), ('Mac', False, False)])


@unittest.skipUnless(share_relay.GO or share_relay.GIVEN, share_relay.NO_RELAY)
class TwoDeviceForwardingTests(unittest.TestCase):
    """Criteria 1 to 3 of T-x8ysj, over the relay built from this checkout."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.relay = self._relay(root)
        self.env = {}
        for me, peer in ((FIRST, SECOND), (SECOND, FIRST)):
            data = root / me
            data.mkdir()
            (data / 'device_id.txt').write_text(me + '\n', encoding='utf-8')
            env = {key: value for key, value in os.environ.items()
                   if key not in ('IMPRINT_DISPATCH_RUN', 'IMPRINT_HOSTED_SESSION')}
            # Each tells the other its name (ADR 0624), and both run on this computer.
            self.env[me] = {**env, 'IMPRINT_DATA_DIR': str(data), 'IMPRINT_WORKSPACE': 'default',
                            'IMPRINT_DEVICE_NAME': identity(me)['hostname']}
            with patch.dict(os.environ, {'IMPRINT_DATA_DIR': str(data)}):
                from imprint import config
                config.register_workspace('private')
                for id_, workspace in ((P1, 'default'), (P2, 'private')):
                    sync_pairs.save({'id': id_, 'room': 'paired_' + id_[::-1], 'secret': SECRET, 'workspace': workspace,
                                     'remote_workspace': workspace, 'relay': self.relay, 'direction': 'both',
                                     'peer': identity(peer), 'enabled': True, 'state': 'active',
                                     'created_at': time.time(), 'last_seen': None, 'last_sync': None, 'last_error': ''})
        self.first = self._start(FIRST, 'first', SECOND)
        self.second = self._start(SECOND, 'second', FIRST)
        self.agent = self.second['ready']['agent']
        self.hosted = self.second['ready']['hosted']

    def _relay(self, root: Path) -> str:
        binary, port = share_relay.relay_binary(), share_relay.free_port()
        log = root / 'relay.log'
        with log.open('wb') as out:
            relay = subprocess.Popen([binary, 'relay', '--port', str(port)], stdout=out, stderr=subprocess.STDOUT)
        self.addCleanup(relay.wait, 10)
        self.addCleanup(relay.terminate)
        for _ in range(200):
            with contextlib.suppress(OSError), \
                    contextlib.closing(http.client.HTTPConnection('127.0.0.1', port, timeout=2)) as probe:
                probe.request('GET', '/health')
                if probe.getresponse().status == 200:
                    return f'ws://127.0.0.1:{port}'
            time.sleep(0.05)
        self.fail(f'the relay did not start: {log.read_text(encoding="utf-8")}')

    def _start(self, me, role, peer) -> dict:
        proc = subprocess.Popen([sys.executable, '-P', str(REPO / 'tests' / 'remote_forwarding_device.py'), str(REPO),
                                 role, self.relay, peer], env=self.env[me], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

        def stop():
            if proc.poll() is None:
                with contextlib.suppress(OSError):
                    proc.stdin.write(json.dumps({'op': 'quit'}) + '\n')
                    proc.stdin.flush()
                try:
                    proc.wait(slack(20))
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        self.addCleanup(stop)
        line = proc.stdout.readline()
        self.assertTrue(line, f'the {role} device did not start')
        return {'proc': proc, 'ready': json.loads(line), 'stop': stop}

    def call(self, device: dict, op: str, **fields):
        proc = device['proc']
        proc.stdin.write(json.dumps({'op': op, **fields}) + '\n')
        proc.stdin.flush()
        line = proc.stdout.readline()
        self.assertTrue(line, f'the device ended during {op}')
        reply = json.loads(line)
        self.assertTrue(reply['ok'], reply.get('error'))
        return reply['body']

    async def acall(self, device: dict, op: str, **fields):
        return await asyncio.to_thread(self.call, device, op, **fields)

    async def pair(self, passkey: SoftwarePasskey, **settings) -> tuple[Controller, dict]:
        paired = await self.acall(self.first, 'pair')
        controller = Controller()
        deadline = time.monotonic() + slack(15)
        while True:
            try:
                self.welcome = await controller.pair(paired['url'])
                break
            except Ended:
                self.assertLess(time.monotonic(), deadline, 'joining by the pairing token')
                await asyncio.sleep(0.1)
        record = await self.acall(self.first, 'confirm', id=paired['pairing'], code=controller.code, name=NAME,
                                  **settings)
        await controller.push('paired')
        answer = await controller.request('passkey', passkey.registration(controller.hash))
        self.assertTrue(answer['ok'], answer)
        return controller, record

    @staticmethod
    def refused(answer, why):
        assert not answer['ok'], answer
        assert why in answer['error'], answer['error']

    async def linked(self, controller, check, what, timeout=20.0):
        """The second device as the first lists it for the controller, once ``check`` holds."""
        deadline = time.monotonic() + slack(timeout)
        while True:
            answer = await controller.request('live')
            self.assertTrue(answer['ok'], answer)
            [device] = answer['body']['devices']
            if check(device):
                return answer['body'], device
            self.assertLess(time.monotonic(), deadline, f'{what}: {device}')
            await asyncio.sleep(0.2)

    def test_a_controller_reaches_the_second_device_only_while_it_grants_the_first(self):
        passkey = SoftwarePasskey()

        async def scenario():
            controller, record = await self.pair(passkey)
            try:
                await self.reach(controller, record, passkey)
            finally:
                await controller.close()

        asyncio.run(asyncio.wait_for(scenario(), slack(150)))

    async def reach(self, controller, record, passkey):
        agent = self.agent
        await self.acall(self.first, 'online')
        own, device = await self.linked(controller, lambda d: d['online'], 'the second device online')
        self.assertEqual([a['id'] for a in own['agents']], ['a1'])
        self.assertEqual((device['fingerprint'], device['granted'], device['agents']), (SECOND, False, []))
        prompt = (await self.acall(self.second, 'prompt'))['prompt']

        # Not granted: every forwarded request is refused there, and nothing happens.
        to_second = {'device': SECOND, 'agent': agent}
        asks = [('live', {'device': SECOND}), ('trail', to_second),
                ('message', {**to_second, 'text': 'Check the fixture'}),
                ('answer', {**to_second, 'prompt': prompt, 'answer': {'decision': 'deny'}}),
                ('stop', {**to_second, 'run': 'fixture-run'})]
        for op, body in asks:
            self.refused(await controller.request(op, body), "doesn't let device-a answer its agents")
        # A grant for a workspace outside the controller's scope opens nothing either.
        await self.acall(self.second, 'grant', pair=P2, on=True)
        for op, body in asks[:2]:
            self.refused(await controller.request(op, body), "doesn't let device-a answer its agents")
        state = await self.acall(self.second, 'state')
        self.assertEqual((state['messages'], state['remote_answers'], state['stop_reason'], state['comments']),
                         ([], [], None, []))
        self.assertEqual(state['pending'], [prompt])

        # Granted: the switched-on session in its scope, and no other.
        await self.acall(self.second, 'grant', pair=P1, on=True)
        _, device = await self.linked(controller, lambda d: d['granted'] and d['agents'], 'the grant')
        self.assertEqual([a['id'] for a in device['agents']], [agent, self.hosted])
        self.assertEqual(device['agents'][0]['prompts'][0]['id'], prompt)
        self.assertEqual(device['counts']['needs_answer'], 1)
        for hidden in ('off-1', 'private-1'):
            self.refused(await controller.request('trail', {'device': SECOND, 'agent': hidden}),
                         'not open to remote control')
        self.assertTrue((await controller.request('watch', {'on': True}))['ok'])
        pushed = await controller.push('live')
        self.assertEqual([a['id'] for a in pushed['body']['devices'][0]['agents']], [agent, self.hosted])

        # Allow needs the passkey, checked on the first device, then reaches the real hook there.
        def allow(signed='allow'):
            challenge = remote_crypto.approval_challenge(controller.device, prompt, signed)
            return {**to_second, 'prompt': prompt, 'answer': {'decision': 'allow'}, 'passkey': passkey.assertion(challenge)}

        self.refused(await controller.request('answer', {**to_second, 'prompt': prompt, 'answer': {'decision': 'allow'}}),
                     'Allow needs your passkey')
        self.refused(await controller.request('answer', allow('deny')), 'another request')
        granted = allow()
        answered = await controller.request('answer', granted)
        self.assertEqual(answered['body']['state'], 'delivered', answered)
        hook = await self.acall(self.second, 'hook', prompt=prompt)
        self.assertEqual(hook['output']['hookSpecificOutput']['decision']['behavior'], 'allow')
        self.refused(await controller.request('answer', granted), 'no longer waiting')

        sent = await controller.request('message', {**to_second, 'text': 'Check the fixture'})
        self.assertEqual(sent['body']['message']['text'], f'From {SOURCE}: Check the fixture')
        trail = (await controller.request('trail', to_second))['body']
        self.assertIn(f'Answered from {SOURCE}', [entry['text'] for entry in trail['remote_actions']])
        self.assertEqual(trail['messages'][0]['text'], f'From {SOURCE}: Check the fixture')
        self.assertEqual((await controller.request('stop', {**to_second, 'run': 'fixture-run'}))['body'], {'stopped': True, 'outcome': 'stopped', 'detail': 'Its client ended'})
        state = await self.acall(self.second, 'state')
        self.assertEqual(state['messages'], [f'From {SOURCE}: Check the fixture'])
        self.assertEqual(state['comments'], [f'From {SOURCE}: Check the fixture'])
        self.assertEqual(state['remote_answers'], [f'Answered from {SOURCE}'])
        self.assertEqual(state['stop_reason'], f'was stopped by the person from {SOURCE}')

        # The grant withdrawn: the very next request is refused, before the first device hears of it.
        await self.acall(self.second, 'grant', pair=P1, on=False)
        self.refused(await controller.request('message', {**to_second, 'text': 'Again'}),
                     "doesn't let device-a answer its agents")
        self.refused(await controller.request('trail', to_second), "doesn't let device-a answer its agents")
        await self.linked(controller, lambda d: not d['granted'] and not d['agents'], 'the withdrawn grant')
        self.assertEqual((await self.acall(self.second, 'state'))['messages'], [f'From {SOURCE}: Check the fixture'])

        # The controller revoked on its device: nothing more is forwarded for it.
        await self.acall(self.second, 'grant', pair=P1, on=True)
        await self.linked(controller, lambda d: d['agents'], 'the grant again')
        await self.acall(self.first, 'revoke', controller=record['id'])
        self.assertIn('revoked', (await controller.push('ended', timeout=slack(10)))['reason'])
        with self.assertRaises(Ended):
            await controller.request('message', {**to_second, 'text': 'After revoking'})
        with self.assertRaises(Ended):
            await controller.connect()
        self.assertEqual((await self.acall(self.second, 'state'))['messages'], [f'From {SOURCE}: Check the fixture'])

    def test_prompt_and_cancel_reach_a_hosted_session_on_the_second_device(self):
        """ADR 0530's ops ride the same path: a prompt is the hosted session's
        next turn and cancel stops it, both named via the first device."""
        async def scenario():
            controller, _ = await self.pair(SoftwarePasskey())
            try:
                prompt = {'device': SECOND, 'agent': self.hosted, 'text': 'Run the tests'}
                cancel = {'device': SECOND, 'agent': self.hosted}
                for op, body in (('prompt', prompt), ('cancel', cancel)):
                    self.refused(await controller.request(op, body), "doesn't let device-a answer its agents")
                await self.acall(self.second, 'grant', pair=P1, on=True)
                await self.linked(controller, lambda d: len(d['agents']) == 2, 'the grant')

                sent = (await controller.request('prompt', prompt))['body']['prompt']
                self.assertEqual((sent['state'], sent['text']), ('sent', f'From {SOURCE}: Run the tests'))
                # A session started in a terminal takes neither there, and says what to do instead.
                self.refused(await controller.request('prompt', {**prompt, 'agent': self.agent}), 'send it a message')
                self.refused(await controller.request('cancel', {**cancel, 'agent': self.agent}), 'stop it there')
                self.assertEqual((await controller.request('cancel', cancel))['body'], {'cancelled': True})
                state = await self.acall(self.second, 'state')
                self.assertEqual((state['acp_calls'], state['acp_notified']),
                                 ([f'From {SOURCE}: Run the tests'], ['session/cancel']))
                trail = (await controller.request('trail', {'device': SECOND, 'agent': self.hosted}))['body']
                self.assertIn(f'You stopped the turn from {SOURCE}',
                              [entry['text'] for entry in trail['entries'] if entry['kind'] == 'notice'])

                # Withdrawn: the next prompt is refused there, and nothing reaches the agent.
                await self.acall(self.second, 'grant', pair=P1, on=False)
                self.refused(await controller.request('prompt', prompt), "doesn't let device-a answer its agents")
                self.assertEqual((await self.acall(self.second, 'state'))['acp_calls'], [f'From {SOURCE}: Run the tests'])
            finally:
                await controller.close()

        asyncio.run(asyncio.wait_for(scenario(), slack(120)))

    @unittest.skipUnless(sys.platform.startswith('linux'), 'the stand-in for Cursor runs as tests/test_hosted_sessions.py runs it')
    def test_a_controller_starts_a_session_on_the_second_device_only_while_it_lets_the_first_start_there(self):
        """ADR 0531: the first device checks the controller's start permission,
        nonce and passkey; the second its own grant "Let device-a start
        sessions here", apart from the grant to answer. Without it nothing
        runs there and no folder is made."""
        from imprint import remote_start
        passkey = SoftwarePasskey()

        def signed(options, **request):
            request = remote_start.check({'workspace': 'default', 'client': 'cursor', **request})
            challenge = remote_start.challenge(self.welcome['device']['key_hash'], options['nonce'], SECOND, request)
            return {'device': SECOND, 'request': request, 'nonce': options['nonce'],
                    'passkey': passkey.assertion(challenge)}

        async def nonce(controller):
            return (await controller.request('start_options'))['body']

        async def scenario():
            controller, _ = await self.pair(passkey, permissions=['see', 'write', 'approve', 'stop', 'start'])
            try:
                # Letting the first device answer its agents lets it start none.
                await self.acall(self.second, 'grant', pair=P1, on=True)
                _, device = await self.linked(controller, lambda d: d['granted'], 'the grant to answer')
                self.assertFalse(device['starts'])
                self.refused(await controller.request('start_options', {'device': SECOND}),
                             "doesn't let device-a start sessions")
                self.refused(await controller.request('start', signed(await nonce(controller), idea='Plant app',
                                                                      text='Sketch it')),
                             "doesn't let device-a start sessions")
                started = await self.acall(self.second, 'started')
                self.assertEqual((started['sessions'], started['ideas']), ([], []))

                await self.acall(self.second, 'grant', pair=P1, on=True, kind='start')
                await self.acall(self.second, 'grant', pair=P1, on=False)
                _, device = await self.linked(controller, lambda d: d['starts'], 'the grant to start')
                self.assertFalse(device['granted'])
                options = (await controller.request('start_options', {'device': SECOND}))['body']
                self.assertIn('fixture', [p['project'] for p in options['projects'] if p['workspace'] == 'default'])
                self.assertNotIn('private', options['workspaces'])
                # A request the passkey did not sign is refused here, before it goes out.
                tampered = signed(options, idea='Plant app', text='Sketch it')
                tampered['request'] = {**tampered['request'], 'text': 'Delete everything'}
                self.refused(await controller.request('start', tampered), 'another request')
                self.refused(await controller.request('start', signed(await nonce(controller), workspace='private',
                                                                      idea='Plant app', text='Sketch it')),
                             'not open to this start')
                started = await self.acall(self.second, 'started')
                self.assertEqual((started['sessions'], started['ideas']), ([], []))

                idea = (await controller.request('start', signed(await nonce(controller), idea='Plant app',
                                                                 text='Sketch it')))['body']
                self.assertEqual(idea['device'], SECOND)
                in_project = (await controller.request('start', signed(await nonce(controller), project='fixture',
                                                                       text='Check the fixture')))['body']
                deadline = time.monotonic() + slack(20)
                while True:
                    started = await self.acall(self.second, 'started')
                    if f'From {SOURCE}: Sketch it' in started['acp'] and f'From {SOURCE}: Check the fixture' in started['acp']:
                        break
                    self.assertLess(time.monotonic(), deadline, 'the first prompts did not reach the agent')
                    await asyncio.sleep(0.1)
                by_id = {s['id']: s for s in started['sessions']}
                self.assertEqual(set(by_id), {idea['session']['id'], in_project['session']['id']})
                self.assertTrue(all(s['remote'] and s['workspace'] == 'default' for s in by_id.values()))
                self.assertTrue(all(f'{SOURCE} started this session' in s['notices'] for s in by_id.values()))
                self.assertEqual(by_id[in_project['session']['id']]['path'], started['project'])
                self.assertEqual(started['ideas'], [idea['session']['project']])
                self.assertEqual(started['git'], started['ideas'])
                self.assertRegex(started['ideas'][0], r'^\d{4}-\d{2}-\d{2}-plant-app$')

                # Withdrawn: the very next start is refused there.
                await self.acall(self.second, 'grant', pair=P1, on=False, kind='start')
                self.refused(await controller.request('start', signed(await nonce(controller), idea='Another',
                                                                      text='Go')),
                             "doesn't let device-a start sessions")
                self.assertEqual(len((await self.acall(self.second, 'started'))['ideas']), 1)
            finally:
                await controller.close()

        asyncio.run(asyncio.wait_for(scenario(), slack(150)))

    def test_an_offline_device_stays_listed(self):
        async def scenario():
            controller, _ = await self.pair(SoftwarePasskey())
            try:
                await self.acall(self.second, 'grant', pair=P1, on=True)
                await self.linked(controller, lambda d: d['agents'], 'the second device')
                await asyncio.to_thread(self.second['stop'])
                _, device = await self.linked(controller, lambda d: not d['online'], 'the second device offline')
                self.assertEqual((device['fingerprint'], device['agents'], device['granted']), (SECOND, [], False))
                self.assertIsNotNone(device['seen_at'])
                self.refused(await controller.request('trail', {'device': SECOND, 'agent': self.agent}), 'offline')
            finally:
                await controller.close()

        asyncio.run(asyncio.wait_for(scenario(), slack(120)))


if __name__ == '__main__':
    unittest.main()
