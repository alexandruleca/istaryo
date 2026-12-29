"""A controller opts into encrypted notifications for remote sessions (ADR 0532)."""
import asyncio
import contextlib
import json
import os
import time
from unittest.mock import Mock, patch

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from dashboard_client import dashboard_client
from emulation import until
from imprint import agents_live, live_link, remote_controllers, remote_crypto, remote_host, remote_push, web_push
from test_remote_host import DataCase


class PushTests(DataCase):
    def setUp(self):
        super().setUp()
        self.receiver = ec.generate_private_key(ec.SECP256R1())
        self.public = self.receiver.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.auth = os.urandom(16)
        self.subscription = {'endpoint': 'https://fcm.googleapis.com/send/private-capability',
                             'keys': {'p256dh': remote_crypto.b64(self.public), 'auth': remote_crypto.b64(self.auth)}}
        self.controller, _ = self.paired()
        self.join = remote_host.Join(None, 1, 'controller', self.controller['id'], '')

    def request(self, **body):
        return asyncio.run(self.join._answer('push', body))

    def stored(self):
        with remote_controllers.connection() as conn:
            return conn.execute('SELECT push FROM controllers WHERE id = ?', (self.controller['id'],)).fetchone()[0]

    def test_browser_accepts_only_the_push_services_over_https(self):
        for host in ('fcm.googleapis.com', 'updates.push.services.mozilla.com', 'web.push.apple.com',
                     'wns2-par02p.notify.windows.com'):
            value = {**self.subscription, 'endpoint': f'https://{host}/send/secret'}
            self.assertEqual(web_push.subscription(value, browser=True), value)
        for origin in ('http://fcm.googleapis.com', 'https://127.0.0.1', 'https://fcm.googleapis.com:444',
                       'https://evilpush.apple.com', 'https://web.push.apple.com.evil.example',
                       'https://a.notify.windows.com@evil.example', 'https://a.fcm.googleapis.com'):
            value = {**self.subscription, 'endpoint': f'{origin}/send/secret'}
            self.assertIsNone(web_push.subscription(value, browser=True))

    def test_only_the_controller_sets_push_and_revocation_drops_it(self):
        from imprint import sync_delta, sync_ws, vectorstore
        from imprint.api import app
        api = dashboard_client(app)
        settings = self.request()
        self.assertEqual(settings, {'vapid': web_push.vapid_public_key(), 'events': []})
        with patch.object(vectorstore, '_scroll_all', return_value=[]), \
                patch.object(vectorstore, '_ensure_collection', return_value=(Mock(), 'empty')) as collection:
            collection.return_value[0].get_collection.return_value.points_count = 0
            before = sync_delta.manifest('default'), sync_ws.stream_export_lines('default')
            answer = self.request(subscription=self.subscription, events=['needs_you'])
            after = sync_delta.manifest('default'), sync_ws.stream_export_lines('default')
        self.assertEqual(before, after)
        self.assertIn(self.subscription['endpoint'], self.stored())
        self.assertEqual(answer, {**settings, 'events': ['needs_you']})
        self.assertEqual(self.request(), answer)
        route = '/api/remote/controllers'
        one = f"{route}/{self.controller['id']}"
        listed = api.get(route).json()
        changed = api.patch(one, json={'name': 'Phone'}).json()
        who = asyncio.run(self.join._answer('whoami', {}))
        revoked = api.post(one + '/revoke').json()
        self.assertTrue(revoked['controller']['revoked_at'])
        self.assertIsNone(self.stored())
        self.assertPrivate(json.dumps([listed, changed, who, revoked, after]))
        with self.assertRaises(remote_host.Refused):
            self.request(subscription=self.subscription, events=['finished'])

    def assertPrivate(self, text):
        for secret in ('private-capability', *self.subscription['keys'].values()):
            self.assertNotIn(secret, text)

    def decrypt(self, request):
        """Receiver side of RFC 8291 §§3–4, independent of the sender."""
        self.assertEqual(request.headers['Content-Encoding'], 'aes128gcm')
        self.assertTrue(request.headers['Authorization'].endswith('k=' + web_push.vapid_public_key()))
        body = request.content
        self.assertEqual(body[16:21], b'\x00\x00\x10\x00\x41')
        server = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), body[21:86])
        shared = self.receiver.exchange(ec.ECDH(), server)
        info = b'WebPush: info\x00' + self.public + body[21:86]
        ikm = HKDF(hashes.SHA256(), 32, self.auth, info).derive(shared)
        key = HKDF(hashes.SHA256(), 16, body[:16], b'Content-Encoding: aes128gcm\x00').derive(ikm)
        nonce = HKDF(hashes.SHA256(), 12, body[:16], b'Content-Encoding: nonce\x00').derive(ikm)
        data = AESGCM(key).decrypt(nonce, body[86:], None)
        self.assertEqual(data[-1:], b'\x02')
        return json.loads(data[:-1])

    def monitor(self, agents):
        report = {'now': time.time(), 'agents': agents}
        self.enterContext(patch.object(agents_live, 'live', return_value=report))
        self.enterContext(patch.object(live_link, '_report', return_value=report))
        self.transport = self.enterContext(patch.object(httpx.HTTPTransport, 'handle_request',
                                                        return_value=httpx.Response(201)))
        return remote_push.Monitor()

    def test_device_sends_only_new_in_scope_events_encrypted_for_the_browser(self):
        self.request(subscription=self.subscription, events=['needs_you', 'finished'])
        agent = {'id': 'live-id', 'workspace': 'default', 'state': 'working', 'client': 'codex',
                 'remote_control': {'on': True, 'id': 'stable-id'}, 'name': 'secret label',
                 'question': 'secret question', 'activity': {'since': 10}}
        off = {**agent, 'id': 'off', 'remote_control': {'id': 'off', 'on': False}}
        private = {**agent, 'id': 'private', 'remote_control': {'id': 'private', 'on': True}, 'workspace': 'private'}
        monitor = self.monitor([agent, off, private])
        self.assertEqual(monitor.poll(), [])
        for state in ('needs_answer', 'working', 'waiting', 'idle'):
            for card in (agent, off, private):
                card['state'] = state
            for notice in monitor.poll():
                remote_push.deliver(notice)
            self.assertEqual(monitor.poll(), [])
        requests = [call.args[0] for call in self.transport.call_args_list]
        self.assertEqual([self.decrypt(request) for request in requests], [
            {'session': 'stable-id', 'kind': 'needs_you', 'title': 'Codex needs your answer'},
            {'session': 'stable-id', 'kind': 'finished', 'title': 'Codex finished its turn'},
        ])
        for request in requests:
            self.assertEqual(str(request.url), self.subscription['endpoint'])

    def test_push_and_typing_naming_another_device_stay_on_this_one(self):
        with patch.object(remote_host.Join, '_forward', side_effect=AssertionError('forwarded')) as forward, \
                patch.object(remote_push, 'typing') as typing:
            settings = self.request(subscription=self.subscription, events=['finished'], device='linked-device')
            self.assertEqual(settings['events'], ['finished'])
            self.assertEqual(json.loads(self.stored())['events'], ['finished'])
            self.assertEqual(asyncio.run(self.join._answer('typing', {'agent': 'first', 'device': 'linked-device'})),
                             {})
        forward.assert_not_called()
        typing.assert_not_called()

    def test_a_subagents_request_left_to_the_terminal_is_not_told_a_second_time(self):
        self.request(subscription=self.subscription, events=['needs_you'])
        agent = {'id': 'a', 'workspace': 'default', 'state': 'working', 'client': 'claude-code',
                 'remote_control': {'id': 's', 'on': True}, 'activity': {'since': 5}}
        monitor = self.monitor([agent])
        monitor.poll()
        agent.update(state='needs_answer', activity={'since': 9, 'rule': 'permission'}, prompts=[{'id': 'p1'}])
        self.assertEqual(len(monitor.poll()), 1)
        agent.update(activity={'since': 9, 'rule': 'subagent'}, prompts=[])
        self.assertEqual(monitor.poll(), [])

    def test_typing_suppresses_only_that_session_including_queued_notices(self):
        self.request(subscription=self.subscription, events=['needs_you', 'finished'])
        one = {'id': 'first', 'client': 'codex', 'workspace': 'default', 'state': 'working',
               'remote_control': {'id': 'typing', 'on': True}, 'activity': {'since': 5}}
        two = {**one, 'id': 'second', 'remote_control': {'id': 'other', 'on': True}}
        monitor = self.monitor([one, two])
        monitor.poll()
        one['state'] = two['state'] = 'needs_answer'
        queued = monitor.poll()
        self.assertEqual(len(queued), 2)
        asyncio.run(self.join._answer('typing', {'agent': 'first'}))
        for notice in queued:
            remote_push.deliver(notice)
        one['state'] = 'waiting'
        self.assertEqual(monitor.poll(), [])
        self.transport.assert_called_once()
        self.assertEqual(self.decrypt(self.transport.call_args.args[0])['session'], 'other')

    def test_no_live_scan_without_opt_in_and_no_replay_of_old_or_superseded_turns(self):
        agent = {'id': 'a', 'workspace': 'default', 'state': 'waiting', 'client': 'codex',
                 'remote_control': {'id': 's', 'on': True, 'at': 1}, 'activity': {'since': 10}}
        monitor = self.monitor([agent])
        self.assertEqual(monitor.poll(), [])
        agents_live.live.assert_not_called()
        self.request(subscription=self.subscription, events=['finished'])
        self.assertEqual(monitor.poll(), [])
        # Two short turns can each finish between checks, with no working card in between.
        agent['activity']['since'] = time.time()
        [first] = monitor.poll()
        agent['activity']['since'] += 1
        [second] = monitor.poll()
        remote_push.deliver(first)
        self.transport.assert_not_called()
        remote_push.deliver(second)
        self.transport.assert_called_once()
        self.request(events=[])
        agents_live.live.reset_mock()
        self.assertEqual(monitor.poll(), [])
        agents_live.live.assert_not_called()

    def test_independent_choices_and_the_last_check_before_sending(self):
        second, _ = self.paired(name='Other')
        other = remote_host.Join(None, 2, 'controller', second['id'], '')
        other_subscription = {**self.subscription, 'endpoint': 'https://web.push.apple.com/other'}
        asyncio.run(other._answer('push', {'subscription': other_subscription, 'events': ['finished']}))
        self.request(subscription=self.subscription, events=['needs_you'])
        agent = {'id': 'a', 'workspace': 'default', 'state': 'working', 'client': 'unknown',
                 'remote_control': {'id': 's', 'on': True}, 'activity': {'since': 10}}
        monitor = self.monitor([agent])
        monitor.poll()
        for state in ('needs_answer', 'waiting'):
            agent['state'] = state
            [notice] = monitor.poll()
            remote_push.deliver(notice)
        self.assertEqual([str(call.args[0].url) for call in self.transport.call_args_list],
                         [self.subscription['endpoint'], other_subscription['endpoint']])
        agent['state'] = 'needs_answer'
        [notice] = monitor.poll()
        agent['remote_control']['on'] = False
        remote_push.deliver(notice)
        agent['remote_control']['on'] = True
        remote_controllers.change(self.controller['id'], workspaces=['private'])
        remote_push.deliver(notice)
        remote_controllers.change(self.controller['id'], workspaces=['default'], permissions=['write'])
        remote_push.deliver(notice)
        with self.assertRaises(remote_host.Refused):
            self.request()
        remote_controllers.change(self.controller['id'], permissions=['see'])
        self.request(events=[])
        remote_push.deliver(notice)
        self.assertIsNone(self.stored())
        self.request(subscription=self.subscription, events=['needs_you'])
        remote_controllers.revoke(self.controller['id'])
        remote_push.deliver(notice)
        self.assertEqual(self.transport.call_count, 2)

    def test_subscription_validation_expiry_and_gone_endpoint(self):
        with self.assertRaises(ValueError) as refused:
            self.request(subscription={**self.subscription, 'keys': {}}, events=['needs_you'])
        self.assertPrivate(str(refused.exception))
        with self.assertRaises(ValueError):
            self.request(subscription=self.subscription, events=['message'])
        self.assertIsNone(self.stored())
        self.request(subscription=self.subscription, events=['needs_you'])
        agent = {'id': 'a', 'workspace': 'default', 'state': 'waiting', 'client': 'codex',
                 'remote_control': {'id': 's', 'on': True}, 'activity': {'since': 10}}
        monitor = self.monitor([agent])
        self.assertEqual(monitor.poll(), [])
        self.transport.return_value = httpx.Response(410)
        agent.update(state='needs_answer', prompts=[{'id': 'first', 'answered': True}])
        self.assertEqual(monitor.poll(), [])
        agent['prompts'].append({'id': 'second'})
        [notice] = monitor.poll()
        remote_push.deliver(notice)
        self.assertIsNone(self.stored())
        self.request(subscription=self.subscription, events=['finished'])
        remote_controllers.announced(now=time.time() + remote_controllers.EXPIRES_AFTER + 1)
        self.assertIsNone(self.stored())

    def test_worker_does_not_log_a_failing_services_url_or_keys(self):
        self.request(subscription=self.subscription, events=['needs_you'])
        agent = {'id': 'a', 'workspace': 'default', 'state': 'working', 'client': 'codex',
                 'remote_control': {'id': 's', 'on': True}, 'activity': {'since': 10}}
        self.monitor([agent])
        self.transport.side_effect = RuntimeError(str(self.subscription))

        async def run():
            task = asyncio.create_task(remote_push.run(0.02))
            try:
                self.assertTrue(await until(lambda: agents_live.live.called))
                agent.update(state='needs_answer', activity={'since': time.time()})
                self.assertTrue(await until(lambda: any('Could not deliver' in line for line in logs.output)))
            finally:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

        with self.assertLogs(level='INFO') as logs:
            asyncio.run(run())
        self.assertPrivate(str(logs.output))
