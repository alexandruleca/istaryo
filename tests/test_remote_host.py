"""Remote control 06 (ADRs 0528, 0529): pairing a browser controller with a
QR and a confirmation code, its passkey, and the remote host that answers it
through the relay's ``/_remote``.

The store and the crypto are tested on their own; the rest goes end to end:
the relay built from this checkout carries the frames, the remote host runs
as the dashboard server runs it, and ``remote_client.Controller`` does what
the controller page does in a browser. Needs Go to build the relay, as CI
has; skipped without it unless IMPRINT_TEST_RELAY names a built binary."""

from __future__ import annotations

import asyncio
import concurrent.futures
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
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from cryptography.hazmat.primitives import serialization

from imprint import (config, imprint_graph, live_link, remote_controllers, remote_crypto, remote_forward, remote_host,
                     remote_start)
from imprint.sync_crypto import FrameError

import test_artifacts_share_relay as share_relay
from remote_client import ORIGIN, RP_ID, Controller, Ended, SoftwarePasskey, read_url

RELAY = 'wss://relay.example'
BOARD = 'conversation:aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'


def tearDownModule():
    share_relay.tearDownModule()


class DataCase(unittest.TestCase):
    """A data folder of its own, the default and a private workspace, and the
    controller page on ``ORIGIN``."""

    def setUp(self):
        from imprint import agent_activity
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        env = {key: value for key, value in os.environ.items()
               if key not in ('IMPRINT_DISPATCH_RUN', 'IMPRINT_WORKSPACE')}
        self.enterContext(patch.dict(os.environ, {**env, 'IMPRINT_DATA_DIR': str(self.data),
                                                  'IMPRINT_WORKSPACE': 'default'}, clear=True))
        self.enterContext(patch.object(remote_controllers, 'viewer_origin', return_value=ORIGIN))
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        self.addCleanup(imprint_graph._close_all)  # Windows cannot delete an open database
        config.register_workspace('private')

    def paired(self, *, now=None, name='Sam phone', permissions=remote_controllers.DEFAULT_PERMISSIONS,
               workspaces=None, relay=RELAY):
        """A controller paired without the relay: what the remote host does
        on a hello, then the person's confirmation."""
        pairing = remote_controllers.start_pairing('dashboard', relay=relay, now=now)
        key = remote_crypto.new_private()
        self.assertTrue(remote_controllers.arrive(pairing['id'], remote_crypto.public_raw(key), 'ABC123', now=now))
        controller = remote_controllers.confirm(pairing['id'], 'ABC123', name, permissions=permissions,
                                                workspaces=workspaces, now=now)
        return controller, key


class StoreTests(DataCase):
    def test_pairing_accepts_only_the_controller_pages_public_tls_relays(self):
        pairing = remote_controllers.start_pairing('cli', relay='WSS://Sync.Example.com:443/')
        self.assertEqual(read_url(pairing['url'])['relay'], 'wss://sync.example.com')
        for relay in ('ws://sync.example.com', 'wss://127.0.0.1:8430', 'wss://[::1]', 'wss://localhost',
                      'wss://relay.local', 'wss://relay.home.arpa', 'https://sync.example.com',
                      'wss://sync.example.com/_remote', 'wss://xn--e1a.example.com', 'wss://a.example:99999'):
            with self.subTest(relay=relay), self.assertRaisesRegex(ValueError, 'public wss://'):
                remote_controllers.start_pairing('dashboard', relay=relay)
        self.assertEqual(remote_controllers.pairing_state(pairing['id'])['state'], 'waiting')
        custom = remote_controllers.start_pairing('dashboard', relay='wss://Sync.Example.com:9443')
        self.assertEqual(custom['relay'], 'wss://sync.example.com:9443')

    def test_a_pairing_needs_the_code_and_its_token_opens_it_once(self):
        pairing = remote_controllers.start_pairing('cli', relay=RELAY)
        found = read_url(pairing['url'])
        self.assertTrue(pairing['url'].startswith(f'{ORIGIN}/remote#v=1&'))
        self.assertEqual((found['relay'], found['device']), (RELAY, remote_controllers.device_hash()))
        hashed = remote_crypto.pairing_hash(found['token'])
        self.assertEqual(remote_controllers.announced(), {RELAY: {hashed: ('pairing', pairing['id'])}})
        self.assertEqual(remote_controllers.pairing_secret(hashed)['token'], found['token'])
        with self.assertRaisesRegex(LookupError, 'No browser has scanned'):
            remote_controllers.confirm(pairing['id'], 'ABC123', 'Sam phone')

        first, second = remote_crypto.new_private(), remote_crypto.new_private()
        self.assertTrue(remote_controllers.arrive(pairing['id'], remote_crypto.public_raw(first), 'ABC123', 'Pixel'))
        self.assertFalse(remote_controllers.arrive(pairing['id'], remote_crypto.public_raw(second), 'XYZ789'))
        self.assertIsNone(remote_controllers.pairing_secret(hashed))
        self.assertEqual(remote_controllers.announced(), {})
        state = remote_controllers.pairing_state(pairing['id'])
        self.assertEqual((state['state'], state['code'], state['suggested_name']), ('arrived', 'ABC123', 'Pixel'))

        with self.assertRaisesRegex(ValueError, 'not the code'):
            remote_controllers.confirm(pairing['id'], 'ABC124', 'Sam phone')
        self.assertEqual(remote_controllers.controllers(), [])
        controller = remote_controllers.confirm(pairing['id'], ' abc123 ', 'Sam  phone')
        self.assertEqual((controller['name'], controller['permissions'], controller['workspaces'], controller['passkey']),
                         ('Sam phone', ['see', 'write', 'approve', 'stop'], ['default'], False))
        self.assertEqual(remote_controllers.pairing_state(pairing['id'])['controller'], controller['id'])
        key_hash = remote_crypto.key_hash(remote_crypto.public_raw(first))
        self.assertEqual(remote_controllers.announced(), {RELAY: {key_hash: ('controller', controller['id'])}})
        self.assertEqual(remote_controllers.by_hash(key_hash), controller['id'])
        with self.assertRaisesRegex(LookupError, 'done'):
            remote_controllers.confirm(pairing['id'], 'ABC123', 'Again')

    def test_a_revoked_or_expired_controller_pairs_again_with_the_same_key(self):
        start = time.time()
        controller, key = self.paired(now=start)
        remote_controllers.register_passkey(
            controller['id'], {'credential': 'AA', 'public_key': 'BB', 'rp_id': RP_ID, 'origin': ORIGIN, 'sign_count': 0},
            now=start + 10)
        remote_controllers.revoke(controller['id'], now=start + 20)
        again = self._pair_key(key, name='Pixel', now=start + 30)
        self.assertEqual(again['id'], controller['id'])
        self.assertTrue(again['usable'])
        self.assertFalse(again['passkey'])
        self.assertEqual(again['name'], 'Pixel')
        self.assertIsNone(again['revoked_at'])

        quiet, quiet_key = self.paired(now=start, name='Tablet')
        month = start + remote_controllers.EXPIRES_AFTER
        self.assertTrue(remote_controllers.get(quiet['id'], now=month)['expired'])
        renewed = self._pair_key(quiet_key, name='Tablet', now=month)
        self.assertEqual(renewed['id'], quiet['id'])
        self.assertTrue(renewed['usable'])

        with self.assertRaisesRegex(ValueError, 'controller already'):
            self._pair_key(key, name='Again', now=start + 40)

    def _pair_key(self, key, *, name, now):
        pairing = remote_controllers.start_pairing('dashboard', relay=RELAY, now=now)
        self.assertTrue(remote_controllers.arrive(pairing['id'], remote_crypto.public_raw(key), 'ABC123', now=now))
        return remote_controllers.confirm(pairing['id'], 'ABC123', name, now=now)

    def test_a_pairing_ends_after_ten_minutes_or_when_another_starts(self):
        pairing = remote_controllers.start_pairing('dashboard', relay=RELAY, now=1000)
        hashed = remote_crypto.pairing_hash(read_url(pairing['url'])['token'])
        key = remote_crypto.public_raw(remote_crypto.new_private())
        self.assertIsNotNone(remote_controllers.pairing_secret(hashed, now=1599))
        self.assertIsNone(remote_controllers.pairing_secret(hashed, now=1600))
        self.assertEqual(remote_controllers.announced(now=1600), {})
        self.assertFalse(remote_controllers.arrive(pairing['id'], key, 'ABC123', now=1600))
        self.assertEqual(remote_controllers.pairing_state(pairing['id'], now=1600)['state'], 'expired')

        late = remote_controllers.start_pairing('dashboard', relay=RELAY, now=2000)
        self.assertTrue(remote_controllers.arrive(late['id'], key, 'ABC123', now=2599))
        with self.assertRaisesRegex(LookupError, 'expired'):
            remote_controllers.confirm(late['id'], 'ABC123', 'Sam phone', now=2600)

        waiting = remote_controllers.start_pairing('dashboard', relay=RELAY)
        newer = remote_controllers.start_pairing('dashboard', relay=RELAY)
        self.assertEqual(remote_controllers.pairing_state(waiting['id'])['state'], 'cancelled')
        self.assertEqual(remote_controllers.pairing_state(newer['id'])['state'], 'waiting')
        self.assertEqual(remote_controllers.cancel(newer['id'])['state'], 'cancelled')
        self.assertEqual(remote_controllers.announced(), {})

    def test_only_the_person_pairs_never_a_dispatched_session(self):
        pairing = remote_controllers.start_pairing('dashboard', relay=RELAY)
        remote_controllers.arrive(pairing['id'], remote_crypto.public_raw(remote_crypto.new_private()), 'ABC123')
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': 'run-1'}):
            with self.assertRaisesRegex(PermissionError, 'Dispatched'):
                remote_controllers.start_pairing('dashboard', relay=RELAY)
            with self.assertRaisesRegex(PermissionError, 'Dispatched'):
                remote_controllers.confirm(pairing['id'], 'ABC123', 'Sam phone')
        with self.assertRaisesRegex(ValueError, 'Only the person'):
            remote_controllers.start_pairing('agent', relay=RELAY)

    def test_permissions_and_workspaces_are_the_known_ones(self):
        controller, _ = self.paired(permissions=['see'], workspaces=['default', 'private'])
        self.assertEqual((controller['permissions'], controller['workspaces']), (['see'], ['default', 'private']))
        for change in ({'permissions': ['fly']}, {'workspaces': ['nowhere']}, {'workspaces': []}, {'name': ' '}):
            with self.assertRaises(ValueError):
                remote_controllers.change(controller['id'], **change)
        changed = remote_controllers.change(controller['id'], name='Tablet', permissions=['stop', 'see', 'start'])
        self.assertEqual((changed['name'], changed['permissions']), ('Tablet', ['see', 'stop', 'start']))
        self.assertEqual(remote_controllers.label(changed), 'Tablet (remote control)')

    def test_a_revoked_or_quiet_controller_acts_no_more(self):
        start = time.time()
        revoked, _ = self.paired(now=start)
        quiet, _ = self.paired(now=start, name='Tablet')
        remote_controllers.revoke(revoked['id'])
        self.assertIsNone(remote_controllers.secret(revoked['id']))
        self.assertNotIn(revoked['id'], [whose for _, whose in remote_controllers.announced()[RELAY].values()])
        self.assertFalse(remote_controllers.get(revoked['id'])['usable'])

        month = start + remote_controllers.EXPIRES_AFTER
        self.assertIsNone(remote_controllers.secret(quiet['id'], now=month))
        self.assertTrue(remote_controllers.get(quiet['id'], now=month)['expired'])
        self.assertEqual(remote_controllers.announced(now=month), {})
        remote_controllers.seen(quiet['id'], now=start + 86400)
        self.assertIsNotNone(remote_controllers.secret(quiet['id'], now=month))

    def test_deadlines_start_at_pairing_even_without_a_last_seen_time(self):
        start = 1000
        controller, _ = self.paired(now=start)
        with remote_controllers.connection() as conn:
            conn.execute('UPDATE controllers SET last_seen = NULL WHERE id = ?', (controller['id'],))
        expiry = start + remote_controllers.EXPIRES_AFTER
        listed, = remote_controllers.controllers(now=expiry)
        self.assertTrue(listed['expired'])
        self.assertEqual(listed['expires_at'], expiry)
        self.assertEqual(listed['passkey_until'], start + remote_controllers.PASSKEY_SECONDS)

    def test_forget_removes_only_unusable_controllers_including_push_and_passkey(self):
        start = 1000
        old, key = self.paired(now=start)
        other, _ = self.paired(now=start + 1)
        controller = old['id']
        remote_controllers.register_passkey(controller, {'credential': 'AA'}, now=start + 2)
        with remote_controllers.connection() as conn:
            conn.execute('UPDATE controllers SET push = ? WHERE id = ?', ('{"endpoint":"test"}', controller))
        expiry = start + remote_controllers.EXPIRES_AFTER
        with self.assertRaisesRegex(ValueError, 'Revoke'):
            remote_controllers.forget(controller, now=expiry - 1)
        self.assertIsNone(remote_controllers.get(controller, now=expiry - 1)['passkey_until'])
        remote_controllers.forget(controller, now=expiry)
        self.assertIsNone(remote_controllers.by_hash(remote_crypto.key_hash(remote_crypto.public_raw(key))))
        with remote_controllers.connection() as conn:
            self.assertIsNone(conn.execute('SELECT push, passkey FROM controllers WHERE id = ?', (controller,)).fetchone())
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertEqual(remote_controllers.controllers(now=expiry), [other])
        remote_controllers.revoke(other['id'], now=expiry)
        remote_controllers.forget(other['id'], now=expiry)
        self.assertEqual(remote_controllers.controllers(now=expiry), [])

    def test_a_passkey_is_registered_once_right_after_pairing(self):
        start = time.time()
        controller, key = self.paired(now=start)
        record = {'credential': 'AA', 'public_key': 'BB', 'rp_id': RP_ID, 'origin': ORIGIN, 'sign_count': 0}
        with self.assertRaisesRegex(PermissionError, 'right after pairing'):
            remote_controllers.register_passkey(controller['id'], record, now=start + 601)
        remote_controllers.register_passkey(controller['id'], record, now=start + 10)
        with self.assertRaisesRegex(PermissionError, 'already'):
            remote_controllers.register_passkey(controller['id'], {**record, 'credential': 'CC'}, now=start + 20)
        self.assertEqual(remote_controllers.secret(controller['id'])['passkey_record']['credential'], 'AA')
        self.assertTrue(remote_controllers.passkey_used(controller['id'], 5))
        self.assertFalse(remote_controllers.passkey_used(controller['id'], 5))
        self.assertFalse(remote_controllers.passkey_used(controller['id'], 3))
        self.assertTrue(remote_controllers.passkey_used(controller['id'], 6))

    def test_the_store_is_private_to_this_user(self):
        self.paired()
        if os.name == 'posix':
            self.assertEqual(remote_controllers.path().stat().st_mode & 0o777, 0o600)


class ViewerOriginTests(unittest.TestCase):
    def test_the_controller_page_has_an_origin_of_its_own_on_the_viewers_suffix(self):
        """remote.<suffix>: neither the relay's apex nor a Public link's host (ADR 0534)."""
        for host, origin in (('quentistaryo.com', 'https://remote.quentistaryo.com'),
                             ('Viewer.Example.com:8443', 'https://remote.viewer.example.com:8443')):
            with self.subTest(host), patch.dict(os.environ, {'IMPRINT_SHARE_VIEWER_HOST': host}):
                self.assertEqual(remote_controllers.viewer_origin(), origin)
                pairing_url = remote_controllers.pairing_url(origin, RELAY, 'd' * 43, b'\0' * 32)
                self.assertTrue(pairing_url.startswith(f'{origin}/remote#v=1&r=wss%3A%2F%2Frelay.example&'))


class RemoteApiTests(DataCase):
    """``/api/remote``: what Devices → Controllers calls, acting for the person (ADR 0320)."""

    def setUp(self):
        super().setUp()
        from fastapi.testclient import TestClient
        from dashboard_client import dashboard_client
        from imprint.api import app
        self.enterContext(patch.object(remote_controllers, 'default_relay', return_value=RELAY))
        self.api = dashboard_client(app)
        self.stranger = TestClient(app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))

    def test_the_person_pairs_changes_and_revokes_a_controller(self):
        pairing = self.api.post('/api/remote/pairings').json()['pairing']
        self.assertTrue(pairing['url'].startswith(f'{ORIGIN}/remote#'))
        self.assertTrue(pairing['qr'].startswith('<svg '))
        self.assertEqual((pairing['state'], pairing['code'], pairing['relay']), ('waiting', None, RELAY))
        route = f"/api/remote/pairings/{pairing['id']}"
        remote_controllers.arrive(pairing['id'], remote_crypto.public_raw(remote_crypto.new_private()), 'ABC123', 'Pixel')
        arrived = self.api.get(route).json()['pairing']
        self.assertEqual((arrived['state'], arrived['code'], arrived['suggested_name']), ('arrived', 'ABC123', 'Pixel'))
        self.assertNotIn('url', arrived)

        wrong = self.api.post(f'{route}/confirm', json={'code': 'ABC124', 'name': 'Pixel'})
        self.assertEqual(wrong.status_code, 400)
        self.assertIn('not the code', wrong.json()['error'])
        bad = self.api.post(f'{route}/confirm', json={'code': 'ABC123', 'name': 'Pixel', 'workspaces': ['nowhere']})
        self.assertEqual(bad.status_code, 400)
        controller = self.api.post(f'{route}/confirm', json={'code': 'ABC123', 'name': 'Pixel',
                                                             'permissions': ['see'], 'workspaces': ['private']}).json()
        controller = controller['controller']
        self.assertEqual((controller['permissions'], controller['workspaces']), (['see'], ['private']))

        listed = self.api.get('/api/remote/controllers').json()
        self.assertEqual([c['id'] for c in listed['controllers']], [controller['id']])
        self.assertEqual((listed['defaults'], listed['active']), (['see', 'write', 'approve', 'stop'], 'default'))
        self.assertIn('private', listed['workspaces'])
        changed = self.api.patch(f"/api/remote/controllers/{controller['id']}", json={'permissions': ['see', 'stop']})
        self.assertEqual(changed.json()['controller']['permissions'], ['see', 'stop'])
        self.assertEqual(self.api.patch(f"/api/remote/controllers/{controller['id']}",
                                        json={'permissions': ['fly']}).status_code, 400)
        revoked = self.api.post(f"/api/remote/controllers/{controller['id']}/revoke").json()['controller']
        self.assertFalse(revoked['usable'])
        self.assertEqual(self.api.post('/api/remote/controllers/c-nobody/revoke').status_code, 404)
        self.assertEqual(self.api.get('/api/remote/pairings/p-nobody').status_code, 404)

    def test_list_shows_both_deadlines_and_only_to_the_persons_dashboard(self):
        self.assertEqual(self.stranger.get('/api/remote/controllers').status_code, 403)
        start = time.time()
        controller, _ = self.paired(now=start)
        remote_controllers.seen(controller['id'], now=start + 50)
        listed, = self.api.get('/api/remote/controllers').json()['controllers']
        self.assertEqual(listed['passkey_until'], start + remote_controllers.PASSKEY_SECONDS)
        self.assertEqual(listed['expires_at'], start + 50 + remote_controllers.EXPIRES_AFTER)
        remote_controllers.register_passkey(controller['id'], {'credential': 'AA'})
        remote_controllers.revoke(controller['id'])
        revoked, = self.api.get('/api/remote/controllers').json()['controllers']
        self.assertIsNone(revoked['passkey_until'])
        self.assertIsNone(revoked['expires_at'])
        self.assertNotIn('passkey_record', revoked)
        self.assertNotIn('push', revoked)

    def test_only_the_dashboard_can_forget_and_only_after_revocation_or_expiry(self):
        active, _ = self.paired()
        route = f"/api/remote/controllers/{active['id']}"
        refused = self.api.delete(route)
        self.assertEqual(refused.status_code, 400)
        self.assertIn('Revoke', refused.json()['error'])
        self.api.post(f'{route}/revoke')
        self.assertEqual(self.stranger.delete(route).status_code, 403)
        self.assertEqual(self.api.delete(route).json(), {'forgotten': active['id']})
        self.assertEqual(self.api.delete(route).status_code, 404)
        expired, _ = self.paired(now=1000)
        self.assertEqual(self.api.delete(f"/api/remote/controllers/{expired['id']}").status_code, 200)
        self.assertEqual(self.api.get('/api/remote/controllers').json()['controllers'], [])

    def test_a_lan_relay_returns_advice_instead_of_a_qr(self):
        with patch.object(remote_controllers, 'default_relay', return_value='ws://relay.lan'):
            refused = self.api.post('/api/remote/pairings')
        self.assertEqual(refused.status_code, 400)
        self.assertIn('public wss://', refused.json()['error'])
        self.assertEqual(remote_controllers.announced(), {})

    def test_only_the_persons_dashboard_pairs_or_reads_the_code(self):
        pairing = self.api.post('/api/remote/pairings').json()['pairing']
        route = f"/api/remote/pairings/{pairing['id']}"
        for method, path in (('post', '/api/remote/pairings'), ('get', route), ('post', f'{route}/confirm'),
                             ('post', f'{route}/cancel'), ('get', '/api/remote/controllers'),
                             ('patch', '/api/remote/controllers/c-abc234'),
                             ('post', '/api/remote/controllers/c-abc234/revoke')):
            with self.subTest(method=method, path=path):
                self.assertEqual(getattr(self.stranger, method)(path).status_code, 403)
        self.assertEqual(self.api.get(route).json()['pairing']['state'], 'waiting')
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': 'run-1'}):
            refused = self.api.post('/api/remote/pairings')
        self.assertEqual(refused.status_code, 403)
        self.assertIn('Dispatched', refused.json()['error'])
        self.assertEqual(self.api.post(f'{route}/cancel').json()['pairing']['state'], 'cancelled')


class JoinTests(DataCase):
    def test_stalled_forwards_leave_the_devices_own_sessions_responsive(self):
        controller, _ = self.paired()
        report = {'agents': [{'id': 'own', 'workspace': 'default', 'remote_control': {'on': True}}]}

        async def scenario():
            join = remote_host.Join(None, 1, 'controller', controller['id'], '')
            full, release = asyncio.Event(), asyncio.Event()
            started = 0

            async def stall(*args):
                nonlocal started
                started += 1
                if started == remote_host.FORWARDS_AT_ONCE:
                    full.set()
                await release.wait()

            with (patch.object(remote_forward, 'forward', side_effect=stall),
                  patch.object(join, '_reply') as reply,
                  patch.object(live_link, '_report', return_value=report),
                  patch.object(remote_forward, 'views', return_value=[])):
                blocked = [asyncio.create_task(join._handle(str(i), 'trail', {'device': 'other', 'agent': 'there'}))
                           for i in range(remote_host.AT_ONCE)]
                try:
                    await asyncio.wait_for(full.wait(), 5)
                    await asyncio.wait_for(join._handle('local', 'live', {}), 5)
                    own = reply.await_args.args[0]
                    self.assertEqual((own['id'], own['body']['agents'][0]['id']), ('local', 'own'))
                    self.assertEqual(started, remote_host.FORWARDS_AT_ONCE)
                finally:
                    release.set()
                    await asyncio.gather(*blocked)
                self.assertEqual(started, len(blocked))

        asyncio.run(scenario())

    def test_a_start_forwarded_to_a_linked_device_waits_as_long_as_a_start_may_take(self):
        """A WSL distribution starting there can take longer than a request:
        a start that goes through is not reported failed, then made again."""
        forward = AsyncMock(side_effect=[{'workspaces': ['default']}, {'session': {'id': 'h-1'}}])
        join = remote_host.Join(SimpleNamespace(device_hash='d' * 64), 1, 'controller', 'c-1', '')
        controller = {'id': 'c-1', 'workspaces': ['default'], 'passkey_record': {'credential': 'x'}}
        request = {'workspace': 'default', 'idea': 'Plant app', 'client': 'cursor', 'text': 'Sketch it'}

        async def scenario():
            options = await join._start(controller, 'start_options', {'device': 'f-x'})
            return await join._start(controller, 'start', {'device': 'f-x', 'request': request,
                                                            'nonce': options['nonce'], 'passkey': {}})
        with (patch.object(remote_forward, 'forward', forward),
              patch.object(remote_crypto, 'verify_assertion', return_value=1),
              patch.object(remote_controllers, 'passkey_used', return_value=True)):
            self.assertEqual(asyncio.run(scenario()), {'device': 'f-x', 'session': {'id': 'h-1'}})
        self.assertEqual([c.args[2] for c in forward.call_args_list], ['start_options', 'start'])
        self.assertEqual({c.kwargs.get('timeout') for c in forward.call_args_list}, {remote_host.START_WAIT})
        self.assertGreater(remote_host.START_WAIT, live_link.REQUEST_TIMEOUT)

    def test_a_taken_pairing_is_withdrawn_at_once_and_a_look_from_before_does_not_announce_it_again(self):
        """A look at the store that began before a join took its pairing
        still lists the pairing: the host withdrew it when the join took it,
        and keeps it withdrawn."""
        pairing, controller = (remote_crypto.key_hash(remote_crypto.public_raw(remote_crypto.new_private()))
                               for _ in range(2))
        stale = {pairing: ('pairing', 'p-1'), controller: ('controller', 'c-1')}

        async def scenario():
            host = remote_host.Host(RELAY, 'd' * 64)
            sent = []
            host._ws = SimpleNamespace(send=AsyncMock(side_effect=lambda frame: sent.append(
                json.loads(frame) if isinstance(frame, str) else 'data')))
            await host.set_keys(stale)
            await host.taken(pairing)
            await host.set_keys(stale)
            # A browser the relay joined by the token's id before the withdraw reached it is closed.
            await host._opened(7, remote_crypto.relay_id(pairing))
            await host.set_keys({controller: ('controller', 'c-1')})
            return host, sent

        host, sent = asyncio.run(scenario())
        self.assertEqual(sent, [{'op': 'announce', 'keys': sorted(stale)}, {'op': 'withdraw', 'keys': [pairing]},
                                {'op': 'close', 'conn': 7}])
        self.assertEqual((host.joins, host._taken), ({}, set()))


class CryptoTests(unittest.TestCase):
    def sessions(self, *, device_token=b'', controller_token=b''):
        device, controller = remote_crypto.new_private(), remote_crypto.new_private()
        device_nonce, controller_nonce = remote_crypto.new_nonce(), remote_crypto.new_nonce()
        mine = remote_crypto.session(device, remote_crypto.public_raw(controller), device=True,
                                     device_nonce=device_nonce, controller_nonce=controller_nonce, token=device_token)
        theirs = remote_crypto.session(controller, remote_crypto.public_raw(device), device=False,
                                       device_nonce=device_nonce, controller_nonce=controller_nonce,
                                       token=controller_token)
        return mine, theirs

    def test_both_sides_derive_the_same_keys_and_code(self):
        token = remote_crypto.new_token()
        device, controller = self.sessions(device_token=token, controller_token=token)
        self.assertEqual(device.code, controller.code)
        self.assertEqual(len(device.code), remote_crypto.CODE_LENGTH)
        self.assertTrue(set(device.code) <= set(remote_crypto.CODE_ALPHABET))
        self.assertEqual(controller.cipher.open(device.cipher.seal(b'to the browser')), b'to the browser')
        self.assertEqual(device.cipher.open(controller.cipher.seal(b'to the device')), b'to the device')
        with self.assertRaises(FrameError):  # a side never opens its own frames
            device.cipher.open(device.cipher.seal(b'echo'))

    def test_a_relay_without_the_token_derives_nothing_the_device_opens(self):
        device, controller = self.sessions(device_token=remote_crypto.new_token(),
                                           controller_token=remote_crypto.new_token())
        self.assertNotEqual(device.code, controller.code)
        with self.assertRaises(FrameError):
            device.cipher.open(controller.cipher.seal(b'hello'))

    def test_hellos_are_read_strictly(self):
        key = remote_crypto.public_raw(remote_crypto.new_private())
        nonce = remote_crypto.new_nonce()
        self.assertEqual(remote_crypto.read_hello(remote_crypto.hello(key, nonce)), (key, nonce))
        for frame in (b'not json', b'{"remote":2}', b'{"remote":1,"key":"AA","nonce":"AA"}'):
            with self.assertRaises(remote_crypto.RemoteCryptoError):
                remote_crypto.read_hello(frame)

    def test_an_assertion_holds_only_for_its_prompt_decision_page_and_passkey(self):
        controller_hash = remote_crypto.key_hash(remote_crypto.public_raw(remote_crypto.new_private()))
        device = remote_crypto.key_hash(remote_crypto.public_raw(remote_crypto.new_private()))
        authenticator = SoftwarePasskey()
        with self.assertRaisesRegex(remote_crypto.RemoteCryptoError, 'another request'):
            remote_crypto.registered_passkey(authenticator.registration('x' * 43), controller_hash=controller_hash,
                                             rp_id=RP_ID, origin=ORIGIN)
        with self.assertRaisesRegex(remote_crypto.RemoteCryptoError, 'outside'):
            remote_crypto.registered_passkey(authenticator.registration(controller_hash, origin='https://evil.example'),
                                             controller_hash=controller_hash, rp_id=RP_ID, origin=ORIGIN)
        bare = authenticator.registration(controller_hash)
        with self.assertRaisesRegex(remote_crypto.RemoteCryptoError, 'base64url|attestation'):
            remote_crypto.registered_passkey({key: bare[key] for key in ('credential', 'algorithm', 'client_data')},
                                             controller_hash=controller_hash, rp_id=RP_ID, origin=ORIGIN)
        with self.assertRaisesRegex(remote_crypto.RemoteCryptoError, 'did not verify you'):
            remote_crypto.registered_passkey(
                authenticator.registration(controller_hash, flags=remote_crypto.USER_PRESENT | remote_crypto.ATTESTED),
                controller_hash=controller_hash, rp_id=RP_ID, origin=ORIGIN)
        with self.assertRaisesRegex(remote_crypto.RemoteCryptoError, 'another site'):
            remote_crypto.registered_passkey(authenticator.registration(controller_hash, rp_id='evil.example'),
                                             controller_hash=controller_hash, rp_id=RP_ID, origin=ORIGIN)
        passkey = remote_crypto.registered_passkey(authenticator.registration(controller_hash),
                                                   controller_hash=controller_hash, rp_id=RP_ID, origin=ORIGIN)
        spki = authenticator.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.assertEqual(passkey['public_key'], remote_crypto.b64(spki))
        challenge = remote_crypto.approval_challenge(device, 'prompt-1', 'allow')
        refused = {
            'another request': authenticator.assertion(remote_crypto.approval_challenge(device, 'prompt-1', 'allow_always')),
            'another request ': authenticator.assertion(remote_crypto.approval_challenge(device, 'prompt-2', 'allow')),
            'did not verify you': authenticator.assertion(challenge, flags=remote_crypto.USER_PRESENT),
            'outside': authenticator.assertion(challenge, origin='https://evil.example'),
            'another site': authenticator.assertion(challenge, rp_id='evil.example'),
            "not this controller's": authenticator.assertion(challenge, credential=b'other'),
            'does not hold': {**authenticator.assertion(challenge),
                              'signature': SoftwarePasskey().assertion(challenge)['signature']},
        }
        for why, assertion in refused.items():
            with self.subTest(why), self.assertRaisesRegex(remote_crypto.RemoteCryptoError, why.strip()):
                remote_crypto.verify_assertion(passkey, assertion, challenge)
        good = authenticator.assertion(challenge, count=7)
        self.assertEqual(remote_crypto.verify_assertion(passkey, good, challenge), 7)
        with self.assertRaisesRegex(remote_crypto.RemoteCryptoError, 'count it used before'):
            remote_crypto.verify_assertion({**passkey, 'sign_count': 7}, good, challenge)


@unittest.skipUnless(share_relay.GO or share_relay.GIVEN, share_relay.NO_RELAY)
class RemoteHostTests(DataCase):
    """The relay built from this checkout, the remote host as the dashboard
    server runs it, and browsers on the other side."""

    def setUp(self):
        super().setUp()
        binary, port = share_relay.relay_binary(), share_relay.free_port()
        log = self.data / 'relay.log'
        with log.open('wb') as out:
            relay = subprocess.Popen([binary, 'relay', '--port', str(port)], stdout=out, stderr=subprocess.STDOUT)
        self.addCleanup(relay.wait, 10)
        self.addCleanup(relay.terminate)
        for _ in range(200):
            with contextlib.suppress(OSError), \
                    contextlib.closing(http.client.HTTPConnection('127.0.0.1', port, timeout=2)) as probe:
                probe.request('GET', '/health')
                if probe.getresponse().status == 200:
                    break
            time.sleep(0.05)
        else:
            self.fail(f'the relay did not start: {log.read_text(encoding="utf-8")}')
        self.relay = f'ws://127.0.0.1:{port}'
        # This Python controller speaks directly to the loopback test relay.
        self.enterContext(patch.object(remote_controllers, '_pairing_relay', return_value=self.relay))
        self.shown = {'now': 0, 'device': {'name': 'here'}, 'agents': []}
        self.enterContext(patch.object(live_link, '_report', side_effect=lambda: self.shown))
        self.controllers: list[Controller] = []

    def run_host(self, scenario):
        """Run ``scenario`` beside the remote host, as the dashboard server runs it."""
        async def main():
            host = asyncio.create_task(remote_host.manage(tick=0.2))
            try:
                return await asyncio.wait_for(scenario(), 90)
            finally:
                for controller in self.controllers:
                    await controller.close()
                host.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await host
        return asyncio.run(main())

    async def until(self, check, what, timeout=15.0):
        deadline = time.monotonic() + timeout
        while True:
            try:
                return await check()
            except Ended:
                if time.monotonic() > deadline:
                    raise AssertionError(f'{what} did not happen in time')
                await asyncio.sleep(0.1)

    async def scan(self, url, controller=None):
        """A browser scanning the QR, once the host announced its token."""
        controller = controller or Controller()
        self.controllers.append(controller)
        welcome = await self.until(lambda: controller.pair(url), 'joining by the pairing token')
        return controller, welcome

    async def pair(self, *, name='Sam phone', passkey: SoftwarePasskey | None = None, **settings):
        pairing = await asyncio.to_thread(remote_controllers.start_pairing, 'dashboard', relay=self.relay)
        controller, _ = await self.scan(pairing['url'])
        record = await asyncio.to_thread(remote_controllers.confirm, pairing['id'], controller.code, name, **settings)
        await controller.push('paired')
        if passkey is not None:
            answer = await controller.request('passkey', passkey.registration(controller.hash))
            self.assertEqual(answer, {'id': answer['id'], 'ok': True, 'body': {'passkey': True}})
        return controller, record

    def refused(self, answer, why):
        self.assertFalse(answer['ok'], answer)
        self.assertIn(why, answer['error'])

    def test_pairing_over_the_relay_takes_the_code_and_the_token_works_once(self):
        async def scenario():
            pairing = await asyncio.to_thread(remote_controllers.start_pairing, 'dashboard', relay=self.relay)
            browser, welcome = await self.scan(pairing['url'])
            self.assertEqual(welcome['device']['key_hash'], remote_controllers.device_hash())
            self.assertEqual((welcome['controller'], welcome['pairing']['id']), (None, pairing['id']))
            state = remote_controllers.pairing_state(pairing['id'])
            self.assertEqual((state['state'], state['code']), ('arrived', browser.code))
            self.refused(await browser.request('live'), 'Confirm the code on the device first')
            self.refused(await browser.request('whoami'), 'Confirm the code on the device first')

            # The token opened the pairing once: a second browser with the same QR gets nothing.
            late = Controller()
            self.controllers.append(late)
            with self.assertRaises(Ended):
                await late.pair(pairing['url'])
            with self.assertRaises(ValueError):
                await asyncio.to_thread(remote_controllers.confirm, pairing['id'], 'WRONG1', 'Sam phone')
            self.refused(await browser.request('live'), 'Confirm the code on the device first')

            record = await asyncio.to_thread(remote_controllers.confirm, pairing['id'], browser.code, 'Sam phone')
            paired = await browser.push('paired')
            self.assertEqual(paired['controller']['id'], record['id'])
            whoami = await browser.request('whoami')
            self.assertEqual(whoami['body'], {'id': record['id'], 'name': 'Sam phone',
                                              'permissions': ['see', 'write', 'approve', 'stop'],
                                              'workspaces': ['default'], 'passkey': False})

            # It comes back by its own key, and the device never held that key's private half.
            await browser.close()
            welcome = await self.until(browser.connect, 'coming back as the controller')
            self.assertEqual((welcome['controller']['id'], welcome['pairing']), (record['id'], None))
            stored = remote_controllers.path().read_bytes()
            private = browser.key.private_numbers().private_value.to_bytes(32, 'big')
            for form in (private, private.hex().encode(), remote_crypto.b64(private).encode(),
                         remote_crypto.private_pem(browser.key)):
                self.assertNotIn(form, stored)
            with self.assertRaises(Ended):
                await Controller().pair(pairing['url'])
        self.run_host(scenario)

    def test_a_look_at_the_store_while_the_pairing_is_taken_keeps_the_join(self):
        """The host looks at the store every tick while a join takes its
        pairing in a thread: a look that sees it arrived before the join
        heard so must not end that join (CI on 2026-12-20)."""
        arrive = remote_controllers.arrive

        def slow(*args, **kwargs):
            taken = arrive(*args, **kwargs)
            time.sleep(1.0)  # several ticks of 0.2 s see the pairing arrived meanwhile
            return taken

        async def scenario():
            pairing = await asyncio.to_thread(remote_controllers.start_pairing, 'dashboard', relay=self.relay)
            browser, _ = await self.scan(pairing['url'])
            self.refused(await browser.request('live'), 'Confirm the code on the device first')
            self.assertEqual(remote_controllers.pairing_state(pairing['id'])['state'], 'arrived')
            await asyncio.to_thread(remote_controllers.confirm, pairing['id'], browser.code, 'Sam phone')
            await browser.push('paired')
        with patch.object(remote_controllers, 'arrive', side_effect=slow):
            self.run_host(scenario)

    def test_a_second_scan_before_the_next_look_at_the_store_leaves_the_browser_that_took_the_pairing(self):
        """The relay joins a newer browser by an id in place of the older one.
        The join that took the pairing withdraws the token's id itself, so a
        second scan of the QR is refused however late the host next looks at
        the store, and the first browser stays joined (Windows CI on
        2026-12-21, where that look came after the second scan)."""
        took = threading.Event()
        arrive, wanted = remote_controllers.arrive, remote_host._wanted

        def arrived(*args, **kwargs):
            taken = arrive(*args, **kwargs)
            took.set()
            return taken

        def slow(*args):
            found = wanted(*args)
            if took.is_set():
                time.sleep(1.0)  # the look that would withdraw the used token comes late
            return found

        async def scenario():
            pairing = await asyncio.to_thread(remote_controllers.start_pairing, 'dashboard', relay=self.relay)
            browser, _ = await self.scan(pairing['url'])
            late = Controller()
            self.controllers.append(late)
            with self.assertRaisesRegex(Ended, 'refused'):
                await late.pair(pairing['url'])
            self.refused(await browser.request('live'), 'Confirm the code on the device first')
            await asyncio.to_thread(remote_controllers.confirm, pairing['id'], browser.code, 'Sam phone')
            await browser.push('paired')
        with patch.object(remote_controllers, 'arrive', side_effect=arrived), \
                patch.object(remote_host, '_wanted', side_effect=slow):
            self.run_host(scenario)

    def test_only_the_join_whose_code_was_confirmed_registers_the_passkey(self):
        """The person compared the code on the join that paired: that join alone
        enrols the passkey. Whoever holds the controller key and opens a later
        join, within the registration window or not, cannot enrol one of their
        own and so cannot Allow (ADR 0528)."""
        async def scenario():
            browser, record = await self.pair()
            await browser.close()
            # The same key comes back on a new join, well inside PASSKEY_SECONDS.
            await self.until(browser.connect, 'coming back as the controller')
            self.refused(await browser.request('passkey', SoftwarePasskey().registration(browser.hash)),
                         'only on the page whose code you confirmed')
            self.assertIsNone(remote_controllers.secret(record['id'])['passkey_record'])
            self.assertFalse((await browser.request('whoami'))['body']['passkey'])

            # The join where the person confirmed the code still enrols it.
            phone, other = await self.pair(name='Sam tablet', passkey=SoftwarePasskey())
            self.assertIsNotNone(remote_controllers.secret(other['id'])['passkey_record'])
        self.run_host(scenario)

    def test_a_hello_without_the_token_does_not_take_the_pairing(self):
        async def scenario():
            pairing = await asyncio.to_thread(remote_controllers.start_pairing, 'dashboard', relay=self.relay)
            stranger = Controller()
            self.controllers.append(stranger)

            async def tokenless():
                try:
                    await stranger.pair(pairing['url'], token=b'')
                except Ended as error:
                    if str(error).startswith('refused'):
                        raise
                    return str(error)
                self.fail('a tokenless hello took the pairing')

            await self.until(tokenless, 'a tokenless hello')
            await stranger.close()
            hashed = remote_crypto.pairing_hash(read_url(pairing['url'])['token'])
            self.assertEqual(remote_controllers.pairing_state(pairing['id'])['state'], 'waiting')
            self.assertIsNotNone(remote_controllers.pairing_secret(hashed))
            browser, _ = await self.scan(pairing['url'])
            self.assertEqual(remote_controllers.pairing_state(pairing['id'])['state'], 'arrived')
            self.assertEqual(remote_controllers.pairing_state(pairing['id'])['code'], browser.code)
        self.run_host(scenario)

    def test_an_expired_or_cancelled_pairing_opens_nothing(self):
        async def scenario():
            pairing = await asyncio.to_thread(remote_controllers.start_pairing, 'dashboard', relay=self.relay)
            with remote_controllers.connection() as conn:
                conn.execute('UPDATE pairings SET expires_at = ? WHERE id = ?', (time.time() - 1, pairing['id']))
            remote_host.wake()
            browser = Controller()
            self.controllers.append(browser)
            with self.assertRaises(Ended):
                await browser.pair(pairing['url'])
            self.assertEqual(remote_controllers.pairing_state(pairing['id'])['state'], 'expired')

            # Cancelled while the browser waits for the person: the join ends.
            pairing = await asyncio.to_thread(remote_controllers.start_pairing, 'dashboard', relay=self.relay)
            browser, _ = await self.scan(pairing['url'])
            await asyncio.to_thread(remote_controllers.cancel, pairing['id'])
            self.assertIn('cancelled', (await browser.push('ended'))['reason'])
            self.assertEqual(remote_controllers.controllers(), [])
        self.run_host(scenario)

    def test_a_controller_sees_and_acts_on_switched_on_sessions_in_its_workspaces_only(self):
        on = {'on': True}
        self.shown['agents'] = [
            {'id': 'a', 'workspace': 'default', 'state': 'working', 'remote_control': on, 'prompts': [{'id': 'p-a'}]},
            {'id': 'b', 'workspace': 'default', 'state': 'working', 'remote_control': {'on': False}},
            {'id': 'c', 'workspace': 'private', 'state': 'waiting', 'remote_control': on},
        ]

        async def scenario():
            browser, record = await self.pair()
            live = (await browser.request('live'))['body']
            self.assertEqual([agent['id'] for agent in live['agents']], ['a'])
            self.assertEqual((live['counts']['working'], live['counts']['waiting']), (1, 0))
            for op, body in (('trail', {'agent': 'b'}), ('trail', {'agent': 'c'}), ('message', {'agent': 'b', 'text': 'hi'}),
                             ('answer', {'agent': 'c', 'prompt': 'p', 'answer': {'decision': 'deny'}})):
                self.refused(await browser.request(op, body), 'not open to remote control')
            self.refused(await browser.request('claim', {}), "does not serve 'claim'")
            # Allow needs a passkey, and this controller registered none.
            allow = {'agent': 'a', 'prompt': 'p-a', 'answer': {'decision': 'allow'}}
            self.refused(await browser.request('answer', allow), 'has no passkey')

            self.assertTrue((await browser.request('watch', {'on': True}))['body']['watching'])
            self.assertEqual([agent['id'] for agent in (await browser.push('live'))['body']['agents']], ['a'])
            await asyncio.to_thread(remote_controllers.change, record['id'], workspaces=['default', 'private'],
                                    permissions=['see'])
            live = (await browser.request('live'))['body']
            self.assertEqual([agent['id'] for agent in live['agents']], ['a', 'c'])
            self.refused(await browser.request('message', {'agent': 'a', 'text': 'hi'}), 'may not write')
            self.refused(await browser.request('stop', {'agent': 'a', 'run': 'r'}), 'may not stop')

            # Revoked: ended at once, refused on the way back.
            await asyncio.to_thread(remote_controllers.revoke, record['id'])
            self.assertIn('revoked', (await browser.push('ended', timeout=5))['reason'])
            with self.assertRaises(Ended):
                await browser.request('live')
            with self.assertRaises(Ended):
                await browser.connect()
        self.run_host(scenario)

    def test_allow_needs_the_passkey_and_reaches_the_real_hook_naming_the_controller(self):
        from imprint import agent_activity, agent_messages, permission_prompts, processes, tasks
        from imprint.dispatch import store
        sid = agent_activity.start_session(None, 'default')
        self.addCleanup(agent_activity.name_client, None, None)
        self.addCleanup(agent_activity.end_session)
        agent_activity.name_client('claude-code', '2.1')
        agent_activity.set_board(BOARD)
        task = tasks.create('Fixture task', project='fixture', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(task['id'], actor=tasks.agent(BOARD, client='claude-code'), workspace='default')
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True)
        self.addCleanup(lambda: child.poll() is None and (child.kill(), child.wait()))
        store.add({'id': 'fixture-run', 'workspace': 'default', 'task': task['id'], 'project': 'fixture',
                   'title': 'Fixture task', 'role': 'work', 'client': 'claude-code', 'session': BOARD,
                   'pid': child.pid, 'pid_started': processes.started(child.pid)})
        passkey = SoftwarePasskey()
        label = 'Sam phone (remote control)'

        async def scenario():
            payload = {'session_id': BOARD.split(':')[1], 'tool_name': 'Bash', 'tool_input': {'command': 'printf hi'}}
            hook = asyncio.create_task(asyncio.to_thread(permission_prompts.wait, payload, self.data, 60))
            while not (prompts := permission_prompts.pending(self.data)):
                await asyncio.sleep(0.02)
            prompt = prompts[0]['id']
            self.shown['agents'] = [{'id': sid, 'workspace': 'default', 'state': 'waiting', 'client': 'claude-code',
                                     'remote_control': {'on': True}, 'prompts': prompts,
                                     'dispatched': {'run': 'fixture-run'}}]
            browser, _ = await self.pair(passkey=passkey)
            device = remote_controllers.device_hash()

            def allow(decision='allow', signed=None, **changes):
                challenge = remote_crypto.approval_challenge(device, prompt, signed or decision)
                return {'agent': sid, 'prompt': prompt, 'answer': {'decision': decision},
                        'passkey': passkey.assertion(challenge, **changes)}

            self.refused(await browser.request('answer', {'agent': sid, 'prompt': prompt,
                                                          'answer': {'decision': 'allow'}}), 'Allow needs your passkey')
            self.refused(await browser.request('answer', allow('allow', signed='deny')), 'another request')
            self.refused(await browser.request('answer', allow(flags=remote_crypto.USER_PRESENT)), 'did not verify you')
            self.refused(await browser.request('answer', allow('allow_always', signed='allow')), 'another request')
            self.assertFalse(permission_prompts.pending(self.data)[0].get('answered'))
            self.assertFalse(hook.done())

            granted = allow()
            self.assertEqual((await browser.request('answer', granted))['body']['state'], 'delivered')
            output = await asyncio.wait_for(hook, 20)
            self.assertEqual(output['hookSpecificOutput']['decision']['behavior'], 'allow')
            # The same signature again: its count was used.
            self.refused(await browser.request('answer', granted), 'count it used before')

            sent = (await browser.request('message', {'agent': sid, 'text': 'Check the fixture'}))['body']
            self.assertEqual(sent['message']['text'], f'From {label}: Check the fixture')
            self.assertEqual((await browser.request('stop', {'agent': sid, 'run': 'fixture-run'}))['body'],
                             {'stopped': True, 'outcome': 'stopped', 'detail': 'Its client ended'})
            trail = (await browser.request('trail', {'agent': sid}))['body']
            self.assertIn(f'Answered from {label}', [entry['text'] for entry in trail['remote_actions']])
            self.assertEqual(trail['messages'][0]['text'], f'From {label}: Check the fixture')

        self.run_host(scenario)
        self.assertNotEqual(child.wait(20), 0)
        self.assertEqual(store.get('fixture-run')['stop_reason'], f'was stopped by the person from {label}')
        self.assertEqual([c['text'] for c in tasks.get(task['id'], workspace='default')['comments']],
                         [f'From {label}: Check the fixture'])
        self.assertEqual([entry['text'] for entry in permission_prompts.remote_answers(self.data, sid)],
                         [f'Answered from {label}'])
        self.assertEqual(agent_messages.messages(BOARD)[0]['text'], f'From {label}: Check the fixture')

    def test_a_controller_with_write_and_stop_prompts_a_hosted_session_and_cancels_its_turn(self):
        """ADR 0530: a prompt is the person's next turn, starting one in an idle
        session and waiting for the one that runs; cancel stops the turn as
        Stop and send now does. ``write`` sends, ``stop`` cancels, and a
        session started in a terminal takes neither."""
        from imprint.hosted import clients, sessions
        calls, notified, answered = [], [], []

        class ACP:
            """The agent of an opened, idle hosted session: a turn runs until it
            is cancelled, and the first asks before it runs a command."""
            turns: list = []

            def call(self, method, params):
                turn = concurrent.futures.Future()
                self.turns.append(turn)
                calls.append(''.join(block['text'] for block in params['prompt']))
                if len(self.turns) == 1:
                    session._permission('permission', {
                        'toolCall': {'title': 'Run the tests', 'kind': 'execute'},
                        'options': [{'optionId': 'run-once', 'name': 'Allow once', 'kind': 'allow_once'}]})
                return turn

            def notify(self, method, params):
                notified.append((method, params))
                for turn in self.turns:  # it stops on its own reader thread, after the cancel
                    if not turn.done():
                        threading.Timer(.1, turn.set_result, ({'stopReason': 'cancelled'},)).start()

            def respond(self, request, result):
                answered.append((request, result))

        self.enterContext(patch.dict(sessions._sessions, clear=True))
        session = sessions.Session(clients.CURSOR, 'fixture', 'default', None, None)
        session.conn, session.acp_session, session.state = ACP(), 'acp-1', 'ready'
        sessions._sessions[session.id] = session
        on = {'on': True}
        self.shown['agents'] = [
            {'id': session.id, 'workspace': 'default', 'state': 'idle', 'client': 'cursor-hosted', 'hosted': True,
             'remote_control': on},
            {'id': 'attached', 'workspace': 'default', 'state': 'working', 'client': 'claude-code', 'remote_control': on},
        ]
        label = 'Sam phone (remote control)'

        async def soon(check, what):
            deadline = time.monotonic() + 10
            while not check():
                if time.monotonic() > deadline:
                    raise AssertionError(f'{what} did not happen in time')
                await asyncio.sleep(0.05)

        async def scenario():
            browser, record = await self.pair(permissions=['see'])
            prompt, cancel = {'agent': session.id, 'text': 'Run the tests'}, {'agent': session.id}
            self.refused(await browser.request('prompt', prompt), 'may not write')
            self.refused(await browser.request('cancel', cancel), 'may not stop')
            await asyncio.to_thread(remote_controllers.change, record['id'], permissions=['see', 'write'])
            self.refused(await browser.request('cancel', cancel), 'may not stop')
            self.refused(await browser.request('prompt', {'agent': 'attached', 'text': 'Go on'}), 'send it a message')
            self.assertEqual(calls, [])

            # Idle, so it starts a turn at once; while that runs, the next waits.
            sent = (await browser.request('prompt', prompt))['body']['prompt']
            self.assertEqual((sent['state'], sent['text']), ('sent', f'From {label}: Run the tests'))
            self.assertEqual(calls, [f'From {label}: Run the tests'])
            waiting = (await browser.request('prompt', {**prompt, 'text': 'Then the docs'}))['body']['prompt']
            self.assertEqual(waiting['state'], 'waiting')

            await asyncio.to_thread(remote_controllers.change, record['id'], permissions=['see', 'write', 'stop'])
            self.refused(await browser.request('cancel', {'agent': 'attached'}), 'stop it there')
            self.assertEqual((await browser.request('cancel', cancel))['body'], {'cancelled': True})
            self.assertEqual(notified, [('session/cancel', {'sessionId': 'acp-1'})])
            self.assertEqual(answered, [('permission', {'outcome': {'outcome': 'cancelled'}})])
            await soon(lambda: len(calls) == 2, 'the waiting prompt going')
            self.assertEqual(calls[1], f'From {label}: Then the docs')
            self.assertEqual((await browser.request('cancel', cancel))['body'], {'cancelled': True})
            await soon(lambda: not session.turn, 'the second turn ending')
            self.assertEqual((await browser.request('cancel', cancel))['body'], {'cancelled': False})

            entries = (await browser.request('trail', {'agent': session.id}))['body']['entries']
            self.assertEqual([e['text'] for e in entries if e['kind'] in ('notice', 'permission')], [
                f'You stopped the turn from {label}', f'Not answered: you stopped the turn from {label}',
                f'You stopped the turn from {label}'])
            self.assertEqual([e['status'] for e in entries if e['kind'] == 'turn'], ['cancelled', 'cancelled'])
        self.run_host(scenario)


@unittest.skipUnless(sys.platform.startswith('linux'), 'the stand-in for Cursor runs as tests/test_hosted_sessions.py runs it')
class RemoteStartTests(RemoteHostTests):
    """ADR 0531: a controller with ``start`` and its passkey starts a hosted
    session on the device it paired with, in a project or a new idea folder,
    with remote control on; anything less starts nothing and makes no folder."""

    def setUp(self):
        super().setUp()
        from imprint import workspace_policy
        from imprint.hosted import sessions
        import test_hosted_sessions
        root = self.data / 'machine'
        self.ideas, self.project = root / 'ideas', root / 'shop'
        self.project.mkdir(parents=True)
        launcher = root / 'cursor-agent'
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{test_hosted_sessions.FAKE}" "$@"\n',
                            encoding='utf-8')
        launcher.chmod(0o755)
        self.acp_log = root / 'acp.log'
        self.enterContext(patch.dict(os.environ, {
            'IMPRINT_DISPATCH_CURSOR_COMMAND': str(launcher), 'IMPRINT_REMOTE_IDEAS_DIR': str(self.ideas),
            'FAKE_ACP_LOG': str(self.acp_log), 'FAKE_ACP_PIDS': str(root / 'pids.json')}))
        self.enterContext(patch.dict(sessions._sessions, clear=True))
        self.enterContext(patch.object(sessions.Session, '_learn'))
        self.addCleanup(sessions.stop_all, 'The test ended.')
        workspace_policy.map_project('shop', str(self.project), 'default')

    # The scenarios of the classes it borrows its setup from run there.
    test_pairing_over_the_relay_takes_the_code_and_the_token_works_once = None
    test_a_look_at_the_store_while_the_pairing_is_taken_keeps_the_join = None
    test_a_second_scan_before_the_next_look_at_the_store_leaves_the_browser_that_took_the_pairing = None
    test_only_the_join_whose_code_was_confirmed_registers_the_passkey = None
    test_a_hello_without_the_token_does_not_take_the_pairing = None
    test_an_expired_or_cancelled_pairing_opens_nothing = None
    test_a_controller_sees_and_acts_on_switched_on_sessions_in_its_workspaces_only = None
    test_allow_needs_the_passkey_and_reaches_the_real_hook_naming_the_controller = None
    test_a_controller_with_write_and_stop_prompts_a_hosted_session_and_cancels_its_turn = None

    def test_a_controller_with_start_and_its_passkey_starts_a_session_in_a_project_or_a_new_idea(self):
        from imprint.hosted import sessions
        passkey = SoftwarePasskey()
        label = 'Sam phone (remote control)'

        def signed(options, **request):
            request = remote_start.check({'workspace': 'default', 'client': 'cursor', **request})
            challenge = remote_start.challenge(remote_controllers.device_hash(), options['nonce'], '', request)
            return {'request': request, 'nonce': options['nonce'], 'passkey': passkey.assertion(challenge)}

        async def scenario():
            browser, record = await self.pair(passkey=passkey, workspaces=['default'])
            self.refused(await browser.request('start_options'), 'may not start')
            await asyncio.to_thread(remote_controllers.change, record['id'],
                                    permissions=[*remote_controllers.DEFAULT_PERMISSIONS, 'start'])
            options = (await browser.request('start_options'))['body']
            self.assertIn({'workspace': 'default', 'project': 'shop', 'place': '', 'available': True, 'reason': None},
                          options['projects'])
            self.assertIn('cursor', [c['client'] for c in options['clients'][''] if c['available']])
            self.assertEqual((options['ideas']['dir'], options['running']), (str(self.ideas), 0))

            # No passkey, a signature over another request, another workspace, a used nonce: nothing starts.
            unsigned = signed(options, idea='Plant app', text='Sketch it')
            self.refused(await browser.request('start', {**unsigned, 'passkey': None}), 'needs your passkey')
            options = (await browser.request('start_options'))['body']
            tampered = signed(options, idea='Plant app', text='Sketch it')
            tampered['request'] = {**tampered['request'], 'text': 'Delete everything'}
            self.refused(await browser.request('start', tampered), 'another request')
            self.refused(await browser.request('start', tampered), 'not confirmed in time')
            options = (await browser.request('start_options'))['body']
            self.refused(await browser.request('start', signed(options, workspace='private', idea='Plant app',
                                                               text='Sketch it')), 'not open to this start')
            self.assertFalse(self.ideas.exists() and any(self.ideas.iterdir()))
            self.assertEqual(sessions.running(), [])

            options = (await browser.request('start_options'))['body']
            started = (await browser.request('start', signed(options, idea='Plant app', text='Sketch it')))['body']
            idea = started['session']
            self.assertEqual(idea['state'], 'starting')
            folder = self.ideas / idea['project']
            self.assertRegex(idea['project'], r'^\d{4}-\d{2}-\d{2}-plant-app$')
            self.assertTrue((folder / '.git').is_dir())
            options = (await browser.request('start_options'))['body']
            in_project = (await browser.request('start', signed(options, project='shop', text='Check the shop')))['body']
            self.assertEqual(in_project['session']['project'], 'shop')
            return idea['id'], in_project['session']['id']

        idea, in_project = self.run_host(scenario)
        for session_id, folder, text in ((idea, None, 'Sketch it'), (in_project, self.project, 'Check the shop')):
            session = sessions.get(session_id)
            self.assertTrue(session.start_remote)
            deadline = time.monotonic() + 20
            while f'From {label}: {text}' not in (self.acp_log.read_text(encoding='utf-8')
                                                   if self.acp_log.exists() else ''):
                self.assertLess(time.monotonic(), deadline, 'the first prompt did not reach the agent')
                time.sleep(0.05)
            if folder is not None:
                self.assertEqual(Path(session.place['path']), folder)
            notices = [e['text'] for e in sessions.conversation(session_id)['entries'] if e['kind'] == 'notice']
            self.assertIn(f'{label} started this session', notices)


if __name__ == '__main__':
    unittest.main()
