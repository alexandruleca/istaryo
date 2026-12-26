"""The external viewer boundary, including the historic client's event gate."""
import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

from imprint import artifacts, config, config_schema, person_link_name, sync_ws
from imprint.artifacts import links, share_provider, store, sync
from test_artifacts_links import LinksTestCase


class ExternalViewerTests(LinksTestCase):
    def setUp(self):
        super().setUp()
        config.register_workspace('peer')
        self.pair = sync_ws.Relay('wss', 'relay.example.com:8443')
        self.relays = self.enterContext(patch.object(links, '_relays', return_value=[self.pair]))
        self.health = {'public_links': 'malicious.example.com', 'public_links_api_version': 2,
                       'viewer_host': 'malicious.example.com', 'relay_origin': 'https://other.example.com'}
        self.reply = self.enterContext(patch('urllib.request.urlopen'))
        self.reply.return_value.__enter__.return_value.read.side_effect = lambda _: json.dumps(self.health).encode()

    def test_path_link_is_stable_across_sync_and_only_announces_the_public_preview(self):
        relay = sync_ws.Relay('wss', 'sync.quentistaryo.com')
        self.relays.return_value = [relay]
        self.health.update(public_links='quentistaryo.com', public_links_path_viewer=True)
        preview = {'title': 'Poftă & <salut>', 'description': 'Descriere scurtă'}
        made = links.create(self.state['id'], preview=preview)
        plain = links.create(self.state['id'])
        for item in (made, plain):
            data = links.secrets_of('default', item['link'])
            self.assertEqual(item['url'], f"https://quentistaryo.com/{item['link']}#{data['key']}")
            self.assertNotIn(data['proof'], item['url'])
            self.assertNotIn(data['key'], json.dumps(artifacts.get(self.state['id'])))
        records = [dict(e, type='event') for e in self.events()]
        event = next(e for e in records if e['kind'] == 'shared_path')
        self.assertEqual(sync.import_records(records, 'peer')['skipped'], 0)
        self.assertEqual({row['url'] for row in links.addresses(self.state['id'], workspace='peer')},
                         {made['url'], plain['url']})
        for change in [{'relay_origin': 'https://other.example.com'}, {'viewer_host': 'evil.com'},
                       {'link_format': 2}, {'host': 'other.example.com'}]:
            bad = dict(event, data={**event['data'], **change})
            self.assertEqual(sync.import_records([bad], 'peer')['skipped'], 1)
        for kind in ('shared', 'shared_external'):
            self.assertEqual(sync.import_records([dict(event, kind=kind)], 'peer')['skipped'], 1)

        async def announce():
            provider = share_provider.Provider(relay, 'quentistaryo.com', {})
            provider._ws = AsyncMock()

            def items():
                return {item['link']: item for item in links.answerable('default')}

            await provider.set_links(items())
            message = json.loads(provider._ws.send.call_args.args[0])
            self.assertEqual(message['previews'], {made['link']: {**preview, 'expires_at': int(made['expires_at'])}})
            self.assertNotIn(event['data']['key'], json.dumps(message))
            links.revoke(self.state['id'], made['link'])
            await provider.set_links(items())
            self.assertEqual(provider._ws.send.call_count, 2)
            self.assertEqual(json.loads(provider._ws.send.call_args.args[0]),
                             {'type': 'announce', 'proofs': [event['data']['proof']]})
        asyncio.run(announce())

    def test_a_link_name_goes_before_the_id_only_when_the_relay_says_its_viewer_reads_it(self):
        self.relays.return_value = [sync_ws.Relay('wss', 'sync.quentistaryo.com')]
        self.health.update(public_links='quentistaryo.com', public_links_path_viewer=True)
        part = f"ada-{person_link_name.choose('ada')['code']}"
        early = links.create(self.state['id'])
        self.assertEqual(urlsplit(early['url']).path, '/' + early['link'])
        self.health['public_links_named_paths'] = True
        _, _, route, reads_names = links.new_route(fresh=True)
        self.assertEqual((route['link_name'], reads_names), (part, True))
        preview = {'title': 'Plans', 'description': 'Summer'}
        made = links.create(self.state['id'], preview=preview)
        data = links.secrets_of('default', made['link'])
        self.assertEqual(made['url'], f"https://quentistaryo.com/{part}/{made['link']}#{data['key']}")
        plain = links.create(self.state['id'], named=False)
        self.assertEqual(urlsplit(plain['url']).path, '/' + plain['link'])
        config_schema.set_value('share.viewer_host', 'custom.example.com')
        self.assertNotIn('ada', links.create(self.state['id'])['url'])
        self.assertFalse(links.new_route()[3])
        config_schema.set_value('share.viewer_host', 'quentistaryo.com')
        person_link_name.choose('grace')
        shown = {row['link']: row['url'] for row in links.addresses(self.state['id'])}
        self.assertEqual((shown[made['link']], shown[early['link']]), (made['url'], early['url']), 'made links keep their address')

        records = [dict(e, type='event') for e in self.events()]
        event = next(e for e in records if e['kind'] == 'shared_named')
        self.assertEqual(sync.import_records(records, 'peer')['skipped'], 0)
        self.assertIn(made['url'], {row['url'] for row in links.addresses(self.state['id'], workspace='peer')})
        self.assertEqual(artifacts.get(self.state['id'], 'peer')['links'][1]['link_name'], part)
        without = {key: value for key, value in event['data'].items() if key != 'link_name'}
        for bad in (without, {**event['data'], 'link_format': 3}, {**event['data'], 'link_name': 'ada'},
                    {**event['data'], 'link_name': 'istaryo-abcdef'}, {**event['data'], 'link_name': '../x-abcdef'},
                    {**event['data'], 'relay_origin': 'https://other.example.com'}):
            self.assertEqual(sync.import_records([dict(event, data=bad)], 'peer')['skipped'], 1)
        # A release that knows no named links must not take one for a format it would write another address from.
        for kind in ('shared', 'shared_external', 'shared_path'):
            self.assertEqual(sync.import_records([dict(event, kind=kind)], 'peer')['skipped'], 1)

        async def announce():
            provider = share_provider.Provider(self.relays.return_value[0], 'quentistaryo.com', {})
            provider._ws = AsyncMock()
            await provider.set_links({item['link']: item for item in links.answerable('default')})
            sent = provider._ws.send.call_args.args[0]
            self.assertEqual(json.loads(sent)['previews'][made['link']]['title'], 'Plans')
            self.assertNotIn(part, sent)  # the relay learns no name
        asyncio.run(announce())

    def test_path_issuance_requires_both_the_official_pair_and_a_ready_relay(self):
        self.health.update(public_links='quentistaryo.com', public_links_path_viewer=True)
        self.assertIn('https://v-', links.create(self.state['id'])['url'])
        self.relays.return_value = [sync_ws.Relay('wss', 'sync.quentistaryo.com')]
        del self.health['public_links_path_viewer']
        old = links.create(self.state['id'])
        self.assertIn('https://v-', old['url'])
        self.health['public_links_path_viewer'] = True
        links.share_host(fresh=True)
        self.assertIn(old['url'], [row['url'] for row in links.addresses(self.state['id'])])
        config_schema.set_value('share.viewer_host', 'custom.example.com')
        self.assertIn('.custom.example.com/', links.create(self.state['id'])['url'])

    def test_address_vector(self):
        vector = json.loads((Path(__file__).parents[1] / 'cmd/share/testdata/viewer-vector.json').read_bytes())
        address = links.address('ignored.example', vector['id'], vector['key'], link_format=2,
                                viewer_host='quentistaryo.com', relay_origin='HTTPS://Sync.Quentistaryo.com:443/')
        self.assertEqual(address, f'https://v-{vector["id"]}-{vector["tag"]}.quentistaryo.com/'
                                  f'?r=https%3A%2F%2Fsync.quentistaryo.com#v=2&key={vector["key"]}')

    def test_relay_cannot_choose_viewer_and_paired_reader_cannot_downgrade(self):
        preview = {'title': 'Poftă & <salut>', 'description': 'Descriere scurtă'}
        made = links.create(self.state['id'], preview=preview)
        url = urlsplit(made['url'])
        self.assertTrue(url.hostname.endswith('.quentistaryo.com'))
        self.assertEqual(parse_qs(url.query), {'r':['https://relay.example.com:8443'], **{k:[v] for k,v in preview.items()}})
        self.assertTrue(url.fragment.startswith('v=2&key='))
        records = [dict(e, type='event') for e in self.events()]
        self.assertNotIn('shared', [r['kind'] for r in records])
        self.assertEqual(sync.import_records(records,'peer')['skipped'],0)
        self.assertEqual(links.addresses(self.state['id'],workspace='peer')[0]['url'],made['url'])
        state = artifacts.get(self.state['id'],'peer')
        self.assertEqual(state['links'][0]['link_format'],2)
        for field in ('key','proof'):
            self.assertNotIn(links.secrets_of('peer',made['link'])[field],json.dumps(state))
        event = next(e for e in records if e['kind']=='shared_external')
        for change in [{'relay_origin':'https://127.0.0.1'}, {'link_format':1}, {'viewer_host':'x@evil.com'},
                       {'preview':{'title':'\n','description':'hello'}}, {'relay_origin':'https://a.com/'},
                       {'key':'a'*43}]:
            bad = dict(event, data={**event['data'],**change})
            self.assertEqual(sync.import_records([bad],'peer')['skipped'],1)
        self.assertEqual(sync.import_records([dict(event,kind='shared')],'peer')['skipped'],1)
        self.relays.return_value = [sync_ws.Relay('wss','other.example.com'), self.pair]
        self.assertIn(made['link'],share_provider.wanted()[self.pair,'malicious.example.com'])
        self.relays.return_value = self.relays.return_value[:1]
        self.assertFalse(any(made['link'] in group for group in share_provider.wanted().values()))

    def test_upgrade_projects_viewer_links_a_legacy_reader_kept_unread(self):
        made = links.create(self.state['id'])
        records = [dict(e, type='event') for e in self.events()]
        sync.import_records(records, 'peer')
        with store.writing('peer') as conn:
            uid = store.uid_of(conn, self.state['id'])
            previous = store.state_of(conn, uid)
            previous['links'] = []
            conn.execute('UPDATE artifacts SET state = ? WHERE uid = ?', (json.dumps(previous), uid))
            conn.execute('PRAGMA user_version = 3')
        self.assertEqual(links.addresses(self.state['id'], workspace='peer')[0]['url'], made['url'])

    def test_legacy_relay_requires_explicit_choice(self):
        del self.health['public_links_api_version']
        with self.assertRaisesRegex(links.Unavailable,'upgrade'):
            links.create(self.state['id'])
        config_schema.set_value('share.viewer_mode','embedded')
        self.assertIn('.malicious.example.com/#',links.create(self.state['id'])['url'])

    def test_generic_link_has_no_preview_or_credential_in_query(self):
        made = links.create(self.state['id'])
        self.assertEqual(list(parse_qs(urlsplit(made['url']).query)),['r'])
        for host in ['x.local', 'localhost','127.0.0.1','a.com?','foo.com:65536','a.com/','a.b:01','a.home.arpa']:
            with self.assertRaises(ValueError):
                config_schema.set_value('share.viewer_host',host)
