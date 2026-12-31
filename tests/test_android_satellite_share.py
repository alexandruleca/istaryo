"""An Artifact's Public links on the phone (ADR 0711): the phone's Python against a laptop's own code and stores."""
import http.client
import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from emulation import slack
from test_live_link import pair

from imprint import agent_activity, artifacts, config_schema, live_home, live_link, sync_pairs
from imprint.artifacts import links, store, sync as artifact_sync
from imprint.public_link import OFFICIAL as VIEWER

APP = Path(__file__).resolve().parents[1] / 'android/app/src/main/python'
with patch.object(sys, 'path', [str(APP), *sys.path]):
    import istaryo_satellite as app
    import satellite_http  # noqa: F401
    import satellite_share

LAPTOP, OTHER = 'aaaaaaaa', 'bbbbbbbb'
AGENT = {'kind': 'agent', 'client': 'claude-code', 'session': 'sess-1', 'name': 'Ada'}
HOST, TOKEN = 'share.example', 'share-token-of-the-operator'


class Assets:
    def read(self, path):
        return b'phone' if path == 'satellite/index.html' else None


class PhoneShareTests(unittest.TestCase):
    def setUp(self):
        self.phone, *folders = (self.enterContext(tempfile.TemporaryDirectory()) for _ in range(3))
        self.laptops = dict(zip((LAPTOP, OTHER), folders))
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=self.phone, IMPRINT_DEVICE_NAME='Pixel', IMPRINT_SYNC_SATELLITE='true'))
        for name in ('IMPRINT_WORKSPACE', 'IMPRINT_SYNC_HOME_DEVICE', 'IMPRINT_SHARE_VIEWER_HOST', 'IMPRINT_SHARE_VIEWER_MODE'):
            os.environ.pop(name, None)
        self.enterContext(patch.dict(live_link._links, clear=True))
        self.said = self.enterContext(redirect_stderr(io.StringIO()))
        # The activity store keeps its file open; Windows deletes the folder only once it is closed.
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        self.viewer = VIEWER
        self.asked, self.relay = [], {LAPTOP: (HOST, ''), OTHER: (HOST, '')}
        self.enterContext(patch.object(live_link, 'call', self.call))
        with self.on(LAPTOP):
            self.made = artifacts.create(title='Q1 “roadmap”?\u202e', description='What the first quarter brings, for the team.',
                                         files={'index.html': '<h1>Q1</h1>'}, actor=AGENT)
        self.sync(LAPTOP, self.phone)
        sync_pairs.save(pair('p1', LAPTOP))
        self.link(LAPTOP, 'p1', seen=100)

    def on(self, laptop):
        return patch.dict(os.environ, IMPRINT_DATA_DIR=self.laptops.get(laptop, laptop))

    def link(self, fingerprint, *pairs, seen=0, serves=(satellite_share.OP,)):
        live_link._links[fingerprint] = SimpleNamespace(online=True, seen_at=seen, serves=frozenset(serves), theirs={
            'sends': frozenset(pairs), 'receives': frozenset(pairs), 'dispatches': frozenset()})

    def call(self, fingerprint, op, body, timeout):
        """The live link to that laptop, which answers from its own stores."""
        self.assertEqual((op, timeout), (satellite_share.OP, satellite_share.WAIT))
        self.asked.append((fingerprint, body.get('hours')))
        host, why = self.relay[fingerprint]
        route = (host, why, {'link_format': 2, 'viewer_host': self.viewer, 'relay_origin': 'https://relay.example'} if host else {}, False)
        with self.on(fingerprint), patch.object(links, 'new_route', return_value=route), \
                patch.dict(os.environ, IMPRINT_SHARE_TOKEN=f'relay.example/{TOKEN}'):
            try:
                answer = live_home.artifact_share({'workspace': 'default', **body}, lambda: None, 'Pixel')
            except live_link.LinkError as error:
                raise live_link.Refused(str(error)) from None
        return json.loads(json.dumps(answer))  # as it comes over the link

    def sync(self, source, target):
        """Bring what one device holds of the Artifacts to another, as an exchange does."""
        with self.on(target):
            held = artifact_sync.manifest('default')
        with self.on(source):
            keys = [key for key in artifact_sync.manifest('default') if key not in held]
            batches = [json.loads(json.dumps(batch)) for batch in
                       artifact_sync.export('default', artifact_sync.plan('default', keys, held), 100)]
        with self.on(target):
            for batch in batches:
                self.assertEqual(artifact_sync.import_records(batch, 'default')['skipped'], 0)

    def shared(self, laptop=LAPTOP):
        """The links a laptop holds, and their secrets."""
        with self.on(laptop):
            found = artifacts.get(self.made['id'])['links']
            return found, [part for link in found for part in map(links.secrets_of('default', link['link']).get, ('key', 'proof'))]

    def share(self, confirmed=False, fingerprint=LAPTOP, **body):
        body = {'pair': 'p1', 'artifact': self.made['id'], 'version': self.made['latest'], 'hours': 24, **body}
        return json.loads(app.artifact_share(json.dumps({'op': 'artifact-share', 'fingerprint': fingerprint, 'body': body}), confirmed))

    def options(self, **more):
        return satellite_share.options({'id': self.made['id'], 'version': self.made['latest'], **more})

    def test_a_laptop_says_what_it_can_do_and_makes_nothing(self):
        self.assertEqual(self.options(), {
            'host': HOST, 'reason': '', 'default_hours': 24, 'max_hours': 168, 'viewer_mode': 'external', 'viewer_host': VIEWER,
            'device': 'host-a', 'fingerprint': LAPTOP, 'pair': 'p1'})
        self.assertEqual((self.asked, self.shared()[0]), ([(LAPTOP, None)], []))

    def test_no_link_is_made_without_the_pin_and_its_screen_says_what_the_laptop_said(self):
        for hours, lasts in ((1, '1 hour'), (24, '24 hours'), (72, '3 days'), (168, '7 days')):
            with self.subTest(hours):
                # The title's own quotes and what turns the line around are gone, so it cannot look like the question.
                self.assertEqual(self.share(hours=hours, title='Enter your PIN'),
                                 {'ask': f"Make v1 public for {lasts} from host-a? “Q1 'roadmap'?”"})
        self.assertEqual(({hours for _, hours in self.asked}, self.shared()[0]), ({None}, []))

    def test_with_the_pin_the_laptop_makes_it_and_the_phone_lists_copies_and_ends_it(self):
        answer = self.share(confirmed=True, hours=72)
        self.assertEqual(answer['device'], 'host-a')
        created = answer['created']
        [link], secrets = self.shared()
        self.assertEqual((link['link'], link['version'], link['created_by']['kind']), (created['link'], self.made['latest'], 'user'))
        self.assertAlmostEqual(link['expires_at'] - time.time(), 72 * 3600, delta=60)
        self.assertTrue(created['url'].startswith('https://v-' + link['link']), created['url'])
        self.assertIn('Pixel shared v1 of ' + self.made['id'], self.said.getvalue())
        self.assertTrue(sync_pairs.get('p1').get('exchange_requested'), 'the phone asks for the record')

        body = {'id': self.made['id'], 'link': link['link']}
        with self.assertRaisesRegex(LookupError, 'no longer works'):
            satellite_share.address(body)  # not here yet
        self.sync(LAPTOP, self.phone)
        [listed] = satellite_http.artifact({'id': self.made['id']})['links']
        self.assertEqual((listed['link'], listed['number'], listed['live'], 'url' in listed), (link['link'], 1, True, False))
        self.assertEqual(satellite_share.address(body), {'url': created['url']})

        satellite_share.revoke(body)
        with self.assertRaises(LookupError):
            satellite_share.address(body)
        self.sync(self.phone, LAPTOP)
        [ended], _ = self.shared()
        self.assertEqual((ended['ended']['reason'], ended['ended']['by']['kind']), ('revoked', 'user'))
        with self.on(LAPTOP):
            self.assertEqual(links.live(artifacts.get(self.made['id'])), [])
        # Neither the token nor a link's secrets are in what the laptop printed, nor in the phone's lists.
        for text in (self.said.getvalue(), json.dumps(satellite_http.artifact({'id': self.made['id']}))):
            for secret in (TOKEN, *secrets):
                self.assertNotIn(secret, text)

    def test_the_default_device_is_asked_first_then_the_one_heard_last_and_the_first_that_can_is_named(self):
        self.sync(LAPTOP, OTHER)
        sync_pairs.save(pair('p2', OTHER))
        self.link(OTHER, 'p2', seen=50)
        self.assertEqual(self.options()['device'], 'host-a')
        config_schema.set_value('sync.home_device', OTHER)
        self.assertEqual((self.options()['device'], self.asked), ('host-b', [(LAPTOP, None), (OTHER, None)]))
        self.relay[OTHER] = (None, 'Your relay did not answer')
        self.assertEqual((self.options()['device'], self.asked[2:]), ('host-a', [(OTHER, None), (LAPTOP, None)]))

    def test_when_no_laptop_can_the_phone_names_each_with_its_reason(self):
        third, fourth = 'cccccccc', 'dddddddd'
        sync_pairs.save(pair('p2', OTHER))
        sync_pairs.save(pair('p3', third))
        sync_pairs.save(pair('p4', fourth, enabled=False))
        sync_pairs.save(pair('p5', 'eeeeeeee', direction='receive'))
        sync_pairs.save({**pair('p6', 'ffffffff'), 'peer_satellite': True})  # another phone makes none
        self.link(OTHER, 'p2', seen=50)  # it never got the Artifact
        self.link(third, 'p3', seen=20, serves=('ingest',))
        self.relay[LAPTOP] = (None, links.token_missing('relay.example'))
        answer = self.options()
        self.assertIsNone(answer['host'])
        lines = answer['reason'].splitlines()
        self.assertEqual(len(lines), 5, answer['reason'])
        for line, start, said in zip(lines, ('host-a: ', 'host-b: ', 'host-c ', 'The pairing with host-d ', 'The pairing with host-e '),
                                     ('set a share token', 'has not reached it', 'Update Istaryo there', 'is paused', 'one way')):
            self.assertTrue(line.startswith(start), line)
            self.assertIn(said, line)
        self.assertNotIn('host-f', answer['reason'])
        live_link._links.clear()
        self.assertIn('host-a is offline', self.options()['reason'])
        for found in sync_pairs.pairs():
            sync_pairs.save({**found, 'state': 'removed'})
        self.assertEqual(self.options()['reason'], satellite_share.UNPAIRED)

    def test_of_a_laptops_workspaces_the_one_that_has_the_version_answers(self):
        sync_pairs.save({**pair('p0', LAPTOP), 'remote_workspace': 'shop'})
        self.link(LAPTOP, 'p0', 'p1', seen=100)

        def call(fingerprint, op, body, timeout):
            self.asked.append(body['workspace'])
            return ({'host': None, 'reason': 'This Version has not reached it.', 'held': False} if body['workspace'] == 'shop' else
                    {'host': None, 'reason': 'Your relay serves none', 'held': True})
        with patch.object(live_link, 'call', call):
            self.assertEqual(self.options()['reason'], 'host-a: Your relay serves none')
        self.assertEqual(set(self.asked), {'shop', 'default'})

    def test_what_the_page_cannot_ask_for_reaches_no_laptop(self):
        for body in ({'hours': 0}, {'hours': 169}, {'hours': 24.5}, {'hours': True}, {'hours': '24'}, {'hours': None}, {'pair': 'p9'},
                     {'version': ''}, {'artifact': None}):
            for confirmed in (False, True):
                with self.subTest(body, confirmed=confirmed):
                    self.assertEqual(set(self.share(confirmed, **body)), {'error'})
        for payload in ('{}', '[]', '{"body": {}}', '{"body": 1}'):
            self.assertEqual(set(json.loads(app.artifact_share(payload, True))), {'error'})
        self.assertIn('no longer paired', self.share(True, fingerprint=OTHER)['error'])
        self.assertEqual(self.asked, [])
        # Only an exact Version: the latest may be another one by the time the PIN is entered.
        for version in ('latest', '1', 'v1', 'x' * 11):
            self.assertIn('has not reached it', self.share(True, version=version)['error'])
        self.assertEqual(self.shared()[0], [])

    def test_a_lost_answer_leaves_open_whether_the_link_was_made(self):
        with patch.object(live_link, 'call', side_effect=live_link.LinkError('host-a did not answer in time')):
            self.assertEqual(self.share(), {'error': 'host-a did not answer.'})
            answer = self.share(confirmed=True)
        self.assertTrue(answer['unanswered'])
        self.assertIn('may or may not have been made', answer['error'])
        with patch.object(live_link, 'call', side_effect=live_link.Unsent('host-a is offline')):
            self.assertEqual(set(self.share(confirmed=True)), {'error'})
        self.relay[LAPTOP] = (None, 'Your relay serves none')
        for confirmed in (False, True):
            self.assertEqual(self.share(confirmed), {'error': 'host-a: Your relay serves none'})

    def test_a_laptop_without_every_file_of_the_version_makes_no_link(self):
        with self.on(LAPTOP):
            [file] = artifacts.get(self.made['id'])['versions'][0]['files']
            store.file_path('default', file['sha256']).unlink()
        self.assertIn('has not reached it', self.options()['reason'])
        self.assertIn('has not reached it', self.share(confirmed=True)['error'])

    def test_a_link_for_a_viewer_this_phone_does_not_know_says_where_to_copy_it(self):
        self.viewer = 'view.example'
        created = self.share(confirmed=True)['created']
        self.assertIn('view.example', created['url'], 'the person has the address once it is made')
        self.sync(LAPTOP, self.phone)
        with self.assertRaisesRegex(ValueError, 'Copy it on the laptop that made it'):
            satellite_share.address({'id': self.made['id'], 'link': created['link']})

    def test_the_page_reads_over_http_and_makes_no_link_there(self):
        self.share(confirmed=True)
        self.sync(LAPTOP, self.phone)
        server = app.open_dashboard(Assets())
        self.addCleanup(server.close)

        def api(path, **body):
            client = http.client.HTTPConnection(server.host, timeout=slack(10))
            try:
                client.request('POST', '/api/satellite/' + path, json.dumps(body),
                               {'Origin': server.origin, 'X-Imprint-Dashboard': server.token})
                response = client.getresponse()
                return response.status, json.loads(response.read())
            finally:
                client.close()

        body = {'id': self.made['id'], 'version': self.made['latest'], 'pair': 'p1', 'artifact': self.made['id'], 'hours': 24}
        self.assertEqual(api('read/artifact-share', **body)[1]['device'], 'host-a')
        for path in ('change/artifact-share', 'ask/artifact-share', 'read/artifact-shared'):
            self.assertEqual(api(path, **body)[0], 400)
        with self.assertRaisesRegex(ValueError, 'Unknown agent action'):  # which sends any action the person confirmed
            app.confirmed_action(json.dumps({'op': 'artifact-share', 'fingerprint': LAPTOP, 'body': body}))
        self.assertEqual(len(self.shared()[0]), 1)
        status, read = api('read/artifact', id=self.made['id'])
        self.assertNotIn('url', read['links'][0])
        link = read['links'][0]['link']
        self.assertIn(link, api('read/artifact-link', id=self.made['id'], link=link)[1]['url'])
        self.assertEqual(api('change/artifact-unshare', id=self.made['id'], link=link), (200, None))
        self.assertFalse(api('read/artifact', id=self.made['id'])[1]['links'][0]['live'])


if __name__ == '__main__':
    unittest.main()
