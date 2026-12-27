"""The model on this device answers Chat while no laptop is reachable (ADR 0634)."""
import http.server
import json
import os
import socketserver
import tempfile
import threading
import unittest
from unittest.mock import patch

import test_android_satellite_home as phone

import satellite_cloud
import satellite_local

TOKEN = phone.TOKEN


class Engine(socketserver.ThreadingMixIn, getattr(socketserver, 'UnixStreamServer', object)):  # none on Windows
    """Answers as llama.cpp's server does, on a socket file."""
    daemon_threads = True

    def __init__(self, path):
        self.requests, self.answers = [], []
        super().__init__(path, Turn)
        threading.Thread(target=self.serve_forever, args=(.05,), daemon=True).start()


class Turn(http.server.BaseHTTPRequestHandler):
    def address_string(self):
        return 'socket'

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.requests.append((self.path, body))
        status, events = self.server.answers.pop(0) if self.server.answers else (200, reply('Aye.'))
        self.send_response(status)
        self.end_headers()
        if status != 200:
            self.wfile.write(json.dumps(events).encode())
            return
        for event in events:
            if event is None:  # breaks off
                return
            self.wfile.write(b'data: ' + json.dumps(event).encode() + b'\n\n')
        self.wfile.write(b'data: [DONE]\n\n')


def reply(*words):
    return [{'choices': [{'delta': {'content': word}}]} for word in words]


class Host:
    """What LocalModel.kt gives Python."""

    def __init__(self, path, **state):
        self.path, self.opened, self.touched, self.why, self.refuses, self.rested = path, [], 0, None, None, 0
        self.values = {'able': True, 'title': 'Test model', 'bytes': 10, 'installed': True, 'downloading': None, 'kept': 0,
                       'first': True, 'window': 65536, 'error': None, **state}

    def state(self):
        return json.dumps(self.values)

    def open(self, tokens):
        self.opened.append(tokens)
        if self.refuses:
            raise RuntimeError(self.refuses)
        return json.dumps({'socket': self.path, 'window': 8192})

    def touch(self):
        self.touched += 1

    def rest(self):
        self.rested += 1

    def trouble(self):
        return self.why


@unittest.skipUnless(hasattr(socketserver, 'UnixStreamServer'), 'needs Unix sockets, as Android has')
class LocalModelTests(phone.PhoneCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.engine = Engine(os.path.join(folder.name, 'm.sock'))
        self.addCleanup(self.engine.server_close)
        self.addCleanup(self.engine.shutdown)
        self.server.model = self.host = Host(self.engine.server_address)
        satellite_local._talk.update(chat=None, messages=[])

    def tokens(self, events):
        return ''.join(e['text'] for e in events if e['type'] == 'token')

    def messages(self, turn=-1):
        return self.engine.requests[turn][1]['messages']

    def test_it_answers_without_a_laptop_and_the_reply_says_so(self):
        self.engine.answers = [(200, [{'choices': [], 'prompt_progress': {'total': 9000, 'processed': 4500}}, *reply('By my ', 'beard.')])]
        with self.online():
            events = self.chat('My token is ' + TOKEN)
            home = self.ask('home')
        self.assertEqual(self.tokens(events), 'By my beard.')
        self.assertIn({'type': 'source', 'here': 'Test model'}, events)
        self.assertIn({'type': 'status', 'text': 'Reading… 50 %'}, events)
        self.assertNotIn(TOKEN, json.dumps(self.engine.requests))
        path, body = self.engine.requests[0]
        self.assertEqual((path, body['stream'], body['chat_template_kwargs']),
                         ('/v1/chat/completions', True, {'enable_thinking': False}))
        self.assertEqual([m['role'] for m in body['messages']], ['system', 'user'])
        self.assertTrue(home['model']['installed'])
        self.assertGreater(self.host.touched, 0)
        self.assertEqual(self.host.rested, 1)
        kept = self.ask('chat-open', where='phone', id=next(e for e in events if e['type'] == 'chat')['id'])
        self.assertEqual(kept['messages'][-1]['source'], 'From Test model on this device, without your memory')

    def test_a_laptop_that_is_reachable_answers_instead(self):
        with self.online('chat'), patch.object(phone.live_link, 'home_chat_parts', return_value=iter([{'type': 'token', 'text': 'Hi'}])):
            events = self.chat('Hello')
        self.assertEqual(self.tokens(events), 'Hi')
        self.assertEqual(self.host.opened, [])

    def test_the_next_question_adds_to_what_the_engine_read_with_the_files_text(self):
        self.engine.answers = [(200, reply('Seven.')), (200, reply('Red.'))]
        with self.online():
            first = self.chat('How many lanterns?', attachments=[phone.upload('halls.txt', b'Seven red lanterns.')])
            chat = {'where': 'phone', 'id': next(e for e in first if e['type'] == 'chat')['id']}
            self.chat('Which colour?', chat)
        before, after = self.messages(0), self.messages(1)
        self.assertIn('Seven red lanterns.', before[1]['content'])
        self.assertEqual(after[:2], before)
        self.assertEqual(after[2:], [{'role': 'assistant', 'content': 'Seven.'}, {'role': 'user', 'content': 'Which colour?'}])

    def test_another_chat_never_sees_the_one_before(self):
        self.engine.answers = [(200, reply('One.')), (200, reply('Two.'))]
        with self.online():
            self.chat('A secret of the first chat')
            self.chat('A new chat')
        self.assertNotIn('secret', json.dumps(self.messages(1)))

    def test_text_that_needs_more_tokens_than_guessed_opens_a_larger_window_once(self):
        long = (400, {'error': {'type': 'exceed_context_size_error', 'n_prompt_tokens': 30000}})
        self.engine.answers = [long, (200, reply('Read.'))]
        with self.online():
            events = self.chat('Hello')
        self.assertEqual(self.tokens(events), 'Read.')
        self.assertEqual(self.host.opened[1], 30000 + satellite_local.REPLY_TOKENS)
        self.engine.answers = [long, long]
        with self.online():
            events = self.chat('Hello again')
        self.assertIn('longer than the model can hold', events[-1]['error'])

    def test_what_stops_it_is_said_in_words(self):
        self.host.refuses = 'Too little memory is free for the model. Close other apps, then ask again.'
        with self.online():
            self.assertEqual(self.chat('Hello')[-1]['error'], self.host.refuses)
        self.assertEqual(self.host.rested, 1)
        self.host.refuses = None
        self.engine.answers = [(200, [*reply('Half an'), None]), (200, [None]), (500, {'error': {'message': 'boom'}})]
        with self.online():
            events = self.chat('Hello')  # the engine died halfway
            self.assertEqual(self.tokens(events), 'Half an')
            self.host.why = 'The model stopped because memory ran low. Close other apps, then ask again.'
            self.assertEqual(self.chat('Hello')[-1]['error'], self.host.why)
            events = self.chat('Hello')
        self.assertEqual(events[-1]['error'], 'The model could not answer this. Start a new chat and ask again.')
        self.assertNotIn('boom', json.dumps(events))

    def test_the_person_chooses_between_it_and_their_provider(self):
        def cloud(*args, **kwargs):
            yield 'From the cloud.'
        self.ask('cloud-save', kind='anthropic', model='claude-opus-5-5', key=phone.KEY)
        with self.online(), patch.object(satellite_cloud, 'stream', side_effect=cloud) as asked:
            self.chat('Hello')
            asked.assert_not_called()
            # A picture is beyond the model, whoever comes first.
            self.assertEqual(self.tokens(self.chat('Look', attachments=[phone.upload('a.png', phone.PNG)])), 'From the cloud.')
            self.host.values['first'] = False
            self.assertEqual(self.tokens(self.chat('Hello')), 'From the cloud.')
            self.host.values.update(first=True, installed=False)
            self.assertEqual(self.tokens(self.chat('Hello')), 'From the cloud.')

    def test_without_a_provider_a_picture_is_refused_and_a_missing_model_is_offered(self):
        with self.online():
            events = self.chat('Look', attachments=[phone.upload('a.png', phone.PNG)])
            self.assertEqual(events, [{'type': 'error', 'error': satellite_local.TEXT_ONLY}])
            self.host.values['installed'] = False
            events = self.chat('Hello')
        self.assertIn('download the model or add a cloud key', events[0]['error'])
        self.assertEqual(self.ask('chats')['phone'], [])

    def test_a_device_that_cannot_run_it_shows_nothing_of_it(self):
        self.host.values['able'] = False
        self.assertIsNone(self.ask('home')['model'])
        with patch.object(self.host, 'state', side_effect=RuntimeError):
            self.assertIsNone(self.ask('home')['model'])

    def test_stopping_a_reply_lets_the_next_question_through(self):
        self.engine.answers = [(200, reply('One ', 'two ')), (200, reply('Fine.'))]
        stream = satellite_local.stream(self.host, 'c', 'Count', [])
        while next(stream)['type'] != 'token':
            pass
        stream.close()
        self.assertEqual(satellite_local._talk['messages'][-1], {'role': 'assistant', 'content': 'One '})
        again = satellite_local.stream(self.host, 'c', 'Go on', [{'role': 'user', 'content': 'Count'}, {'role': 'assistant', 'content': 'One '}])
        self.assertEqual(''.join(e['text'] for e in again if e['type'] == 'token'), 'Fine.')


if __name__ == '__main__':
    unittest.main()
