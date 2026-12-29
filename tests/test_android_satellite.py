"""The Android host's Python boundary with a disposable data folder."""

import asyncio
import base64
import http.client
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path
from unittest.mock import patch

from imprint import (agent_activity, artifacts, config, core_memories, device, live_link, person_notes_sync,
                     sync_delta, sync_pairs, sync_ws, tasks)
from imprint.artifacts import comments as artifact_comments, sync as artifact_sync

from emulation import slack

APP = Path(__file__).resolve().parents[1] / 'android/app/src/main/python'
with patch.object(sys, 'path', [str(APP), *sys.path]):
    import istaryo_satellite as app
    import satellite_agents
    import satellite_audio
    import satellite_files
    import satellite_http
    import satellite_staged

FIXTURES = Path(__file__).resolve().parent / 'fixtures'
PNG = b'\x89PNG\r\n\x1a\n' + b'\0' * 64


class SetupTests(unittest.TestCase):
    def test_setup_passes_the_device_name_and_accepts_an_older_call_without_it(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ), \
                patch.object(sync_pairs, 'set_secret_store'), patch('socket.gethostname', return_value='localhost'):
            app.setup(folder, None, None, '', 'Kitchen tablet')
            self.assertEqual(os.environ['IMPRINT_DEVICE_NAME'], 'Kitchen tablet')
            self.assertEqual(device.device_name(), 'Kitchen tablet')
            app.set_name('Hall tablet')  # renamed in Android's settings while the app runs
            self.assertEqual(device.device_name(), 'Hall tablet')
            app.setup(folder, None)
            self.assertEqual(device.device_name(), 'localhost')


class Assets:
    def read(self, path):
        return {'satellite/index.html': b'phone', '_next/static/a.js': b'code', 'models/imprint-echo.glb': b'look',
                'models/licence.txt': b'text'}.get(path)


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for setting in (patch.object(config, 'get_data_dir', return_value=self.root),
                        patch.dict(os.environ, IMPRINT_WORKSPACE='default', IMPRINT_SYNC_SATELLITE='true')):
            setting.start()
            self.addCleanup(setting.stop)
        # Reading a Task's details opens agent_activity's database in this data folder; close it
        # once the server has stopped, before the folder goes, or Windows refuses to delete it.
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        self.server = app.open_dashboard(Assets())
        self.addCleanup(self.server.close)

    def request(self, path, body=None, **headers):
        client = http.client.HTTPConnection(self.server.host, timeout=slack(10))
        try:
            auth = {'Origin': self.server.origin, 'X-Imprint-Dashboard': self.server.token}
            client.request('GET' if body is None else 'POST', path, body if body is None or isinstance(body, bytes) else json.dumps(body),
                           {**auth, **headers})
            response = client.getresponse()
            return response.status, response.read()
        finally:
            client.close()

    def api(self, path, **body):
        status, response = self.request('/api/satellite/' + path, body)
        self.assertEqual(status, 200, response)
        return json.loads(response)

    def frame(self, path, **headers):
        """A GET as an Artifact's sandboxed frame makes it: no token, an opaque origin."""
        client = http.client.HTTPConnection(self.server.host, timeout=slack(10))
        try:
            client.request('GET', path, None, {'Sec-Fetch-Dest': 'iframe', **headers})
            response = client.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            client.close()

    def test_stopped_for_a_picker_denies_requests_even_with_the_pages_token(self):
        self.server.locked = True
        self.assertEqual(self.request('/satellite/')[0], 403)
        self.assertEqual(self.request('/api/satellite/ask/home', b'')[0], 403)
        self.server.locked = False
        self.assertEqual(self.request('/api/satellite/ask/home', {})[0], 200)

    def test_only_chat_allows_uploads_above_two_mib_and_stops_before_sixteen(self):
        # Refuse by declared size before reading a byte, even on a slow client. None is sent:
        # one left unread when the server closes can cost Windows the answer.
        for route, size in [('ask/home', (2 << 20) + 1), ('change/comment', (2 << 20) + 1), ('staged/drop', (2 << 20) + 1),
                            ('chat', 16 << 20), ('staged/add', 16 << 20)]:
            with self.subTest(route=route):
                status, error = self.request('/api/satellite/' + route, b'', **{'Content-Length': str(size)})
                self.assertEqual(status, 413)
                if size == 16 << 20:
                    self.assertIn('16 MB', json.loads(error)['error'])
        file = {'name': 'photo.png', 'mime': 'image/png',
                'data': base64.b64encode(PNG.ljust(2 << 20, b'x')).decode('ascii')}
        def parts(body, device):
            yield {'type': 'chat', 'id': 'new'}

        with patch.object(live_link, 'home_device', return_value='fp'), patch.object(live_link, 'peers', return_value=[]), \
                patch.object(live_link, 'home_chat_parts', side_effect=parts) as send:
            status, _ = self.request('/api/satellite/chat', {'attachments': [file]})
        self.assertEqual(status, 200)
        send.assert_called_once_with({'message': '', 'chat': '', 'attachments': [file]}, device='fp')

    def test_the_page_may_play_the_phones_own_audio(self):
        """The page's policy lets an <audio> element load from its own origin,
        so Listen plays a recording through the audio route (T-w5ck9); the
        rest stays as strict as before."""
        client = http.client.HTTPConnection(self.server.host, timeout=slack(10))
        try:
            client.request('GET', '/satellite/')
            response = client.getresponse()
            response.read()
            policy = [part.strip() for part in response.getheader('Content-Security-Policy').split(';')]
        finally:
            client.close()
        self.assertEqual(response.status, 200)
        self.assertIn("media-src 'self'", policy)
        self.assertIn("default-src 'none'", policy)
        self.assertIn("frame-ancestors 'none'", policy)

    def test_only_the_phone_and_its_assets_are_served(self):
        self.assertEqual(self.request('/satellite/'), (200, b'phone'))
        self.assertEqual(self.request('/_next/static/a.js'), (200, b'code'))
        self.assertEqual(self.request('/models/imprint-echo.glb'), (200, b'look'))
        for path in ('/settings/', '/agents/', '/_next/static/../satellite/index.html', '/models/licence.txt', '/api/satellite/note/list'):
            self.assertEqual(self.request(path)[0], 404)
        for headers in ({'Origin': 'http://example.org'}, {'Host': 'example.org'}, {'X-Imprint-Dashboard': ''}):
            # Refused by its headers, before a byte of a body is read. None is sent: Windows resets a connection
            # that closes with something unread, which can take the answer with it. An empty body alone is a 413.
            for route in ('read/board', 'note/list', 'note/create', 'change/create'):
                self.assertEqual(self.request('/api/satellite/' + route, b'', **headers)[0], 403)
        self.assertEqual(self.request('/api/satellite/read/board', b'')[0], 413)
        empty = self.api('read/board')
        self.assertEqual((empty['total'], empty['features'], empty['columns']['backlog']), (0, [], []))
        other = app.open_dashboard(Assets())
        try:
            self.assertNotEqual(other.token, self.server.token)
        finally:
            other.close()

    def test_only_the_native_path_sends_confirmed_actions(self):
        with patch.object(live_link, 'call', return_value={'state': 'delivered'}) as send:
            # A hosted session's prompt and its turn's stop too (ADRs 0530, 0539), and a new session (ADR 0542).
            # Automode too, which the device keeps on for the hours given (ADR 0554).
            # So is the decision on a copy to another workspace (ADR 0678) and on a change in a connector (ADR 0702).
            for op in ('answer', 'message', 'stop', 'prompt', 'cancel', 'start', 'automode', 'copy', 'connector_change'):
                payload = {'op': op, 'fingerprint': 'laptop', 'body': {'agent': 'a', 'prompt': 'p'}}
                # change/cancel is the pairing's Cancel, which reaches no agent.
                # No change of the page's own has a name with an underscore, so that one is not even a route.
                self.assertEqual(self.request('/api/satellite/change/' + op, payload)[0], {'cancel': 200, 'connector_change': 404}.get(op, 400))
                send.assert_not_called()
                self.assertEqual(json.loads(app.confirmed_action(json.dumps(payload))), {'state': 'delivered'})
                # A start may wait for that device to start a WSL distribution first, as a controller's does.
                wait = satellite_agents.START_WAIT if op == 'start' else live_link.REQUEST_TIMEOUT
                send.assert_called_once_with('laptop', op, payload['body'], wait)
                send.reset_mock()
            self.assertGreater(satellite_agents.START_WAIT, live_link.REQUEST_TIMEOUT)
            for path in ('ask/start', 'note/start', 'read/start'):
                self.assertIn(self.request('/api/satellite/' + path, {'request': {}})[0], (400, 404))
            send.assert_not_called()
            with self.assertRaises(ValueError):
                app.confirmed_action(json.dumps({'op': 'claim'}))
            send.assert_not_called()

    def test_only_the_native_side_says_that_the_pin_confirmed_a_message(self):
        """ADR 0629: what the page wrote about a confirmation never leaves the
        phone, and only a message carries the PIN's age."""
        claimed = {'agent': 'a', 'text': 'yes', 'confirmed': {'pin_age': 0}}
        with patch.object(live_link, 'call', return_value={'state': 'delivered'}) as send:
            def sent(op, *age):
                app.confirmed_action(json.dumps({'op': op, 'fingerprint': 'laptop', 'body': claimed, 'pin_age': 1,
                                                 'confirmed': {'pin_age': 1}}), *age)
                return send.call_args.args[2]

            for op in ('message', 'prompt'):
                self.assertEqual(sent(op, 61500), {'agent': 'a', 'text': 'yes', 'confirmed': {'pin_age': 61.5}})
                self.assertEqual(sent(op), {'agent': 'a', 'text': 'yes'})
                self.assertEqual(sent(op, None), {'agent': 'a', 'text': 'yes'})
            for op in ('answer', 'stop', 'cancel', 'start', 'automode'):
                self.assertNotIn('confirmed', sent(op, 61500), op)

    def test_a_messages_files_wait_on_the_phone_until_its_confirmed_action_sends_them(self):
        """ADR 0602: the page stages a message's files on the phone's own server
        before Android asks; the confirmed action names them by id and count,
        sends them with the message over the live link, and lets them go,
        whatever the laptop answers. Nothing else can send them."""
        self.addCleanup(satellite_staged.clear)
        note = {'name': 'notes.txt', 'mime': 'text/plain', 'data': base64.b64encode(b'Pack the tickets').decode()}
        photo = {'name': 'photo.png', 'mime': 'image/png', 'data': base64.b64encode(PNG).decode()}

        def act(op, body, answer=None):
            payload = {'op': op, 'fingerprint': 'laptop', 'body': {'agent': 'h1', **body}}
            with patch.object(live_link, 'call', **(answer or {})) as send:
                return json.loads(app.confirmed_action(json.dumps(payload))), send

        staged = self.api('staged/add', attachments=[photo, note])
        self.assertEqual(staged['count'], 2)
        reply, send = act('prompt', {'text': '', 'staged': staged}, {'return_value': {'prompt': {'state': 'sent'}}})
        self.assertEqual(reply, {'prompt': {'state': 'sent'}})
        body = {'agent': 'h1', 'text': '', 'attachments': [photo, note]}
        send.assert_called_once_with('laptop', 'prompt', body, live_link.action_wait(body))
        # They went with it: the same action again sends nothing.
        reply, send = act('prompt', {'text': '', 'staged': staged})
        self.assertEqual(reply, {'error': satellite_staged.GONE})
        send.assert_not_called()

        # A laptop that is offline, or refuses: the files leave the phone all the same; the page keeps its draft.
        for error in (live_link.LinkError('Workstation is offline'), live_link.Refused('Cursor takes no images here')):
            staged = self.api('staged/add', attachments=[photo])
            reply, send = act('message', {'text': 'Look', 'staged': staged}, {'side_effect': error})
            self.assertEqual(reply, {'error': str(error)})
            send.assert_called_once()
            self.assertEqual(satellite_staged._staged, {})

        # Android said how many files go: another count, files in the action itself, or files on an
        # answer send nothing, and the staged ones go.
        stage = lambda *files: self.api('staged/add', attachments=list(files))  # noqa: E731
        for op, body in (('message', lambda: {'staged': {'id': stage(photo, note)['id'], 'count': 1}}),
                         ('message', lambda: {'staged': {'id': stage(photo)['id']}}),
                         ('message', lambda: {'text': 'Look', 'attachments': [photo]}),
                         ('answer', lambda: {'prompt': 'p', 'staged': stage(note)})):
            with self.subTest(op=op):
                reply, send = act(op, body())
                self.assertIn('error', reply)
                send.assert_not_called()
                self.assertEqual(satellite_staged._staged, {})

        # A cancelled confirmation: the page lets them go.
        staged = self.api('staged/add', attachments=[note])
        self.assertEqual(self.api('staged/drop', id=staged['id']), {'dropped': True})
        self.assertEqual(self.api('staged/drop', id=staged['id']), {'dropped': False})
        self.assertEqual(act('message', {'text': 'x', 'staged': staged})[0], {'error': satellite_staged.GONE})

    def test_the_phone_checks_staged_files_as_chat_does_and_keeps_them_only_in_memory_for_a_while(self):
        self.addCleanup(satellite_staged.clear)
        words = b'Only in the phone memory'
        note = {'name': 'notes.txt', 'mime': 'text/plain', 'data': base64.b64encode(words).decode()}
        for files, said in (([], 'Attach a file first.'), ([note] * 7, 'Send at most 6 files with one message.'),
                            ([{**note, 'data': base64.b64encode(b'\0\1').decode()}], 'Cannot read notes.txt'),
                            ([{'name': 'a.png', 'mime': 'image/png', 'data': base64.b64encode(PNG.ljust((2 << 20) + 1, b'x')).decode()}],
                             'over the 2 MB image limit')):
            status, body = self.request('/api/satellite/staged/add', {'attachments': files})
            self.assertEqual(status, 400 if 'limit' not in said else 413)
            self.assertIn(said, json.loads(body)['error'])
        self.assertEqual(satellite_staged._staged, {})
        # Two messages' files wait at most, and none for over ten minutes.
        first, second, third = (self.api('staged/add', attachments=[note]) for _ in range(3))
        self.assertEqual(sorted(satellite_staged._staged), sorted([second['id'], third['id']]))
        later = time.monotonic() + satellite_staged.KEEP_FOR + 1
        with patch.object(satellite_staged.time, 'monotonic', return_value=later):
            with self.assertRaisesRegex(ValueError, 'no longer on this phone'):
                satellite_staged.take(second)
        self.assertEqual(satellite_staged._staged, {})
        # Their time up, they go even when nothing stages or sends again.
        with patch.object(satellite_staged.threading, 'Timer') as timer:
            self.api('staged/add', attachments=[note])
        [(delay, sweep), _] = timer.call_args
        self.assertGreater(delay, satellite_staged.KEEP_FOR)
        with patch.object(satellite_staged.time, 'monotonic', return_value=time.monotonic() + delay):
            sweep()
        self.assertEqual(satellite_staged._staged, {})
        # Locking the app lets every one go; nothing was written to the data folder.
        self.api('staged/add', attachments=[note])
        other = app.open_dashboard(Assets())
        other.close()
        self.assertEqual(satellite_staged._staged, {})
        written = [path.read_bytes() for path in self.root.rglob('*') if path.is_file()]
        self.assertFalse([data for data in written if words in data or note['data'].encode() in data])

    def test_a_message_close_to_sixteen_mb_waits_long_enough_for_a_slow_upload(self):
        """Over the 10 s of other actions and the laptop's own 60 s: about three
        minutes at 1 Mbit/s for a message near the 16 MB limit."""
        near = {'text': 'x', 'attachments': [{'name': 'a.pdf', 'mime': 'application/pdf', 'data': 'A' * (15 << 20)}]}
        self.assertGreaterEqual(live_link.action_wait(near), live_link.UPLOAD_TIMEOUT + 120)
        self.assertEqual(live_link.action_wait({'text': 'x'}), live_link.REQUEST_TIMEOUT)

    def test_start_options_are_asked_of_their_device_and_its_refusal_or_an_earlier_release_say_why(self):
        """ADR 0542: the start sheet's options come from the device that would
        run the session, over the live link and with no confirmation; an
        offline device answers offline, one that refuses gives its reason, and
        one of an earlier release is said to need an update."""
        laptop = {'fingerprint': 'laptop', 'name': 'Workstation', 'online': True}
        offered = {'workspaces': ['team'], 'projects': [], 'clients': {'': []}, 'ideas': {'dir': '~/istaryo-ideas', 'place': ''},
                   'max': 4, 'running': 1}
        with patch.object(live_link, 'peers', return_value=[{**laptop, 'online': False}]), \
                patch.object(live_link, 'call') as call:
            self.assertEqual(self.api('read/start-options', fingerprint='laptop'),
                             {'offline': True, 'error': 'Workstation is offline'})
            call.assert_not_called()
        with patch.object(live_link, 'peers', return_value=[laptop]), \
                patch.object(live_link, 'call', return_value=offered) as call:
            self.assertEqual(self.api('read/start-options', fingerprint='laptop', request={'text': 'ignored'}), offered)
            call.assert_called_once_with('laptop', 'start_options', {}, satellite_agents.START_WAIT)
        for refusal, said in (("Workstation doesn't let device-b start sessions here",
                               "Workstation doesn't let device-b start sessions here"),
                              ("unknown op 'start_options'",
                               'Workstation runs an earlier Istaryo, which starts no session from here: update it')):
            with patch.object(live_link, 'peers', return_value=[laptop]), \
                    patch.object(live_link, 'call', side_effect=live_link.Refused(refusal)):
                status, body = self.request('/api/satellite/read/start-options', {'fingerprint': 'laptop'})
                self.assertEqual((status, json.loads(body)), (400, {'error': said}))
        for error in (live_link.LinkError('The live link closed'), TimeoutError()):
            with patch.object(live_link, 'peers', return_value=[laptop]), patch.object(live_link, 'call', side_effect=error):
                self.assertTrue(self.api('read/start-options', fingerprint='laptop')['offline'])
        self.assertEqual(self.request('/api/satellite/read/start-options', {})[0], 400)

    def test_a_conversation_is_read_on_its_device_and_an_offline_one_keeps_what_was_loaded(self):
        """ADR 0539: the page reads a paired device's agent over the live link,
        with no confirmation; a device that is down answers offline, one that
        refuses gives its reason."""
        laptop = {'fingerprint': 'laptop', 'name': 'Workstation', 'online': True}
        page = {'entries': [{'kind': 'prompt', 'id': '1:p', 'text': 'Go'}], 'next': 9, 'messages': []}
        with patch.object(live_link, 'peers', return_value=[{**laptop, 'online': False}]), \
                patch.object(live_link, 'call') as call:
            self.assertEqual(self.api('read/conversation', fingerprint='laptop', agent='a1'),
                             {'offline': True, 'error': 'Workstation is offline'})
            call.assert_not_called()
        with patch.object(live_link, 'peers', return_value=[laptop]), \
                patch.object(live_link, 'call', return_value=page) as call:
            self.assertEqual(self.api('read/conversation', fingerprint='laptop', agent='a1', after=5, before=True), page)
            call.assert_called_once_with('laptop', 'trail', {'agent': 'a1', 'after': 5})
        with patch.object(live_link, 'peers', return_value=[laptop]), \
                patch.object(live_link, 'call', side_effect=live_link.Refused('That agent is not shared with this device')):
            status, body = self.request('/api/satellite/read/conversation', {'fingerprint': 'laptop', 'agent': 'a1'})
            self.assertEqual((status, json.loads(body)), (400, {'error': 'That agent is not shared with this device'}))
        for error in (live_link.LinkError('The live link closed'), TimeoutError()):
            with patch.object(live_link, 'peers', return_value=[laptop]), patch.object(live_link, 'call', side_effect=error):
                self.assertTrue(self.api('read/conversation', fingerprint='laptop', agent='a1')['offline'])
        self.assertEqual(self.request('/api/satellite/read/conversation', {'agent': 'a1'})[0], 400)

    def test_history_keeps_the_sessions_it_saw_until_their_device_reports_them_again(self):
        """ADR 0540: what names a session, never its conversation, from the
        Live reports the page reads; a device without a report yet keeps its
        sessions running, last seen in the report before."""
        agent = {'id': 'a1', 'client': 'claude-code', 'name': 'Ada', 'project': 'harbor', 'title': None, 'started_at': 100,
                 'task': {'id': 'T-rate', 'title': 'Rate limits', 'status': 'in_progress'}, 'question': 'Bash: rm -rf build',
                 'prompts': [{'id': 'p', 'preview': 'rm -rf build'}]}
        other = {**agent, 'id': 'a2', 'task': None, 'title': 'Schema move'}

        def peers(*agents, online=True, report=True):
            return [{'fingerprint': 'laptop', 'name': 'Workstation', 'online': online,
                     'report': {'agents': list(agents)} if report else None}]
        with patch.object(live_link, 'want'):
            for seen, at in ((peers(agent, other), 1000), (peers(other, report=False), 1010), (peers(other), 1020)):
                with patch.object(live_link, 'peers', return_value=seen), patch.object(satellite_agents.time, 'time', return_value=at):
                    self.api('read/live')
            with patch.object(satellite_agents.time, 'time', return_value=1030):
                [ended] = self.api('read/history')
            self.assertEqual({k: ended[k] for k in ('id', 'fingerprint', 'device', 'task', 'seen_at')},
                             {'id': 'a1', 'fingerprint': 'laptop', 'device': 'Workstation',
                              'task': {'id': 'T-rate', 'title': 'Rate limits'}, 'seen_at': 1000})
            saved = (self.root / satellite_agents.SEEN).read_text(encoding='utf-8')
            self.assertNotIn('rm -rf', saved)
            # Offline, the rest goes there too, last seen first; reported again, they leave.
            for seen, at, shown in ((peers(other, online=False), 1040, ['a2', 'a1']), (peers(agent, other), 1050, [])):
                with patch.object(live_link, 'peers', return_value=seen), patch.object(satellite_agents.time, 'time', return_value=at):
                    self.api('read/live')
                    self.assertEqual([e['id'] for e in self.api('read/history')], shown)
            # A week later it is gone.
            with patch.object(live_link, 'peers', return_value=peers()), patch.object(satellite_agents.time, 'time', return_value=2000):
                self.api('read/live')
            with patch.object(satellite_agents.time, 'time', return_value=2000 + 8 * 86400):
                self.assertEqual(self.api('read/history'), [])

    def test_history_keeps_a_running_sessions_last_seen_time_across_a_restart(self):
        """The saved last-seen time of a running session lags at most REFRESH
        seconds, so after the host restarts History does not show its first
        sighting as when it was last seen."""
        agent = {'id': 'a1', 'client': 'codex', 'name': 'Bo', 'project': 'harbor', 'title': 'Upload test', 'started_at': 100}

        def live(at, *agents):
            seen = [{'fingerprint': 'laptop', 'name': 'Workstation', 'online': True, 'report': {'agents': list(agents)}}]
            with patch.object(live_link, 'peers', return_value=seen), patch.object(satellite_agents.time, 'time', return_value=at):
                self.api('read/live')
        with patch.object(live_link, 'want'):
            live(1000, agent)
            with patch.object(satellite_agents, '_save', wraps=satellite_agents._save) as save:
                live(1030, agent)  # nothing changed and the saved time is recent
                save.assert_not_called()
                live(1000 + satellite_agents.REFRESH, agent)
                save.assert_called_once()
            satellite_agents._states.pop(str(self.root))  # the host restarts
            live(1100)
            with patch.object(satellite_agents.time, 'time', return_value=1100):
                [ended] = self.api('read/history')
        self.assertEqual(ended['seen_at'], 1000 + satellite_agents.REFRESH)

    def test_an_unreadable_history_file_starts_again_like_a_corrupt_one(self):
        (self.root / satellite_agents.SEEN).mkdir()  # reading it raises an OSError other than FileNotFoundError
        seen = [{'fingerprint': 'laptop', 'name': 'Workstation', 'online': True, 'report': {'agents': [{'id': 'a1'}]}}]
        with patch.object(live_link, 'want'), patch.object(live_link, 'peers', return_value=seen), \
                self.assertLogs(level='WARNING') as logs:
            self.api('read/live')
            self.assertEqual(self.api('read/history'), [])
        self.assertTrue(any('unreadable' in line for line in logs.output), logs.output)

    def test_the_laptop_counts_the_needs_you_entries_the_phone_shows(self):
        """The scenario satellite-agents.spec.ts gives the phone: the laptop's
        own list counts it as the phone must (ADRs 0248, 0539)."""
        from imprint import needs_you
        scenario = json.loads((FIXTURES / 'satellite-needs-you.json').read_text(encoding='utf-8'))
        rows = needs_you._answers(scenario['workspace'], {'agents': scenario['agents']}) + scenario['rows']
        self.assertEqual(needs_you.entries(rows), scenario['entries'])

    def test_needs_can_include_who_decides_from_the_synced_board(self):
        tasks.sync_import([{'type': 'setting', 'key': 'dispatching:north', 'updated_at': 1.0,
                            'value': json.dumps({'name': 'Northgate', 'on': True, 'roles': ['mend'], 'decides': True})}])
        shown = self.api('read/needs', mend=True)
        self.assertEqual(shown['mend'], {'devices': [{'name': 'Northgate', 'here': False}]})
        self.assertEqual(shown['rows'], self.api('read/needs'))

    def test_board_comments_and_questions_work_from_the_local_store(self):
        self.api('change/create', title='Pick a title', project='field')
        task = self.api('read/board')['columns']['backlog'][0]['id']
        agent = tasks.agent('s:test', name='Ada')
        tasks.comment(task, 'Need help', actor=agent, to=['user'])
        self.assertEqual(self.api('read/needs')[0]['task'], task)
        self.api('change/comment', id=task, text='Yes')
        self.assertEqual(self.api('read/needs'), [])
        self.assertEqual([c['text'] for c in self.api('read/task', id=task)['task']['comments']], ['Need help', 'Yes'])
        tasks.block(task, 'Which title?', actor=agent, options=['Short', 'Long'], recommendation='Short',
                    category='decision')
        question = self.api('read/needs')[0]['question']
        self.assertEqual(self.api('read/task', id=task)['question'], question)
        self.api('change/question', id=task, question=question['id'], text='Long')
        details = self.api('read/task', id=task)
        self.assertIsNone(details['task']['blocked'])
        self.assertIsNone(details['question'])

    def test_the_drawer_offers_no_question_on_a_cancelled_task(self):
        """As Needs you does, the drawer offers no Question on a Cancelled
        Task (the review of T-3ndz4)."""
        self.api('change/create', title='Pick a name', project='field')
        task = self.api('read/board')['columns']['backlog'][0]['id']
        agent = tasks.agent('s:test', name='Ada')
        tasks.block(task, 'Which name?', actor=agent, options=['Short', 'Long'], recommendation='Short',
                    category='decision')
        self.assertIsNotNone(self.api('read/task', id=task)['question'])
        self.api('change/move', id=task, status='cancelled')
        self.assertEqual([row for row in self.api('read/needs') if row.get('task') == task], [])
        self.assertIsNone(self.api('read/task', id=task)['question'])

    def test_local_editors_and_stale_note_rejection(self):
        note = self.api('note/create', title='Shopping', body='Oats')
        edit = {'id': note['id'], 'revision': note['revision']}
        self.api('note/save', **edit, body='Milk')
        status, error = self.request('/api/satellite/note/save', {**edit, 'body': 'Stale'})
        self.assertEqual((status, json.loads(error)['code']), (409, 'changed'))
        self.assertEqual(self.api('note/get', id=note['id'])['body'], 'Milk')
        self.api('change/save-core', text='Write short sentences.')
        core = self.api('read/core')['memories'][0]
        self.api('change/save-core', id=core['id'], version=core['updated_at'], text='Write short paragraphs.')
        self.assertEqual(self.api('read/core')['memories'][0]['text'], 'Write short paragraphs.')
        self.api('change/save-skill', kind='persona', name='reader', description='A reader', text='Read carefully.')
        item = next(i for i in self.api('read/skills')['items'] if i['name'] == 'reader')
        self.assertIn('Read carefully.', self.api('read/skill', id=item['id'])['files']['PERSONA.md'])

    def test_skills_answer_the_desktop_shape_and_edit_only_the_instructions_at_the_version_shown(self):
        """read/skills and read/skill answer the desktop's /api/skills shapes,
        and change/save-skill returns the item. An edit changes only SKILL.md
        or PERSONA.md, at the hash the page showed (T-n75c2)."""
        from imprint import registry
        with patch.object(sync_pairs, 'request_exchange') as exchange:
            written = self.api('change/save-skill', kind='skill', name='cut-a-release', description='Cut a release',
                               text='Bump, tag, write notes.')
            exchange.assert_called_once_with()
        self.assertEqual((written['name'], written['kind'], written['state'], written['origin']),
                         ('cut-a-release', 'skill', 'active', 'user'))
        listed = self.api('read/skills')
        self.assertEqual({key: value for key, value in listed.items() if key != 'items'},
                         {'report': None, 'kinds': ['skill', 'persona'], 'main': {'skill': 'SKILL.md', 'persona': 'PERSONA.md'},
                          'max_name': registry.MAX_NAME, 'max_description': registry.MAX_DESCRIPTION,
                          'max_file': registry.MAX_FILE, 'max_total': registry.MAX_TOTAL})
        self.assertIn(written['id'], [item['id'] for item in listed['items']])
        self.assertNotIn('files', next(item for item in listed['items'] if item['id'] == written['id']))
        registry.update(written['id'], files={**written['files'], 'scripts/tag.sh': 'git tag "$1"\n'})
        opened = self.api('read/skill', id=written['id'])
        self.assertEqual((opened['history'][0]['paths'], opened['difference']), (['SKILL.md'], ''))
        self.assertNotIn('files', opened['history'][0])
        main = opened['files']['SKILL.md'].replace('Bump, tag, write notes.', 'Bump, tag, write the notes.')
        edited = self.api('change/save-skill', id=written['id'], hash=opened['hash'], files={**opened['files'], 'SKILL.md': main})
        self.assertEqual((edited['files']['SKILL.md'], edited['files']['scripts/tag.sh']), (main, 'git tag "$1"\n'))
        refusals = [
            ({'hash': opened['hash'], 'files': {**opened['files'], 'SKILL.md': 'Stale'}},
             'This item is read-only or has changed. Open it again.'),
            ({'hash': edited['hash'], 'files': {**edited['files'], 'scripts/tag.sh': 'git tag -s "$1"\n'}},
             'This device edits only SKILL.md; your laptop changes its other files.'),
            ({'hash': edited['hash'], 'files': {'SKILL.md': main}},
             'This device edits only SKILL.md; your laptop changes its other files.'),
            # A path out of the item's folder is another file, and an edit names the version it was shown at.
            ({'hash': edited['hash'], 'files': {**edited['files'], '../x.md': 'escaped'}},
             'This device edits only SKILL.md; your laptop changes its other files.'),
            ({'hash': edited['hash'], 'files': {**edited['files'], 'SKILL.md': main, 'scripts/../../x.md': 'escaped'}},
             'This device edits only SKILL.md; your laptop changes its other files.'),
            ({'files': {**edited['files'], 'SKILL.md': 'No version'}}, 'This item is read-only or has changed. Open it again.'),
            ({'hash': edited['hash']}, 'This device edits only SKILL.md; your laptop changes its other files.'),
        ]
        for fields, error in refusals:
            status, answer = self.request('/api/satellite/change/save-skill', {'id': written['id'], **fields})
            self.assertEqual((status, json.loads(answer)['error']), (400, error))
        self.assertEqual(registry.get(written['id'])['hash'], edited['hash'])
        builtin = next((item for item in listed['items'] if item['origin'] == 'builtin'), None)
        if builtin:
            shipped = self.api('read/skill', id=builtin['id'])
            status, answer = self.request('/api/satellite/change/save-skill',
                                          {'id': builtin['id'], 'hash': shipped['hash'], 'files': shipped['files']})
            self.assertEqual((status, json.loads(answer)['error']), (400, 'This item is read-only or has changed. Open it again.'))
        status, answer = self.request('/api/satellite/read/skill', {'id': 'f' * 32})
        self.assertEqual((status, json.loads(answer)['error']), (400, 'This skill or persona is not on this device'))
        status, answer = self.request('/api/satellite/read/skills', {'kind': 'skill'})
        self.assertEqual((status, json.loads(answer)['error']), (400, 'Unknown fields: kind'))

    def test_core_memories_answer_the_desktop_shape_and_refuse_a_stale_text_edit(self):
        with patch.object(sync_pairs, 'request_exchange') as exchange:
            written = self.api('change/save-core', text='Lead with the result.')
            exchange.assert_called_once_with()
        self.assertEqual((written['text'], written['kind'], written['scope'], written['state'], written['tier'],
                          written['origin']), ('Lead with the result.', 'preference', '*', 'active', 'guideline', 'user'))
        record = core_memories.record('Asked for the result first in the release notes', evidence=[{'quote': 'result first'}])
        listed = self.api('read/core')
        self.assertEqual({key: listed[key] for key in ('budget', 'used', 'kinds', 'max_text')},
                         {'budget': core_memories.SESSION_BUDGET, 'used': core_memories.used_budget(),
                          'kinds': ['preference', 'instruction', 'fact'], 'max_text': core_memories.MAX_TEXT})
        self.assertEqual(listed['used'], core_memories.tokens(len('Lead with the result.') + 3))  # records never count
        self.assertEqual({m['id'] for m in listed['memories']}, {written['id'], record['id']})
        edited = self.api('change/save-core', id=record['id'], version=record['updated_at'], text='Result first, then why')
        self.assertEqual((edited['text'], edited['tier']), ('Result first, then why', 'record'))
        status, error = self.request('/api/satellite/change/save-core',
                                     {'id': record['id'], 'version': record['updated_at'], 'text': 'Stale'})
        self.assertEqual((status, json.loads(error)['error']),
                         (400, 'It changed after it was shown: read it again before you decide'))
        self.assertEqual(core_memories.get(record['id'])['text'], 'Result first, then why')
        status, error = self.request('/api/satellite/read/core', {'state': 'active'})
        self.assertEqual((status, json.loads(error)['error']), (400, 'Unknown fields: state'))

    def test_offline_note_autosaves_are_offered_for_sync_without_requesting_it_on_every_key(self):
        key = 'a' * 32
        with patch.object(sync_pairs, 'request_exchange') as exchange:
            note = self.api('note/create', id=key, body='Oats')
            exchange.assert_called_once_with()
            saved = self.api('note/save', id=key, revision=note['revision'], body='Milk')
            self.assertGreater(saved['revision'], note['revision'])
            exchange.assert_called_once_with()
            self.assertIn(key, person_notes_sync.manifest('default'))
            self.api('note/save', id=key, revision=saved['revision'], done=True)
            self.assertEqual(exchange.call_count, 2)
        self.assertEqual(self.api('note/create', id=key, body='Oats'), saved)
        self.assertEqual(self.api('note/get', id=key), saved)
        listed = self.api('note/list', query='milk', project='notes', offset=0, limit=50)
        self.assertEqual([row['id'] for row in listed['notes']], [key])
        self.assertEqual((listed['projects'], listed['trashed'], listed['model'], listed['trash_days']),
                         ({'notes': 1}, 0, False, 30))
        self.assertEqual(self.api('note/list', query='Oats')['total'], 0)
        self.assertEqual(self.api('note/list', project='travel')['total'], 0)

    def test_versions_projects_and_trash_work_on_the_phone_alone(self):
        note = self.api('note/create', body='From the laptop', project='travel')
        key = note['id']
        self.assertEqual((note['project'], note['picked']), ('travel', True))
        saved = self.api('note/save', id=key, revision=note['revision'], body='From here', keep=True)
        history = self.api('note/versions', id=key)
        self.assertEqual(history['kept'], 10)
        version = history['versions'][0]
        self.assertEqual((version['reason'], version['body']), ('elsewhere', 'From the laptop'))
        restored = self.api('note/restore-version', id=key, number=version['number'], revision=saved['revision'])
        self.assertEqual(restored['body'], 'From the laptop')
        picked = self.api('note/pick', id=key, project='plans')
        self.assertEqual((picked['project'], picked['picked']), ('plans', True))
        self.assertEqual(self.api('note/list', project='plans')['total'], 1)
        trashed = self.api('note/trash', id=key)
        status, error = self.request('/api/satellite/note/save', {'id': key, 'revision': trashed['revision'], 'body': 'x'})
        self.assertEqual((status, json.loads(error)['code']), (400, 'trashed'))
        self.assertEqual(self.api('note/list')['trashed'], 1)
        self.assertEqual(self.api('note/list', view='trash')['notes'][0]['id'], key)
        self.assertIsNone(self.api('note/restore', id=key)['trashed_at'])
        self.api('note/trash', id=key)
        self.assertEqual(self.api('note/remove', id=key), {'removed': key})
        status, error = self.request('/api/satellite/note/get', {'id': key})
        self.assertEqual((status, json.loads(error)), (404, {'error': 'This note does not exist', 'code': 'missing'}))

    def test_note_fields_are_specific_to_the_operation(self):
        for op in ('list', 'get', 'create', 'save', 'pick', 'decide', 'trash', 'restore', 'remove', 'summarize',
                   'tidy', 'stop-tidy', 'versions', 'restore-version'):
            status, error = self.request('/api/satellite/note/' + op, {'workspace': 'other', 'extra': 1})
            self.assertEqual((status, json.loads(error)), (400, {'error': 'Unknown fields: extra, workspace'}), op)
        status, error = self.request('/api/satellite/note/decide', {'id': 'n1', 'accept': 1})
        self.assertEqual((status, json.loads(error)), (400, {'error': 'accept must be true or false'}))
        self.assertEqual(self.request('/api/satellite/note/unknown', {})[0], 400)

    def test_artifact_comments_name_the_version_being_read(self):
        artifacts.create(title='Report', description='A short report. Read the draft.', files={'index.html': '<p>Draft</p>'},
                         entry='index.html')
        item = self.api('read/artifacts')[0]
        view = self.api('read/artifact', id=item['id'])
        self.assertIn('Draft', view['text'])
        self.api('change/artifact-comment', id=item['id'], version=view['version'], text='One more example')
        self.assertEqual(self.api('read/artifact', id=item['id'])['comments'], ['One more example'])

    def test_the_library_answers_the_desktops_cards_without_thumbnail_bytes(self):
        ada = tasks.agent('s:ada', name='Ada', client='claude-code')
        made = artifacts.create(title='Pricing', description='Plans and prices. Compare them.', project_name='harbor',
                                tags=['pricing'], files={'index.html': '<p>Plans</p>'}, actor=ada)
        later = artifacts.publish(made['id'], base=made['latest'], files={'index.html': '<p>Lower prices</p>'},
                                  note='Lower prices', actor=ada)
        artifacts.set_thumbnail(made['id'], later['latest'], PNG)
        artifact_comments.add(made['id'], made['latest'], 'Name the plans')
        artifacts.pin(made['id'], True)
        plain = artifacts.create(title='Notes', description='Meeting notes. Read them.', files={'notes.md': '# Notes'})
        status, raw = self.request('/api/satellite/read/artifacts', {})
        self.assertEqual(status, 200)
        self.assertNotIn(base64.b64encode(PNG).decode('ascii'), raw.decode('utf-8'))
        card, other = json.loads(raw)
        # What lib/api.ts's ArtifactCard holds, and nothing more.
        self.assertEqual(set(card), {'id', 'title', 'description', 'kind', 'project', 'tags', 'pinned', 'created_at',
                                     'updated_at', 'number', 'latest', 'by', 'created_by', 'thumbnail', 'link',
                                     'latest_note', 'comments_open', 'links_live', 'demos', 'archived'})
        self.assertEqual({k: card[k] for k in ('id', 'kind', 'title', 'project', 'tags', 'pinned', 'number', 'latest',
                                                'thumbnail', 'latest_note', 'comments_open', 'links_live', 'demos')},
                         {'id': made['id'], 'kind': 'page', 'title': 'Pricing', 'project': 'harbor',
                          'tags': ['pricing'], 'pinned': True, 'number': 2, 'latest': later['latest'],
                          'thumbnail': True, 'latest_note': 'Lower prices', 'comments_open': 1, 'links_live': 0,
                          'demos': 0})
        self.assertEqual({k: card['by'][k] for k in ('kind', 'name', 'client')},
                         {'kind': 'agent', 'name': 'Ada', 'client': 'claude-code'})
        self.assertIn('device_name', card['created_by'])
        self.assertEqual(card['updated_at'], artifacts.get(made['id'])['updated_at'])
        self.assertEqual((other['id'], other['kind'], other['thumbnail'], other['pinned'], other['by']['kind']),
                         (plain['id'], 'document', False, False, 'user'))

    def test_a_thumbnail_that_arrived_by_sync_is_served_and_a_missing_one_says_why(self):
        """The laptop's Artifact and its thumbnail reach the phone as Artifact
        sync brings them: the events first, then the files' pieces."""
        config.register_workspace('laptop')
        made = artifacts.create(title='Pricing', description='Plans and prices. Compare them.',
                                files={'index.html': '<p>Plans</p>'}, workspace='laptop')
        later = artifacts.publish(made['id'], base=made['latest'], files={'index.html': '<p>Prices</p>'},
                                  note='Prices', workspace='laptop')
        artifacts.set_thumbnail(made['id'], later['latest'], PNG, workspace='laptop')
        sent = artifact_sync.manifest('laptop')
        planned = artifact_sync.plan('laptop', list(sent), artifact_sync.manifest('default'))
        records = [record for chunk in artifact_sync.export('laptop', planned, 200) for record in chunk]
        events = [record for record in records if record['type'] == 'event']
        pieces = [record for record in records if record['type'] == 'piece']
        artifact_sync.import_records(events, 'default')
        self.assertTrue(self.api('read/artifacts')[0]['thumbnail'])
        waiting = self.api('read/artifact-thumbnail', id=made['id'], version=later['latest'])
        self.assertEqual((waiting['type'], waiting['image']), (None, None))
        self.assertIn('does not hold file', waiting['missing'])
        # Both Versions' pages and the thumbnail, each whole in one piece.
        self.assertEqual(artifact_sync.import_records(pieces, 'default')['files'], 3)
        self.assertEqual(artifact_sync.manifest('default'), sent)
        served = {'type': 'image/png', 'image': base64.b64encode(PNG).decode('ascii')}
        self.assertEqual(self.api('read/artifact-thumbnail', id=made['id'], version=later['latest']), served)
        self.assertEqual(self.api('read/artifact-thumbnail', id=made['id']), served)  # the latest Version's
        self.assertEqual(self.api('read/artifact-thumbnail', id=made['id'], version='v2'), served)
        for version, said in ((made['latest'], f'v1 of {made["id"]} has no thumbnail yet'),
                              ('v7', f'{made["id"]} has no Version v7')):
            self.assertEqual(self.api('read/artifact-thumbnail', id=made['id'], version=version),
                             {'type': None, 'image': None, 'missing': said})
        self.assertEqual(self.api('read/artifact-thumbnail', id='A-zzzzz'),
                         {'type': None, 'image': None, 'missing': 'No Artifact A-zzzzz'})
        self.assertEqual(self.request('/api/satellite/read/artifact-thumbnail', {'version': 'v1'})[0], 400)

    def test_a_link_to_a_version_or_artifact_not_here_yet_shows_the_latest_or_says_so(self):
        made = artifacts.create(title='Pricing', description='Plans and prices. Compare them.', files={'index.html': '<p>Plans</p>'})
        here, read = made['latest'], '/api/satellite/read/artifact'
        view = self.api('read/artifact', id=made['id'], version='v0000000000')
        self.assertEqual((view['version'], view['absent']), (here, 'v0000000000'))
        self.assertIsNone(self.api('read/artifact', id=made['id'], version=here)['absent'])
        # A file is read from the Version it is asked of, or not at all.
        self.assertEqual(self.request(read, {'id': made['id'], 'version': 'v0000000000', 'path': 'index.html'})[0], 400)
        status, body = self.request(read, {'id': 'A-zzzzz'})
        self.assertEqual((status, json.loads(body)['error']),
                         (400, 'A-zzzzz is not on this device. If its workspace syncs here, it opens after the next sync.'))
        artifacts.delete(made['id'])
        self.assertEqual(json.loads(self.request(read, {'id': made['id']})[1])['error'], f'Artifact {made["id"]} was deleted')

    def test_an_artifact_lists_its_versions_and_comments_with_author_time_version_and_spot(self):
        made = artifacts.create(title='Pricing', description='Plans and prices. Compare them.',
                                files={'index.html': '<p>Plans</p><p>Prices</p>'})
        first = made['latest']
        later = artifacts.publish(made['id'], base=first, files={'index.html': '<p>Plans</p><p>Lower prices</p>'},
                                  note='Lower prices')
        latest = later['latest']
        artifacts.keep(made['id'], first)
        spot = {'type': 'element', 'path': 'p:nth-of-type(1)', 'x': 0.5, 'y': 0.5}
        _, pinned = artifact_comments.add(made['id'], first, 'Name the plans', spot)
        self.api('change/artifact-comment', id=made['id'], version=latest, text='Looks right')
        view = self.api('read/artifact', id=made['id'])
        # What the page has read from the start stays as it was.
        self.assertEqual({k: view[k] for k in ('title', 'version', 'path', 'files', 'type', 'image', 'comments')},
                         {'title': 'Pricing', 'version': latest, 'path': 'index.html', 'files': ['index.html'],
                          'type': 'text/html', 'image': None, 'comments': ['Looks right']})
        self.assertIn('Lower prices', view['text'])
        self.assertEqual((view['id'], view['latest'], view['comments_open']), (made['id'], latest, 2))
        listed = [{k: v[k] for k in ('id', 'number', 'note', 'kept', 'thumbnail')} for v in view['versions']]
        self.assertEqual(listed, [
            {'id': latest, 'number': 2, 'note': 'Lower prices', 'kept': False, 'thumbnail': False},
            {'id': first, 'number': 1, 'note': '', 'kept': True, 'thumbnail': False}])
        # Each Version is shown from this server's own address for its files.
        self.assertEqual([self.frame(v['view'])[2] for v in view['versions']],
                         [b'<p>Plans</p><p>Lower prices</p>', b'<p>Plans</p><p>Prices</p>'])
        state = artifacts.get(made['id'])
        self.assertEqual([v['at'] for v in view['versions']], [v['at'] for v in reversed(state['versions'])])
        self.assertEqual(view['versions'][0]['files'],
                         [{'path': 'index.html', 'size': len(b'<p>Plans</p><p>Lower prices</p>'), 'type': 'text/html'}])
        talk = view['discussion']
        self.assertEqual((talk['artifact'], talk['version'], talk['number'], talk['open']), (made['id'], latest, 2, 2))
        self.assertEqual([{k: c[k] for k in ('id', 'text', 'author', 'version', 'number', 'pin', 'where', 'state')}
                          for c in talk['comments']],
                         [{'id': pinned['id'], 'text': 'Name the plans', 'author': {'kind': 'person'}, 'version': first,
                           'number': 1, 'pin': spot, 'where': 'carried', 'state': 'open'},
                          {'id': talk['comments'][1]['id'], 'text': 'Looks right', 'author': {'kind': 'person'},
                           'version': latest, 'number': 2, 'pin': None, 'where': 'whole', 'state': 'open'}])
        self.assertEqual([c['at'] for c in talk['comments']], [c['at'] for c in state['comments']])
        self.assertEqual(talk['comments'][0]['by']['kind'], 'user')
        # On the first Version the pinned one is on its own spot; one on the whole Artifact is on every Version.
        older = self.api('read/artifact', id=made['id'], version=first)['discussion']
        self.assertEqual((older['version'], [c['where'] for c in older['comments']]), (first, ['own', 'whole']))
        self.assertEqual(older['comments'][0]['here'], spot)

    def test_a_versions_files_are_served_to_a_sandboxed_frame_that_cannot_reach_the_page_or_its_data(self):
        made = artifacts.create(title='Pricing', description='Plans and prices. Compare them.', files={
            'index.html': '<link rel="stylesheet" href="css/site.css"><p>Plans</p>', 'css/site.css': 'p { color: teal }'})
        view = self.api('read/artifact', id=made['id'])
        address = view['versions'][0]['view']
        folder = address.rsplit('/', 1)[0] + '/'
        self.assertEqual(address, satellite_files.folder(self.server.files, made['id'], made['latest']) + 'index.html')
        status, headers, body = self.frame(address)
        self.assertEqual((status, body), (200, b'<link rel="stylesheet" href="css/site.css"><p>Plans</p>'))
        self.assertEqual(headers['Content-Type'], 'text/html; charset=utf-8')
        status, headers, body = self.frame(folder + 'css/site.css', **{'Sec-Fetch-Dest': 'style'})
        self.assertEqual((status, body, headers['Content-Type']), (200, b'p { color: teal }', 'text/css; charset=utf-8'))
        # Inert as the desktop's origin keeps it: a sandbox without the same origin, framed only by the page,
        # loading and fetching only its own folder; no cookie, no referrer, no cache.
        policy = [part.strip() for part in headers['Content-Security-Policy'].split(';')]
        own = self.server.origin + folder
        self.assertIn('sandbox allow-scripts', policy)
        self.assertNotIn('same-origin', headers['Content-Security-Policy'])
        self.assertIn(f'frame-ancestors {self.server.origin}', policy)
        self.assertIn(f'connect-src {own}', policy)
        self.assertIn("default-src 'none'", policy)
        self.assertIn("form-action 'none'", policy)
        self.assertEqual((headers['X-Content-Type-Options'], headers['Referrer-Policy'], headers['Cache-Control']),
                         ('nosniff', 'no-referrer', 'no-store'))
        self.assertNotIn('Set-Cookie', headers)
        # What the frame can send to the page's API: an opaque origin, no token. Refused, as is any change.
        for path, body in (('/api/satellite/read/artifact', {'id': made['id']}),
                           ('/api/satellite/change/artifact-comment', {'id': made['id'], 'version': made['latest'],
                                                                     'text': 'from the frame'})):
            client = http.client.HTTPConnection(self.server.host, timeout=slack(10))
            try:
                client.request('POST', path, json.dumps(body), {'Origin': 'null', 'Content-Type': 'application/json'})
                self.assertEqual(client.getresponse().status, 403)
            finally:
                client.close()
        self.assertEqual(artifacts.get(made['id'])['comments'], [])
        # Files are read here, never written.
        client = http.client.HTTPConnection(self.server.host, timeout=slack(10))
        try:
            client.request('POST', address, b'<p>Changed</p>', {'Origin': 'null'})
            self.assertEqual(client.getresponse().status, 403)
        finally:
            client.close()
        self.assertEqual(self.frame(address, Host='example.org')[0], 403)

    def test_a_frame_gets_nothing_outside_its_own_version(self):
        from imprint.artifacts import deck as artifact_deck
        made = artifacts.create(title='Pricing deck', description='Plans and prices. Compare them.', kind='deck',
                                files={'index.html': '<section id="plans"><h1>Plans</h1></section>',
                                       'notes.json': json.dumps({'plans': 'Say the prices last.'})})
        later = artifacts.publish(made['id'], base=made['latest'], note='Prices',
                                  files={'index.html': '<section id="plans"><h1>Prices</h1></section>'})
        other = artifacts.create(title='Roadmap', description='The plan for spring. Read it.',
                                 files={'index.html': '<p>Spring</p>'})
        mine = satellite_files.folder(self.server.files, made['id'], made['latest'])
        theirs = satellite_files.folder(self.server.files, other['id'], other['latest'])
        self.assertEqual(self.frame(theirs + 'index.html')[2], b'<p>Spring</p>')
        key = mine.split('/')[2]
        refused = [
            mine + 'notes.json',  # the speaker notes are the Version's, never a frame's
            mine + '../' + later['latest'] + '/index.html', mine + '..%2Findex.html', mine + '%2E%2E/index.html',
            mine + 'missing.html', mine + '/etc/passwd', mine[:-1],
            f'/artifact/{key}/{made["id"]}/{later["latest"]}/index.html',  # its key names one Version only
            f'/artifact/{key}/{other["id"]}/{other["latest"]}/index.html',  # and one Artifact only
            f'/artifact/{key}/{other["id"]}/{made["latest"]}/index.html',
            theirs.replace(other['latest'], '2') + 'index.html',  # by its id, never its number
            f'/artifact/{"0" * 64}/{made["id"]}/{made["latest"]}/index.html',
            f'/artifact/{key.upper()}/{made["id"]}/{made["latest"]}/index.html',
        ]
        for path in refused:
            status, headers, body = self.frame(path)
            self.assertEqual(status, 404, path)
            self.assertNotIn(b'Plans', body)
            self.assertNotIn(b'Spring', body)
            self.assertIn('sandbox', headers['Content-Security-Policy'])
        # A key from another unlock opens nothing either.
        other_server = app.open_dashboard(Assets())
        try:
            self.assertEqual(self.frame(satellite_files.folder(other_server.files, made['id'], made['latest'])
                                        + 'index.html')[0], 404)
        finally:
            other_server.close()
        # The deck's frame gets deck.js; a fetch of the same file as data does not.
        entry = self.frame(mine + 'index.html')[2]
        self.assertIn(b'<script data-imprint-deck>', entry)
        self.assertNotIn(b'Say the prices last', entry)
        self.assertNotIn(b'<script', self.frame(mine + 'index.html', **{'Sec-Fetch-Dest': 'empty'})[2])
        self.assertEqual(artifact_deck.KIND, self.api('read/artifact', id=made['id'])['kind'])

    def test_a_diagram_drawing_or_canvas_screen_is_served_as_the_desktop_shows_it(self):
        from imprint.artifacts import render
        diagram = artifacts.create(title='Flow', description='How a booking moves. Read it.',
                                   files={'flow.mmd': 'graph TD; A-->B'})
        drawing = artifacts.create(title='Logo', description='The new logo. Look at it.',
                                   files={'logo.svg': '<svg xmlns="http://www.w3.org/2000/svg"><script>x()</script></svg>'})
        board = {'screens': [{'id': 'pay', 'title': 'Pay', 'page': 'Checkout', 'file': 'pay.html', 'x': 0, 'y': 0,
                              'width': 390, 'height': 844}]}
        canvas = artifacts.create(title='Checkout', description='Checkout screens. Try them.', kind='canvas',
                                  files={'board.json': json.dumps(board), 'pay.html': '<body><button>Pay</button></body>'})
        shown = lambda made: self.api('read/artifact', id=made['id'])['versions'][0]['view']  # noqa: E731
        status, headers, page = self.frame(shown(diagram) + '?view')
        self.assertEqual((status, headers['Content-Type']), (200, 'text/html; charset=utf-8'))
        self.assertIn(render.MERMAID_URL.encode('ascii'), page)
        self.assertIn(b'graph TD; A--&gt;B', page)
        self.assertEqual(self.frame(shown(diagram))[2], b'graph TD; A-->B')
        status, headers, page = self.frame(shown(drawing) + '?view')
        self.assertIn(b'<img src="logo.svg"', page)
        self.assertEqual(self.frame(shown(drawing))[1]['Content-Type'], 'image/svg+xml; charset=utf-8')
        screen = shown(canvas).rsplit('/', 1)[0] + '/pay.html'
        self.assertIn(b'<script data-imprint-canvas>', self.frame(screen + '?prototype&pin')[2])
        self.assertEqual(self.frame(screen + '?pin')[2], b'<body><button>Pay</button></body>')
        # The Mermaid the WebView lets diagrams load is the one render.py pins.
        kotlin = (APP.parent / 'kotlin/com/istaryo/satellite/PageLoads.kt').read_text(encoding='utf-8')
        self.assertIn(f'const val MERMAID = "{render.MERMAID_URL}"', kotlin)

    def test_a_file_still_on_its_way_says_so(self):
        made = artifacts.create(title='Pricing', description='Plans and prices. Compare them.',
                                files={'index.html': '<p>Plans</p>'})
        address = self.api('read/artifact', id=made['id'])['versions'][0]['view']
        with patch.object(artifacts, 'read_file', side_effect=LookupError('This device does not hold file 0 yet')):
            status, _, body = self.frame(address)
        self.assertEqual(status, 503)
        self.assertIn(b'on its way', body)

    def test_every_pair_write_uses_the_host_key_and_public_data_contains_neither_form(self):
        class Keys:
            def wrap(self, pair, secret):
                return 'wrapped-' + pair

            def unwrap(self, pair, wrapped):
                if wrapped != 'wrapped-' + pair:
                    raise ValueError('Wrong pair')
                return 'canary-secret'

        pair = sync_pairs.offer('default', {'fingerprint': 'abc', 'hostname': 'laptop'},
                                sync_ws.SyncPolicy.parse('both'), 'default', 'wss://example.org')
        pair['secret'] = 'canary-secret'
        with patch.object(sync_pairs, '_secret_store', Keys()):
            sync_pairs.save(pair)
            sync_pairs.request_exchange()
            self.assertEqual(sync_pairs.get(pair['id'])['secret'], 'canary-secret')
            with sqlite3.connect(self.root / 'sync-pairs.sqlite3') as db:
                row = db.execute('select body from pairs').fetchone()[0]
            db.close()
            self.assertNotIn('canary-secret', row)
            self.assertIn('wrapped_secret', row)
            for public in (self.api('read/status'), sync_pairs.pairs(public=True)):
                self.assertNotIn('secret', json.dumps(public))
                self.assertNotIn(pair['room'], json.dumps(public))
        with self.assertRaises(ValueError):
            sync_pairs.get(pair['id'])
        # A status poll can still read the public fields without the wrapping key.
        self.assertEqual(self.api('read/status')['pairs'][0]['name'], 'laptop')


# RFC 8291's example receiver keys, as tests/test_web_push.py uses them.
PUSH_KEYS = {'auth': 'BTBZMqHH6r4Tts7J_aSIgg',
             'p256dh': 'BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4'}


class PushAndUpdateTests(unittest.TestCase):
    """The phone's push subscription and update channel (ADRs 0513, 0516)."""
    setUp = DashboardTests.setUp
    request = DashboardTests.request
    api = DashboardTests.api

    def test_a_changed_subscription_asks_the_pairs_for_an_exchange_and_names_its_host(self):
        ntfy = {'endpoint': 'https://ntfy.example.org/upAbc?up=1', 'keys': PUSH_KEYS}
        app._push.clear()
        self.addCleanup(app._push.clear)
        self.addCleanup(sync_pairs.set_push_subscription, None)
        with patch.object(sync_pairs, 'request_exchange') as exchange:
            # At startup every exchange offers it anyway.
            app.set_push(json.dumps(ntfy))
            app.set_push(json.dumps(ntfy))
            exchange.assert_not_called()
            self.assertEqual(sync_pairs._local_push[1], ntfy)
            self.assertEqual(self.api('read/status')['push'], 'ntfy.example.org')
            app.set_push(None)
            exchange.assert_called_once_with()
        self.assertIsNone(sync_pairs._local_push)
        self.assertIsNone(self.api('read/status')['push'])

    def test_the_phone_subscribes_without_the_senders_http_client(self):
        """The app bundles no httpx, and only a sender needs it."""
        code = ('import json, sys; sys.modules["httpx"] = None; from imprint import sync_pairs; '
                'sync_pairs.set_push_subscription(json.loads(sys.argv[1])); print(sync_pairs._local_push[1]["endpoint"])')
        subscription = json.dumps({'endpoint': 'https://push.quentistaryo.com/v1/sealed', 'keys': PUSH_KEYS})
        result = subprocess.run([sys.executable, '-P', '-c', code, subscription], capture_output=True, text=True,
                                encoding='utf-8', timeout=60, cwd=APP.parents[4],
                                env={**os.environ, 'PYTHONPATH': str(APP.parents[4]), 'IMPRINT_DATA_DIR': str(self.root)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'https://push.quentistaryo.com/v1/sealed')

    def _as_phone_owner(self):
        # DashboardTests.setUp patches the environment and restores both pins at cleanup.
        os.environ.pop('IMPRINT_DISPATCH_RUN', None)
        os.environ.pop('IMPRINT_WORKSPACE', None)

    def test_the_update_channel_is_the_phones_own_setting(self):
        self._as_phone_owner()
        self.assertEqual(self.api('read/status')['channel'], 'stable')
        self.assertIsNone(self.api('change/update-channel', channel='dev'))
        self.assertEqual(app.update_channel(), 'dev')
        self.assertEqual(self.api('read/status')['channel'], 'dev')
        self.assertEqual(self.request('/api/satellite/change/update-channel', {'channel': 'nightly'})[0], 400)
        self.assertEqual(app.update_channel(), 'dev')

    def test_the_status_says_when_an_exchange_last_found_both_sides_in_sync(self):
        pair = sync_pairs.offer('default', {'fingerprint': 'abc', 'hostname': 'laptop'},
                                sync_ws.SyncPolicy.parse('both'), 'default', 'wss://example.org')
        sync_pairs.save({**pair, 'last_sync': 1000.0, 'last_checked': 2000.0})
        shown = self.api('read/status')['pairs'][0]
        # Data last moved at 1000; the check at 2000 found nothing to exchange (T-56tvw).
        self.assertEqual((shown['last'], shown['checked']), (1000.0, 2000.0))

    def test_the_sidebars_fold_is_kept_on_the_phone_without_an_exchange(self):
        self._as_phone_owner()
        self.assertEqual(self.api('read/status')['sidebar'], 'expanded')
        with patch.object(sync_pairs, 'request_exchange') as exchange:
            self.assertIsNone(self.api('change/sidebar', sidebar='collapsed'))
            exchange.assert_not_called()
        self.assertEqual(self.api('read/status')['sidebar'], 'collapsed')
        self.assertEqual(self.request('/api/satellite/change/sidebar', {'sidebar': 'hidden'})[0], 400)
        self.assertEqual(self.api('read/status')['sidebar'], 'collapsed')

    def test_the_theme_is_kept_on_the_phone_without_an_exchange(self):
        self._as_phone_owner()
        self.assertEqual(self.api('read/status')['theme'], 'system')
        with patch.object(sync_pairs, 'request_exchange') as exchange:
            self.assertIsNone(self.api('change/theme', theme='dark'))
            exchange.assert_not_called()
        self.assertEqual(self.api('read/status')['theme'], 'dark')
        self.assertEqual(self.request('/api/satellite/change/theme', {'theme': 'sepia'})[0], 400)
        self.assertEqual(self.api('read/status')['theme'], 'dark')

    def test_the_page_comes_at_the_size_the_phone_keeps(self):
        """The viewport tag carries the scale, so no other size shows first (ADR 0617)."""
        self._as_phone_owner()
        page = b'<head><meta name="viewport" content="width=device-width, initial-scale=1"/></head>'

        class Page:
            def read(self, path):
                return page if path == 'satellite/index.html' else None

        self.server.close()
        self.server = app.open_dashboard(Page(), None, .858)
        self.addCleanup(self.server.close)
        def drawn(scale):
            return 200, page.replace(b'initial-scale=1', b'initial-scale=' + scale)

        status = self.api('read/status')
        self.assertEqual((status['size'], status['scales']), ('auto', {'auto': .858, 'compact': .772, 'large': 1}))
        self.assertEqual(self.request('/satellite/'), drawn(b'0.858'))
        with patch.object(sync_pairs, 'request_exchange') as exchange:
            self.assertIsNone(self.api('change/size', size='compact'))
            exchange.assert_not_called()
        self.assertEqual(self.api('read/status')['size'], 'compact')
        self.assertEqual(self.request('/satellite/'), drawn(b'0.772'))
        self.assertEqual(self.request('/api/satellite/change/size', {'size': 'huge'})[0], 400)
        self.assertIsNone(self.api('change/size', size='large'))
        self.assertEqual(self.request('/satellite/'), (200, page))

    def test_the_default_device_is_a_laptop_that_syncs_with_the_phone(self):
        """The Devices page's choice is the phone's sync.home_device (ADR 0614)."""
        from imprint.config_schema import resolve
        self._as_phone_owner()
        policy = sync_ws.SyncPolicy.parse('both')
        studio = sync_pairs.offer('default', {'fingerprint': 'studio', 'hostname': 'Studio PC'}, policy, 'team', 'wss://example.org')
        travel = sync_pairs.offer('default', {'fingerprint': 'travel', 'hostname': 'Travel laptop'}, policy, 'home', 'wss://example.org')
        tablet = sync_pairs.offer('default', {'fingerprint': 'tablet', 'hostname': 'Tablet'}, policy, 'default', 'wss://example.org')
        for pair in (studio, travel, {**tablet, 'peer_satellite': True}):
            sync_pairs.save(pair)
        status = self.api('read/status')
        # Another satellite answers nothing, so it is no choice.
        self.assertEqual({row['fingerprint']: row['name'] for row in status['laptops']},
                         {'studio': 'Studio PC', 'travel': 'Travel laptop'})
        self.assertEqual(status['home_device'], '')
        with patch.object(sync_pairs, 'request_exchange') as exchange:
            self.assertIsNone(self.api('change/home-device', fingerprint='studio'))
            exchange.assert_not_called()
        self.assertEqual(resolve('sync.home_device')[0], 'studio')
        self.assertEqual(self.api('read/status')['home_device'], 'studio')
        for wrong in ({'fingerprint': 'tablet'}, {'fingerprint': 'stranger'}, {'fingerprint': None}, {'fingerprint': ['studio']}, {}):
            with self.subTest(wrong):
                self.assertEqual(self.request('/api/satellite/change/home-device', wrong)[0], 400)
        self.assertEqual(self.api('read/status')['home_device'], 'studio')
        # Paused, it answers nothing and shows as no choice; resumed, the choice is back.
        sync_pairs.save({**sync_pairs.get(studio['id']), 'enabled': False})
        self.assertEqual(self.api('read/status')['home_device'], '')
        self.assertEqual([row['fingerprint'] for row in self.api('read/status')['laptops']], ['travel'])
        sync_pairs.save({**sync_pairs.get(studio['id']), 'enabled': True})
        self.assertEqual(self.api('read/status')['home_device'], 'studio')
        self.assertIsNone(self.api('change/home-device', fingerprint=''))
        self.assertEqual(self.api('read/status')['home_device'], '')

    def test_the_devices_page_reads_and_changes_the_phones_own_pairings(self):
        """read/peers and change/peer answer the desktop's Paired devices card (ADR 0560)."""
        policy = sync_ws.SyncPolicy.parse('both')
        studio = sync_pairs.offer('default', {'fingerprint': 'studio', 'hostname': 'Studio PC', 'os': 'Windows', 'user': 'a'},
                                  policy, 'team', 'wss://relay.example.org')
        old = sync_pairs.offer('default', {'fingerprint': 'old', 'hostname': 'Old box', 'os': 'Linux', 'user': 'a'},
                               policy, 'home', 'wss://relay.example.org')
        for pair in (studio, old):
            sync_pairs.save(pair)
        peers = {p['peer']['hostname']: p for p in self.api('read/peers')}
        self.assertEqual(set(peers), {'Studio PC', 'Old box'})
        self.assertEqual((peers['Studio PC']['id'], peers['Studio PC']['remote_workspace'], peers['Studio PC']['state'],
                          peers['Studio PC']['lets_peer_answer']), (studio['id'], 'team', 'active', False))
        self.assertNotIn(studio['secret'], json.dumps(peers))
        self.assertNotIn(studio['room'], json.dumps(peers))

        def refused(**body):
            status, response = self.request('/api/satellite/change/peer', body)
            self.assertEqual(status, 400, response)
            return json.loads(response)['error']

        with patch.object(sync_pairs, 'request_exchange') as exchange, patch.object(live_link, 'recheck'):
            # Sync now asks for an exchange with that pairing alone.
            self.assertIsNone(self.api('change/peer', id=studio['id'], action='sync'))
            exchange.assert_called_once_with([studio['id']])
            # A pause leaves the pairing listed and out of the status's syncing pairs, and Sync now waits for a resume.
            self.api('change/peer', id=studio['id'], action='enabled', enabled=False)
            self.assertFalse(next(p for p in self.api('read/peers') if p['id'] == studio['id'])['enabled'])
            self.assertEqual([p['name'] for p in self.api('read/status')['pairs']], ['Old box'])
            self.assertEqual(refused(id=studio['id'], action='sync'), 'Resume automatic sync with this device first')
            self.api('change/peer', id=studio['id'], action='enabled', enabled=True)
            # A name for the laptop on this phone, which its pages show from then on.
            self.api('change/peer', id=studio['id'], action='name', name='Desk')
            self.assertEqual(next(p for p in self.api('read/peers') if p['id'] == studio['id'])['peer'],
                             {'fingerprint': 'studio', 'hostname': 'Desk', 'own_name': 'Studio PC', 'os': 'Windows', 'user': 'a'})
            self.assertIn('Desk', [p['name'] for p in self.api('read/status')['pairs']])
            self.assertIn('at most 64', refused(id=studio['id'], action='name', name='x' * 65))
            self.api('change/peer', id=studio['id'], action='name', name='')
            # Forgetting and removing need the card's confirmation, as on the desktop.
            self.assertIn('confirmation', refused(id=studio['id'], action='forget'))
            self.api('change/peer', id=studio['id'], action='forget', confirm=True)
            self.assertEqual(next(p for p in self.api('read/peers') if p['id'] == studio['id'])['state'], 'forget_pending')
            self.assertIn('confirmation', refused(id=old['id'], action='remove'))
            self.api('change/peer', id=old['id'], action='remove', confirm=True)
            self.assertEqual([p['id'] for p in self.api('read/peers')], [studio['id']])
            # The phone runs no agents: it gives a laptop no grant to answer or start them.
            self.assertIn('action must be', refused(id=studio['id'], action='lets_peer_answer', enabled=True))
            self.assertEqual(refused(id='missing', action='sync'), 'Unknown pairing')
            exchange.assert_called_once_with([studio['id']])


def _call_arguments(source, opening):
    """The argument text of each call that starts with `opening`, across lines."""
    calls = []
    start = source.find(opening)
    while start != -1:
        depth, end = 1, start + len(opening)
        while depth:
            depth += {'(': 1, ')': -1}.get(source[end], 0)
            end += 1
        calls.append(source[start + len(opening):end - 1])
        start = source.find(opening, end)
    return calls


class PhoneBoardTests(unittest.TestCase):
    """read/board and read/progress answer from the Board the phone synced, in
    the shapes the desktop's BoardView and progress read (T-6pk6c)."""
    setUp = DashboardTests.setUp
    request = DashboardTests.request
    api = DashboardTests.api

    def synced_board(self):
        """A laptop's Board, sent to the phone as one delta sync sends it: a
        Feature with two Tasks, one held by an agent and one waiting on it,
        and a Done Task of another project."""
        config.register_workspace('laptop')
        ada = tasks.agent('conversation:c1', name='ada', client='claude-code')
        with patch.object(tasks.actors, '_device', return_value='laptop-device'):
            feature = tasks.create('Checkout', project='shop', kind='feature', workspace='laptop')['id']
            held = tasks.create('Fix the total', project='shop', feature=feature, status='ready', tags=['cart'],
                                acceptance=['Tax included'], workspace='laptop')['id']
            waiting = tasks.create('Search box', project='shop', feature=feature, priority='P1', blockers=[held],
                                   workspace='laptop')['id']
            tasks.claim(held, actor=ada, workspace='laptop')
            done = tasks.create('Old idea', project='notes', status='ready', acceptance=['Kept'], workspace='laptop')['id']
            tasks.move(done, 'review', workspace='laptop')
            tasks.move(done, 'done', workspace='laptop')
        keys = sync_delta.wanted({'tasks': tasks.sync_manifest('laptop')}, {'tasks': tasks.sync_manifest('default')})
        for number, stream in enumerate(sync_delta.export_chunks('laptop', {'tasks': keys['tasks']})):
            buffer = self.root / f'tasks-{number}.jsonl'
            buffer.write_text('\n'.join(stream), encoding='utf-8')
            sync_ws.process_import_buffer(str(buffer), 'default', datasets=sync_ws.ALL_DATASETS)
        return feature, held, waiting, done

    def laptop_only(self):
        """What only a laptop knows fails the read: its Dispatcher runs, and
        whether a Done Task's work has landed."""
        from imprint import landing
        from imprint.dispatch import feature_status, store
        guards = [patch.object(store, 'recent', side_effect=AssertionError('Dispatcher runs')),
                  patch.object(store, 'runs_of', side_effect=AssertionError('Dispatcher runs')),
                  patch.object(feature_status, 'attach', side_effect=AssertionError('Feature landing')),
                  patch.object(landing, 'attach', side_effect=AssertionError('Task landing'))]
        for guard in guards:
            guard.start()
            self.addCleanup(guard.stop)

    def test_the_board_is_the_desktops_board_data_with_its_features(self):
        feature, held, waiting, done = self.synced_board()
        self.laptop_only()
        board = self.api('read/board')
        self.assertEqual(set(board), {'workspace', 'columns', 'total', 'options', 'autonomy', 'features'})
        self.assertEqual(list(board['columns']), list(tasks.STATUSES))
        self.assertEqual(board['total'], 3)
        self.assertIn(board['autonomy'], tasks.AUTONOMY)
        [card] = board['columns']['in_progress']
        self.assertEqual((card['id'], card['priority'], card['tags'], card['feature'], card['feature_title']),
                         (held, 'P2', ['cart'], feature, 'Checkout'))
        self.assertEqual({key: card['holder'][key] for key in ('name', 'client', 'device')},
                         {'name': 'ada', 'client': 'claude-code', 'device': 'laptop-device'})
        self.assertEqual((card['stale'], card['blocking'], card['acceptance']), (False, [waiting], ['Tax included']))
        [blocked] = board['columns']['backlog']
        self.assertEqual((blocked['id'], blocked['priority'], blocked['blockers'], blocked['open_blockers'], blocked['holder']),
                         (waiting, 'P1', [held], [held], None))
        [old] = board['columns']['done']
        self.assertEqual(old['id'], done)
        self.assertNotIn('landing', old)  # only a laptop knows whether it landed
        [group] = board['features']
        self.assertEqual((group['id'], group['kind'], group['status'], group['tasks'], group['progress']),
                         (feature, 'feature', 'in_progress', sorted([held, waiting]), {'done': 0, 'working': 1, 'total': 2}))
        self.assertEqual(board['options'], {'projects': ['notes', 'shop'], 'tags': ['cart'], 'assignees': [],
                                            'holders': ['ada'], 'features': [{'id': feature, 'title': 'Checkout'}]})

        # The desktop's filters narrow the columns; the options still offer the whole Board.
        only = self.api('read/board', project='notes')
        self.assertEqual(([t['id'] for t in only['columns']['done']], only['total'], only['features']), ([done], 1, []))
        self.assertEqual(only['options']['projects'], ['notes', 'shop'])
        of_feature = self.api('read/board', feature=feature, holder='ada')
        self.assertEqual([t['id'] for status in tasks.STATUSES for t in of_feature['columns'][status]], [held])
        self.assertEqual(self.request('/api/satellite/read/board', {'workspace': 'laptop'})[0], 400)

    def test_statistics_read_the_synced_board_and_landing_answers_offline(self):
        from imprint import landing
        _, _, _, done = self.synced_board()
        self.laptop_only()
        self.enterContext(patch.object(landing, 'refresh', side_effect=AssertionError('laptop refresh')))
        report = self.api('read/stats')
        self.assertEqual(report['periods'][0], {'days': 1, 'new': 3, 'started': 1, 'review': 1,
                                                'landed': 0, 'unknown': 1})
        self.assertEqual(report['daily']['started'][-1], 1)
        tasks.sync_import([{'type': 'setting', 'key': f'landing:{done}', 'updated_at': time.time(),
                            'value': json.dumps({'landed': True, 'device': 'laptop-device'})}])
        notes = self.api('read/stats', project='notes')
        self.assertEqual(notes['project'], 'notes')
        self.assertEqual(notes['daily']['landed'], [0] * 29 + [1])
        self.assertEqual(notes['periods'][1], {'days': 7, 'new': 1, 'started': 0, 'review': 1,
                                               'landed': 1, 'unknown': 0})
        self.assertEqual(self.request('/api/satellite/read/stats', {'workspace': 'laptop'})[0], 400)

    def test_progress_counts_the_projects_and_features_of_the_synced_board(self):
        feature, held, waiting, done = self.synced_board()
        self.laptop_only()
        progress = self.api('read/progress')
        self.assertEqual(progress, tasks.progress(workspace='default'))
        shop, notes = sorted(progress['projects'], key=lambda p: p['name'], reverse=True)
        self.assertEqual((shop['name'], shop['total'], shop['done'], shop['blocked']), ('shop', 2, 0, 1))
        self.assertEqual({k: v for k, v in shop['counts'].items() if v}, {'backlog': 1, 'in_progress': 1})
        self.assertEqual((notes['name'], notes['total'], notes['done'], notes['days_left']), ('notes', 1, 1, 0))
        [group] = progress['features']
        self.assertEqual((group['id'], group['title'], group['project'], group['total'], group['done']),
                         (feature, 'Checkout', 'shop', 2, 0))
        self.assertEqual(self.api('read/progress', feature=feature), {'projects': [], 'features': [group]})
        self.assertEqual([p['name'] for p in self.api('read/progress', project='notes')['projects']], ['notes'])
        self.assertEqual(self.request('/api/satellite/read/progress', {'workspace': 'laptop'})[0], 400)

    def test_a_task_is_the_desktops_task_details_without_what_only_a_laptop_knows(self):
        """read/task answers what the desktop's /api/tasks/{id} answers, so
        the tablet opens the desktop's TaskDrawer on it (T-3ndz4)."""
        from imprint import landing, tasks_api
        feature, held, waiting, done = self.synced_board()
        # details() starts Landing's background refresh for the Done Task: a thread that held this test's
        # stores open as its temp folder went (WinError 32 on Windows CI), as in test_dispatch_unlanded.
        self.enterContext(patch.object(landing, '_refresh_later'))
        desktop = {task: tasks_api.details(task) for task in (held, done)}
        self.laptop_only()
        details = self.api('read/task', id=held)
        self.assertEqual(set(details), {'task', 'history', 'handoff', 'related', 'question'})
        # The review's evidence rests on the laptop's own records of its sessions and checks (ADR 0660).
        self.assertEqual({key: details[key] for key in ('task', 'history', 'handoff', 'related')},
                         {key: value for key, value in desktop[held].items() if key != 'evidence'})
        self.assertEqual((details['task']['generation'], details['task']['acceptance'], details['question']),
                         (0, ['Tax included'], None))
        self.assertEqual(details['handoff']['previous_holder']['name'], 'ada')
        self.assertEqual(set(details['related']), {feature, waiting})
        self.assertEqual(details['related'][waiting]['status'], 'backlog')
        self.assertEqual([event['kind'] for event in details['history']][:2], ['created', 'claimed'])
        # A Done Task's landing is left out: only a laptop knows whether its work landed.
        old = self.api('read/task', id=done)
        self.assertNotIn('landing', old['task'])
        self.assertEqual(old['task'], {k: v for k, v in desktop[done]['task'].items() if k != 'landing'})
        status, error = self.request('/api/satellite/read/task', {'id': 'T-zzzzz'})
        self.assertEqual(status, 400, error)

    def test_the_drawers_comment_move_and_answer_change_the_local_board_offline_and_sync(self):
        """The TaskDrawer's changes go through the phone's change/* views with
        the fields the desktop sends, need no laptop, and offer the change for
        the next exchange as every change does."""
        feature, held, waiting, done = self.synced_board()
        self.laptop_only()
        ada = tasks.agent('conversation:c1', name='ada', client='claude-code')
        with patch.object(sync_pairs, 'request_exchange') as exchange, \
                patch.object(live_link, 'call', side_effect=AssertionError('the live link')):
            self.assertIsNone(self.api('change/comment', id=held, text='Use the gross total', to=['ada']))
            [comment] = self.api('read/task', id=held)['task']['comments']
            self.assertEqual((comment['text'], comment['to'], comment['by']['kind']), ('Use the gross total', ['ada'], 'user'))
            self.api('change/comment', id=waiting, text='Later')
            self.assertEqual(self.api('read/task', id=waiting)['task']['comments'][0]['to'], [])
            status, error = self.request('/api/satellite/change/comment', {'id': held, 'text': 'x', 'to': 'ada'})
            self.assertEqual(status, 400, error)

            # A move, and a card dragged above another in its column.
            first = tasks.create('Coupons', project='shop', status='ready', acceptance=['Codes work'])['id']
            second = tasks.create('Gift cards', project='shop', acceptance=['Balance shown'])['id']
            self.api('change/move', id=second, status='ready')
            self.assertEqual([t['id'] for t in self.api('read/board')['columns']['ready']], [first, second])
            self.api('change/move', id=second, status='ready', position=-1)
            self.assertEqual([t['id'] for t in self.api('read/board')['columns']['ready']], [second, first])

            # A Question answered by its option's number; the answer says whether work went back.
            tasks.block(waiting, 'Which search?', actor=ada, options=['Prefix', 'Fuzzy'], recommendation='Prefix',
                        category='decision')
            question = self.api('read/task', id=waiting)['question']
            self.assertEqual((question['text'], question['options'], question['recommendation'], question['assumed']),
                             ('Which search?', ['Prefix', 'Fuzzy'], 0, None))
            self.assertEqual(self.api('change/question', id=waiting, question=question['id'], option=2),
                             {'reopened': False, 'follow_up': None})
            answered = self.api('read/task', id=waiting)
            self.assertEqual((answered['task']['blocked'], answered['question']), (None, None))
            self.assertEqual(answered['task']['comments'][-1]['text'], 'Answer to the Question "Which search?": Fuzzy')
        self.assertEqual(exchange.call_count, 5)

    def test_an_unsynced_phone_has_an_empty_board_and_no_progress(self):
        self.assertEqual(self.api('read/progress'), {'projects': [], 'features': []})
        board = self.api('read/board')
        self.assertEqual((board['total'], board['features'], board['options']['projects']), (0, [], []))
        self.assertFalse((self.root / 'tasks.sqlite3').exists())

    def test_core_scopes_include_synced_board_projects_and_projects_in_the_memories(self):
        self.synced_board()
        core_memories.record('I keep a garden', scope='garden', evidence=[{'project': 'journal'}])
        core_memories.add('Keep it short', scope='shop')
        core_memories.add('Use metric units')
        self.assertEqual(self.api('read/core')['projects'], ['garden', 'journal', 'notes', 'shop'])


class PhoneCoreTests(unittest.TestCase):
    setUp = DashboardTests.setUp
    request = DashboardTests.request
    api = DashboardTests.api

    def change(self, action='save-core', **fields):
        with patch.object(sync_pairs, 'request_exchange') as exchange:
            answer = self.api('change/' + action, **fields)
            exchange.assert_called_once_with()
        return answer

    def refused(self, action='save-core', **fields):
        with patch.object(sync_pairs, 'request_exchange') as exchange:
            status, body = self.request('/api/satellite/change/' + action, fields)
            self.assertEqual(status, 400, body)
            exchange.assert_not_called()
        return json.loads(body)['error']

    def test_write_and_edit_a_guideline_from_records(self):
        records = [core_memories.record(text)['id'] for text in ('Short emails', 'Short replies')]
        secret = 'ghp_' + 'a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8'
        made = self.change(text='Keep it short ' + secret, kind='instruction', scope='shop', covers=records)
        self.assertEqual((made['kind'], made['scope'], made['covers']), ('instruction', 'shop', records))
        self.assertIn('[REDACTED:', made['text'])
        edited = self.change(id=made['id'], version=made['updated_at'], text='Be brief ' + secret,
                             kind='preference', scope='*')
        self.assertEqual((edited['kind'], edited['scope'], edited['covers']), ('preference', '*', records))
        self.assertIn('Be brief [REDACTED:', edited['text'])
        self.assertNotIn(secret, core_memories.get(made['id'])['text'])

    def test_approve_reject_and_undo_a_rewrite_or_a_plain_proposal(self):
        original = core_memories.add('Use tabs')['id']
        for proposal in (core_memories.propose_guideline('Use spaces', amends=original,
                                                         conflicts=[{'id': original, 'reason': 'Indentation'}]),
                         core_memories.propose_guideline('Use metric units')):
            key = proposal['id']
            for decision in ('active', 'retired'):
                version = {'version': proposal['updated_at']} if decision == 'active' else {}
                decided = self.change(id=key, state=decision, **version)
                self.assertEqual(decided['state'], decision)
                if decision == 'active':
                    self.assertIsNotNone(decided['approved_at'])
                replaced = decision == 'active' and proposal['amends']
                self.assertEqual(core_memories.get(original)['state'], 'retired' if replaced else 'active')
                undone = self.change(id=key, state='proposed')
                self.assertEqual((undone['state'], undone['approved_at']), ('proposed', None))
                self.assertEqual(core_memories.get(original)['state'], 'active')

    def test_settle_and_reopen_a_records_conflict(self):
        earlier = core_memories.record('Spaces')['id']
        newer = core_memories.record('Tabs')['id']
        core_memories.flag_conflict(newer, earlier, 'Indentation')
        for keep in ('newer', 'older', 'both'):
            answer = self.change('resolve-core', id=newer, keep=keep)
            self.assertEqual({m['id'] for m in answer['changed']}, {newer, earlier} if keep == 'newer' else {newer})
            self.assertEqual(core_memories.get(earlier)['state'], 'retired' if keep == 'newer' else 'active')
            self.assertEqual(core_memories.get(newer)['state'], 'retired' if keep == 'older' else 'active')
            self.assertEqual(core_memories.get(newer)['conflicts'][0]['resolution'], keep)
            self.change('resolve-core', id=newer, keep='open')
            self.assertEqual(core_memories.get(newer)['conflicts'][0]['resolution'], '')
            self.assertEqual({m['id'] for m in core_memories.list_all('active')}, {newer, earlier})

    def test_only_the_version_shown_can_be_approved_restored_or_edited(self):
        proposed = core_memories.propose_guideline('Keep it short')
        retired = self.change(id=core_memories.add('Use tabs')['id'], state='retired')
        for shown in (proposed, retired):
            key = shown['id']
            revised = core_memories.update(key, text=shown['text'] + ' in emails')
            for fields in ({'state': 'active'}, {'text': 'Stale'}, {'kind': 'fact'}, {'scope': 'shop'}):
                self.assertIn('changed after it was shown', self.refused(id=key, version=shown['updated_at'], **fields))
                self.assertEqual(core_memories.get(key), revised)
            row = next(m for m in self.api('read/core')['memories'] if m['id'] == key)
            self.assertEqual(row, revised)
            self.assertEqual(self.change(id=key, state='active', version=row['updated_at'])['state'], 'active')

    def test_bad_changes_leave_the_store_alone(self):
        row = core_memories.add('Original')
        key = row['id']
        for fields in ({'text': 'New', 'origin': 'agent'}, {'text': 'New', 'covers': key},
                       {'id': key, 'text': 'No version'}, {'id': key, 'kind': 'fact', 'version': None},
                       {'id': key, 'state': 'unknown'}, {'id': key, 'state': 'retired', 'extra': 1},
                       {'id': key, 'state': 'active', 'version': 'bad'}, {'id': key, 'approved_at': 1}):
            with self.subTest(fields=fields):
                self.refused(**fields)
        self.assertIn('keep', self.refused('resolve-core', id=key, keep='neither'))
        self.assertIn('extra', self.refused('resolve-core', id=key, keep='open', extra=1))
        for action, fields in [('save-core', {'state': 'retired'}), ('resolve-core', {'keep': 'both'})]:
            self.assertIn('core memory', self.refused(action, id='f' * 32, **fields))
        self.assertEqual(core_memories.list_all(), [row])

    def test_offline_decisions_reach_the_other_device_at_the_next_paired_exchange(self):
        proposal = core_memories.propose_guideline('Use metric units')
        retired = core_memories.add('Always use miles')['id']
        earlier = core_memories.record('Spaces')['id']
        newer = core_memories.record('Tabs')['id']
        core_memories.flag_conflict(newer, earlier, 'Indentation')
        # Both stores start with the same rows. Core memories belong to the device, across workspaces.
        initial = core_memories.list_all()
        laptop = self.root / 'laptop'
        with patch.object(config, 'get_data_dir', return_value=laptop):
            core_memories.import_records(initial)
            remote = core_memories.manifest()

        approved = self.change(id=proposal['id'], state='active', version=proposal['updated_at'])
        self.change(id=retired, state='retired')
        self.change('resolve-core', id=newer, keep='newer')
        keys = sync_delta.wanted(sync_delta.small_manifest('default'), {'core': remote})
        chunks = list(sync_delta.export_chunks('default', {'core': keys['core']}))
        with patch.object(config, 'get_data_dir', return_value=laptop):
            for index, chunk in enumerate(chunks):
                buffer = laptop / f'core-{index}.jsonl'
                buffer.write_text('\n'.join(chunk), encoding='utf-8')
                sync_ws.process_import_buffer(str(buffer), 'default', datasets=sync_ws.ALL_DATASETS)
            self.assertEqual(core_memories.get(proposal['id']), approved)
            self.assertIn('Use metric units', core_memories.session_text())
            self.assertEqual(core_memories.get(retired)['state'], 'retired')
            self.assertEqual(core_memories.get(earlier)['state'], 'retired')
            self.assertEqual(core_memories.get(newer)['conflicts'][0]['resolution'], 'newer')


class ReleaseBuildTests(unittest.TestCase):
    def test_every_object_handed_to_python_keeps_its_names_in_release_builds(self):
        """R8 renames what Python calls by name unless proguard-rules.pro keeps
        it: the release APK lost CloudKeys.load/save/clear that way."""
        android = APP.parents[2]
        kotlin = '\n'.join(path.read_text(encoding='utf-8')
                           for path in (android / 'src/main/kotlin').rglob('*.kt'))
        # Only the app's own classes: R8 leaves a library's alone, such as the
        # JSONObject that Alarms.kt turns into a string before handing it over.
        declared = set(re.findall(r'\bclass\s+(\w+)', kotlin))
        handed = {name for call in _call_arguments(kotlin, 'callAttr(')
                  for name in re.findall(r'\b([A-Z]\w*)\(', call)} & declared
        self.assertTrue({'PairKeys', 'DashboardAssets', 'CloudKeys', 'AlarmHost'} <= handed, handed)
        rules = (android / 'proguard-rules.pro').read_text(encoding='utf-8')
        for name in sorted(handed):
            self.assertIn(f'-keep class com.istaryo.satellite.{name} {{ public *; }}', rules)


class RotationTests(unittest.TestCase):
    def test_turning_the_screen_keeps_the_unlocked_app_instead_of_locking_it(self):
        """Without configChanges a rotation recreates MainActivity: onStop
        destroys the WebView and locks the app, so every turn of a tablet
        asked for the fingerprint again and lost the open page (T-3dqp1)."""
        import xml.etree.ElementTree as ET
        android = APP.parents[2]
        name = '{http://schemas.android.com/apk/res/android}'
        root = ET.parse(android / 'src/main/AndroidManifest.xml').getroot()
        main = next(a for a in root.iter('activity') if a.get(name + 'name') == '.MainActivity')
        kept = set((main.get(name + 'configChanges') or '').split('|'))
        self.assertLessEqual({'orientation', 'screenSize', 'screenLayout', 'smallestScreenSize',
                              'keyboard', 'keyboardHidden', 'navigation'}, kept)
        # Leaving the app still locks it.
        activity = (android / 'src/main/kotlin/com/istaryo/satellite/MainActivity.kt').read_text(encoding='utf-8')
        stop = activity[activity.index('override fun onStop()'):]
        stop = stop[:stop.index('super.onStop()')]
        self.assertIn('picker.choices.active && !pickerLocked && !isFinishing', stop)
        self.assertIn('dashboard?.put("locked", true)', stop)
        self.assertIn('else closeDashboard()', stop)
        close = activity[activity.index('private fun closeDashboard()'):activity.index('private fun showLock(')]
        # The page is hidden and let go before its last words are waited for (ADR 0593).
        wait = close.index('PageClose(')
        for now in ('web = null', 'dashboard = null', 'view.visibility = View.INVISIBLE'):
            self.assertLess(close.index(now), wait)
        self.assertIn('view.destroy()', close[wait:])
        self.assertIn('it.callAttr("close")', close[wait:])
        self.assertIn('showLock(LockScreen.State.LOCKED)', close)
        show = activity[activity.index('private fun showLock('):activity.index('private fun hideLock()')]
        self.assertIn('lock.show(state)', show)

    def test_actions_that_wait_long_run_off_the_lifecycle_executor(self):
        activity = (APP.parent / 'kotlin/com/istaryo/satellite/MainActivity.kt').read_text(encoding='utf-8')
        action = activity[activity.index('private fun confirmAction('):activity.index('private fun unlocked()')]
        self.assertIn('if (AgentActions.slow(op, body)) Thread(act, "istaryo-action").start() else Satellite.executor.execute(act)',
                      action)
        actions = (APP.parent / 'kotlin/com/istaryo/satellite/AgentActions.kt').read_text(encoding='utf-8')
        self.assertIn('fun slow(op: String?, body: JSONObject?) = op == "start" || files(body) > 0', actions)
        self.addCleanup(satellite_staged.clear)
        file = {'name': 'a.txt', 'mime': '', 'data': 'YQ=='}
        with patch.object(live_link, 'call', return_value={}) as send:
            staged = satellite_staged.add({'attachments': [file]})
            app.confirmed_action(json.dumps({'op': 'message', 'fingerprint': 'laptop', 'body': {'agent': 'a', 'staged': staged}}))
        body = {'agent': 'a', 'attachments': [file]}
        send.assert_called_once_with('laptop', 'message', body, live_link.UPLOAD_TIMEOUT + 4 / live_link.UPLOAD_RATE)


class WorkerTests(unittest.TestCase):
    def test_periodic_and_foreground_share_one_watcher_until_both_finish(self):
        owner = app.Sync()
        runs = []

        async def watch():
            runs.append('start')
            try:
                await asyncio.Event().wait()
            finally:
                runs.append('stop')

        async def links(report):
            self.assertEqual(report(), {'agents': []})
            await asyncio.Event().wait()

        with patch.object(app, '_sync', owner), patch.object(sync_pairs, 'request_exchange', return_value=3), \
                patch.object(sync_pairs, 'run', watch), patch.object(live_link, 'run', links), \
                patch.object(sync_pairs, 'pairs', return_value=[]):
            app.foreground(True)
            try:
                thread = owner.thread
                app.periodic()
                self.assertIs(thread, owner.thread)
                self.assertTrue(thread.is_alive())
                self.assertEqual(owner.users, {'service'})
                # Echo's window over other apps opens as Ranyar leaves, and goes as it comes back.
                app.foreground(True, 'echo')
                app.foreground(False)
                self.assertTrue(thread.is_alive())
                app.foreground(True)
                app.foreground(False, 'echo')
                self.assertIs(thread, owner.thread)
                self.assertTrue(thread.is_alive())
            finally:
                app.foreground(False)
            self.assertEqual(runs, ['start', 'stop'])
            self.assertFalse(thread.is_alive())

    def test_echos_window_over_other_apps_holds_the_links_itself(self):
        # Ranyar stops its own as it leaves the screen, which is when that window can show.
        kotlin = APP.parent / 'kotlin/com/istaryo/satellite'
        answers = (kotlin / 'EchoAnswers.kt').read_text(encoding='utf-8')
        window = (kotlin / 'EchoSession.kt').read_text(encoding='utf-8')
        self.assertIn('callAttr("foreground", on, "echo")', answers)
        self.assertRegex(answers, r'(?s)fun open\(\) = hold\(true\).*fun close\(\) \{[^}]*hold\(false\)')
        self.assertRegex(window, r'(?s)private fun load\(\) \{.*answers\.open\(\)')
        self.assertRegex(window, r'(?s)private fun close\(\) \{.*answers\.close\(\)')


class PairTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_way_offer_stops_before_persistence(self):
        async def session(*args, **kwargs):
            yield {'type': 'plan', 'pull': True, 'push': False}
            self.fail('A one-way offer reached request_pair')

        with patch.object(sync_ws, 'receive_session', session):
            with self.assertRaisesRegex(ValueError, 'both directions'):
                await app.Pairing().join(('relay', 'room', 'pin'))

    async def test_explicit_approval_is_bound_to_the_session_before_a_two_way_pair(self):
        async def session(relay, room, pin, workspace, policy, remember):
            self.assertTrue(remember and policy.send and policy.receive)
            yield {'type': 'session', 'session_id': 'session'}
            yield {'type': 'confirm_push', 'hostname': 'laptop', 'fingerprint': 'peer'}
            approve.assert_called_once_with('session', 'accept')
            yield {'type': 'plan', 'pull': True, 'push': True}
            yield {'type': 'paired', 'pair_id': 'pair'}

        pairing = app.Pairing()
        with patch.object(sync_ws, 'receive_session', session), patch.object(sync_ws, 'submit_approval') as approve, \
                patch.object(sync_pairs, 'request_exchange') as exchange:
            job = asyncio.create_task(pairing.join(('relay', 'room', 'pin')))
            await asyncio.sleep(0)
            self.assertEqual(pairing.state['fingerprint'], 'peer')
            with self.assertRaises(ValueError):
                pairing.confirm('other')
            approve.assert_not_called()
            pairing.confirm('session')
            await asyncio.wait_for(job, 5)
            exchange.assert_called_once_with(['pair'])

    def test_a_repeated_confirm_for_the_confirmed_session_is_accepted(self):
        """The page's button is enabled again once the first confirm returns,
        while its status poll may still show the confirm stage: the same
        session confirmed again, while it connects or once it paired, is
        accepted, and only another session's confirm has expired."""
        async def session(*args, **kwargs):
            yield {'type': 'session', 'session_id': 'session'}
            yield {'type': 'confirm_push', 'hostname': 'laptop', 'fingerprint': 'peer'}
            pairing.confirm('session')  # again, while it connects
            yield {'type': 'plan', 'pull': True, 'push': True}
            yield {'type': 'paired', 'pair_id': 'pair'}

        pairing = app.Pairing()
        with patch.object(sync_ws, 'parse_code', return_value=('relay', 'room', 'pin')), \
                patch.object(sync_ws, 'receive_session', session), \
                patch.object(sync_ws, 'submit_approval') as approve, \
                patch.object(sync_pairs, 'request_exchange'), patch.object(live_link, 'recheck'):
            pairing.start('code')
            joining = pairing.pending
            deadline = time.monotonic() + 5
            while pairing.state.get('stage') != 'confirm' and time.monotonic() < deadline:
                time.sleep(.01)
            pairing.confirm('session')
            joining.join(5)
            self.assertEqual(pairing.state, {'stage': 'paired'})
            pairing.confirm('session')  # again, once it paired
            approve.assert_called_once_with('session', 'accept')
            with self.assertRaisesRegex(ValueError, 'expired'):
                pairing.confirm('other')


class LaptopSummaryTests(unittest.TestCase):
    """read/summary (ADR 0557): the home laptop's memory summary, kept on the
    phone with its time and served from there when no laptop answers."""

    setUp, request, api = DashboardTests.setUp, DashboardTests.request, DashboardTests.api
    TOKEN = 'ghp_' + 'a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8'
    LAPTOP = {'fingerprint': 'laptop', 'name': 'Studio PC', 'online': True}

    def answer(self):
        """What a laptop sends, with more than the phone keeps: a list it
        should not have sent, a long title holding a key, fifteen sources."""
        return {'device': 'Studio PC', 'built_at': 1766300000.5, 'stale': False, 'total': 1234, 'added_7d': 56,
                'project_count': 7, 'source_count': 89, 'topic_count': 12, 'lang_count': 3,
                'projects': [['secret-project', 1000]], 'refresh_error': 'at /home/someone',
                'timeline': [{'month': '2026-12', 'count': 56, 'extra': 'x'}] * 20,
                'recent': [{'title': f'Plan {self.TOKEN} ' + 'z' * 300, 'project': 'launch', 'kind': 'conversation',
                            'time': 1766299000.0, 'memories': 4, 'source': '/home/someone/talk.jsonl'}]
                + [{'title': f'file{i}.md', 'project': 'launch', 'kind': 'other', 'time': 1766290000.0 - i,
                    'memories': 1} for i in range(14)]}

    def pair(self, enabled=True):
        sync_pairs.save({'id': 'pair-1', 'peer': {'fingerprint': 'laptop', 'hostname': 'Studio PC'},
                         'workspace': 'default', 'remote_workspace': 'team', 'state': 'active', 'enabled': enabled,
                         'direction': 'both', 'relay': 'wss://example.org', 'room': 'room', 'secret': 'secret',
                         'created_at': time.time()})

    def laptop(self, *ops, answer=None, error=None):
        """A laptop online serving ``ops``: home_call answers ``answer`` or raises ``error``."""
        import contextlib

        def home_pair(op, workspace=''):
            if op not in ops:
                raise live_link.LinkError(f'No linked device serves {op} for this workspace')
            return 'laptop', 'pair-1'
        stack = contextlib.ExitStack()
        stack.enter_context(patch.object(live_link, 'home_pair', side_effect=home_pair))
        stack.enter_context(patch.object(live_link, 'peers', return_value=[self.LAPTOP]))
        self.call = stack.enter_context(patch.object(live_link, 'home_call', return_value=answer, side_effect=error))
        return stack

    def test_the_answer_is_bounded_kept_and_served_with_its_time_when_no_laptop_answers(self):
        import satellite_home
        self.pair()
        with self.laptop('search', 'summary', answer=self.answer()):
            live = self.api('read/summary')
        self.call.assert_called_once_with('summary', {}, satellite_home.SEARCH_TIMEOUT, device='laptop', pair_id='pair-1')
        self.assertEqual(set(live), {'state', 'received_at', 'summary'})
        self.assertEqual(live['state'], 'live')
        self.assertAlmostEqual(live['received_at'], time.time(), delta=30)
        laptop = live['summary']
        self.assertEqual(set(laptop), {'device', 'built_at', 'stale', 'total', 'added_7d', 'project_count', 'source_count',
                                       'topic_count', 'lang_count', 'timeline', 'recent'})
        self.assertEqual((laptop['device'], laptop['built_at'], laptop['total'], laptop['source_count']),
                         ('Studio PC', 1766300000.5, 1234, 89))
        self.assertEqual(laptop['timeline'], [{'month': '2026-12', 'count': 56}] * 12)
        self.assertEqual(len(laptop['recent']), 10)
        first = laptop['recent'][0]
        self.assertEqual(set(first), {'title', 'project', 'kind', 'time', 'memories'})
        self.assertTrue(first['title'].startswith('Plan [REDACTED:'), first['title'])
        self.assertEqual(len(first['title']), 120)
        self.assertEqual(laptop['recent'][1]['kind'], 'document')
        kept_file = (self.root / 'laptop-summary.json').read_text(encoding='utf-8')
        for leaked in (self.TOKEN, 'secret-project', '/home/someone', 'z' * 200):
            self.assertNotIn(leaked, json.dumps(live))
            self.assertNotIn(leaked, kept_file)
        # The laptop goes offline, times out or refuses: the kept answer, marked with when it came.
        for ops, error, reason in (((), None, 'No paired laptop is reachable'),
                                   (('summary',), live_link.LinkError('The home device did not answer in time'),
                                    'Studio PC could not answer: The home device did not answer in time'),
                                   (('summary',), live_link.Refused('summary failed on this device'),
                                    'Studio PC could not answer: summary failed on this device')):
            with self.laptop(*ops, error=error):
                kept = self.api('read/summary')
            self.assertEqual(kept['state'], 'kept')
            self.assertEqual((kept['received_at'], kept['summary']), (live['received_at'], laptop))
            self.assertTrue(kept['reason'].startswith(reason), kept['reason'])

    def test_with_no_answer_ever_kept_it_says_so_rather_than_showing_zeros(self):
        self.pair()
        for ops, answer, said in (((), None, 'No paired laptop is reachable'),
                                  (('search',), None, 'Studio PC runs an older Istaryo, which sends no memory summary'),
                                  (('summary',), '[1] id:abc', 'Studio PC could not answer: it sent no summary')):
            with self.laptop(*ops, answer=answer):
                shown = self.api('read/summary')
            self.assertEqual(set(shown), {'state', 'reason'})
            self.assertEqual(shown['state'], 'none')
            self.assertTrue(shown['reason'].startswith(said), shown['reason'])
            self.assertIn('No laptop has sent its memory summary to this phone yet', shown['reason'])
        self.assertFalse((self.root / 'laptop-summary.json').exists())

    def test_a_kept_summary_goes_once_its_laptop_is_paused_or_removed(self):
        self.pair()
        with self.laptop('summary', answer=self.answer()):
            self.assertEqual(self.api('read/summary')['state'], 'live')
        with self.laptop():
            self.assertEqual(self.api('read/summary')['state'], 'kept')
        self.pair(enabled=False)
        with self.laptop():
            self.assertEqual(self.api('read/summary')['state'], 'none')
        self.assertFalse((self.root / 'laptop-summary.json').exists())
        self.pair()
        with self.laptop():
            self.assertEqual(self.api('read/summary')['state'], 'none')


class PhoneRecordingTests(unittest.TestCase):
    """The recorder's Python side and the upload of its audio to the laptop
    that transcribes it (ADRs 0514, 0523). ``phone`` and ``laptop`` are two
    data folders; the native recorder is replaced by writing to its path."""

    LAPTOP = 'laptopfingerprint1'

    def setUp(self):
        import contextvars
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.side = contextvars.ContextVar('device', default='phone')
        self.dirs = {side: Path(directory.name) / side for side in ('phone', 'laptop')}
        for patcher in (patch.object(config, 'get_data_dir', side_effect=lambda: self.dirs[self.side.get()]),
                        patch.dict(os.environ, IMPRINT_WORKSPACE='default', IMPRINT_SYNC_RECORDINGS='1'),
                        patch.object(sync_pairs, 'request_exchange', return_value=1.0)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.satellite = patch.dict(os.environ, IMPRINT_SYNC_SATELLITE='true')
        self.satellite.start()
        self.addCleanup(self.satellite.stop)

    def on_laptop(self, fn, *args):
        token = self.side.set('laptop')
        self.satellite.stop()
        try:
            return fn(*args)
        finally:
            self.satellite.start()
            self.side.reset(token)

    def pair(self, takes_recordings=True):
        sync_pairs.save({'id': 'pair-1', 'peer': {'fingerprint': self.LAPTOP, 'hostname': 'Laptop'},
                         'workspace': 'default', 'remote_workspace': 'team', 'state': 'active', 'enabled': True,
                         'last_seen': time.time(), 'peer_recordings': takes_recordings, 'direction': 'both',
                         'relay': 'wss://example.org', 'room': 'room', 'secret': 'secret', 'created_at': time.time()})

    def record(self, audio, title='Standup'):
        from imprint import recordings
        begun = json.loads(app.begin_recording(title, True))
        Path(begun['path']).write_bytes(audio)  # what MediaRecorder writes
        recordings.update(begun['id'], started_at=time.time() - 120)  # begun two minutes ago
        return begun

    def test_a_meeting_waits_for_the_laptop_and_its_audio_arrives_whole_after_the_network_drops(self):
        import hashlib
        from imprint import recording_sync, recordings
        self.pair()
        audio = os.urandom(5 * 1024 * 1024 + 123)
        begun = self.record(audio)
        self.assertEqual(recordings.get(begun['id'])['status'], 'recording')
        self.assertEqual(begun['limit'], 1024 * 1024 * 1024)
        # Nothing travels while it records.
        self.assertEqual(recording_sync.manifest(), {})
        ended = json.loads(app.end_recording(begun['id'], 61.5))
        self.assertEqual((ended['status'], ended['transcribe_on']), ('stopped', self.LAPTOP))
        sync_pairs.request_exchange.assert_called()
        rid = begun['id']

        def send(remote):
            planned = recording_sync.plan([rid, rid + '#audio'], remote)
            return planned, list(recording_sync.export(planned))

        planned, pieces = send({})
        self.assertEqual((planned, len(pieces)), ([f'{rid}@0'], 6))
        with patch.object(recordings, 'own_fingerprint', return_value=self.LAPTOP), \
                patch.object(recordings, '_transcription_queued', return_value=False), \
                patch('imprint.queue.submit', return_value={'job_id': 'j1', 'merged': False}) as submit:
            # The connection drops after two pieces: the laptop keeps them.
            self.assertEqual(self.on_laptop(recording_sync.import_records, pieces[:2]), {'completed': 0, 'skipped': 0})
            held = self.on_laptop(recording_sync.manifest)
            self.assertEqual(held, {rid + '#part': float(2 * recording_sync.PIECE)})
            planned, pieces = send(held)
            self.assertEqual((planned, len(pieces)), ([f'{rid}@{2 * recording_sync.PIECE}'], 4))
            self.assertEqual(self.on_laptop(recording_sync.import_records, pieces), {'completed': 1, 'skipped': 0})
        arrived = self.dirs['laptop'] / 'recordings' / rid / 'audio.webm'
        self.assertEqual(arrived.stat().st_size, len(audio))
        self.assertEqual(hashlib.sha256(arrived.read_bytes()).hexdigest(), hashlib.sha256(audio).hexdigest())
        # Named here, so the laptop transcribes it, in the workspace its pair calls it.
        submit.assert_called_once_with('transcribe-recording', {'id': rid})
        meta = self.on_laptop(recordings.get, rid)
        self.assertEqual((meta['status'], meta['transcribe_on'], meta['duration']), ('stopped', self.LAPTOP, 61.5))

    def test_a_recording_needs_consent_and_one_without_audio_is_removed(self):
        from imprint import recordings
        with self.assertRaises(ValueError):
            app.begin_recording('Standup', False)
        begun = self.record(b'')
        self.assertIn('Nothing was recorded', json.loads(app.end_recording(begun['id'], 3))['error'])
        self.assertEqual(recordings.list_all(), [])

    def test_recordings_left_by_a_stopped_process_keep_their_audio(self):
        from imprint import recordings
        self.pair()
        kept, empty = self.record(b'opus' * 100), self.record(b'')
        os.utime(kept['path'], (time.time(), recordings.get(kept['id'])['started_at'] + 42))
        app.finish_orphans()
        meta = recordings.get(kept['id'])
        self.assertEqual((meta['status'], meta['duration'], meta['transcribe_on']), ('stopped', 42.0, self.LAPTOP))
        self.assertEqual([m['id'] for m in recordings.list_all()], [kept['id']])

    def test_the_phone_says_who_transcribes_and_shows_the_transcript_by_speaker(self):
        from imprint import recordings
        self.pair(takes_recordings=False)
        begun = self.record(b'opus')
        app.end_recording(begun['id'], 3)
        server = app.open_dashboard(Assets())
        self.addCleanup(server.close)
        body = {'recordings': [], 'devices': []}
        body.update(satellite_http.read('recordings', {}, server.pairing))
        row = body['recordings'][0]
        # Named, but the laptop does not take recordings: the page says so.
        self.assertEqual((row['transcriber'], row['takes_recordings'], body['devices']), ('', False, []))
        recordings.leave_waiting(begun['id'], self.LAPTOP)
        self.pair()
        row = satellite_http.read('recordings', {}, server.pairing)['recordings'][0]
        self.assertEqual((row['transcriber'], row['takes_recordings']), ('Laptop', True))
        folder = recordings.root() / begun['id']
        (folder / 'segments.json').write_text(json.dumps({'entries': [
            {'speaker': 'mic-1', 'start': 0.5, 'end': 2.0, 'text': 'Morning.'},
            {'speaker': 'mic-2', 'start': 2.5, 'end': 4.0, 'text': 'Ship it today?'}]}), encoding='utf-8')
        (folder / 'transcript.md').write_text('# Standup\n', encoding='utf-8')
        recordings.update(begun['id'], status='ready', speakers={'mic-1': 'You', 'mic-2': 'Speaker 2'})
        detail = satellite_http.read('recording', {'id': begun['id']}, server.pairing)
        self.assertEqual(detail['speakers'], ['Speaker 2', 'You'])
        self.assertEqual([(p['speaker'], p['text']) for p in detail['parts']],
                         [('You', 'Morning.'), ('Speaker 2', 'Ship it today?')])
        with self.assertRaises(KeyError):
            satellite_http.read('recording', {'id': '../x'}, server.pairing)

    def dashboard(self):
        server = app.open_dashboard(Assets())
        self.addCleanup(server.close)
        return server

    def get(self, server, path, **headers):
        """A GET as the page's audio player or the Android host's download makes it: no token."""
        client = http.client.HTTPConnection(server.host, timeout=slack(10))
        try:
            client.request('GET', path, None, headers)
            response = client.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            client.close()

    def test_listen_and_download_read_the_recordings_own_audio_at_an_address_only_the_page_knows(self):
        """ADR 0562: the list gives each recording its project and the address
        of its audio, which plays without the page's token, in parts as a
        player seeks, and downloads named after its title; nothing else does."""
        from imprint import recordings
        self.pair()
        audio = os.urandom(300 * 1024 + 7)
        begun = self.record(audio, title='Standup: 09:58 / ops')
        app.end_recording(begun['id'], 61.5)
        server = self.dashboard()
        row = satellite_http.read('recordings', {}, server.pairing, server.files)['recordings'][0]
        self.assertEqual((row['project'], row['audio']), (recordings.DEFAULT_PROJECT, satellite_audio.PREFIX
                                                         + satellite_audio.key(server.files, begun['id']) + '/' + begun['id']))
        status, headers, body = self.get(server, row['audio'])
        self.assertEqual((status, body), (200, audio))
        self.assertEqual({name: headers.get(name) for name in ('Content-Type', 'X-Content-Type-Options', 'Cache-Control',
                                                                'Cross-Origin-Resource-Policy', 'Accept-Ranges')},
                         {'Content-Type': 'audio/webm', 'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store',
                          'Cross-Origin-Resource-Policy': 'same-origin', 'Accept-Ranges': 'bytes'})
        self.assertIn('sandbox', headers['Content-Security-Policy'])
        self.assertNotIn('Content-Disposition', headers)
        status, headers, body = self.get(server, row['audio'] + '?download=1')
        self.assertEqual((status, body), (200, audio))
        self.assertEqual(headers['Content-Disposition'],
                         "attachment; filename=\"Standup- 09-58 - ops.webm\"; filename*=UTF-8''Standup-%2009-58%20-%20ops.webm")
        # A player seeking asks for parts.
        self.assertEqual(self.get(server, row['audio'], Range='bytes=10-19')[::2], (206, audio[10:20]))
        self.assertEqual(self.get(server, row['audio'], Range='bytes=10-19')[1]['Content-Range'], f'bytes 10-19/{len(audio)}')
        self.assertEqual(self.get(server, row['audio'], Range='bytes=-5')[::2], (206, audio[-5:]))
        self.assertEqual(self.get(server, row['audio'], Range=f'bytes={len(audio) - 3}-')[::2], (206, audio[-3:]))
        self.assertEqual(self.get(server, row['audio'], Range=f'bytes={len(audio)}-')[0], 416)
        self.assertEqual(self.get(server, row['audio'], Range='bytes=0-1,5-9')[::2], (200, audio))
        # Read only, and on the dashboard's own host.
        self.assertEqual(self.get(server, row['audio'], Host='example.org')[0], 403)
        client = http.client.HTTPConnection(server.host, timeout=slack(10))
        try:
            client.request('POST', row['audio'], b'{}', {'Origin': server.origin, 'X-Imprint-Dashboard': server.token})
            self.assertEqual(client.getresponse().status, 404)
        finally:
            client.close()
        self.assertEqual(recordings.get(begun['id'])['audio_bytes'], len(audio))

    def test_the_audio_route_refuses_any_other_path_a_link_and_audio_that_is_gone(self):
        from imprint import recordings
        self.pair()
        kept, other = self.record(b'kept' * 100), self.record(b'other' * 100, title='Retro')
        for begun in (kept, other):
            app.end_recording(begun['id'], 3)
        live = self.record(b'live' * 100, title='Live')
        server = self.dashboard()
        mine = satellite_audio.key(server.files, kept['id'])
        good = f'{satellite_audio.PREFIX}{mine}/{kept["id"]}'
        self.assertEqual(self.get(server, good)[0], 200)
        stranger = app.open_dashboard(Assets())
        try:
            theirs = satellite_audio.key(stranger.files, kept['id'])
        finally:
            stranger.close()
        unknown = 'f' * 32
        refused = [
            f'{satellite_audio.PREFIX}{theirs}/{kept["id"]}',  # a key from another unlock
            f'{satellite_audio.PREFIX}{mine}/{other["id"]}',  # this recording's key for another one
            f'{satellite_audio.PREFIX}{"0" * 64}/{kept["id"]}',
            f'{satellite_audio.PREFIX}{satellite_audio.key(server.files, unknown)}/{unknown}',  # no such recording
            f'{satellite_audio.PREFIX}{satellite_audio.key(server.files, live["id"])}/{live["id"]}',  # still recording
            good + '/meta.json', good + '/../' + other['id'], f'{satellite_audio.PREFIX}{mine}/../../{kept["id"]}',
            f'{satellite_audio.PREFIX}{mine}/%2e%2e%2f{kept["id"]}', f'{satellite_audio.PREFIX}{mine}/{kept["id"].upper()}',
            satellite_audio.PREFIX, '/recordings/' + kept['id'] + '/audio.webm',
        ]
        for path in refused:
            status, headers, body = self.get(server, path)
            self.assertEqual((status, body), (404, b''), path)
            self.assertEqual((headers['X-Content-Type-Options'], headers['Cache-Control']), ('nosniff', 'no-store'), path)
        rows = {r['id']: r for r in satellite_http.read('recordings', {}, server.pairing, server.files)['recordings']}
        self.assertEqual(rows[live['id']]['audio'], '')
        # A link in place of the audio, or of the recording's folder, is never followed.
        folder = recordings.root() / other['id']
        secret = Path(self.dirs['phone']) / 'secret.txt'
        secret.write_bytes(b'not audio')
        (folder / 'audio.webm').unlink()
        try:
            (folder / 'audio.webm').symlink_to(secret)
        except OSError:
            self.skipTest('This system cannot make links')
        self.assertEqual(self.get(server, f'{satellite_audio.PREFIX}{satellite_audio.key(server.files, other["id"])}'
                                          f'/{other["id"]}')[::2], (404, b''))
        outside = Path(self.dirs['phone']) / 'outside'
        (folder / 'audio.webm').unlink()
        folder.rename(outside)
        (outside / 'audio.webm').write_bytes(b'moved')
        folder.symlink_to(outside, target_is_directory=True)
        self.assertEqual(self.get(server, f'{satellite_audio.PREFIX}{satellite_audio.key(server.files, other["id"])}'
                                          f'/{other["id"]}')[::2], (404, b''))
        # Audio deleted: the address answers 404 and the list gives none.
        (recordings.root() / kept['id'] / 'audio.webm').unlink()
        self.assertEqual(self.get(server, good)[::2], (404, b''))
        rows = {r['id']: r for r in satellite_http.read('recordings', {}, server.pairing, server.files)['recordings']}
        self.assertEqual(rows[kept['id']]['audio'], '')

    def test_transcribe_again_asks_the_named_laptop_once_and_can_retry_a_failure(self):
        from imprint import recordings
        self.pair()
        rid = self.record(b'opus')['id']
        app.end_recording(rid, 3)
        (recordings.root() / rid / 'transcript.md').write_text('First pass', encoding='utf-8')
        ready = recordings.update(rid, status='ready')
        server = self.dashboard()
        # A more recently seen laptop does not change the default for this recording.
        pair = sync_pairs.get('pair-1')
        other = 'otherlaptop'
        sync_pairs.save(dict(pair, id='pair-2', peer={'fingerprint': other, 'hostname': 'Other'},
                             remote_workspace='studio', last_seen=time.time() + 1))
        sync_pairs.request_exchange.reset_mock()
        satellite_http.change('transcriber', {'id': rid}, server.pairing)
        asked = recordings.get(rid)
        self.assertEqual((asked['transcribe_on'], asked['transcribe_workspace']), (self.LAPTOP, 'team'))
        self.assertGreater(recordings.version(asked), recordings.version(ready))
        self.assertRegex(asked['transcribe_request'], '^[a-f0-9]{32}$')
        self.assertTrue(asked['consent'])
        row = satellite_http.read('recordings', {}, server.pairing)['recordings'][0]
        self.assertEqual((row['status'], row['transcript'], row['transcriber']), ('stopped', True, 'Laptop'))
        with self.assertRaisesRegex(ValueError, 'already'):
            satellite_http.change('transcriber', {'id': rid}, server.pairing)
        sync_pairs.request_exchange.assert_called_once()
        recordings.update(rid, status='failed', transcribe_request=None, error='No model')
        self.pair(takes_recordings=False)
        row = satellite_http.read('recordings', {}, server.pairing)['recordings'][0]
        self.assertEqual((row['status'], row['error'], row['takes_recordings']), ('failed', 'No model', False))
        with self.assertRaisesRegex(ValueError, 'does not sync recordings'):
            satellite_http.change('transcriber', {'id': rid, 'fingerprint': self.LAPTOP}, server.pairing)
        satellite_http.change('transcriber', {'id': rid, 'fingerprint': other}, server.pairing)
        retry = recordings.get(rid)
        self.assertEqual((retry['transcribe_on'], retry['transcribe_workspace']), (other, 'studio'))
        self.assertNotEqual(retry['transcribe_request'], asked['transcribe_request'])

    def test_a_retry_needs_audio_and_a_laptop_that_syncs_recordings_with_this_phone(self):
        from imprint import recordings
        self.pair(takes_recordings=False)
        rid = self.record(b'opus')['id']
        app.end_recording(rid, 3)
        recordings.update(rid, status='failed')
        server = self.dashboard()
        sync_pairs.request_exchange.reset_mock()
        with self.assertRaisesRegex(ValueError, 'No paired laptop syncs recordings'):
            satellite_http.change('transcriber', {'id': rid}, server.pairing)
        self.pair()
        with patch.dict(os.environ, IMPRINT_SYNC_RECORDINGS='0'):
            self.assertEqual(satellite_http.read('recordings', {}, server.pairing)['devices'], [])
            with self.assertRaisesRegex(ValueError, 'sync'):
                satellite_http.change('transcriber', {'id': rid, 'fingerprint': self.LAPTOP}, server.pairing)
        with self.assertRaisesRegex(ValueError, 'paired'):
            satellite_http.change('transcriber', {'id': rid, 'fingerprint': 'notpaired'}, server.pairing)
        recordings.remove_audio(rid)
        with self.assertRaisesRegex(ValueError, 'audio'):
            satellite_http.change('transcriber', {'id': rid}, server.pairing)
        self.assertFalse(recordings.get(rid).get('transcribe_request'))
        sync_pairs.request_exchange.assert_not_called()

    def test_delete_audio_asks_for_a_transcript_and_keeps_it_and_transcribe_again_names_a_laptop(self):
        from imprint import recordings
        self.pair(takes_recordings=False)
        begun = self.record(b'opus' * 100)
        app.end_recording(begun['id'], 3)
        server = self.dashboard()
        rid = begun['id']
        audio = recordings.root() / rid / 'audio.webm'
        # Transcribe again names the laptop a stop would, and says when none syncs recordings.
        with self.assertRaisesRegex(ValueError, 'No paired laptop syncs recordings'):
            satellite_http.change('transcriber', {'id': rid}, server.pairing)
        self.pair()
        sync_pairs.request_exchange.reset_mock()
        satellite_http.change('transcriber', {'id': rid}, server.pairing)
        self.assertEqual(recordings.get(rid)['transcribe_on'], self.LAPTOP)
        sync_pairs.request_exchange.assert_called_once()
        # A recording not transcribed yet keeps its audio: the laptop still needs it.
        with self.assertRaisesRegex(ValueError, 'transcribed'):
            satellite_http.change('delete-audio', {'id': rid}, server.pairing)
        self.assertTrue(audio.exists())
        (audio.parent / 'transcript.md').write_text('# Standup\n\n**You** (00:00:01): Morning.\n', encoding='utf-8')
        recordings.update(rid, status='ready')
        address = satellite_http.read('recordings', {}, server.pairing, server.files)['recordings'][0]['audio']
        satellite_http.change('delete-audio', {'id': rid}, server.pairing)
        meta = recordings.get(rid)
        self.assertEqual((audio.exists(), meta['transcript'], meta['status'], meta['audio_bytes']), (False, True, 'ready', 0))
        # A newer version: the laptop that syncs recordings deletes its copy at the next exchange (ADR 0177).
        self.assertIsNotNone(meta['audio_removed_at'])
        self.assertEqual(self.get(server, address)[::2], (404, b''))
        self.assertIn('Morning.', satellite_http.read('recording', {'id': rid}, server.pairing)['text'])
        with self.assertRaises(KeyError):
            satellite_http.change('delete-audio', {'id': '../' + rid}, server.pairing)


class PhoneAlarmTests(unittest.TestCase):
    """Reminders from the laptop ring on the phone, and done or snoozed there
    reaches the other devices (ADRs 0515, 0524)."""

    def setUp(self):
        from imprint import schedule
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.now = 1_900_000_000.0
        for setting in (patch.object(config, 'get_data_dir', return_value=self.root),
                        patch.dict(os.environ, IMPRINT_WORKSPACE='default', IMPRINT_SYNC_SATELLITE='true'),
                        patch.object(schedule, '_now', lambda: self.now),
                        patch.object(schedule, '_device', return_value='phonefingerprint'),
                        patch.object(sync_pairs, 'request_exchange', return_value=1.0)):
            setting.start()
            self.addCleanup(setting.stop)
        self.addCleanup(schedule.attach, None)

    def from_laptop(self, kind='reminder', due=None, **fields):
        """An entry the laptop created, as its sync sends it."""
        import uuid
        from imprint import schedule
        entry = {'id': uuid.uuid4().hex, 'kind': kind, 'title': 'Call the bank', 'message': '',
                 'due_at': due or self.now + 600, 'timezone': 'UTC', 'recurrence': None, 'workspace': '',
                 'payload': {'command': 'refresh-urls'} if kind == 'job' else {}, 'status': 'scheduled',
                 'created_by': 'dashboard', 'created_at': self.now - 60, 'updated_at': self.now - 60,
                 'last_fired_at': None, 'snoozed_until': None, 'ended_at': None, 'changed_at': self.now - 60,
                 'created_on': 'laptopfingerprint', **fields}
        self.assertEqual(schedule.import_records([entry])['inserted'], 1)
        return entry

    def test_a_reminder_from_the_laptop_rings_once_and_done_on_the_phone_travels_as_done(self):
        from imprint import schedule
        host = unittest.mock.Mock()
        schedule.attach(app._Alarms(host))
        entry = self.from_laptop()
        host.changed.assert_called()  # the synced entry sets the alarm
        state = json.loads(app.alarms())
        self.assertEqual((state['next'], state['alerts']), (int((self.now + 600) * 1000), []))
        self.now += 601
        state = json.loads(app.alarms(fire=True))
        self.assertEqual([(a['entry'], a['title'], a['snooze'], a['new']) for a in state['alerts']],
                         [(entry['id'], 'Call the bank', True, True)])
        self.assertIsNone(state['next'])
        self.assertEqual(state['alerts'][0]['by'], '')
        self.posted(state)
        # Read again, say after the next exchange: it is not notified twice.
        self.assertFalse(json.loads(app.alarms(fire=True))['alerts'][0]['new'])
        state = json.loads(app.alert_action(entry['id'], 'done'))
        self.assertEqual(state['alerts'], [])
        sync_pairs.request_exchange.assert_called()
        done = [r for r in schedule.export(schedule.manifest()) if r.get('entry_id') == entry['id']]
        self.assertEqual([r['state'] for r in done], ['done'])
        self.assertEqual(schedule.get(entry['id'])['status'], 'done')
        # A second tap, or a laptop that marked it done first, changes nothing.
        self.assertEqual(json.loads(app.alert_action(entry['id'], 'done'))['alerts'], [])

    def posted(self, state):
        """What the app reports once Android posted each new alert's notification."""
        app.alerts_shown(json.dumps({a['id']: a['ring'] for a in state['alerts'] if a['new']}))

    def test_an_alert_counts_as_shown_only_once_the_app_posted_it(self):
        self.from_laptop(due=self.now - 5)
        state = json.loads(app.alarms(fire=True))
        self.assertEqual([a['new'] for a in state['alerts']], [True])
        # The process ended, or posting failed, before the app reported it: the next read posts it.
        self.assertEqual([a['new'] for a in json.loads(app.alarms())['alerts']], [True])
        self.posted(state)
        self.assertEqual([a['new'] for a in json.loads(app.alarms())['alerts']], [False])

    def test_a_reminder_an_agent_set_names_it_in_the_notification(self):
        self.from_laptop(created_by='agent', agent='Brokk (codex)')
        self.now += 601
        [alert] = json.loads(app.alarms(fire=True))['alerts']
        self.assertEqual((alert['title'], alert['by']), ('Call the bank', 'Brokk (codex)'))

    def test_a_snoozed_alert_sets_the_alarm_and_rings_again(self):
        entry = self.from_laptop(due=self.now - 5)
        state = json.loads(app.alarms(fire=True))
        self.assertTrue(state['alerts'][0]['new'])
        self.posted(state)
        state = json.loads(app.alert_action(entry['id'], 'snooze'))
        self.assertEqual((state['alerts'], state['next']), ([], int((self.now + 600) * 1000)))
        self.now += 600
        state = json.loads(app.alarms(fire=True))
        self.assertEqual([(a['entry'], a['new']) for a in state['alerts']], [(entry['id'], True)])

    def test_a_reminder_that_came_due_while_the_phone_was_off_rings_late(self):
        self.from_laptop(due=self.now - 3600)
        state = json.loads(app.alarms())
        self.assertLessEqual(state['next'], self.now * 1000)  # the alarm fires at once
        self.assertTrue(json.loads(app.alarms(fire=True))['alerts'][0]['text'].startswith('Was due '))

    def test_a_job_another_device_runs_never_rings_here(self):
        self.from_laptop(kind='job', due=self.now - 5)
        self.assertIsNone(json.loads(app.alarms())['next'])
        self.assertEqual(json.loads(app.alarms(fire=True))['alerts'], [])

    def test_a_question_another_device_answered_names_that_device(self):
        from imprint import schedule
        entry = self.from_laptop(kind='prompt', due=self.now - 5, title='What did I do?',
                                 payload={'question': 'What did I do?'})
        self.assertEqual(schedule.import_records([{
            'id': 'a' * 32, 'entry_id': entry['id'], 'occurrence_at': entry['due_at'],
            'fired_at': self.now - 5, 'late': 0, 'missed': 0, 'state': 'pending',
            'snoozed_until': None, 'ring': 1, 'alerted_at': self.now - 5, 'changed_at': self.now - 5,
        }])['inserted'], 1)
        with patch.object(schedule, 'device_names', return_value={'laptopfingerprint': 'northgate'}):
            [alert] = json.loads(app.alarms())['alerts']
        self.assertEqual(alert['text'], 'Answered in chat on northgate')
        with patch.object(schedule, 'device_names', return_value={}):   # paired without a hostname: its id
            [alert] = json.loads(app.alarms())['alerts']
        self.assertEqual(alert['text'], 'Answered in chat on laptopfingerprint')

    def in_zone(self, name):
        """The phone starts in this zone, as setup() gives it."""
        import time
        from imprint import schedule
        if not getattr(self, 'zone_kept', False):
            self.zone_kept = True
            held = os.environ.get('TZ')

            def restore():
                os.environ.pop('TZ', None)
                if held is not None:
                    os.environ['TZ'] = held
                if hasattr(time, 'tzset'):
                    time.tzset()
                schedule.forget_local_zone()
            self.addCleanup(restore)
        app.set_zone(name)

    @staticmethod
    def at(zone, *when):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        return datetime(*when, tzinfo=ZoneInfo(zone)).timestamp()

    def daily(self, zone, *when, **fields):
        return self.from_laptop(due=self.at(zone, *when), timezone=zone,
                                recurrence=json.dumps({'every': 'daily', 'time': f'{when[3]:02}:{when[4]:02}'}), **fields)

    def test_a_daily_reminder_moves_to_the_new_zones_clock_while_the_process_lives(self):
        from imprint import schedule
        host = unittest.mock.Mock()
        schedule.attach(app._Alarms(host))
        self.now = self.at('Europe/Bucharest', 2030, 1, 15, 12, 0)
        self.in_zone('Europe/Bucharest')
        entry = self.daily('Europe/Bucharest', 2030, 1, 16, 9, 0)
        self.assertEqual(schedule.local_zone_name(), 'Europe/Bucharest')  # looked up, and remembered
        stamp = schedule.manifest()[schedule.entry_key(entry['id'])]
        host.changed.reset_mock()
        app.set_zone('America/New_York')
        self.assertEqual((os.environ['TZ'], schedule.local_zone_name()), ('America/New_York',) * 2)
        due = self.at('America/New_York', 2030, 1, 16, 9, 0)
        self.assertEqual(json.loads(app.alarms())['next'], int(due * 1000))
        host.changed.assert_called()
        sync_pairs.request_exchange.assert_called()
        self.assertGreater(schedule.manifest()[schedule.entry_key(entry['id'])], stamp)  # the laptops take it
        # It rings and reads on the new clock, and so does the next day's.
        self.now = due + 1
        state = json.loads(app.alarms(fire=True))
        self.assertEqual([a['text'] for a in state['alerts']], ['Due today 09:00'])
        self.assertEqual(state['next'], int(self.at('America/New_York', 2030, 1, 17, 9, 0) * 1000))
        # The same zone again changes nothing.
        host.changed.reset_mock()
        app.set_zone('America/New_York')
        host.changed.assert_not_called()

    def test_an_alert_reads_on_the_new_clock_and_only_times_of_day_in_the_old_zone_move(self):
        from imprint import schedule
        self.now = self.at('Europe/Bucharest', 2030, 1, 15, 12, 0)
        self.in_zone('Europe/Bucharest')
        rang = self.from_laptop(due=self.now - 5, timezone='Europe/Bucharest')
        stay = [self.from_laptop(due=self.now + 3600, timezone='Europe/Bucharest'),
                self.from_laptop(due=self.now + 3600, timezone='Europe/Bucharest',
                                 recurrence=json.dumps({'every': 'interval', 'seconds': 7200})),
                self.daily('Asia/Tokyo', 2030, 1, 16, 9, 0),
                self.daily('Europe/Bucharest', 2030, 1, 16, 9, 0, kind='job'),
                self.daily('Europe/Bucharest', 2030, 1, 16, 9, 0, kind='prompt', payload={'question': 'What did I do?'})]
        app.alarms(fire=True)
        app.set_zone('Europe/London')
        [alert] = json.loads(app.alarms())['alerts']
        self.assertEqual((alert['entry'], alert['text']), (rang['id'], 'Due today 09:59'))
        for entry in stay:
            held = schedule.get(entry['id'])
            self.assertEqual((held['due_at'], held['timezone']), (entry['due_at'], entry['timezone']))

    def test_a_reminder_whose_time_has_passed_in_the_new_zone_rings_at_once_and_none_rings_twice(self):
        from imprint import schedule
        self.now = self.at('Europe/London', 2030, 1, 15, 8, 0)
        self.in_zone('Europe/London')
        self.daily('Europe/London', 2030, 1, 15, 9, 0)
        app.set_zone('Europe/Bucharest')  # 10:00 there: today's 9:00 is over
        state = json.loads(app.alarms(fire=True))
        self.assertEqual([a['text'] for a in state['alerts']], ['Was due today 09:00'])
        tomorrow = self.at('Europe/Bucharest', 2030, 1, 16, 9, 0)
        self.assertEqual(state['next'], int(tomorrow * 1000))
        app.set_zone('Europe/London')  # 8:00 again: today's has already rung
        self.assertEqual(json.loads(app.alarms())['next'], int((tomorrow + 7200) * 1000))
        # One due but not fired yet keeps that occurrence, then follows the new clock.
        due = self.at('Europe/London', 2030, 1, 16, 9, 0)
        self.now = due + 5
        app.set_zone('Europe/Bucharest')
        [entry] = schedule.list_entries('upcoming', 25)['entries']
        self.assertEqual((entry['due_at'], entry['timezone']), (due, 'Europe/Bucharest'))

    def test_a_zone_changed_while_no_process_ran_is_noticed_at_the_next_start(self):
        import sqlite3
        from imprint import schedule
        self.now = self.at('Europe/Bucharest', 2030, 1, 15, 12, 0)
        self.in_zone('Europe/Bucharest')
        entry = self.daily('Europe/Bucharest', 2030, 1, 16, 9, 0)
        with patch.object(sync_pairs, 'set_secret_store'), patch.object(app, 'finish_orphans'):
            # A start that cannot reach the schedule still opens the app, and the next one tries again.
            with patch.object(schedule, 'move_reminders', side_effect=sqlite3.OperationalError('locked')), \
                    self.assertLogs(level='WARNING'):
                app.setup(str(self.root), None, None, 'Europe/London')
            self.assertEqual(schedule.get(entry['id'])['timezone'], 'Europe/Bucharest')
            app.setup(str(self.root), None, None, 'GMT+02:00')  # a zone without a name moves nothing
            self.assertEqual(schedule.get(entry['id'])['timezone'], 'Europe/Bucharest')
            app.setup(str(self.root), None, None, 'Europe/London')
        held = schedule.get(entry['id'])
        self.assertEqual((held['timezone'], held['due_at']), ('Europe/London', self.at('Europe/London', 2030, 1, 16, 9, 0)))

    def page(self):
        """The phone's dashboard, whose Reminders page reads and writes through these views."""
        server = app.open_dashboard(Assets())
        self.addCleanup(server.close)
        return lambda kind, name, body=None: (satellite_http.read if kind == 'read' else satellite_http.change)(
            name, body or {}, server.pairing)

    @patch.dict(os.environ, IMPRINT_DEVICE_NAME='Kitchen phone')
    def test_reminders_name_the_phone_or_the_laptop_that_created_them(self):
        call = self.page()
        phone = call('change', 'reminder', {'action': 'create', 'entry': {
            'kind': 'reminder', 'message': 'Pay rent', 'in': '5m'}})
        laptop = self.from_laptop()
        legacy = self.from_laptop(created_on='', created_by='chat', due=self.now + 900)
        for hostname in ('Studio PC', ''):
            peer = {'fingerprint': 'laptopfingerprint', 'hostname': hostname}
            with self.subTest(hostname=hostname), patch.object(sync_pairs, 'pairs', return_value=[{'peer': peer}]):
                entries = call('read', 'schedule')['entries']
                self.assertEqual([(e['id'], e['created_by'], e['creator_name'], e['owner_name']) for e in entries],
                                 [(phone['id'], 'dashboard', 'Kitchen phone', ''),
                                  (laptop['id'], 'dashboard', hostname or 'laptopfingerprint', ''),
                                  (legacy['id'], 'chat', 'Kitchen phone', '')])

    def test_the_reminders_page_names_the_device_that_owns_another_devices_job_or_question(self):
        from imprint import schedule
        call = self.page()
        job = self.from_laptop(kind='job', title='Refresh links')
        prompt = self.from_laptop(kind='prompt', due=self.now - 5, title='What did I do?',
                                  payload={'question': 'What did I do?'})
        self.assertEqual(schedule.import_records([{
            'id': 'b' * 32, 'entry_id': prompt['id'], 'occurrence_at': prompt['due_at'],
            'fired_at': self.now - 5, 'late': 0, 'missed': 0, 'state': 'pending',
            'snoozed_until': None, 'ring': 1, 'alerted_at': self.now - 5, 'changed_at': self.now - 5,
        }])['inserted'], 1)
        for names, owner in (({'laptopfingerprint': 'northgate'}, 'northgate'), ({}, 'laptopfingerprint')):
            with self.subTest(owner=owner), patch.object(schedule, 'device_names', return_value=names):
                [alert] = call('read', 'schedule-alerts')['alerts']
                self.assertEqual((alert['entry_id'], alert['owned'], alert['owner_name']), (prompt['id'], False, owner))
                upcoming = {entry['id']: entry for entry in call('read', 'schedule')['entries']}
                self.assertEqual((upcoming[job['id']]['owned'], upcoming[job['id']]['owner_name']), (False, owner))

    def test_the_reminders_page_reads_the_desktops_pages_and_alerts(self):
        """read/schedule and read/schedule-alerts answer as the desktop's
        GET /api/schedule and /api/schedule/alerts do, so its page reads them."""
        from imprint import schedule
        call = self.page()
        later = self.from_laptop(title='Water the plants', due=self.now + 7200)
        rang = self.from_laptop(due=self.now - 5)
        app.alarms(fire=True)
        self.assertEqual(call('read', 'schedule'), schedule.list_entries('upcoming', 25))
        self.assertEqual([e['id'] for e in call('read', 'schedule')['entries']], [later['id']])
        self.assertEqual([e['id'] for e in call('read', 'schedule', {'view': 'past'})['entries']], [rang['id']])
        self.assertEqual(call('read', 'schedule-alerts'), {'alerts': schedule.alerts(), 'snooze_minutes': [5, 10, 30]})
        self.assertEqual([a['entry_id'] for a in call('read', 'schedule-alerts')['alerts']], [rang['id']])
        # A page at a time, by the cursor the last page gave.
        second = self.from_laptop(title='Pay rent', due=self.now + 9000)
        first = call('read', 'schedule', {'limit': 1})
        self.assertEqual(([e['id'] for e in first['entries']], first['total']), ([later['id']], 2))
        self.assertEqual([e['id'] for e in call('read', 'schedule', {'before': first['next']})['entries']], [second['id']])
        for body in ({'view': 'all'}, {'what': 1}, {'before': 'nonsense'}, {'before': 5}, {'before': ['next']}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                call('read', 'schedule', body)

    def test_a_reminder_set_on_the_page_rings_on_the_phone_and_travels_to_the_laptop(self):
        from imprint import schedule
        host = unittest.mock.Mock()
        schedule.attach(app._Alarms(host))
        call = self.page()
        saved = call('change', 'reminder', {'action': 'create', 'entry': {
            'kind': 'reminder', 'title': '', 'message': 'Water the plants', 'in': '10m', 'recurrence': 'none',
            'timezone': 'UTC'}})
        # The page gets the desktop's entry back, for its toast.
        self.assertEqual((saved['kind'], saved['title'], saved['status'], saved['created_by'], saved['owned']),
                         ('reminder', 'Water the plants', 'scheduled', 'dashboard', True))
        self.assertEqual(saved['due_at'], self.now + 600)
        host.changed.assert_called()                  # the alarm is set again
        sync_pairs.request_exchange.assert_called()   # and the laptops are asked for an exchange
        self.assertEqual(json.loads(app.alarms())['next'], int((self.now + 600) * 1000))
        # The laptop gets it as the phone's, so it rings there too.
        [record] = [r for r in schedule.export(schedule.manifest()) if r.get('id') == saved['id']]
        self.assertEqual((record['created_on'], record['message'], record['due_at']),
                         ('phonefingerprint', 'Water the plants', self.now + 600))
        self.now += 601
        state = json.loads(app.alarms(fire=True))
        self.assertEqual([(a['entry'], a['title'], a['snooze'], a['new']) for a in state['alerts']],
                         [(saved['id'], 'Water the plants', True, True)])
        # A timer too; it says how long, as on a laptop.
        timer = call('change', 'reminder', {'action': 'create', 'entry': {'kind': 'timer', 'title': '', 'in': '25m'}})
        self.assertEqual((timer['title'], timer['payload']), ('Timer 25m', {'seconds': 1500}))

    def test_a_reminder_changed_on_the_page_moves_its_alarm_and_reaches_the_laptop(self):
        from imprint import schedule
        host = unittest.mock.Mock()
        schedule.attach(app._Alarms(host))
        call = self.page()
        entry = self.from_laptop(due=self.now + 600)
        before = schedule.manifest()[schedule.entry_key(entry['id'])]
        host.changed.reset_mock()
        changed = call('change', 'reminder', {'action': 'update', 'id': entry['id'], 'changes': {
            'title': 'Call the bank', 'message': 'About the card', 'in': '2h', 'recurrence': 'daily', 'timezone': 'UTC'}})
        self.assertEqual((changed['message'], changed['due_at'], changed['recurrence']['every']),
                         ('About the card', self.now + 7200, 'daily'))
        host.changed.assert_called()
        sync_pairs.request_exchange.assert_called()
        self.assertEqual(json.loads(app.alarms())['next'], int((self.now + 7200) * 1000))
        # A newer stamp, so the laptop takes the change; it stays the laptop's entry.
        self.assertGreater(schedule.manifest()[schedule.entry_key(entry['id'])], before)
        [record] = [r for r in schedule.export(schedule.manifest()) if r.get('id') == entry['id']]
        self.assertEqual((record['created_on'], record['message'], record['due_at']),
                         ('laptopfingerprint', 'About the card', self.now + 7200))
        # The old time no longer rings; the new one does, and then every day.
        self.now += 601
        self.assertEqual(json.loads(app.alarms(fire=True))['alerts'], [])
        self.now += 7200
        self.assertEqual([a['entry'] for a in json.loads(app.alarms(fire=True))['alerts']], [entry['id']])
        self.assertEqual(schedule.get(entry['id'])['status'], 'scheduled')

    def test_the_reminders_page_snoozes_finishes_and_cancels_on_the_phone(self):
        from imprint import schedule
        call = self.page()
        entry = self.from_laptop(due=self.now - 5)
        app.alarms(fire=True)
        snoozed = call('change', 'reminder', {'action': 'snooze', 'id': entry['id'], 'minutes': 30})
        self.assertEqual(snoozed['alert']['snoozed_until'], self.now + 1800)
        self.assertEqual(json.loads(app.alarms())['next'], int((self.now + 1800) * 1000))
        self.now += 1800
        app.alarms(fire=True)
        done = call('change', 'reminder', {'action': 'done', 'id': entry['id']})
        self.assertEqual(done['status'], 'done')
        self.assertEqual(call('read', 'schedule-alerts')['alerts'], [])
        [alert] = [r for r in schedule.export(schedule.manifest()) if r.get('entry_id') == entry['id']]
        self.assertEqual(alert['state'], 'done')
        later = self.from_laptop(title='Pay rent', due=self.now + 600)
        self.assertEqual(call('change', 'reminder', {'action': 'cancel', 'id': later['id']})['status'], 'cancelled')
        self.assertIsNone(json.loads(app.alarms())['next'])
        with self.assertRaises(LookupError):
            call('change', 'reminder', {'action': 'later', 'id': entry['id']})
        with self.assertRaisesRegex(LookupError, 'no longer on this phone'):
            call('change', 'reminder', {'action': 'done', 'id': 'f' * 32})

    def test_the_phone_sets_only_reminders_and_timers_and_leaves_jobs_to_a_laptop(self):
        from imprint import schedule
        call = self.page()
        for kind, entry in (('job', {'kind': 'job', 'in': '1h', 'payload': {'command': 'learn'}}),
                            ('prompt', {'kind': 'prompt', 'in': '1h', 'payload': {'question': 'What did I do?'}}),
                            ('unknown field', {'kind': 'reminder', 'message': 'Hi', 'in': '1h', 'created_by': 'voice'})):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                call('change', 'reminder', {'action': 'create', 'entry': entry})
        self.assertEqual(call('read', 'schedule')['entries'], [])
        job = self.from_laptop(kind='job', title='Refresh links')
        with self.assertRaisesRegex(ValueError, 'changed on a laptop'):
            call('change', 'reminder', {'action': 'update', 'id': job['id'], 'changes': {'in': '2h'}})
        # A laptop's question can be moved: that laptop still answers it.
        prompt = self.from_laptop(kind='prompt', title='What did I do?', payload={'question': 'What did I do?'})
        moved = call('change', 'reminder', {'action': 'update', 'id': prompt['id'], 'changes': {
            'title': 'What did I do?', 'in': '3h', 'payload': {'question': 'What did I do today?'}}})
        self.assertEqual((moved['payload'], moved['owned'], moved['due_at']),
                         ({'question': 'What did I do today?'}, False, self.now + 3 * 3600))
        # The schedule's own checks answer as on a laptop.
        with self.assertRaisesRegex(ValueError, 'Snooze for 1 to 1440 minutes'):
            call('change', 'reminder', {'action': 'snooze', 'id': prompt['id'], 'minutes': 0})
        with self.assertRaisesRegex(ValueError, 'Say when'):
            call('change', 'reminder', {'action': 'create', 'entry': {'kind': 'reminder', 'message': 'Hi'}})
        self.assertEqual(schedule.get(job['id'])['due_at'], job['due_at'])
