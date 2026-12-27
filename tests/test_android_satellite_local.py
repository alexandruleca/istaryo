"""The model on this device answers Chat while no laptop is reachable (ADRs 0646, 0648)."""
import http.server
import json
import os
import socketserver
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_android_satellite_home as phone

import satellite_cloud
import satellite_local
import satellite_recall

TOKEN = phone.TOKEN


class Engine(socketserver.ThreadingMixIn, getattr(socketserver, 'UnixStreamServer', object)):  # none on Windows
    """Answers as llama.cpp's server does, on a socket file."""
    daemon_threads = True

    def __init__(self, path):
        self.requests, self.answers, self.embedded = [], [], []
        super().__init__(path, Turn)
        threading.Thread(target=self.serve_forever, args=(.05,), daemon=True).start()


class Turn(http.server.BaseHTTPRequestHandler):
    def address_string(self):
        return 'socket'

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/v1/embeddings':
            self.server.embedded += body['input']
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({'data': [{'index': i, 'embedding': meaning(t)} for i, t in enumerate(body['input'])]}).encode())
            return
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


MEANINGS = (('key', 'shed', 'flowerpot'), ('roof', 'gutter', 'leak'), ('watch', 'clock'))


def meaning(text):
    """A vector with one direction for each of a few things a text can be about."""
    about = [float(any(word in text.lower() for word in words)) for words in MEANINGS]
    return [*about, 0. if any(about) else 1.]


def reply(*words):
    return [{'choices': [{'delta': {'content': word}}]} for word in words]


class Host:
    """What LocalModel.kt gives Python."""

    def __init__(self, path, **state):
        self.path, self.opened, self.touched, self.why, self.refuses, self.rested = path, [], 0, None, None, 0
        self.running, self.searches = 0, True
        self.values = {'able': True, 'title': 'Test model', 'bytes': 10, 'installed': True, 'downloading': None, 'kept': 0,
                       'first': True, 'window': 65536, 'error': None, **state}

    def state(self):
        return json.dumps(self.values)

    def open(self, tokens):
        self.opened.append(tokens)
        if self.refuses:
            raise RuntimeError(self.refuses)
        self.running = max(self.running, next(size for size in (8192, 32768, 65536, 131072, 262144, 1 << 30) if size >= tokens))
        return json.dumps({'socket': self.path, 'window': self.running})

    def window(self):
        return self.running

    def search(self):
        if not self.searches:
            raise RuntimeError('The search model did not start: no')
        return self.path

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
        satellite_local._held.update(chat=None, start=0)
        self.addCleanup(satellite_local.rest, 10)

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
            events = self.chat('ab ' * 4000)
        self.assertEqual(self.tokens(events), 'Read.')
        self.assertGreaterEqual(self.host.opened[1], 30000 + satellite_local.REPLY_TOKENS)
        self.engine.answers = [long] * 3
        with self.online():
            events = self.chat('ab ' * 4000 + 'again')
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
        self.assertEqual(satellite_local._held, {'chat': 'c', 'start': 0})
        again = satellite_local.stream(self.host, 'c', 'Go on', [{'role': 'user', 'content': 'Count'}, {'role': 'assistant', 'content': 'One '}])
        self.assertEqual(''.join(e['text'] for e in again if e['type'] == 'token'), 'Fine.')

    def test_typed_questions_about_the_agents_are_looked_up_and_typed_requests_add_nothing(self):
        with self.online():
            events = self.chat('How are the agents doing?')
            self.assertIn('no paired computer is reachable', self.tokens(events))
            self.assertIn({'type': 'source', 'here': 'Echo'}, events)
            self.assertEqual(self.engine.requests, [])
            self.assertEqual(self.tokens(self.chat('Write down three ideas for dinner')), 'Aye.')
            # The model would claim that it did it.
            self.assertIn('nothing has changed', self.tokens(self.chat('set the study')))
            self.assertEqual(len(self.engine.requests), 1)
        self.assertEqual(phone.person_notes.list_notes()['notes'], [])

    # ── A long chat (ADR 0648) ──

    KEY = 'The spare key hangs behind the blue flowerpot.'

    def long_chat(self, *turns, size=3000):
        """A chat kept on this phone with these turns first, then enough others to outgrow the fast window."""
        chat = phone.satellite_home._new_phone_chat('Long')
        for question, answer in (*turns, *((f'Tale {i}? ' + 'The mine is deep. ' * (size // 18), f'Tale {i} is told.') for i in range(70))):
            phone.satellite_home._append_phone(chat['id'], 'user', question)
            phone.satellite_home._append_phone(chat['id'], 'assistant', answer)
        return {'where': 'phone', 'id': chat['id']}

    def tended(self):
        # Hundreds of writes, each synced: a busy CI disk took longer than 10 seconds for them.
        satellite_local._tending.join(90)
        self.assertFalse(satellite_local._tending.is_alive())

    def test_a_long_chat_keeps_its_newer_messages_and_brings_the_older_ones_that_fit(self):
        chat = self.long_chat((self.KEY, 'Noted.'), ('What is 7 times 8?', 'Fifty-six.'), ('Call the roofer about the leak, order 4471-B.', 'I will remind you.'))
        self.engine.answers = [(200, reply('Behind the flowerpot.'))]
        with patch.object(satellite_local, 'tend'), self.online():
            events = self.chat('How do I get into the shed when I forgot mine?', chat)
        system, *older, question, search, found = self.messages()
        self.assertLess(sum(len(m['content']) for m in self.messages()) // 3, satellite_local.FAST)
        self.assertLessEqual(self.host.opened[-1], satellite_local.FAST)
        self.assertEqual(older[0]['role'], 'user')
        self.assertIn('Tale 69', older[-1]['content'])
        self.assertIn(satellite_local.LONG, system['content'])
        # Not a word is added to the message: what fits it comes after it, as a search the model made.
        self.assertEqual(question, {'role': 'user', 'content': 'How do I get into the shed when I forgot mine?'})
        call = search['tool_calls'][0]
        self.assertEqual((search['role'], json.loads(call['function']['arguments'])), ('assistant', {'query': question['content']}))
        self.assertEqual((found['role'], found['tool_call_id']), ('tool', call['id']))
        self.assertIn('- Me: ' + self.KEY, found['content'])
        self.assertTrue(found['content'].endswith('\n\nNow answer the message: ' + question['content']))
        self.assertNotIn('The mine is deep', found['content'])  # what is not near the question would only mislead the model
        source = [e for e in events if e['type'] == 'source'][-1]
        self.assertIn('This chat is long: it read the newer messages, the ', source['older'])
        kept = self.ask('chat-open', **chat)['messages']
        self.assertEqual((len(kept), kept[0]['content']), (148, self.KEY))  # the chat itself lost nothing
        self.assertIn('This chat is long', kept[-1]['source'])
        # Exact words find what the meaning does not, and without the search model they are all there is.
        self.host.searches = False
        with patch.object(satellite_local, 'tend'), self.online():
            self.chat('What was 4471-B?', chat)
        self.assertIn('Call the roofer', self.messages()[-1]['content'])
        self.assertEqual(self.messages()[1:3], older[:2])  # what the engine has read already stays as it was

    def test_after_an_answer_the_shortened_chat_is_read_before_the_window_is_full(self):
        chat = self.long_chat((self.KEY, 'Noted.'), size=2100)  # three quarters full, so that the next ones still fit
        with self.online():
            events = self.chat('How deep?', chat)
            while len(self.engine.requests) < 2:
                time.sleep(.01)
            whole, read = self.messages(0), self.messages(1)
            self.chat('And the key?', chat)  # it does not wait for the notes
        self.assertNotIn('older', [e for e in events if e['type'] == 'source'][-1])
        self.assertIn(self.KEY, whole[1]['content'])
        self.assertEqual(self.engine.requests[1][1]['max_tokens'], 1)
        self.assertLess(len(read), len(whole) // 2)
        self.assertEqual(self.messages(2)[:len(read)], read)  # the next question adds to what was read
        self.assertIn(self.KEY, self.messages(2)[-1]['content'])
        self.assertIn(self.KEY, self.engine.embedded)
        self.assertEqual(satellite_recall.state(chat['id'])['notes'], '')

    def test_older_messages_are_noted_slice_by_slice_when_the_person_pauses(self):
        chat = self.long_chat((self.KEY, 'Noted. ' + 'Keys are old. ' * 40), size=2100)
        lines = [' keeps the key behind the flowerpot. Token ' + TOKEN, *(f'The person asked about tale {i}.' for i in range(20))]
        circle = 'asked how deep the mine is.' + '\n- The person asked how deep the mine is.' * 50
        self.engine.answers = [(200, reply('Deep.')), (200, reply('x')), (200, reply('\n- '.join(lines))), (200, reply(circle))]
        with patch.object(satellite_local, 'QUIET', 0), self.online():
            self.chat('How deep?', chat)
            self.tended()
        state = satellite_recall.state(chat['id'])
        self.assertEqual(state['through'], state['start'])
        notes = state['notes'].splitlines()
        self.assertIn('- The person keeps the key behind the flowerpot. Token [REDACTED', notes[0])
        self.assertEqual(notes[1:9], [*(f'- The person asked about tale {i}.' for i in range(7)), '- The person asked how deep the mine is.'])
        self.assertEqual(len(notes), len(set(notes)))
        slices = [m[1] for m in self.engine.requests[2:-1]]
        self.assertGreater(len(slices), 3)
        self.assertEqual({(m['max_tokens'], m['messages'][-1]['content']) for m in slices}, {(satellite_local.LINES_TOKENS, satellite_local.BEGUN)})
        asked = [m['messages'][1]['content'] for m in slices]
        self.assertIn(f'The person: {self.KEY}\nThe assistant: Noted. Keys', asked[0])
        self.assertNotIn('Keys are old. ' * 10, asked[0])  # how an answer began is enough
        self.assertEqual(sum(text.count('is told.') for text in asked), state['start'] // 2 - 1)
        self.assertLess(max(map(len, asked)), satellite_local.SLICE + 2_000)
        self.assertIn(state['notes'], self.messages()[0]['content'])  # and the chat is read again, with them

    def test_the_oldest_notes_go_when_there_are_too_many(self):
        chat = self.long_chat((self.KEY, 'Noted.'), size=2100)
        self.engine.answers = [(200, reply('Deep.')), (200, reply('x')), *((200, reply(f'told tale {i}, ' + 'deep ' * 60)) for i in range(40))]
        with patch.object(satellite_local, 'QUIET', 0), patch.object(satellite_local, 'NOTES_TOKENS', 300), self.online():
            self.chat('How deep?', chat)
            self.tended()
        notes = satellite_recall.state(chat['id'])['notes']
        self.assertNotIn('told tale 0,', notes)
        self.assertIn('told tale', notes)
        self.assertLess(len(notes), 300 * 7)

    def test_a_question_stops_the_work_between_questions(self):
        chat = self.long_chat(size=2100)
        reached, go = threading.Event(), threading.Event()
        self.addCleanup(go.set)
        ask = satellite_local._ask

        def slow(engine, messages, tokens=satellite_local.REPLY_TOKENS, hold=lambda connection: None, **sampling):
            if tokens == satellite_local.LINES_TOKENS:
                reached.set()
                go.wait(90)
            return ask(engine, messages, tokens, hold, **sampling)
        with patch.object(satellite_local, '_ask', slow), patch.object(satellite_local, 'QUIET', 0), self.online():
            self.chat('How deep?', chat)
            self.assertTrue(reached.wait(90))
            tending = satellite_local._tending
            tending.stop()
            go.set()
            tending.join(90)
            state = satellite_recall.state(chat['id'])
            self.assertEqual((state['notes'], state['through']), ('', 0))
            self.assertGreater(state['start'], 0)  # the next question reads the shortened chat, not all of it
            self.assertEqual(self.tokens(self.chat('Still there?', chat)), 'Aye.')

    def test_a_long_file_is_read_whole_and_the_next_question_finds_its_parts(self):
        text = 'The tunnels were dug by hand. ' * 7000 + 'The hall of Durgan has nine doors. ' + 'Ale was served. ' * 2000
        with self.online():
            first = self.chat('How many doors?', attachments=[phone.upload('saga.txt', text.encode())])
            chat = {'where': 'phone', 'id': next(e for e in first if e['type'] == 'chat')['id']}
            self.tended()
            self.assertIn(text, self.messages(0)[-1]['content'])
            self.assertGreater(self.host.opened[0], satellite_local.FAST)
            self.host.running = 131072
            self.chat('Sure?', chat)  # the engine still holds the file
            self.tended()
            self.assertIn(text, self.messages(-1)[1]['content'])
            self.host.running = 0  # it stopped meanwhile
            self.chat('What did you read about Durgan and his doors?', chat)
        question = self.messages()[-1]['content']
        self.assertIn('From the file "saga.txt":', question)
        self.assertIn('The hall of Durgan has nine doors.', question)
        self.assertLessEqual(self.host.opened[-1], satellite_local.FAST)

    def test_a_deleted_chat_leaves_nothing_behind(self):
        with self.online():
            first = self.chat('The hall is called Karazhun', attachments=[phone.upload('halls.txt', b'Seven lanterns of Karazhun.')])
            chat = next(e for e in first if e['type'] == 'chat')['id']
            self.tended()
            listed = self.ask('chat-delete', id=chat)
        self.assertEqual(listed['phone'], [])
        for file in self.root.glob('phone-chats*'):
            if file.is_file():
                self.assertNotIn(b'Karazhun', file.read_bytes(), file.name)

    def test_a_text_file_need_not_be_attached_again_to_retry(self):
        self.engine.answers = [(500, {}), (200, reply('Seven.'))]
        with self.online():
            first = self.chat('How many?', attachments=[phone.upload('halls.txt', b'Seven lanterns.')])
            chat = {'where': 'phone', 'id': next(e for e in first if e['type'] == 'chat')['id']}
            self.assertEqual(self.tokens(self.chat('How many?', chat, retry=True)), 'Seven.')
        self.assertEqual(self.messages(0), self.messages(1))


class PieceTests(unittest.TestCase):
    def test_the_pieces_of_a_text_are_short_and_give_it_back(self):
        text = 'Ale. Bread!\n\n' + 'A long tale without a stop ' * 40 + '\n' + 'x' * 900 + ' Fin. «Что?» Да.'
        pieces = satellite_recall.split(text)
        self.assertEqual(''.join(pieces), text)
        self.assertLessEqual(max(map(len, pieces)), satellite_recall.PIECE)
        self.assertEqual(satellite_recall.split(''), [])


class FindTests(unittest.TestCase):
    """What a question brings back of a chat's older part."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.object(satellite_recall.config, 'get_data_dir', return_value=Path(folder.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def keep(self, *messages):
        """Messages as (text, how near it is to the question [1, 0] by its cosine)."""
        for i, (text, near) in enumerate(messages):
            satellite_recall.add('c', i, [('', text)])
            rows, _ = satellite_recall.without_vector('c', 100)
            satellite_recall.set_vectors('c', rows, [[near, (1 - near * near) ** .5, 0.]] * len(rows))

    def found(self, *questions, before=1000, characters=10_000):
        return [item['text'] for item in satellite_recall.find('c', before, questions, characters)]

    def test_only_what_is_near_the_question_comes_back(self):
        self.keep(('A', .95), ('B', .9), ('C', .84), ('D', .5))
        self.assertEqual(self.found(('q', [1., 0., 0.])), ['A', 'B'])
        self.keep(*[('x', 0.)] * 4, ('E', .5))
        self.assertEqual(self.found(('q', [0., 0., 1.])), [])  # nothing in the chat is about it

    def test_a_follow_up_adds_a_few_and_never_hides_what_the_question_itself_finds(self):
        self.keep(('The key', .95), *((f'Tale {i}', .0) for i in range(20)))
        found = self.found(('Where is it?', [1., 0., 0.]), ('Tell me a tale. Where is it?', [0., 1., 0.]))
        self.assertIn('The key', found)
        self.assertEqual(len(found), 1 + satellite_recall.FOLLOWING)

    def test_a_word_finds_a_piece_only_when_few_hold_it(self):
        self.keep(*((f'The relay hums {i}', 0.) for i in range(9)), ('The relay has order 4471-B', 0.))
        self.assertEqual(self.found(('relay 4471-B', None)), ['The relay has order 4471-B'])

    def test_short_questions_are_looked_for_alone_and_with_the_message_before(self):
        rows = [{'role': 'user', 'content': 'When is the feast?'}, {'role': 'assistant', 'content': 'On Friday.'}]
        self.assertEqual(satellite_local._questions('And who comes?', rows), ['And who comes?', 'When is the feast?\nAnd who comes?'])
        self.assertEqual(satellite_local._questions('Which of the dwarves in the northern hall brew the ale for the feast?', rows),
                         ['Which of the dwarves in the northern hall brew the ale for the feast?'])
        self.assertEqual(satellite_local._questions('Hello', []), ['Hello'])


if __name__ == '__main__':
    unittest.main()
