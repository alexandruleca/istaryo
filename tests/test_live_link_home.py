"""A satellite and its home device over the loopback relay (ADR 0512)."""
import asyncio
import base64
import contextlib
import io
import json
import os
import threading
import time
from unittest.mock import patch

from imprint import artifacts, chat, chat_replies, chat_store, config, extractors, imprint_graph, live_home, live_link, person_notes, sync_pairs
from imprint.artifacts import links
from imprint.live_link import LinkError, Refused
from imprint.tasks import USER
from emulation import slack, until
from test_chat_stream import call_chunk, remote_provider, text_chunk
from test_live_link import A, B, LinkHarness, pair, scope
from test_source_snapshots import SourceFixture

TOKEN = 'ghp_' + 'a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8'
PHONE = scope(('p1', 'default', 'team'))
HOME = scope(('p1', 'team', 'default'))


class SatelliteTests(LinkHarness, SourceFixture):
    """Use the source fixture's disposable store and deterministic embeddings."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        config.register_workspace('team')
        self.enterContext(patch('imprint.embeddings.embed_query', return_value=[1., 0., 0.]))
        self.enterContext(patch.dict(os.environ, {'IMPRINT_SYNC_SATELLITE': 'false', 'IMPRINT_RECALL_LLM': '0',
                                                   'IMPRINT_SYNC_HOME_DEVICE': ''}))
        self.enterContext(patch.object(live_link, '_links', {}))
        self.enterContext(patch.object(live_link, '_loop', asyncio.get_running_loop()))
        sync_pairs.save(pair('p1', A, workspace='team'))

    async def satellite(self, *, old=False):
        phone = self.link(A, B, pairs=PHONE)
        home = self.link(B, A, pairs=HOME)
        with patch.dict(os.environ, {'IMPRINT_SYNC_SATELLITE': 'true'}):
            hello = phone._capabilities()
        self.assertEqual(hello, {'satellite': True})
        phone._capabilities = lambda: {**hello, 'future_key': ['ignored']}
        if old:
            home._capabilities = lambda: {}
        self.assertTrue(await until(lambda: phone.online and home.online), (phone.error, home.error))
        self.assertTrue(home.peer_satellite)
        self.assertFalse(home.serves)
        self.assertEqual(phone.serves, set() if old else set(live_link.HOME_OPS))
        live_link._links[B] = phone
        return phone, home

    def records(self):
        lines = (self.root / 'live-requests.jsonl').read_text(encoding='utf-8').splitlines()
        records = [json.loads(line) for line in lines]
        for record in records:
            self.assertEqual(record['remote_device'], 'device-a')
            self.assertEqual(record['workspace'], 'team')
            self.assertEqual(set(record), {'at', 'op', 'remote_device', 'workspace'})
        return [r['op'] for r in records]

    async def test_only_a_satellite_can_ask(self):
        a, b = await self.linked()
        for op in live_link.HOME_OPS:
            with self.assertRaisesRegex(Refused, 'Only a satellite'):
                await a.request(op, {'satellite': True})
        self.assertTrue(a.online and b.online)
        self.assertFalse((self.root / 'live-requests.jsonl').exists())

    async def test_older_device_refuses_each_unknown_op_and_stays_linked(self):
        phone, home = await self.satellite(old=True)
        with patch.dict(live_link.HANDLERS):
            for op in live_link.HOME_OPS:
                del live_link.HANDLERS[op]
                with self.assertRaisesRegex(Refused, f"unknown op '{op}'"):
                    await phone.request(op)
        self.assertTrue(phone.online and home.online)
        self.assertTrue((await phone.request('watch', {'on': True}))['watching'])
        self.assertEqual((await phone.request('live'))['agents'], [])
        self.assertEqual(self.relay.connections, 2)

    async def test_home_search_and_recall_read_only_the_shared_workspace(self):
        phone, home = await self.satellite()
        await asyncio.to_thread(self.store, 'The launch codename is Heron. ' + TOKEN, workspace='team')
        await asyncio.to_thread(self.store, 'The launch codename is Private.', workspace='default')
        for workspace, name in [('team', 'Heron'), ('default', 'Private')]:
            imprint_graph.add('launch', 'named', name, workspace=workspace)
        search = {'query': 'launch', 'limit': 1, 'project': 'project', 'remote_device': 'forged'}
        recall = {'question': 'Which launch?', 'plan': [{'tool': 'kg_query', 'args': {'subject': 'launch'}}]}
        result = await live_link.home_request('search', search)
        self.assertIn('[1] id:', result)
        self.assertIn('[REDACTED:', result)
        self.assertNotIn(TOKEN, result)
        facts = await live_link.home_request('recall', recall)
        self.assertIn('fact:', facts)
        for text in (result, facts):
            self.assertIn('Heron', text)
            self.assertNotIn('Private', text)
        self.assertEqual(self.records(), ['search', 'recall'])
        for op, args in [('search', search), ('recall', recall)]:
            with self.assertRaisesRegex(Refused, 'not shared'):
                await phone.request(op, {**args, 'workspace': 'default'})
        recall['plan'][0]['args']['workspace'] = 'default'
        self.assertIn('invalid plan', await live_link.home_request('recall', recall))
        self.assertTrue(home.online)

    def store_long(self, text, source, workspace):
        """One memory of ``text`` whole, not cut into the fixture's small chunks."""
        from imprint import vectorstore
        return vectorstore.replace_source(self.rows(text, source=source, size=8000), source, 'project', workspace)

    async def test_search_nodes_carry_a_redacted_snippet_and_opening_one_reads_it_alone(self):
        """ADR 0558: with ``nodes`` the search op answers memory nodes with a
        snippet cut from the redacted content; ``memory`` opens one node's
        content, redacted, from the shared workspace only."""
        phone, _ = await self.satellite()
        text = 'Intro words. ' * 60 + 'The launch codename is Heron, key ' + TOKEN + '. ' + 'Tail words. ' * 300
        await asyncio.to_thread(self.store_long, text, 'project/launch.md', 'team')
        await asyncio.to_thread(self.store_long, 'The launch codename is Private.', 'private/launch.md', 'default')
        found = await live_link.home_request('search', {'query': 'launch codename', 'nodes': True, 'limit': 5})
        self.assertEqual(set(found), {'nodes', 'notes'})
        self.assertEqual(len(found['nodes']), 1)
        node = found['nodes'][0]
        self.assertEqual(set(node), {'id', 'title', 'project', 'type', 'source', 'tags', 'time', 'snippet', 'score',
                                     'match'})
        self.assertEqual((node['project'], node['type'], node['source']), ('project', 'finding', 'project/launch.md'))
        self.assertEqual(set(node['tags']), {'lang', 'layer', 'kind', 'domain', 'topics'})
        self.assertIsInstance(node['time'], float)
        self.assertIn(node['match'], live_home.MATCHES)
        self.assertLessEqual(len(node['snippet']), live_home.SNIPPET + 2)
        self.assertIn('launch codename is Heron, key [REDACTED:', node['snippet'])
        self.assertTrue(node['snippet'].startswith('…') and node['snippet'].endswith('…'), node['snippet'])
        listed = json.dumps(found)
        for kept in (TOKEN, 'Private', 'Tail words. ' * 30, 'Intro words. ' * 30):
            self.assertNotIn(kept, listed)
        # Opened, the node's content alone, redacted whole.
        opened = await live_link.home_request('memory', {'id': node['id']})
        self.assertEqual(set(opened), {'id', 'title', 'project', 'type', 'source', 'tags', 'time', 'content', 'length',
                                       'truncated'})
        self.assertEqual((opened['id'], opened['source'], opened['truncated']), (node['id'], 'project/launch.md', False))
        self.assertIn('Tail words. ' * 30, opened['content'])
        self.assertIn('key [REDACTED:', opened['content'])
        self.assertNotIn(TOKEN, json.dumps(opened))
        self.assertEqual(opened['length'], len(opened['content']))
        with patch.object(live_home, 'MEMORY_CHARS', 100):
            cut = await live_link.home_request('memory', {'id': node['id']})
        self.assertEqual((len(cut['content']), cut['truncated'], cut['length']), (100, True, opened['length']))
        # Another workspace's memory, and ids that are not one.
        from imprint import vectorstore
        private = vectorstore.search('Private', workspace='default')[0]['id']
        for memory_id, refusal in ((private, 'not in the shared workspace'), ('', 'Invalid id'), ('x' * 200, 'Invalid id')):
            with self.assertRaisesRegex(Refused, refusal):
                await live_link.home_request('memory', {'id': memory_id})
        with self.assertRaisesRegex(Refused, 'not shared'):
            await phone.request('memory', {'id': private, 'workspace': 'default'})
        self.assertEqual(self.records(), ['search', 'memory', 'memory', 'memory', 'memory', 'memory'])

    def test_search_nodes_are_bounded_whatever_the_store_holds(self):
        """Every field is cut, at most SEARCH_NODES nodes, results below the
        relevance cut-off left out, and the answer within SEARCH_BOUND;
        nothing else of a result (its content, its path context) is sent."""
        huge = 'q' * 100_000
        rows = [{'id': f'm{i}', 'content': huge + ' launch ' + TOKEN + ' ' + huge, 'project': huge, 'type': huge,
                 'source': '/home/someone/' + huge, 'similarity': 0.9, 'match_type': 'odd', 'timestamp': 5.0 + i,
                 'tags': {'lang': huge, 'domain': [huge] * 50, 'topics': ['a', ''] * 50},
                 'path_context': {'local_source_path': '/home/someone/secret'}, 'source_hash': 'abc'}
                for i in range(30)]
        rows.insert(1, {'id': 'weak', 'content': 'launch', 'similarity': 0.1})
        with patch('imprint.cli_viz.search_nodes', return_value={'nodes': rows, 'notes': ['Semantic ' + huge]}) as ranked:
            answer = live_home.search_nodes('launch', {'workspace': 'team', 'limit': 30, 'project': 'p'})
        ranked.assert_called_once_with('launch', project='p', type_='', domain='', limit=30, mode='hybrid',
                                       workspace='team')
        nodes = answer['nodes']
        self.assertNotIn('weak', [node['id'] for node in nodes])
        self.assertLessEqual(len(nodes), live_home.SEARCH_NODES)
        first = nodes[0]
        self.assertEqual(first['id'], 'm0')
        self.assertIn('launch [REDACTED:', first['snippet'])
        self.assertEqual((first['match'], first['score'], first['time']), ('semantic', 0.9, 5.0))
        for key, limit in (('title', live_home.NODE_TITLE), ('project', live_home.NODE_NAME),
                           ('type', live_home.NODE_NAME), ('source', live_home.NODE_SOURCE)):
            self.assertLessEqual(len(first[key]), limit)
        self.assertLessEqual(len(first['snippet']), live_home.SNIPPET + 2)
        self.assertEqual(len(first['tags']['domain']), live_home.NODE_TAGS)
        self.assertLessEqual(max(len(tag) for tag in first['tags']['domain']), live_home.NODE_TAG)
        self.assertEqual(first['tags']['topics'], ['a'] * 5)
        self.assertLessEqual(len(answer['notes'][0]), 200)
        wire = json.dumps(answer)
        self.assertLessEqual(len(wire), live_home.SEARCH_BOUND)
        for kept in (TOKEN, '/home/someone/secret', 'path_context', 'source_hash', 'q' * 400):
            self.assertNotIn(kept, wire)
        # For a satellite whose own server writes the answer, more of the redacted content (ADR 0670).
        with patch('imprint.cli_viz.search_nodes', return_value={'nodes': rows, 'notes': []}):
            [longer, *_] = live_home.search_nodes('launch', {'workspace': 'team', 'limit': 30, 'content': 1200})['nodes']
        self.assertIn('launch [REDACTED:', longer['content'])
        self.assertTrue(1000 < len(longer['content']) <= 1200)
        # Past the bound, the lowest-ranked nodes go first.
        with patch('imprint.cli_viz.search_nodes', return_value={'nodes': rows, 'notes': []}), \
                patch.object(live_home, 'SEARCH_BOUND', 5000):
            bounded = live_home.search_nodes('launch', {'workspace': 'team', 'limit': 30})
        self.assertLessEqual(len(json.dumps(bounded)), 5000)
        self.assertEqual([node['id'] for node in bounded['nodes']], [node['id'] for node in nodes][:len(bounded['nodes'])])
        for body, refusal in (({'limit': 31}, 'Invalid limit'), ({'limit': True}, 'Invalid limit'),
                              ({'content': live_home.CONTENT + 1}, 'Invalid content'), ({'content': True}, 'Invalid content'),
                              ({'project': 7}, 'Invalid project'), ({'mode': 'fuzzy'}, 'Search mode')):
            with self.assertRaisesRegex(LinkError, refusal):
                live_home.search_nodes('launch', {'workspace': 'team', **body})

    async def test_recall_redacts_both_prompts_for_a_linked_turn(self):
        await self.satellite()
        imprint_graph.add('launch', 'named', 'Heron', workspace='team')
        plan = json.dumps({'steps': [{'tool': 'kg_query', 'args': {'subject': 'launch'}}]})
        with patch('imprint.recall.local_model', return_value=('local', '')), \
             patch('imprint.recall._generate', side_effect=[plan, 'Heron [1].']) as generate:
            answer = await live_link.home_request('recall', {'question': 'Which launch? ' + TOKEN})
        self.assertIn('Heron [1]', answer)
        self.assertEqual(generate.call_count, 2)
        for call in generate.call_args_list:
            self.assertNotIn(TOKEN, call.args[1])
            self.assertIn('[REDACTED:', call.args[1])

    async def test_capture_stores_text_file_and_fetched_url_only_in_the_paired_workspace(self):
        await self.satellite()
        url = 'https://example.test/guide'
        file = {'name': 'directions.txt', 'base64': base64.b64encode(b'Walk towards the gate.').decode()}
        with patch('imprint.extractors.url.fetch', return_value=[extractors.ExtractedDoc('Ride the blue tram.')]) as fetch:
            for body, expected in [({'text': 'Find the station. ' + TOKEN}, 'station'),
                                   ({'file': file}, 'gate'), ({'url': url}, 'tram')]:
                answer = await live_link.home_request('ingest', body)
                self.assertEqual((answer['status'], answer['workspace'], answer['chunks']), ('stored', 'team', 1))
                found = await live_link.home_request('search', {'query': expected, 'source': answer['source']})
                self.assertIn(expected, found)
                self.assertNotIn(TOKEN, found)
            fetch.assert_called_once_with(url)
        self.assertEqual(self.records().count('ingest'), 3)
        from imprint import vectorstore
        self.assertEqual(vectorstore.search('station', workspace='default'), [])
        with self.assertRaisesRegex(Refused, 'file name'):
            await live_link.home_request('ingest', {'file': {**file, 'name': '../secrets.txt'}})
        with patch('imprint.extractors.url.fetch') as fetch:
            for url in ('file:///etc/hosts', 'https://user:password@example.test/'):
                with self.assertRaisesRegex(Refused, 'HTTP'):
                    await live_link.home_request('ingest', {'url': url})
            fetch.assert_not_called()

    async def test_a_url_on_the_home_devices_networks_is_never_fetched(self):
        await self.satellite()
        with patch('imprint.vectorstore.replace_source') as store:
            for url in ('http://127.0.0.1:9/admin', 'http://169.254.169.254/latest/meta-data/'):
                with self.assertRaisesRegex(Refused, 'is not a public address'):
                    await live_link.home_request('ingest', {'url': url})
            store.assert_not_called()

    async def test_one_way_sharing_allows_reads_but_never_ingest(self):
        phone, home = await self.satellite()
        phone.set_scope(live_link.Scope((('p2', 'other'),), PHONE.receives, receive_only=PHONE.sends))
        home.set_scope(live_link.Scope(HOME.sends, (('p2', 'other'),)))
        self.assertTrue(await until(lambda: 'p2' in home.theirs['sends'] and 'p2' in phone.theirs['receives']))
        self.assertEqual(live_link.home_device('search'), B)
        self.assertIn('No relevant', await live_link.home_request('search', {'query': 'launch'}))
        with self.assertRaisesRegex(LinkError, 'No linked device'):
            await live_link.home_request('ingest', {'text': 'Not two-way.'})
        with self.assertRaisesRegex(Refused, 'two-way'):
            await phone.request('ingest', {'text': 'Not two-way.'})

    async def test_a_satellites_share_makes_one_link_in_the_shared_workspace_by_a_two_way_pair(self):
        """ADR 0711: the laptop makes the link, by its own relay, and its log names neither the link nor its key."""
        phone, _ = await self.satellite()
        made = {name: artifacts.create(title=name, description='One page to look at.', files={'index.html': name},
                                       workspace=name, actor=USER) for name in ('team', 'default')}
        ask = {name: {'artifact': state['id'], 'version': state['latest'], 'workspace': name} for name, state in made.items()}
        route = ('share.example', '', {'link_format': 2, 'viewer_host': 'view.example', 'relay_origin': 'https://relay.example'}, False)
        printed = self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        with patch.object(links, 'new_route', return_value=route):
            offer = await phone.request('artifact_share', ask['team'])
            self.assertEqual((offer['host'], offer['title'], offer['number']), ('share.example', 'team', 1))
            self.assertEqual(artifacts.get(made['team']['id'], 'team')['links'], [])
            sync_pairs.update('p1', exchange_requested=None)
            created = await phone.request('artifact_share', {**ask['team'], 'hours': 6, 'preview': {'title': 'x'}, 'named': True})
            [link] = artifacts.get(made['team']['id'], 'team')['links']
            self.assertEqual((link['link'], link['created_by']['kind']), (created['link'], 'user'))
            key = links.secrets_of('team', link['link'])['key']
            self.assertIn(key, created['url'])
            self.assertTrue(sync_pairs.get('p1')['exchange_requested'], 'the phone lists the link without waiting a minute')
            self.assertIn('device-a shared v1 of', printed.getvalue())
            for text in (printed.getvalue(), (self.root / 'live-requests.jsonl').read_text(encoding='utf-8')):
                self.assertNotIn(key, text)
                self.assertNotIn(link['link'], text)
            for body, why in ((ask['default'], 'not shared'), ({**ask['default'], 'workspace': 'team', 'hours': 6}, 'has not reached it'),
                              ({**ask['team'], 'hours': 169}, 'at most 168 hours'), ({**ask['team'], 'hours': True}, 'Invalid hours')):
                with self.subTest(body), self.assertRaisesRegex(Refused, why):
                    await phone.request('artifact_share', body)
            sync_pairs.save(pair('p1', A, workspace='team', direction='send'))
            for body in (ask['team'], {**ask['team'], 'hours': 6}):
                with self.assertRaisesRegex(Refused, 'needs an active two-way pair'):
                    await phone.request('artifact_share', body)
        self.assertEqual(len(artifacts.get(made['team']['id'], 'team')['links']), 1)
        self.assertEqual(artifacts.get(made['default']['id'], 'default')['links'], [])
        self.assertEqual(set(self.records()), {'artifact_share'})

    async def test_ingest_rechecks_the_two_way_pair_after_fetching(self):
        phone, home = await self.satellite()
        sync_pairs.update('p1', direction='send')
        with self.assertRaisesRegex(Refused, 'two-way'):
            await live_link.home_request('ingest', {'text': 'One way only.'})
        sync_pairs.update('p1', direction='both')

        def pause(url):
            sync_pairs.update('p1', enabled=False)
            return [extractors.ExtractedDoc('Fetched after a pause.')]

        with patch('imprint.extractors.url.fetch', side_effect=pause), patch('imprint.vectorstore.replace_source') as store:
            with self.assertRaisesRegex(Refused, 'two-way'):
                await live_link.home_request('ingest', {'url': 'https://example.test/'})
            store.assert_not_called()
        self.assertTrue(phone.online and home.online)

    async def test_note_suggestions_use_the_existing_redacted_prompts_without_editing_a_note(self):
        await self.satellite()
        text = 'Meet at the station on Tuesday for the last train, and bring all three tickets. ' + TOKEN

        def model(prompt, schema, limit):
            self.assertNotIn(TOKEN, prompt)
            self.assertIn('[REDACTED:', prompt)
            return {'title': 'Tuesday tickets', 'summary': 'Bring tickets.', 'text': prompt.split('NOTE:\n')[1]}

        with patch.object(person_notes, '_ask', side_effect=model), patch.object(person_notes, '_db') as db:
            for action, expected in [('title', 'Tuesday tickets'), ('summarize', 'Bring tickets.'), ('tidy', text)]:
                answer = await live_link.home_request('notes_assist', {'action': action, 'note': {'body': text}})
                self.assertEqual(answer, {'suggestion': expected})
            db.assert_not_called()
        self.assertEqual(self.records(), ['notes_assist'] * 3)

    async def test_summary_counts_the_shared_workspace_and_lists_its_newest_sources_redacted(self):
        """ADR 0557: counts and the ten newest sources, titles redacted and
        without the source's path, from the shared workspace alone."""
        from imprint import dashboard_summary
        dashboard_summary.reset()
        self.addCleanup(dashboard_summary.reset)
        phone, _ = await self.satellite()
        for i in range(10):
            await asyncio.to_thread(self.store, f'Filler memory number {i}.', source=f'project/file{i}.md',
                                    workspace='team')
        await asyncio.to_thread(self.store, 'A conversation.', source='/home/someone/chats/talk.jsonl', workspace='team')
        await asyncio.to_thread(self.store, 'Named after a key.', source=f'/home/someone/project/key {TOKEN}.md',
                                project='launch', workspace='team')
        await asyncio.to_thread(self.store, 'Private memory.', source='private/hidden.md', project='private',
                                workspace='default')
        titles = {'/home/someone/chats/talk.jsonl': 'Plan the launch ' + TOKEN + ' ' + 'x' * 500}
        self.assertEqual(live_link.home_pair('summary'), (B, 'p1'))
        with self.assertRaisesRegex(LinkError, 'pairing changed'):
            await asyncio.to_thread(live_link.home_call, 'summary', {}, device=B, pair_id='replaced')
        with patch.dict(os.environ, {'IMPRINT_DEVICE_NAME': 'Studio PC'}), \
                patch('imprint.source_snapshots.conversation_titles', return_value=titles):
            answer = await asyncio.to_thread(live_link.home_call, 'summary', {}, device=B, pair_id='p1')
        self.assertEqual(set(answer), {'device', 'built_at', 'stale', 'total', 'added_7d', 'project_count', 'source_count',
                                       'topic_count', 'lang_count', 'timeline', 'recent'})
        self.assertEqual(answer['device'], 'Studio PC')
        self.assertEqual((answer['total'], answer['source_count'], answer['added_7d']), (12, 12, 12))
        self.assertEqual(answer['project_count'], 2)
        self.assertEqual(sum(month['count'] for month in answer['timeline']), 12)
        self.assertIsInstance(answer['built_at'], float)
        recent = answer['recent']
        self.assertEqual(len(recent), live_home.SUMMARY_RECENT)
        for row in recent:
            self.assertEqual(set(row), {'title', 'project', 'kind', 'time', 'memories'})
        newest, talk = recent[0], recent[1]
        self.assertEqual((newest['project'], newest['kind'], newest['memories']), ('launch', 'document', 1))
        self.assertTrue(newest['title'].startswith('key [REDACTED:'), newest['title'])
        self.assertEqual(talk['kind'], 'conversation')
        self.assertTrue(talk['title'].startswith('Plan the launch [REDACTED:'), talk['title'])
        self.assertLessEqual(len(talk['title']), live_home.SUMMARY_TITLE)
        wire = json.dumps(answer)
        for kept in (TOKEN, '/home/someone', 'Private', 'private', 'x' * 200, 'file0.md', 'file1.md'):
            self.assertNotIn(kept, wire)
        self.assertEqual(self.records(), ['summary'])
        # The Home page still lists its six.
        self.assertEqual(len(dashboard_summary.get('team')['recent']), dashboard_summary.RECENT_SOURCES)
        with self.assertRaisesRegex(Refused, 'not shared'):
            await phone.request('summary', {'workspace': 'default'})

    def test_a_summary_answer_is_bounded_whatever_the_snapshot_holds(self):
        """Each field is cut, the lists capped, and the whole answer stays
        within SUMMARY_BOUND, far under a frame; nothing else of the
        snapshot (its lists, its errors, a source's path) is sent."""
        huge = 'y' * 100_000
        snapshot = {'workspace': 'team', 'built_at': 1.5, 'age': 3, 'stale': True, 'refreshing': True,
                    'refresh_error': 'Qdrant at /home/someone failed', 'total': 7, 'added_7d': -3, 'project_count': '9',
                    'source_count': 4, 'topic_count': 2, 'lang_count': 1, 'tag_pending': 5,
                    'projects': [['secret-project', 7]], 'topics': [['private-topic', 2]], 'langs': [['python', 1]],
                    'timeline': [{'month': f'2026-{i:02}-01', 'count': i} for i in range(1, 100)],
                    'recent': [{'source': f'/home/someone/{huge}/{i}.md', 'project': huge, 'type': 'finding',
                                'timestamp': 10.0 + i, 'memories': 2, 'title': ''} for i in range(50)]}
        with patch('imprint.dashboard_summary.get', return_value=snapshot) as get:
            answer = live_home.summary({'workspace': 'team'})
        get.assert_called_once_with('team', recent=live_home.SUMMARY_RECENT)
        self.assertEqual((answer['total'], answer['added_7d'], answer['project_count']), (7, 0, 0))
        self.assertTrue(answer['stale'])
        self.assertEqual(len(answer['timeline']), 12)
        self.assertEqual(answer['timeline'][0], {'month': '2026-01', 'count': 1})
        self.assertEqual(len(answer['recent']), live_home.SUMMARY_RECENT)
        self.assertEqual(answer['recent'][0], {'title': '0.md', 'project': 'y' * (live_home.SUMMARY_NAME - 1) + '…',
                                               'kind': 'document', 'time': 10.0, 'memories': 2})
        wire = json.dumps(answer)
        self.assertLessEqual(len(wire), live_home.SUMMARY_BOUND)
        self.assertLess(live_home.SUMMARY_BOUND, live_link.FRAME_LIMIT // 100)
        for kept in ('/home/someone', 'secret-project', 'private-topic', 'python', 'refresh_error', 'tag_pending'):
            self.assertNotIn(kept, wire)
        # Past the bound, the oldest sources go first.
        with patch('imprint.dashboard_summary.get', return_value=snapshot), patch.object(live_home, 'SUMMARY_BOUND', 2000):
            bounded = live_home.summary({'workspace': 'team'})
        self.assertLessEqual(len(json.dumps(bounded)), 2000)
        self.assertEqual(bounded['recent'], answer['recent'][:len(bounded['recent'])])
        self.assertLess(len(bounded['recent']), live_home.SUMMARY_RECENT)

    async def test_the_phone_sees_each_tool_call_and_how_it_ended_but_never_its_result(self):
        phone, home = await self.satellite()
        frames = self.spy(phone)
        result = 'memory quote: the launch moved to Friday'
        long = 'launch plan ' + TOKEN + ' ' + 'word ' * 60

        def reply(prior, message, **kwargs):
            yield {'type': 'tool_call', 'name': 'search', 'args': {'query': long, 'limit': 5, 'project': 'secret-project'}}
            yield {'type': 'tool_result', 'name': 'search', 'result': result}
            yield {'type': 'tool_call', 'name': 'get_memory', 'args': {'memory_id': 'abc123'}}
            yield {'type': 'tool_result', 'name': 'get_memory', 'result': '[tool error] Unknown memory abc123'}
            yield {'type': 'tool_call', 'name': 'edit_file', 'args': {'path': 'notes/plan.md', 'old_string': 'a\nb',
                                                                      'new_string': 'a\nb\nc'}}
            yield {'type': 'tool_result', 'name': 'edit_file', 'result': 'Edited notes/plan.md'}
            yield {'type': 'tool_call', 'name': 'status', 'args': {}}
            yield {'type': 'token', 'text': 'Friday.'}

        with patch.object(chat, 'stream_reply', side_effect=reply):
            parts = [part async for part in live_link.home_chat({'message': 'When?', 'history': []})]
        summary = parts[0]['summary']
        self.assertEqual(parts[0], {'type': 'tool_call', 'name': 'search', 'summary': summary})
        self.assertLessEqual(len(summary), live_home.TOOL_SUMMARY)
        self.assertTrue(summary.startswith('launch plan [REDACTED:'), summary)
        self.assertTrue(summary.endswith('…'), summary)
        self.assertEqual(parts[1:], [
            {'type': 'tool_done', 'name': 'search', 'failed': False},
            {'type': 'tool_call', 'name': 'get_memory', 'summary': 'abc123'},
            {'type': 'tool_done', 'name': 'get_memory', 'failed': True},
            {'type': 'tool_call', 'name': 'edit_file', 'summary': 'notes/plan.md', 'added': 3, 'removed': 2},
            {'type': 'tool_done', 'name': 'edit_file', 'failed': False},
            {'type': 'tool_call', 'name': 'status', 'summary': ''},
            {'type': 'token', 'text': 'Friday.'}])
        # What crossed the relay to the phone: no result, no secret, no argument past the one shown.
        wire = json.dumps([frame for _, frame in frames])
        for kept in (result, 'Unknown memory', 'Edited notes', TOKEN, 'secret-project', 'word ' * 30):
            self.assertNotIn(kept, wire)
        self.assertIn('launch plan [REDACTED:', wire)

    def test_a_summary_is_redacted_before_it_is_cut(self):
        # Cut first, the token would lose the end its pattern needs and pass in part.
        summary = live_home._summary({'query': 'x' * 100 + ' ' + TOKEN})
        self.assertNotIn(TOKEN[:12], summary)
        self.assertLessEqual(len(summary), live_home.TOOL_SUMMARY)
        self.assertEqual(live_home._summary({'command': 'npm\n  test', 'id': 'ignored'}), 'npm test')
        self.assertEqual(live_home._summary({'message': 4}), '4')
        self.assertEqual(live_home._summary({'limit': 5, 'flag': True}), '')
        self.assertEqual(live_home._summary('not a dict'), '')
        self.assertEqual(live_home._changed('write', {'path': 'a.md', 'content': 'one\ntwo'}), {'added': 2})
        self.assertEqual(live_home._changed('apply_patch', {'input': '*** Begin Patch\n+new\n-old\n-older'}),
                         {'added': 1, 'removed': 2})
        self.assertEqual(live_home._changed('multi_edit', {'edits': [{'old_string': 'a', 'new_string': 'b\nc'}]}),
                         {'added': 2, 'removed': 1})
        self.assertEqual(live_home._changed('store', {'content': 'a memory'}), {})

    async def test_chat_streams_beyond_ten_seconds_while_live_still_answers(self):
        phone, home = await self.satellite()
        frames = self.spy(phone)

        def reply(prior, message, *, workspace, cancel_event, **kwargs):
            yield {'type': 'token', 'text': workspace}
            for word in ('second', 'last'):
                if cancel_event.wait(5.1):
                    return
                yield {'type': 'token', 'text': word}

        with patch.object(chat, 'stream_reply', side_effect=reply):
            began = time.monotonic()
            async with contextlib.aclosing(live_link.home_chat({'message': 'Hello'})) as parts:
                self.assertEqual((await anext(parts))['text'], 'team')
                self.assertEqual(len(home._streams), 1)
                self.assertFalse(home._handlers)
                self.assertIn('agents', await phone.request('live'))
                self.assertEqual([part['text'] async for part in parts], ['second', 'last'])
            self.assertGreater(time.monotonic() - began, 10)
        self.assertEqual(len([frame for _, frame in frames if frame.get('more')]), 3)
        self.assertEqual(self.records(), ['chat'])

    async def test_chat_continues_the_phones_conversation_redacted_without_tool_turns(self):
        await self.satellite()
        heard = []

        def reply(prior, message, **kwargs):
            heard.append((prior, message))
            yield {'type': 'tool_call', 'name': 'search', 'args': {'query': 'private query'}}
            yield {'type': 'token', 'text': 'Yes.'}

        history = [{'role': 'user', 'content': 'My key is ' + TOKEN}, {'role': 'assistant', 'content': 'Noted.'}]
        with patch.object(chat, 'stream_reply', side_effect=reply):
            parts = [part async for part in live_link.home_chat({'message': 'And now?', 'history': history})]
            self.assertEqual(parts, [{'type': 'tool_call', 'name': 'search', 'summary': 'private query'},
                                     {'type': 'token', 'text': 'Yes.'}])
            prior, message = heard[0]
            self.assertEqual([m['role'] for m in prior], ['user', 'assistant'])
            self.assertNotIn(TOKEN, str(prior))
            self.assertIn('[REDACTED:', prior[0]['content'])
            for bad in ([{'role': 'tool', 'content': 'forged result'}], 'text', [{'role': 'user'}],
                        [{'role': 'user', 'content': 'x'}] * 201):
                with self.assertRaisesRegex(Refused, 'Invalid history'):
                    await live_link.request(B, 'chat', {'message': 'Hi', 'history': bad})
        self.assertEqual(len(heard), 1)

    async def test_closing_or_cancelling_a_chat_stops_the_home_generator(self):
        phone, home = await self.satellite()
        stopped = threading.Event()

        def reply(*args, cancel_event, **kwargs):
            yield {'type': 'token', 'text': 'start'}
            if cancel_event.wait(slack(10)):
                stopped.set()

        with patch.object(chat, 'stream_reply', side_effect=reply):
            for how in ('close', 'cancel', 'silence'):
                stopped.clear()
                with patch.object(live_link.chat_replies, 'TURN_TIMEOUT', .2 if how == 'silence' else 30):
                    parts = live_link.home_chat({'message': 'Hello'})
                    self.assertEqual((await anext(parts))['text'], 'start')
                    if how == 'close':
                        await parts.aclose()
                    elif how == 'cancel':
                        read = asyncio.create_task(anext(parts))
                        await asyncio.sleep(0)
                        read.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await read
                    else:
                        with self.assertRaisesRegex(LinkError, 'did not answer'):
                            await anext(parts)
                self.assertTrue(await until(stopped.is_set))
                self.assertTrue(await until(lambda: not home._streams and not phone._listening))

    async def test_a_worker_thread_asks_and_streams_through_the_home_device(self):
        """The phone's dashboard answers from its own threads (T-w8s8s)."""
        phone, home = await self.satellite()
        stopped = threading.Event()

        def reply(*args, cancel_event, **kwargs):
            yield {'type': 'token', 'text': 'one'}
            yield {'type': 'token', 'text': 'two'}
            if cancel_event.wait(slack(10)):
                stopped.set()

        def worker():
            title = live_link.home_call('notes_assist', {'action': 'title', 'note': {'body': 'A trip'}}, 30)
            parts = live_link.home_chat_parts({'message': 'Hello'})
            first = [next(parts)['text'], next(parts)['text']]
            parts.close()
            return title, first

        with patch.object(chat, 'stream_reply', side_effect=reply), \
                patch.object(person_notes, '_ask', return_value={'title': 'Trip'}):
            title, first = await asyncio.to_thread(worker)
        self.assertEqual((title, first), ({'suggestion': 'Trip'}, ['one', 'two']))
        self.assertTrue(await until(stopped.is_set))
        self.assertTrue(await until(lambda: not home._streams and not phone._listening))
        self.assertEqual(self.records(), ['notes_assist', 'chat'])
        with patch.object(live_link, '_loop', None):
            with self.assertRaisesRegex(LinkError, 'No live links'):
                live_link.home_call('search', {'query': 'x'})
            with self.assertRaisesRegex(LinkError, 'No live links'):
                next(live_link.home_chat_parts({'message': 'x'}))

    async def test_chat_uses_the_home_model_and_never_acts_outside_the_read_tools(self):
        await self.satellite()
        client, patches = remote_provider([call_chunk(0, 'take_note', '{"text":"save me","title":"x"}', id='a')],
                                          [text_chunk('One '), text_chunk('answer.')])
        for item in patches:
            self.enterContext(item)
        with patch.object(person_notes, 'create') as save:
            parts = [part async for part in live_link.home_chat({'message': 'Hi ' + TOKEN})]
            save.assert_not_called()
        self.assertEqual(''.join(p['text'] for p in parts if p['type'] == 'token'), 'One answer.')
        requests = client.chat.completions.create.call_args_list
        self.assertEqual(len(requests), 2)
        self.assertNotIn(TOKEN, str(requests))
        self.assertIn('[REDACTED:', str(requests))
        self.assertIn('unavailable over the live link', str(requests[1]))
        self.assertEqual({tool['function']['name'] for tool in requests[0].kwargs['tools']}, chat._LINKED_READS | {'workspace_copy'})

    async def test_chat_from_a_phone_prepares_a_copy_in_its_own_workspace_only(self):
        """ADR 0678: it changes nothing until the person approves the list in Needs you."""
        await self.satellite()
        asked = '{"action":"find","subject":"payment gateway","workspace":"elsewhere"}'
        client, patches = remote_provider([call_chunk(0, 'workspace_copy', asked, id='a')], [text_chunk('Look in Needs you.')])
        for item in patches:
            self.enterContext(item)
        with patch('imprint.workspace_copy_tool.answer', return_value='W-1: what fits') as answer:
            parts = [part async for part in live_link.home_chat({'message': 'Make a workspace about the payment gateway'})]
        answer.assert_called_once_with(action='find', subject='payment gateway', told=False, workspace='team')
        self.assertEqual(''.join(p['text'] for p in parts if p['type'] == 'token'), 'Look in Needs you.')
        self.assertIn('approves it there', str(client.chat.completions.create.call_args_list[0]))

    async def test_home_choice_respects_capability_seen_time_and_the_setting_without_retry(self):
        phone, home = await self.satellite()
        other = 'cccccccc'
        second = self.link(A, other, pairs=PHONE, secret='3a' * 32)
        second._capabilities = phone._capabilities
        laptop = self.link(other, A, pairs=HOME, secret='3a' * 32)
        laptop._capabilities = lambda: {'serves': ['ingest']}
        self.assertTrue(await until(lambda: second.online and laptop.online))
        live_link._links[other] = second
        second.seen_at = phone.seen_at + 1
        self.assertEqual(live_link.home_device('ingest'), other)
        self.assertEqual(live_link.home_device('search'), B)
        os.environ['IMPRINT_SYNC_HOME_DEVICE'] = B
        self.assertEqual(live_link.home_device('ingest'), B)
        first_frames, second_frames = self.spy(home), self.spy(laptop)
        # Losing the first answer must never trigger a second write.
        with patch('imprint.live_home.ingest', side_effect=LinkError('lost answer')):
            with self.assertRaisesRegex(Refused, 'lost answer'):
                await live_link.home_request('ingest', {'text': 'Only sent once.'})
        self.assertEqual([frame['op'] for _, frame in first_frames], ['ingest'])
        self.assertFalse(second_frames)
        phone.set_scope(live_link.Scope())
        self.assertEqual(live_link.home_device('ingest'), other)
        with self.assertRaisesRegex(LinkError, 'No linked device'):
            await live_link.home_request('search', {'query': 'launch'})

    async def test_a_queued_result_and_the_next_chat_part_are_refused_after_a_pause(self):
        phone, home = await self.satellite()
        frames = self.spy(phone)
        queued = asyncio.Event()
        send = home._send_scoped

        async def sending(*args):
            queued.set()
            return await send(*args)

        home._send_scoped = sending
        with patch('imprint.live_home.search', return_value='private result'):
            async with home._send_lock:
                result = asyncio.create_task(live_link.home_request('search', {'query': 'launch'}))
                await asyncio.wait_for(queued.wait(), slack(5))
                home.set_scope(live_link.Scope())
            with self.assertRaisesRegex(Refused, 'not shared'):
                await result
        home.set_scope(HOME)
        self.assertTrue(await until(lambda: phone.received == {'team'}))
        proceed, stopped = threading.Event(), threading.Event()

        def reply(*args, cancel_event, **kwargs):
            yield {'type': 'token', 'text': 'first'}
            proceed.wait(slack(5))
            yield {'type': 'token', 'text': 'private result'}
            if cancel_event.wait(slack(5)):
                stopped.set()

        with patch.object(chat, 'stream_reply', side_effect=reply):
            parts = live_link.home_chat({'message': 'Hello'})
            self.assertEqual((await anext(parts))['text'], 'first')
            queued.clear()
            async with home._send_lock:
                proceed.set()
                await asyncio.wait_for(queued.wait(), slack(5))
                phone.set_scope(live_link.Scope())
                self.assertTrue(await until(lambda: not home.workspaces))
            with self.assertRaisesRegex(Refused, 'not shared'):
                await anext(parts)
            self.assertTrue(await until(stopped.is_set))
        self.assertNotIn('private result', str(frames))

    async def test_chat_first_part_is_timed_and_large_unicode_deltas_fit_the_wire(self):
        phone, home = await self.satellite()
        stopped = threading.Event()

        def silent(*args, cancel_event, **kwargs):
            if cancel_event.wait(slack(5)):
                stopped.set()
            return iter(())

        with patch.object(chat, 'stream_reply', side_effect=silent):
            with self.assertRaisesRegex(LinkError, 'did not answer'):
                await anext(phone.chat({'message': 'Hello'}, timeout=slack(.3)))
            self.assertTrue(await until(stopped.is_set))
        frames = self.spy(phone)
        text = '🪐' * 1500
        with patch.object(live_link, 'FRAME_LIMIT', 4096), \
             patch.object(chat, 'stream_reply', return_value=iter([{'type': 'token', 'text': text}])):
            parts = [piece async for piece in live_link.home_chat({'message': 'Hello'})]
        self.assertGreater(len(parts), 1)
        self.assertEqual(''.join(p['text'] for p in parts), text)
        self.assertTrue(all(len(live_link._compact(m)) <= 4096 for _, m in frames))
        self.assertTrue(home.online)

    async def test_a_queued_chat_send_keeps_its_first_part_deadline(self):
        phone, home = await self.satellite()
        async with phone._send_lock:
            with self.assertRaisesRegex(LinkError, 'did not answer'):
                await asyncio.wait_for(anext(phone.chat({'message': 'Hello'}, timeout=.1)), slack(2))
        self.assertFalse(home._streams)

    async def test_two_streams_leave_the_regular_slots_free_and_a_drop_stops_them(self):
        phone, home = await self.satellite()
        stopped = threading.Event()

        def reply(*args, cancel_event, **kwargs):
            yield {'type': 'token', 'text': 'start'}
            if cancel_event.wait(slack(10)):
                stopped.set()

        with patch.object(chat, 'stream_reply', side_effect=reply):
            first, second = (phone.chat({'message': 'Hello'}) for _ in range(2))
            self.assertEqual((await anext(first))['type'], 'token')
            self.assertEqual((await anext(second))['type'], 'analysis')
            self.assertEqual(len(home._streams), 2)
            self.assertFalse(home._handlers)
            frames = self.spy(phone)
            await phone._send({'id': 'third', 'op': 'chat', 'body': {'message': 'again'}})
            self.assertTrue(await until(lambda: any(m.get('error') == 'busy' for _, m in frames)))
            self.assertIn('agents', await phone.request('live'))
            await self.relay.drop()
            for parts in (first, second):
                with self.assertRaisesRegex(LinkError, 'closed'):
                    await anext(parts)
            self.assertTrue(await until(stopped.is_set))
            self.assertTrue(await until(lambda: not home._streams))

    def chat_store(self):
        """Chat's store pools a connection per workspace: open this test's own."""
        chat_store._close_all()
        self.addCleanup(chat_store._close_all)

    async def test_chat_uploads_cross_the_link_only_on_chat_and_stay_in_the_paired_workspace(self):
        from test_chat_attachments import picture, upload
        from websockets.asyncio.server import serve
        self.chat_store()
        # Match the paired Go relay, rather than websockets' 1 MiB default.
        async with serve(self.relay.handler, '127.0.0.1', 0, max_size=80 << 20) as server:
            self.endpoint = f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}'
            phone, home = await self.satellite()
            image = upload('tablet.png', picture().ljust(1536 << 10, b'0'), 'image/png')
            self.assertEqual(len(image['data']), 2 << 20)
            body = {'chat': '', 'message': '', 'attachments': [
                image, image, image, image, image, upload('note.txt', TOKEN.encode())]}
            self.assertGreater(len(live_link._compact(body)), 8 << 20)
            with self.assertRaises(live_link.FrameTooLarge):
                await phone.request('ingest', body)
            with self.assertRaises(live_link.FrameTooLarge):
                await phone.request('chat', {'message': image['data'] * 3})
            with patch.object(chat, '_is_remote_provider', return_value=False):
                with self.assertRaisesRegex(Refused, "local model can't read images"):
                    await phone.request('chat', {'message': '', 'chat': '', 'attachments': [image]})
            self.assertFalse(chat_store.list_sessions('team'))
            client, patches = remote_provider([text_chunk('Done.')], [text_chunk('Phone.')])
            for item in patches:
                self.enterContext(item)
            self.enterContext(patch.object(chat, '_remote_limits', return_value=(64000, 1024)))
            parts = [part async for part in live_link.home_chat(body)]
            self.assertEqual(parts[-1], {'type': 'token', 'text': 'Done.'})
            sid = parts[0]['id']
            self.assertIsNone(chat_store.get_session(sid, 'default'))
            user = chat_store.get_messages(sid, 'team')[0]
            self.assertEqual(user['content'], '')
            self.assertEqual(len(user['attachments']), 6)
            opened = await live_link.home_request('chat_open', {'chat': sid})
            self.assertEqual(opened['messages'][0]['attachments'], user['attachments'])
            self.assertNotIn('base64', str(opened))
            content = client.chat.completions.create.call_args.kwargs['messages'][-1]['content']
            self.assertEqual(len(content), 6)
            self.assertNotIn(TOKEN, content[0]['text'])
            self.assertIn('[REDACTED:', content[0]['text'])
            self.assertTrue(content[1]['image_url']['url'].endswith(image['data']))
            # A conversation kept on the phone gets the same processing without a new session.
            await phone.request('chat', {'message': 'Look', 'history': [], 'attachments': [image]})
            self.assertEqual(len(chat_store.list_sessions('team')), 1)
            self.assertTrue(phone.online and home.online)

    def _session(self, workspace, first, reply='Noted.', tool=None):
        sid = chat_store.create_session(workspace)
        chat_store.append_message(sid, 'user', first, workspace=workspace)
        if tool:
            chat_store.append_message(sid, 'tool', tool, tool_name='search', workspace=workspace)
        chat_store.append_message(sid, 'assistant', reply, workspace=workspace)
        return sid

    async def test_chats_and_chat_open_read_only_the_shared_workspace(self):
        await self.satellite()
        self.chat_store()
        older = self._session('team', 'Older launch ' + TOKEN, tool='memory quote ' + TOKEN)
        newer = self._session('team', 'Newer launch')
        chat_store.create_session('team')  # empty: not listed
        foreign = self._session('default', 'Private launch')
        listed = await live_link.home_request('chats', {})
        self.assertEqual([row['id'] for row in listed['chats']], [newer, older])
        self.assertNotIn(TOKEN, listed['chats'][1]['title'])
        self.assertIn('[REDACTED:', listed['chats'][1]['title'])
        opened = await live_link.home_request('chat_open', {'chat': older})
        self.assertEqual([m['role'] for m in opened['messages']], ['user', 'tool', 'assistant'])
        self.assertNotIn(TOKEN, opened['messages'][0]['content'])
        self.assertIn('[REDACTED:', opened['messages'][0]['content'])
        self.assertEqual(opened['messages'][1], {'role': 'tool', 'name': 'search', 'summary': '', 'failed': False})
        self.assertNotIn('memory quote', json.dumps(opened))
        with self.assertRaisesRegex(Refused, 'not on this device'):
            await live_link.home_request('chat_open', {'chat': foreign})
        with self.assertRaisesRegex(Refused, 'Invalid chat'):
            await live_link.home_request('chat_open', {'chat': 'not-a-chat'})
        self.assertEqual(self.records(), ['chats', 'chat_open', 'chat_open', 'chat_open'])

    async def test_chat_open_keeps_tool_calls_in_order_reduced_and_within_the_frame_bound(self):
        await self.satellite()
        self.chat_store()
        sid = chat_store.create_session('team')
        for role, content in (('user', 'Older question'), ('assistant', 'Older answer'), ('user', 'When is the launch?')):
            chat_store.append_message(sid, role, content, workspace='team')
        chat_store.append_message(sid, 'tool', 'memory quote: Friday', tool_name='search',
                                  tool_args={'query': 'launch ' + TOKEN + ' ' + 'x' * 200_000}, workspace='team')
        chat_store.append_message(sid, 'tool', '[tool error] Unknown memory', tool_name='get_memory',
                                  tool_args={'memory_id': 'm1'}, workspace='team')
        # Its own words say that nothing came of it, with no error in front.
        chat_store.append_message(sid, 'tool', 'No chunks found for: plan.md', tool_name='file_chunks',
                                  tool_args={'source': 'plan.md'}, workspace='team')
        chat_store.append_message(sid, 'assistant', 'Friday.', workspace='team')
        opened = await live_link.home_request('chat_open', {'chat': sid})
        rows = opened['messages']
        self.assertEqual([m['role'] for m in rows], ['user', 'assistant', 'user', 'tool', 'tool', 'tool', 'assistant'])
        self.assertEqual(set(rows[3]), {'role', 'name', 'summary', 'failed'})
        self.assertTrue(rows[3]['summary'].startswith('launch [REDACTED:'), rows[3]['summary'])
        self.assertLessEqual(len(rows[3]['summary']), live_home.TOOL_SUMMARY)
        self.assertEqual(rows[4], {'role': 'tool', 'name': 'get_memory', 'summary': 'm1', 'failed': True})
        self.assertEqual(rows[5], {'role': 'tool', 'name': 'file_chunks', 'summary': 'plan.md', 'failed': True})
        for kept in (TOKEN, 'memory quote', 'Unknown memory', 'x' * 200):
            self.assertNotIn(kept, json.dumps(opened))
        # Tool rows count toward the bound with the words: the newest rows that fit, the rest counted in `earlier`.
        newest = sum(len(json.dumps(row)) + 1 for row in rows[-3:])
        with patch.object(live_home, 'OPEN_CHAT', newest):
            bounded = await live_link.home_request('chat_open', {'chat': sid})
        self.assertEqual(bounded['messages'], rows[-3:])
        self.assertEqual(bounded['earlier'], 4)

    async def test_a_kept_chat_is_a_session_of_the_shared_workspace(self):
        await self.satellite()
        self.chat_store()
        heard = []

        def reply(prior, message, summary=None, **kwargs):
            heard.append((prior, message, summary))
            yield {'type': 'summary', 'text': 'They asked about the launch.', 'covers': 1, 'retry_after': 0}
            yield {'type': 'token', 'text': 'Friday.'}
            yield {'type': 'assistant_message', 'text': 'Friday.'}

        with patch.object(chat, 'stream_reply', side_effect=reply):
            parts = [part async for part in live_link.home_chat({'message': 'When? ' + TOKEN, 'chat': ''})]
            self.assertEqual(parts[0]['type'], 'chat')
            sid = parts[0]['id']
            self.assertEqual(parts[1:], [{'type': 'token', 'text': 'Friday.'}])
            stored = chat_store.get_messages(sid, 'team')
            self.assertEqual([m['role'] for m in stored], ['user', 'assistant'])
            self.assertNotIn(TOKEN, stored[0]['content'])
            self.assertIn('[REDACTED:', stored[0]['content'])
            self.assertEqual(stored[1]['content'], 'Friday.')
            self.assertEqual(chat_store.get_summary(sid, 'team')['text'], 'They asked about the launch.')
            self.assertIsNone(chat_store.get_session(sid, 'default'))
            parts = [part async for part in live_link.home_chat({'message': 'And then?', 'chat': sid})]
            self.assertEqual(parts[0], {'type': 'chat', 'id': sid})
            prior, message, summary = heard[1]
            self.assertEqual([m['role'] for m in prior], ['user', 'assistant'])
            self.assertEqual(prior[1]['content'], 'Friday.')
            self.assertEqual(summary['text'], 'They asked about the launch.')
            self.assertEqual(message, 'And then?')
            with self.assertRaisesRegex(Refused, 'not both'):
                await live_link.request(B, 'chat', {'message': 'Hi', 'chat': sid, 'history': []})

    async def test_a_phone_turn_waits_while_the_desktop_writes_that_chat(self):
        await self.satellite()
        self.chat_store()
        sid = self._session('team', 'Hello')
        hold = threading.Event()

        def produce(cancel):
            hold.wait(slack(10))
            return iter(())

        chat_replies.start(sid, produce)
        try:
            with patch.object(live_home, 'STOPPING', .2), self.assertRaisesRegex(Refused, 'still being written'):
                async for _ in live_link.home_chat({'message': 'Again', 'chat': sid}):
                    pass
        finally:
            hold.set()
            chat_replies.stop(sid)

    async def test_closing_a_kept_chat_keeps_the_partial_reply(self):
        phone, home = await self.satellite()
        self.chat_store()
        stopped = threading.Event()

        def reply(*args, cancel_event, **kwargs):
            yield {'type': 'token', 'text': 'Half an answer'}
            if cancel_event.wait(slack(10)):
                stopped.set()

        with patch.object(chat, 'stream_reply', side_effect=reply):
            parts = live_link.home_chat({'message': 'Hello', 'chat': ''})
            first = await anext(parts)
            self.assertEqual(first['type'], 'chat')
            self.assertEqual((await anext(parts))['text'], 'Half an answer')
            await parts.aclose()
            self.assertTrue(await until(stopped.is_set))
            self.assertTrue(await until(lambda: len(chat_store.get_messages(first['id'], 'team')) == 2))
            stored = chat_store.get_messages(first['id'], 'team')
            self.assertEqual([m['role'] for m in stored], ['user', 'assistant'])
            self.assertEqual(stored[1]['content'], 'Half an answer')
        self.assertTrue(await until(lambda: not home._streams and not phone._listening))

    async def test_the_laptops_chat_page_follows_a_reply_the_phone_started(self):
        from imprint import api
        await self.satellite()
        self.chat_store()
        hold = threading.Event()

        def reply(*args, **kwargs):
            yield {'type': 'tool_call', 'name': 'search', 'args': {'query': 'launch'}}
            yield {'type': 'token', 'text': 'Fri'}
            hold.wait(slack(10))
            yield {'type': 'token', 'text': 'day.'}
            yield {'type': 'assistant_message', 'text': 'Friday.'}

        def read(frames):
            # As the dashboard's readChatEvents does: only `data: ` lines.
            return [json.loads(line[len('data: '):]) for frame in frames for line in frame.split('\n')
                    if line.startswith('data: ')]

        with patch.object(chat, 'stream_reply', side_effect=reply):
            parts = live_link.home_chat({'message': 'When?', 'chat': ''})
            sid = (await anext(parts))['id']
            self.assertEqual(await anext(parts), {'type': 'tool_call', 'name': 'search', 'summary': 'launch'})
            self.assertEqual(await anext(parts), {'type': 'token', 'text': 'Fri'})
            replying = chat_replies.current(sid)
            self.assertIsNotNone(replying)  # the session list says it is being written
            desktop = api._watch(replying)
            frames = [await anext(desktop), await anext(desktop)]
            self.assertEqual(read(frames), [{'type': 'tool_call', 'name': 'search', 'args': {'query': 'launch'}},
                                            {'type': 'token', 'text': 'Fri'}])
            hold.set()
            frames += [frame async for frame in desktop]
            rest = [part async for part in parts]
        events = read(frames)
        self.assertEqual(''.join(e['text'] for e in events if e['type'] == 'token'), 'Friday.')
        self.assertEqual(events[-1], {'type': 'assistant_message', 'text': 'Friday.'})
        self.assertEqual(rest, [{'type': 'token', 'text': 'day.'}])  # nor the final message

    async def test_a_retried_question_is_kept_once_and_heard_once(self):
        await self.satellite()
        self.chat_store()
        heard = []

        def reply(prior, message, **kwargs):
            heard.append((prior, message))
            if len(heard) == 1:
                yield {'type': 'error', 'error': 'The model is not loaded'}
                return
            yield {'type': 'token', 'text': 'Friday.'}
            yield {'type': 'assistant_message', 'text': 'Friday.'}

        with patch.object(chat, 'stream_reply', side_effect=reply):
            parts = live_link.home_chat({'message': 'When?', 'chat': ''})
            sid = (await anext(parts))['id']
            with self.assertRaisesRegex(Refused, 'not loaded'):
                async for _ in parts:
                    pass
            self.assertTrue(await until(lambda: chat_replies.current(sid) is None))
            self.assertEqual([m['role'] for m in chat_store.get_messages(sid, 'team')], ['user'])
            [_ async for _ in live_link.home_chat({'message': 'When?', 'chat': sid, 'retry': True})]
            self.assertEqual(heard[1], ([], 'When?'))
            stored = chat_store.get_messages(sid, 'team')
            self.assertEqual([(m['role'], m['content']) for m in stored], [('user', 'When?'), ('assistant', 'Friday.')])
            # After an answer, a retry is a new question again.
            [_ async for _ in live_link.home_chat({'message': 'When?', 'chat': sid, 'retry': True})]
            self.assertEqual([m['role'] for m in chat_store.get_messages(sid, 'team')], ['user', 'assistant'] * 2)

    async def test_a_turn_sent_just_after_a_stop_waits_for_the_stopped_reply(self):
        await self.satellite()
        self.chat_store()
        heard, finishing = [], [.5]

        def reply(prior, message, cancel_event, **kwargs):
            heard.append(prior)
            yield {'type': 'token', 'text': 'Half an answer'}
            if cancel_event.wait(slack(10)):
                time.sleep(finishing[0])  # a stopped model takes a moment to let go

        with patch.object(chat, 'stream_reply', side_effect=reply):
            parts = live_link.home_chat({'message': 'Hello', 'chat': ''})
            sid = (await anext(parts))['id']
            await anext(parts)
            await parts.aclose()  # Stop on the phone
            parts = live_link.home_chat({'message': 'Go on', 'chat': sid})
            self.assertEqual(await anext(parts), {'type': 'chat', 'id': sid})
            self.assertEqual(await anext(parts), {'type': 'token', 'text': 'Half an answer'})
            self.assertEqual([(m['role'], m['content']) for m in heard[1]],
                             [('user', 'Hello'), ('assistant', 'Half an answer')])
            finishing[0] = slack(2)
            await parts.aclose()
            # The stop has reached the laptop, and the reply is still letting go.
            self.assertTrue(await until(lambda: (r := chat_replies.current(sid)) is not None and r.cancel.is_set()))
            with patch.object(live_home, 'STOPPING', .2), \
                    self.assertRaisesRegex(Refused, 'The reply you stopped is still finishing'):
                async for _ in live_link.home_chat({'message': 'And?', 'chat': sid}):
                    pass
            self.assertTrue(await until(lambda: chat_replies.current(sid) is None, 5))

    async def test_home_request_and_home_chat_honour_a_device_fingerprint(self):
        await self.satellite()
        await asyncio.to_thread(self.store, 'The launch codename is Heron.', workspace='team')
        with self.assertRaises(LinkError):
            await live_link.home_request('search', {'query': 'launch'}, device='0' * 8)
        self.assertIn('Heron', await live_link.home_request('search', {'query': 'launch'}, device=B))
        with patch.object(chat, 'stream_reply', return_value=iter([{'type': 'token', 'text': 'Hi'}])):
            with self.assertRaises(LinkError):
                await anext(live_link.home_chat({'message': 'Hello'}, device='0' * 8))
            parts = [part async for part in live_link.home_chat({'message': 'Hello'}, device=B)]
        self.assertEqual(parts, [{'type': 'token', 'text': 'Hi'}])
