"""Images and files sent with a message to a hosted session (ADR 0574),
through the dashboard's API to a stand-in ACP agent (``fake_acp_agent.py``)."""
import json
import os
import threading
import time
from unittest.mock import patch

from fastapi.testclient import TestClient

from imprint import agents_live, chat_attachments, dashboard_auth, hosted, live_link
from imprint.api import app
from imprint.hosted import attachments, learn, record, sessions
from test_chat_attachments import CREDENTIAL, picture, upload
from test_hosted_sessions import HostedCase, wait_until

RTF = rb'{\rtf1\ansi A real document.}'


class AttachmentCase(HostedCase):
    images = True

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, FAKE_ACP_IMAGES='1' if self.images else ''))
        self.api = TestClient(app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))
        self.api.headers[dashboard_auth.HEADER] = app.state.dashboard_secret

    def ready(self, text='Say hello'):
        session = self.start(text)
        if text == 'wait':
            wait_until(lambda: [e for e in self.entries(session) if e['kind'] == 'reply'], what='the turn to run')
        else:
            self.wait_state(session, 'waiting')
        return session

    def post(self, session, *items, status=200, **body):
        answer = self.api.post(f'/api/agents/hosted/{session.id}/messages', json={'attachments': items, **body})
        self.assertEqual(answer.status_code, status, answer.text)
        return answer.json()['message' if status == 200 else 'error']

    def prompts(self, count):
        """The content blocks of each prompt the agent got, once there are ``count``."""
        def sent():
            return [m['params']['prompt'] for m in self.received() if m.get('method') == 'session/prompt']
        wait_until(lambda: len(sent()) >= count, what=f'{count} prompts')
        return sent()

    def kept(self, session):
        return sorted(p.name for p in attachments.folder(sessions.folder(), session.id).glob('*'))

    def asked(self, session):
        return [e for e in self.entries(session) if e['kind'] == 'prompt']


class SendTests(AttachmentCase):
    def test_each_kind_reaches_the_agent_in_order_and_only_what_names_it_is_kept_in_the_record(self):
        session = self.ready()
        png, jpeg = picture(), picture('JPEG')
        items = [upload('one.png', png, 'image/png'), upload(f'key-{CREDENTIAL}.txt', f'token {CREDENTIAL} <b>'.encode()),
                 upload('essay.rtf', RTF, 'application/rtf'), upload('two.jpg', jpeg, 'image/jpeg')]
        message = self.post(session, *items, text='')
        self.wait_state(session, 'waiting')
        text, *pictures = self.prompts(2)[1]
        self.assertEqual(pictures, [{'type': 'image', 'mimeType': 'image/png', 'data': items[0]['data']},
                                    {'type': 'image', 'mimeType': 'image/jpeg', 'data': items[3]['data']}])
        parts = text['text'].split('\n\n')
        self.assertEqual((text['type'], parts[0], parts[2:]), (
            'text', '[image: one.png]', ['<attachment name="essay.rtf">A real document.</attachment>', '[image: two.jpg]']))
        self.assertRegex(parts[1], r'^<attachment name="key-\[REDACTED:github-token:40\].txt">token \[REDACTED:github-token:40\] <b>')
        infos = message['attachments']
        self.assertEqual([(i['name'], i['kind'], i['mime'], i['size']) for i in infos], [
            ('one.png', 'image', 'image/png', len(png)), ('key-[REDACTED:github-token:40].txt', 'text', 'text/plain', len(f'token {CREDENTIAL} <b>')),
            ('essay.rtf', 'document', 'application/rtf', len(RTF)), ('two.jpg', 'image', 'image/jpeg', len(jpeg))])
        self.assertNotIn('blocks', message)
        entry = self.asked(session)[1]
        self.assertEqual((entry['text'], entry['attachments']), ('', infos))
        written = (sessions.folder() / f'{session.id}.jsonl').read_text(encoding='utf-8')
        for secret in (CREDENTIAL, items[0]['data'], 'A real document'):
            self.assertNotIn(secret, written)
            self.assertNotIn(secret, json.dumps(session.view()))
        self.assertIn('[REDACTED:github-token:40]', written)
        # What is learned names the files.
        learned = learn.document(sessions.folder() / f'{session.id}.jsonl', project='shop', session_id=session.id)['text']
        self.assertIn('[Files: one.png, key-[REDACTED:github-token:40].txt, essay.rtf, two.jpg]', learned)
        self.assertNotIn(items[0]['data'][:60], learned)

    def test_the_view_and_the_card_say_what_a_message_may_carry(self):
        session = self.ready()
        for shown in (session.view(), session.live_card()):
            self.assertEqual(shown['attachments'], chat_attachments.capabilities(True))
        self.assertEqual(session.takes, {'image': True})
        hosted.stop(session.id)
        self.assertIsNone(session.view()['attachments'])

    def test_a_refused_request_queues_and_saves_nothing(self):
        session = self.ready()
        image, note = upload('a.png', picture(), 'image/png'), upload('a.txt', b'a')
        big = upload('b.png', picture().ljust((2 << 20) + 1, b'0'))
        for status, why, items in (
                (413, 'over the 2 MB image limit', [note, big]),
                (413, 'over the 256 KB text limit', [note, upload('l.txt', b'a' * ((256 << 10) + 1))]),
                (413, 'over the 10 MB document limit', [upload('l.pdf', b'a' * ((10 << 20) + 1))]),
                (413, 'less than 16 MB', [{**note, 'data': 'A' * (16 << 20)}]),
                (400, 'at most 6 files', [image] * 7),
                (400, 'Cannot read', [image, upload('x.bin', b'\0\1')]),
                (400, 'not a readable', [upload('x.png', b'no')]),
                (400, 'plain base64', [{**note, 'data': 'data:;base64,YQ=='}])):
            with self.subTest(why):
                self.assertIn(why, self.post(session, *items, text='Look', status=status))
        self.assertIn('Write a message first', self.post(session, text=' ', status=400))
        self.assertIn('Write a message first', self.post(session, status=400))
        answer = self.api.post(f'/api/agents/hosted/{session.id}/messages', json={'text': 'Look', 'attachments': 'a'})
        self.assertEqual(answer.status_code, 400)
        with patch('imprint.redaction.redact_all', side_effect=RuntimeError('no model')):
            self.assertIn('Privacy Filter', self.post(session, note, status=400))
        with patch.object(sessions, 'QUEUE_MAX', 0):
            self.assertIn('waiting already', self.post(session, note, status=400))
        self.assertEqual((session.queue, self.kept(session), len(self.asked(session)), len(self.prompts(1))), ([], [], 1, 1))
        hosted.stop(session.id)
        self.assertIn('has ended', self.post(session, note, status=409))
        self.assertEqual(self.kept(session), [])

    def test_a_session_that_ends_while_the_files_are_read_keeps_none_of_them(self):
        session = self.ready()
        save = attachments.save

        def save_and_stop(*args):
            save(*args)
            session.stop()
        with patch.object(attachments, 'save', save_and_stop):
            self.assertIn('has ended', self.post(session, upload('a.txt', b'a'), status=409))
        self.assertEqual(self.kept(session), [])

    def test_waiting_messages_and_one_sent_now_keep_their_files_in_order(self):
        session = self.ready('wait')
        image = upload('c.png', picture(), 'image/png')
        waiting = self.post(session, upload('a.txt', b'A'), upload('b.txt', b'B'), text='later')
        self.assertEqual(waiting['state'], 'waiting')
        [queued] = session.view()['queue']
        self.assertEqual((queued['text'], queued['attachments']), ('later', waiting['attachments']))
        self.assertEqual(set(queued), {'id', 'text', 'sent_at', 'attachments'})
        self.post(session, image, upload('d.txt', b'D'), text='first', now=True)
        _, first, later = self.prompts(3)
        self.assertEqual(first, [
            {'type': 'text', 'text': 'first\n\n[image: c.png]\n\n<attachment name="d.txt">D</attachment>'},
            {'type': 'image', 'mimeType': 'image/png', 'data': image['data']}])
        self.assertEqual(later, [{'type': 'text', 'text': 'later\n\n<attachment name="a.txt">A</attachment>\n\n'
                                                          '<attachment name="b.txt">B</attachment>'}])
        self.wait_state(session, 'waiting')
        self.assertEqual([[f['name'] for f in e.get('attachments', [])] for e in self.asked(session)],
                         [[], ['c.png', 'd.txt'], ['a.txt', 'b.txt']])

    def test_a_turn_stopped_while_its_files_are_written_is_cancelled_after_its_prompt(self):
        session = self.ready()
        writing, go = threading.Event(), threading.Event()
        pictures = attachments.pictures

        def held(*args):
            writing.set()
            go.wait(10)
            return pictures(*args)
        with patch.object(attachments, 'pictures', held):
            self.post(session, upload('a.png', picture()), text='wait')
            self.assertTrue(writing.wait(10))
            self.assertTrue(session.cancel())
            time.sleep(.1)
            self.assertFalse([m for m in self.received() if m.get('method') == 'session/cancel'])
            go.set()
            wait_until(lambda: self.entries(session)[-1]['kind'] == 'turn' and len(self.asked(session)) == 2
                       and not session.turn, what='the turn to end')
        order = [m['method'] for m in self.received() if m.get('method') in ('session/prompt', 'session/cancel')]
        self.assertEqual(order[-2:], ['session/prompt', 'session/cancel'])
        self.assertEqual(self.entries(session)[-1]['status'], 'cancelled')

    def test_a_prompt_the_agent_refuses_shows_its_reason_and_the_session_goes_on(self):
        session = self.ready()
        self.post(session, upload('a.png', picture()), text='refuse')
        wait_until(lambda: self.entries(session)[-1].get('error'), what='the refusal')
        self.assertEqual(self.entries(session)[-1]['status'], 'Internal error: This model takes no images')
        # So does one whose files are gone by the time it goes.
        with patch.object(attachments, 'pictures', side_effect=OSError(2, 'No such file')):
            self.post(session, upload('a.png', picture()), text='Look')
            wait_until(lambda: 'could not be read' in str(self.entries(session)[-1].get('status')), what='the reason')
        self.post(session, text='Go on')
        self.wait_state(session, 'waiting')
        self.assertEqual(self.entries(session)[-1]['status'], 'end_turn')

    def test_a_task_copy_names_the_files_and_a_controllers_files_are_refused(self):
        session = self.ready()
        image = upload('a.png', picture())
        agent = {**session.live_card(), 'workspace': session.workspace}
        with patch('imprint.agent_messages.copy_to_task', return_value='T-1') as copied:
            live_link.act(agent, 'message', {'text': 'See', 'attachments': [image]}, 'laptop', files=True)
            self.assertEqual(copied.call_args.args[2], 'From laptop: See\n\n[Files: a.png]')
            self.wait_state(session, 'waiting')
            for op in ('prompt', 'message'):
                with self.assertRaisesRegex(live_link.LinkError, 'Files cannot be sent from here'):
                    live_link.act(agent, op, {'text': 'See', 'attachments': [image]}, 'phone browser')
            with self.assertRaisesRegex(live_link.LinkError, 'started in a terminal'):
                live_link.act({**agent, 'hosted': False}, 'message', {'text': 'See', 'attachments': [image]}, 'laptop', files=True)
        self.assertEqual(len(self.asked(session)), 2)

    def test_a_malformed_capability_from_a_linked_device_is_left_out(self):
        card = {'id': 'x', 'state': 'idle', 'activity': {'since': 1.0}}
        self.assertNotIn('attachments', agents_live._remote_agent({**card, 'attachments': 'yes'}))
        self.assertEqual(agents_live._remote_agent({**card, 'attachments': {'images': True}})['attachments'], {'images': True})


class KeptTests(AttachmentCase):
    def test_a_session_serves_its_own_files_as_chat_does(self):
        session, other = self.ready(), self.ready()
        image, note = self.post(session, upload('a.png', picture()), upload('ü.html', b'<script>'), text='Look')['attachments']
        self.wait_state(session, 'waiting')
        path = f'/api/agents/hosted/{session.id}/attachments/'
        for live in (True, False):   # also once this server no longer holds the session
            with self.subTest(live=live):
                shown, saved = self.api.get(path + image['id']), self.api.get(path + note['id'])
                self.assertEqual((shown.content, saved.content), (picture(), b'<script>'))
                self.assertEqual((shown.headers['content-type'], shown.headers['content-disposition']), ('image/png', 'inline'))
                self.assertEqual((saved.headers['content-type'], saved.headers['content-disposition']),
                                 ('application/octet-stream', "attachment; filename*=UTF-8''%C3%BC.html"))
                for answer in (shown, saved):
                    self.assertEqual((answer.headers['x-content-type-options'], answer.headers['content-security-policy']),
                                     ('nosniff', "sandbox; frame-ancestors 'self'"))
                for wrong in (f'/api/agents/hosted/{other.id}/attachments/{image["id"]}', path + 'f' * 32,
                              path + '..%5c' + session.id, f'/api/agents/hosted/nobody/attachments/{image["id"]}'):
                    self.assertEqual(self.api.get(wrong).status_code, 404, wrong)
            if live:
                hosted.stop(session.id)
                self.wait_state(session, 'ended')
                del sessions._sessions[session.id]

    def test_the_files_go_30_days_after_the_session_ended_and_unsent_ones_with_its_end(self):
        session = self.ready()
        [sent] = self.post(session, upload('a.txt', b'a'), text='wait')['attachments']
        self.prompts(2)
        self.post(session, upload('b.txt', b'b'), text='never sent')
        self.assertEqual(len(self.kept(session)), 2)
        hosted.stop(session.id)
        self.wait_state(session, 'ended')
        self.assertEqual(self.kept(session), [sent['id']])
        days = 86400
        sessions.tidy(session.ended_at + 30 * days - 60)
        self.assertEqual(self.kept(session), [sent['id']])
        with patch.object(session, 'state', 'ready'):   # reopened meanwhile
            sessions.tidy(session.ended_at + 31 * days)
        self.assertEqual(self.kept(session), [sent['id']])
        sessions.tidy(session.ended_at + 30 * days + 60)
        self.assertFalse(attachments.folder(sessions.folder(), session.id).exists())
        self.assertEqual(self.api.get(f'/api/agents/hosted/{session.id}/attachments/{sent["id"]}').status_code, 404)
        entries = record.load(sessions.folder() / f'{session.id}.jsonl')
        self.assertEqual([e['attachments'][0]['name'] for e in entries if e.get('attachments')], ['a.txt'])


class NoImageTests(AttachmentCase):
    images = False

    def test_a_client_that_takes_no_images_is_named_and_text_still_goes(self):
        session = self.ready()
        image = upload('a.png', picture())
        shown = session.view()['attachments']
        self.assertEqual((shown['images'], shown['note']), (False, 'Cursor CLI takes no images here: send text or documents instead'))
        self.assertEqual(self.post(session, upload('a.txt', b'a'), image, text='Look', status=400), shown['note'])
        self.assertEqual((self.kept(session), len(self.asked(session))), ([], 1))
        self.post(session, upload('a.txt', b'a'), text='Look')
        self.assertEqual(self.prompts(2)[1], [{'type': 'text', 'text': 'Look\n\n<attachment name="a.txt">a</attachment>'}])
        with patch.object(session, 'takes', None):
            self.assertIn('Cursor CLI is still starting', self.post(session, image, status=400))
