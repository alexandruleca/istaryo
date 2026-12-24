"""Chat files stay with their session, separate from what the model reads (ADR 0570)."""
import asyncio
import base64
import http.client
import http.server
import io
import json
import os
import sqlite3
import threading
from unittest.mock import patch

from PIL import Image
from starlette.requests import Request
from starlette.testclient import TestClient

from imprint import api, chat, chat_attachments as files, chat_memory, chat_store, config, extractors
from imprint.chat_analysis import SectionAnalysis
from test_chat_stream import ChatCase, call_chunk, remote_provider, text_chunk

CREDENTIAL = 'ghp_' + 'Ab12' * 9


def picture(fmt='PNG'):
    data = io.BytesIO()
    Image.new('RGB', (11, 7), 'red').save(data, format=fmt)
    return data.getvalue()


def upload(name, data, mime='text/plain'):
    return {'name': name, 'mime': mime, 'data': base64.b64encode(data).decode('ascii')}


class ChatFiles(ChatCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, IMPRINT_CHAT_N_CTX='64000'))
        self.enterContext(patch.dict(chat_store._conns, clear=True))
        self.addCleanup(chat_store._close_all)
        self.client = TestClient(api.app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))
        self.sid = chat_store.create_session()
        self.path = '/api/chat/sessions/' + self.sid
        self.folder = chat_store._db_path().with_suffix('.attachments') / self.sid
        self.provider, patches = remote_provider(*[[text_chunk('OK')] for _ in range(10)])
        for p in patches:
            self.enterContext(p)

    def send(self, *items, message='', **extra):
        return self.client.post('/api/chat', json={'session_id': self.sid, 'message': message,
                                                  'attachments': items, **extra})

    def messages(self):
        return self.client.get(self.path).json()['messages']

    def heard(self):
        return self.provider.chat.completions.create.call_args.kwargs['messages']

    def test_one_picture_reaches_the_provider_in_the_default_context(self):
        with patch.dict(os.environ, IMPRINT_CHAT_N_CTX='8192'):
            response = self.send(upload('look.png', picture()), message='What is this?')
        self.assertIn('assistant_message', response.text)
        self.assertEqual(self.heard()[-1]['content'][1]['type'], 'image_url')
        offered = self.provider.chat.completions.create.call_args.kwargs['tools']
        self.assertIn('ask_user', [tool['function']['name'] for tool in offered])

    def test_graph_server_uses_the_same_storage_and_limits(self):
        from imprint.cli_viz import VizHandler
        with http.server.ThreadingHTTPServer(('127.0.0.1', 0), VizHandler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            client = http.client.HTTPConnection(*server.server_address, timeout=10)
            try:
                body = {'session_id': self.sid, 'message': '', 'attachments': [upload('abc.txt', b'abc')]}
                client.request('POST', '/api/chat', json.dumps(body))
                self.assertIn(b'assistant_message', client.getresponse().read())
                info = self.messages()[0]['attachments'][0]
                client.request('GET', info['url'])
                self.assertEqual(client.getresponse().read(), b'abc')
                client.request('POST', '/api/chat', headers={'Content-Length': str(16 << 20)})
                self.assertEqual(client.getresponse().status, 413)
            finally:
                client.close()
                server.shutdown()
                worker.join()

    def test_existing_database_gains_an_empty_list_in_place(self):
        chat_store.append_message(self.sid, 'user', 'old')
        chat_store._close_all()
        db = sqlite3.connect(chat_store._db_path())
        try:
            db.execute("ALTER TABLE chat_messages DROP COLUMN attachments")
            db.commit()
        finally:
            db.close()
        self.assertEqual(self.messages()[0]['attachments'], [])
        self.assertEqual(self.send(upload('later.txt', b'hi')).status_code, 200)
        self.assertEqual(self.messages()[0]['content'], 'old')
        self.assertEqual(self.messages()[1]['attachments'][0]['name'], 'later.txt')

    def test_round_trip_types_safe_downloads_and_deletion(self):
        image = picture()
        rtf = rb'{\rtf1\ansi A real document.}'
        items = [upload('../<scan>.txt', image), upload('..\\a\r\n"b.txt', b'hello'),
                 upload('essay.rtf', rtf, 'application/rtf')]
        self.assertEqual(self.send(*items).status_code, 200)
        user, assistant = self.messages()
        self.assertEqual(user['content'], '')
        self.assertEqual(assistant['attachments'], [])
        self.assertEqual(len(user['attachments']), 3)
        other = chat_store.create_session()
        for info, (name, kind, mime, data) in zip(user['attachments'], [
                ('scan.txt', 'image', 'image/png', image), ('ab.txt', 'text', 'text/plain', b'hello'),
                ('essay.rtf', 'document', 'application/rtf', rtf)]):
            aid = info['id']
            self.assertRegex(aid, '^[a-f0-9]{32}$')
            self.assertEqual(info, {'id': aid, 'name': name, 'kind': kind, 'mime': mime, 'size': len(data),
                                    'url': self.path + '/attachments/' + aid,
                                    **({'width': 11, 'height': 7} if kind == 'image' else {})})
            self.assertEqual((self.folder / aid).read_bytes(), data)
            response = self.client.get(info['url'])
            self.assertEqual(response.content, data)
            self.assertEqual(response.headers['x-content-type-options'], 'nosniff')
            self.assertIn('sandbox', response.headers['content-security-policy'])
            self.assertEqual(response.headers['content-type'], mime if kind == 'image' else 'application/octet-stream')
            disposition = response.headers['content-disposition']
            if kind == 'image':
                self.assertEqual(disposition, 'inline')
            else:
                self.assertTrue(disposition.startswith('attachment;'))
                self.assertIn(name, disposition)
            self.assertEqual(self.client.get(info['url'].replace(self.sid, other)).status_code, 404)
            self.assertEqual(self.client.get(info['url'] + '.txt').status_code, 404)
        self.assertEqual((self.folder / (aid + '.txt')).read_text(encoding='utf-8'), 'A real document.')
        self.assertEqual(self.client.get(self.path + '/attachments/%2e%2e%5csecret').status_code, 404)
        self.assertEqual(self.client.delete(self.path).status_code, 200)
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.client.get(info['url']).status_code, 404)

    def test_images_are_identified_by_bytes_and_names_bounded(self):
        kinds = ['PNG', 'JPEG', 'WEBP', 'GIF']
        items = [upload('a' * 150, picture(fmt), 'application/octet-stream') for fmt in kinds]
        with patch.object(chat, '_prompt_tokens', return_value=100):
            sent = self.send(*items, upload('one', b''), upload('two', b'a' * files.MAX_TEXT))
        self.assertIn('assistant_message', sent.text)
        info = self.messages()[0]['attachments']
        self.assertEqual(len(info), 6)
        for fmt, row in zip(kinds, info):
            self.assertEqual((row['mime'], row['width'], row['height']), ('image/' + fmt.lower(), 11, 7))
            self.assertEqual(len(row['name']), 128)

    def test_symlink_cannot_substitute_another_file(self):
        self.send(upload('abc.txt', b'abc'))
        info = self.messages()[0]['attachments'][0]
        path = self.folder / info['id']
        path.unlink()
        try:
            path.symlink_to(chat_store._db_path())
        except OSError:
            self.skipTest('Creating symlinks requires permission on this machine')
        self.assertEqual(self.client.get(info['url']).status_code, 404)

    def test_failed_write_leaves_no_files_or_question(self):
        with patch.object(chat_store, 'append_message', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                api._start_chat(json.dumps({'session_id': self.sid, 'attachments': [
                    upload('abc.txt', b'abc'), upload('image', picture())]}).encode(), config.get_active_workspace())
        self.assertEqual(list(self.folder.glob('*')), [])
        self.assertEqual(self.messages(), [])

    def test_redaction_failure_refuses_the_whole_question(self):
        with patch('imprint.redaction.redact_all', side_effect=RuntimeError('filter unavailable')):
            response = self.send(upload('data.txt', b'private'), message='check this')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Privacy Filter', response.json()['error'])
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.messages(), [])

    def test_refusals_are_atomic(self):
        good = upload('first.txt', b'first')
        for bad, status in [
                (upload('wrong.png', b'not an image', 'image/png'), 400),
                (upload('bad.jpg', b'\xff\xd8\xffnot jpeg'), 400),
                (upload('unknown.bin', b'\xff'), 400), (upload('nul.txt', b'x\0y'), 400),
                ({**good, 'data': 'data:text/plain;base64,eA=='}, 400),
                (upload('big.png', picture().ljust(files.MAX_IMAGE + 1, b'0')), 413),
                (upload('big.txt', b'a' * (files.MAX_TEXT + 1)), 413),
                (upload('big.pdf', b'a' * (files.MAX_DOCUMENT + 1), 'application/pdf'), 413)]:
            with self.subTest(name=bad['name']):
                response = self.send(good, bad, message='must not be saved')
                self.assertEqual(response.status_code, status)
                self.assertIn(bad['name'], response.json()['error'])
        self.assertEqual(self.send(*[good] * 7).status_code, 400)
        self.assertEqual(self.send().status_code, 400)
        self.assertEqual(self.send(None).status_code, 400)
        self.assertEqual(self.messages(), [])
        self.assertFalse(self.folder.exists())
        self.provider.chat.completions.create.assert_not_called()

    def test_request_limit_before_parsing_even_without_content_length(self):
        response = self.client.post('/api/chat', content=b'{' * (16 << 20))
        self.assertEqual(response.status_code, 413)
        self.assertIn('16 MB', response.json()['error'])
        reads = 0

        async def receive():
            nonlocal reads
            reads += 1
            self.assertLessEqual(reads, 2)
            return {'type': 'http.request', 'body': b'{' * (8 << 20), 'more_body': True}

        request = Request({'type': 'http', 'headers': []}, receive)
        self.assertEqual(asyncio.run(api.api_chat(request)).status_code, 413)
        self.assertEqual(self.messages(), [])
        self.assertFalse(self.folder.exists())

    def test_document_extracted_once_cut_by_byte_and_redacted_while_the_typed_words_stay(self):
        document = upload('book.pdf', b'%PDF-1.6', 'application/pdf')
        doc = extractors.ExtractedDoc(text=CREDENTIAL + '🪐' * 70000)
        with patch.object(extractors, 'dispatch_by_mime', return_value=[doc]) as extract, \
             patch.object(chat, '_prompt_tokens', return_value=100):
            self.send(document, upload('data.txt', CREDENTIAL.encode()), message='read ' + CREDENTIAL)
            self.send(message='reread')
        extract.assert_called_once_with('application/pdf', b'%PDF-1.6')
        original = self.messages()[0]
        self.assertEqual(original['content'], 'read ' + CREDENTIAL)
        saved = self.folder / (original['attachments'][0]['id'] + '.txt')
        self.assertLessEqual(saved.stat().st_size, 256 << 10)
        self.assertTrue(saved.read_text(encoding='utf-8').endswith(files.CUT))
        self.assertEqual(self.provider.chat.completions.create.call_count, 2)
        for call in self.provider.chat.completions.create.call_args_list:
            text = call.kwargs['messages'][1]['content']
            self.assertIn('<attachment name="book.pdf">', text)
            self.assertIn(files.CUT + '</attachment>', text)
            self.assertIn('<attachment name="data.txt">[REDACTED:', text)
            # The files' secrets are hidden; what the person typed goes as written, as in any Chat message.
            self.assertEqual(text.count('[REDACTED:'), 2)
            self.assertTrue(text.startswith('read ' + CREDENTIAL + '\n\n<attachment'))
            self.assertEqual(text.count(CREDENTIAL), 1)

    def test_a_secret_in_a_name_or_across_a_limit_never_reaches_the_model_in_part(self):
        """Cleaning or cutting first would leave a piece that no rule recognizes."""
        secret = 'hunter2hunter2'
        names = [f'password:{secret}', 'x' * 100 + CREDENTIAL + '.txt', CREDENTIAL[:9] + '\u200b' + CREDENTIAL[9:]]
        limit = files.MAX_TEXT - len(files.CUT)
        documents = {b'%PDF-1': 'y' * (limit - 22) + ' ' + CREDENTIAL + ' z' * files.MARGIN,
                     b'%PDF-2': 'y' * (files.MAX_TEXT + files.MARGIN - 21) + ' ' + CREDENTIAL + ' z' * files.MARGIN}
        sent = [upload(names[0], picture()), upload(names[1], b'one'), upload(names[2], b'two'),
                *(upload(f'{data[-1:].decode()}.pdf', data, 'application/pdf') for data in documents)]

        def extract(_mime, data):
            return [extractors.ExtractedDoc(text=documents[data])]
        self.enterContext(patch.object(extractors, 'dispatch_by_mime', side_effect=extract))
        self.enterContext(patch.object(chat, '_prompt_tokens', return_value=100))
        with patch.object(chat, 'stream_reply', side_effect=lambda *a, **k: iter([{'type': 'error', 'error': 'offline'}])) as reply:
            self.send(*sent)                 # fails, so both retries below are of this question
            first = self.messages()
            self.send(*sent)
            self.send(retry=True)
            heard = [call.args[1] for call in reply.call_args_list]
        self.assertEqual(self.messages(), first)
        self.send(message='next')            # and then as history, from what was stored
        heard += [next(m['content'] for m in self.heard() if m['role'] == 'user')]
        self.assertEqual(len(heard), 4)
        for value in heard:
            seen = json.dumps([part for part in value if part['type'] == 'text']) + value[1].get('_name', '') + files.plain(value)
            for part in (secret[:6], CREDENTIAL[:8], CREDENTIAL[4:12]):
                self.assertNotIn(part, seen)
            self.assertIn('[REDACTED:github-token:40]', seen)
            self.assertEqual(files.plain(value).count(files.CUT), 2)
        self.assertIn('[REDACTED:password:14]', files.plain(heard[0]))
        for info, item in zip(first[0]['attachments'], sent):
            self.assertLessEqual(len(info['name']), 128)
            self.assertEqual(self.client.get(info['url']).content, base64.b64decode(item['data']))
        for saved in self.folder.glob('*.txt'):
            self.assertLessEqual(saved.stat().st_size, files.MAX_TEXT)

    def test_no_document_reader_and_local_model(self):
        with patch.object(files, 'find_spec', return_value=None):
            self.assertFalse(self.client.get('/api/chat/status').json()['attachments']['documents'])
            response = self.send(upload('book.pdf', b'%PDF-', 'application/pdf'))
            self.assertEqual(response.status_code, 400)
            self.assertIn('reader', response.json()['error'])
        with patch.object(chat, '_is_remote_provider', return_value=False), \
             patch.object(chat, '_get_chat_provider', return_value='local'), patch.object(chat, '_llama'):
            note = "The local model can't read images. Choose a cloud model in Chat settings to send them."
            self.assertEqual(self.client.get('/api/chat/status').json()['attachments'], {
                'images': False, 'documents': True, 'max_files': 6, 'max_image_bytes': 2 << 20,
                'max_text_bytes': 256 << 10, 'max_document_bytes': 10 << 20, 'note': note})
            response = self.send(upload('pic', picture()))
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json(), {'error': note})
        self.assertEqual(self.messages(), [])
        self.assertFalse(self.folder.exists())

    def test_images_replay_three_turns_and_only_names_reach_memory(self):
        item = upload('first.png', picture())
        self.send(item)
        self.send({**item, 'name': 'two'}, {**item, 'name': 'three'})
        self.send(message='next')
        self.send({**item, 'name': 'four'})
        self.send({**item, 'name': 'five'})
        self.send(message='again')
        users = [m['content'] for m in self.heard() if m['role'] == 'user']
        self.assertEqual(len(users), 6)
        self.assertEqual(users[0].strip(), '[image: first.png]')
        self.assertEqual(users[2], 'next')
        self.assertEqual([len(users[i]) for i in (1, 3, 4)], [3, 2, 2])
        for i in (1, 3, 4):
            self.assertEqual(users[i][0]['type'], 'text')
            self.assertEqual(users[i][1], {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + item['data']}})
        earlier = chat_store.model_history(self.sid, config.get_active_workspace(), self.messages(), 'later', images=True)
        for view in (chat_memory.History(earlier).read(3), str(chat_memory.request('', earlier, lambda _: True))):
            self.assertIn('[image: two]', view)
            self.assertNotIn(item['data'], view)
        local = chat_store.model_history(self.sid, config.get_active_workspace(), self.messages(), 'later', images=False)
        self.assertTrue(all(isinstance(m['content'], str) for m in local))
        self.assertIn('[image: five]', str(local))

    def test_retry_reuses_files_and_tool_loop_keeps_parts(self):
        picture_file = upload('photo.png', picture())
        with patch.object(chat, 'stream_reply', return_value=iter([{'type': 'error', 'error': 'offline'}])):
            self.send(picture_file, upload('text', b'hello'))
        self.provider.chat.completions.create.side_effect = remote_provider(
            [call_chunk(0, 'search', '{"query":"check"}', id='abc')], [text_chunk('done')])[0].streams
        with patch.object(chat, '_run_tool', return_value='found'):
            self.send(retry=True)
        requests = self.provider.chat.completions.create.call_args_list
        self.assertEqual(len(requests), 2)
        for call in requests:
            messages = call.kwargs['messages']
            self.assertEqual(sum(m['role'] == 'user' for m in messages), 1)
            self.assertIn('hello', messages[1]['content'][0]['text'])
            self.assertEqual(messages[1]['content'][1]['type'], 'image_url')
        self.assertEqual(messages[-1]['role'], 'tool')
        self.assertEqual([m['role'] for m in self.messages()], ['user', 'tool', 'assistant'])
        final = chat._final_messages(messages, [], 'time', spoken=False)
        self.assertIn('Research notes', final[-1]['content'][0]['text'])
        self.assertEqual(final[-1]['content'][1], messages[1]['content'][1])

    def test_resending_the_same_failed_upload_reuses_its_id(self):
        image = upload('again.png', picture())
        with patch.object(chat, 'stream_reply', return_value=iter([{'type': 'error', 'error': 'offline'}])):
            self.send(image)
        first = self.messages()[0]
        self.assertIn('assistant_message', self.send(image).text)
        self.assertEqual(self.messages()[0], first)
        self.assertEqual(len(list(self.folder.iterdir())), 1)
        self.assertEqual(sum(m['role'] == 'user' for m in self.heard()), 1)

    def test_provider_summarizes_by_name_without_receiving_pixels(self):
        item = upload('old.png', picture())
        self.send(item, upload('words.txt', CREDENTIAL.encode()))
        with patch.object(chat_memory, 'plan', side_effect=lambda earlier, *args: earlier):
            self.send(message='what came before?')
        calls = self.provider.chat.completions.create.call_args_list
        self.assertEqual(len(calls), 3)
        summary = calls[1].kwargs['messages'][-1]['content']
        self.assertIn('[image: old.png]', summary)
        self.assertIn('[REDACTED:', summary)
        self.assertNotIn(CREDENTIAL, summary)
        self.assertNotIn(item['data'], str(calls[1:]))

    def test_image_token_estimate_and_section_analysis_never_summarize_base64(self):
        value = files.content('begin ' + 'x' * 8000, files.validate({'attachments': [upload('eye', picture())]}, True))
        messages = [{'role': 'system', 'content': 'system'}, {'role': 'user', 'content': value}]
        size = chat._prompt_tokens(None, messages, [], True)
        self.assertEqual(size - chat._prompt_tokens(None, chat_memory.text_only(messages), [], True), 1600)
        seen = []

        def generate(prompt, tokens):
            seen.extend(prompt)
            yield 'notes'

        analysis = SectionAnalysis(context=4500, workers=1, max_tokens=200, generate=generate,
                                   cancelled=lambda: False, measure=lambda m, t: chat._prompt_tokens(None, m, t, True))
        prepared = analysis.prepare(messages, lambda: [])
        with self.assertRaises(StopIteration) as done:
            while True:
                next(prepared)
        self.assertIn('[image: eye]', str(seen))
        self.assertNotIn('base64', str(seen))
        self.assertEqual(done.exception.value[-1]['content'][1], value[1])
