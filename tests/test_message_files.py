"""Files sent with a message to a session started in a terminal (ADR 0601):
written where the session runs, told as paths, shown without them, and
removed once they are kept no longer."""
import asyncio
import json
import os
import re
import stat
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import agent_activity as aa
from imprint import agent_conversation, agent_messages, agents_live, chat_attachments, live_link, message_files, message_paths, notices, sandbox, tasks, tasks_tool, wsl_paths
from imprint.dispatch import wsl
from test_agent_messages import BOARD, CONVERSATION, MessagesCase
from test_chat_attachments import CREDENTIAL, picture, upload

DISTRO = 'Ubuntu-26.04'
DAY = 86400
RTF = rb'{\rtf1\ansi A real document, key ' + CREDENTIAL.encode() + b'.}'
PLACEHOLDER = '[REDACTED:github-token:40]'


class FilesCase(MessagesCase):
    def setUp(self):
        super().setUp()
        self.home = self.data / 'home'
        self.home.mkdir()
        self.enterContext(patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), IMPRINT_DISPATCH_RUN='',
                                     IMPRINT_WSL_DISTRO='', IMPRINT_HOSTED_SESSION=''))
        self.in_container = self.enterContext(patch.object(aa, '_in_container', return_value=False))   # a CI runner is one
        from dashboard_client import dashboard_client
        from imprint.api import app
        self.api = dashboard_client(app)
        self.here = self.home / '.imprint' / message_files.FOLDER
        self.kept = self.data / message_files.FOLDER

    def post(self, sid, *items, status=200, **body):
        answer = self.api.post(f'/api/agents/{sid}/messages', json={'attachments': items, **body})
        self.assertEqual(answer.status_code, status, answer.text)
        return answer.json()['message' if status == 200 else 'error']

    def told(self):
        with self.claude():
            return tasks_tool.notices(client='claude-code')

    def nothing_is_left(self, board=BOARD):
        self.assertEqual(agent_messages.messages(board), [])
        for root in (self.here, self.kept):
            self.assertEqual(list(root.glob('*')), [], root)

    def paths(self, message):
        with aa.connection() as conn:
            [row] = conn.execute('SELECT files FROM agent_messages WHERE id = ?', (message['id'],)).fetchall()
        return [Path(file['path']) for file in json.loads(row['files'])]


class SendTests(FilesCase):
    def test_each_kind_is_written_for_the_agent_and_told_once_with_its_path(self):
        sid = self.session()
        png = picture()
        message = self.post(sid, upload('screen.png', png, 'image/png'), upload(f'{CREDENTIAL}.py', f'k = "{CREDENTIAL}"'.encode()),
                            upload('essay.rtf', RTF, 'application/rtf'), text='Look at these')
        self.assertEqual([(a['name'], a['kind'], a['mime'], a['size']) for a in message['attachments']], [
            ('screen.png', 'image', 'image/png', len(png)), (f'{PLACEHOLDER}.py', 'text', 'text/plain', len(CREDENTIAL) + 6),
            ('essay.rtf', 'document', 'application/rtf', len(RTF))])
        paths = self.paths(message)
        self.assertEqual(paths, [self.here / message['id'] / name for name in ('1.png', '2.py', '3.txt')])
        self.assertEqual(paths[0].read_bytes(), png)
        self.assertEqual(paths[1].read_text(encoding='utf-8'), f'k = "{PLACEHOLDER}"')
        self.assertIn(f'A real document, key {PLACEHOLDER}', paths[2].read_text(encoding='utf-8'))
        if sys.platform != 'win32':
            self.assertEqual({stat.S_IMODE(p.stat().st_mode) for p in paths}, {0o600})
            self.assertEqual(stat.S_IMODE(paths[0].parent.stat().st_mode), 0o700)
        # The secret is nowhere on disk, and no view holds a path.
        for file in self.data.rglob('*'):
            if file.is_file():
                self.assertNotIn(CREDENTIAL.encode(), file.read_bytes(), file)
        listed = self.api.get(f'/api/agents/{sid}/messages').json()['messages']
        self.assertEqual(listed[0]['attachments'], message['attachments'])
        shown = agents_live.live()['agents'][0]
        self.assertEqual(shown['messages'][0]['attachments'], message['attachments'])
        for view in (message, listed, shown):
            self.assertNotIn(message_files.FOLDER, json.dumps(view))
        told = self.told()
        for name, path in zip(('screen.png (image)', f'{PLACEHOLDER}.py (text)', 'essay.rtf (text read from the document)'), paths):
            self.assertEqual(told.count(f'- {name}: {path}'), 1, told)
        self.assertIn('Look at these', told)
        self.assertEqual(self.told(), '')

    def test_a_message_without_words_takes_files_and_a_full_one_has_room_for_their_paths(self):
        sid = self.session()
        bare = self.post(sid, upload('a.txt', b'a'))
        self.assertEqual(bare['text'], '')
        self.assertIn(f'The user sent a file: open it at its path.\n  - a.txt (text): {self.paths(bare)[0]}', self.told())
        full = self.post(sid, *[upload(f'{n}{"n" * 200}.txt', b'a') for n in range(6)], text='x' * agent_messages.TEXT_CHARS)
        told = self.told()
        for path in self.paths(full):
            self.assertIn(str(path), told)
        self.assertIn('at most', self.post(sid, upload('a.txt', b'a'), text='x' * (agent_messages.TEXT_CHARS + 1), status=400))
        # As much as a message can hold still fits what Cursor's hook may say, or it would wait for ever.
        self.assertLess(len(told), 6000 - len(str(self.here)))

    def test_the_fullest_message_of_many_lines_fits_every_clients_notice(self):
        sid = self.session()
        text = ('abcde\n' * 700)[:agent_messages.TEXT_CHARS - 1] + 'x'
        items = [upload(f'{n}{"n" * 200}.txt', b'a') for n in range(6)]
        for cap in (notices.HOOK_CAPS['cursor'], notices.CAP):
            with self.subTest(cap):
                first = self.post(sid, *items, text=text)
                second = self.post(sid, text='And then this')
                me = {'session': BOARD}
                keys, told = notices.gather(me, 'default', cap)
                self.assertEqual(keys[0], f"msg:{first['id']}")
                self.assertLessEqual(len(told), cap)
                for path in self.paths(first):
                    self.assertEqual(told.count(str(path)), 1)
                notices.settle(keys, BOARD, 'tool')
                later, _ = notices.gather(me, 'default', cap)
                self.assertEqual({*keys, *later}, {f"msg:{first['id']}", f"msg:{second['id']}"})
                notices.settle(later, BOARD, 'tool')

    def long_home(self, chars):
        """A home folder whose path is as long as ``chars``."""
        home = self.data
        while (left := chars - len(str(home)) - 1) > 200:
            home /= 'h' * 100
        home /= 'h' * left
        home.mkdir(parents=True)
        self.assertEqual(len(str(home)), chars)
        self.enterContext(patch.dict(os.environ, HOME=str(home), USERPROFILE=str(home)))

    def test_a_full_message_in_a_long_home_folder_is_told_and_so_is_the_next(self):
        self.long_home(181)
        text = 'abcde\n' * 666 + 'abcd'
        items = [upload(f'{n}{"report" * 7}.rtf', RTF, 'application/rtf') for n in range(6)]
        for client in ('cursor', 'claude-code'):
            with self.subTest(client):
                sid = self.session(client=client)
                first, second = self.post(sid, *items, text=text), self.post(sid, text='And then this')
                me, cap = {'session': BOARD, 'client': client}, notices.cap_of(client)
                keys, told = notices.gather(me, 'default', cap)
                self.assertEqual(keys[0], f"msg:{first['id']}")
                self.assertLessEqual(len(told), cap)
                self.assertIn(text, told.replace('\n  ', '\n'))
                for number, path in enumerate(self.paths(first)):
                    self.assertRegex(told, rf'- {number}report[^\n]*: {re.escape(str(path))}(\n|$)')
                notices.settle(keys, BOARD, 'tool')
                keys += notices.gather(me, 'default', cap)[0]
                self.assertEqual(sorted(keys), sorted(f"msg:{m['id']}" for m in (first, second)))
                notices.settle(keys, BOARD, 'tool')
                aa.end_session()

    @unittest.skipIf(sys.platform == 'win32', 'a folder this deep needs long paths switched on')
    def test_a_message_that_no_notice_could_hold_is_refused(self):
        self.long_home(260)
        sid = self.session(client='cursor')
        items = [upload(f'{n}.txt', b'a') for n in range(6)]
        with patch.object(agent_messages, 'copy_to_task') as copied:
            why = self.post(sid, *items, text='x' * agent_messages.TEXT_CHARS, status=400)
        copied.assert_not_called()
        self.nothing_is_left()
        over = int(why.partition('shorten the text by ')[2].split()[0])
        self.assertIn('by 1 characters', self.post(sid, *items, text='x' * (agent_messages.TEXT_CHARS + 1 - over), status=400))
        sent = self.post(sid, *items, text='x' * (agent_messages.TEXT_CHARS - over))
        self.post(sid, text='next')
        # The longest pointers of the other sources take their part too.
        others = [notices.Section('Other:', ['o:1'], ['y' * notices.CAP], more='z' * (notices.OTHERS // 2 - 2)) for _ in range(2)]
        mine = agent_messages._section({'session': BOARD}, None)
        keys, _ = notices.compose([*others, mine], notices.cap_of('cursor'))
        self.assertEqual(keys[0], f"msg:{sent['id']}")

    def test_files_are_not_written_into_the_sessions_project(self):
        project = self.home / '.imprint'
        subprocess.run(['git', 'init', '-q', str(project)], check=True)
        within = project / 'packages' / 'inner'
        subprocess.run(['git', 'init', '-q', str(within)], check=True)
        linked = self.home / 'work'
        for directory in (project, within, *([linked] if sys.platform != 'win32' else [])):   # there a link takes a privilege
            with self.subTest(directory.name):
                if directory == linked:   # what is in the way of the folder is a link into the project
                    project.rename(linked)
                    project.symlink_to(linked, target_is_directory=True)
                sid = self.session()
                aa._write('UPDATE agent_sessions SET directory = ? WHERE id = ?', (str(directory), sid))
                self.assertIn("inside that session's project", self.post(sid, upload('a.txt', b'a'), text='Look', status=409))
                self.nothing_is_left()
                self.assertFalse(self.here.exists())
        # Of a server with a folder of its own, the conversation's counts.
        sid = self.session()
        aa.record_transcript(CONVERSATION, 'cursor', str(project), '')
        self.assertIn("inside that session's project", self.post(sid, upload('a.txt', b'a'), status=409))
        aa.record_transcript(CONVERSATION, 'cursor', str(self.home), '')   # a home folder is no project
        self.post(sid, upload('a.txt', b'a'))

    def test_a_cursor_host_takes_files_only_for_a_conversation_it_has_named(self):
        # Until a conversation calls, a message to the host's process reaches whichever calls first,
        # so its project is not known: the files could land in it.
        project = self.home / '.imprint'
        subprocess.run(['git', 'init', '-q', str(project)], check=True)
        daemon = self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd'
        daemon.mkdir(parents=True)
        transcript = self.data / f'{CONVERSATION}.jsonl'
        transcript.write_text('', encoding='utf-8')
        sid = aa.start_session(str(daemon), 'default')
        aa.name_client('Cursor', '3')
        aa.record_transcript(CONVERSATION, 'cursor', str(project), str(transcript))
        [card] = agents_live.live()['agents']
        self.assertEqual((card['id'], card['board_session'], card['attachments']), (sid, f'process:{sid}', None))
        self.assertIn('has not called Istaryo yet', self.post(sid, upload('a.txt', b'a'), text='Look', status=409))
        self.nothing_is_left(f'process:{sid}')
        self.assertEqual(subprocess.run(['git', '-C', str(project), 'status', '--porcelain', '-uall'], check=True,
                                        capture_output=True, text=True).stdout, '')
        # Once it has called, the conversation's own project is the one kept out of.
        aa.set_board(BOARD)
        self.assertIsNotNone(agents_live.live()['agents'][0]['attachments'])
        self.assertIn("inside that session's project", self.post(sid, upload('a.txt', b'a'), status=409))
        self.nothing_is_left()
        aa.record_transcript(CONVERSATION, 'cursor', str(self.home / 'shop'), str(transcript))
        subprocess.run(['git', 'init', '-q', str(self.home / 'shop')], check=True)
        self.post(sid, upload('a.txt', b'a'))

    def test_a_data_folder_inside_the_sessions_project_keeps_no_copy_there(self):
        repo = self.home / 'shop'
        subprocess.run(['git', 'init', '-q', str(repo)], check=True)
        sid = self.session(board=None, client='codex')
        aa._write('UPDATE agent_sessions SET directory = ? WHERE id = ?', (str(repo), sid))
        inside = repo / 'local-data'
        kept = message_files._kept

        def data_folder(folder):   # its copy only: the session's record stays where it is
            return patch.object(message_files, '_kept', lambda message_id: folder / message_files.FOLDER / kept(message_id).name)
        with data_folder(inside):
            self.assertIn("Istaryo's data folder", self.post(sid, upload('a.txt', b'a'), text='Look', status=409))
        self.assertFalse(inside.exists())
        self.assertFalse(self.here.exists())
        self.assertEqual(subprocess.run(['git', '-C', str(repo), 'status', '--porcelain', '-uall'], check=True,
                                        capture_output=True, text=True).stdout, '')
        if sys.platform != 'win32':   # there a link takes a privilege
            outside = self.home / 'elsewhere'
            outside.mkdir()
            (outside / 'data').symlink_to(repo / 'local-data', target_is_directory=True)
            (repo / 'local-data').mkdir()
            with data_folder(outside / 'data'):
                self.assertIn("Istaryo's data folder", self.post(sid, upload('a.txt', b'a'), status=409))
            self.assertEqual(list((repo / 'local-data').iterdir()), [])
        self.post(sid, upload('a.txt', b'a'))   # with the data folder outside it

    def test_no_name_leaves_the_folder(self):
        sid = self.session()
        names = ['../../up.sh', '/etc/passwd', 'C:\\Windows\\system.ini', 'CON', '..', 'a.b/c.$(id)']
        message = self.post(sid, *[upload(name, b'a') for name in names])
        paths = self.paths(message)
        self.assertEqual([p.name for p in paths], ['1.sh', '2.txt', '3.ini', '4.txt', '5.txt', '6.txt'])
        self.assertEqual(sorted(p for p in self.home.rglob('*') if p.is_file()), paths)
        self.assertEqual({p.parent for p in paths}, {self.here / message['id']})

    def test_a_refused_request_stores_and_writes_nothing(self):
        sid = self.session()
        note = upload('a.txt', b'a')
        for status, why, items in (
                (413, 'over the 2 MB image limit', [note, upload('b.png', picture().ljust((2 << 20) + 1, b'0'))]),
                (413, 'over the 256 KB text limit', [note, upload('l.txt', b'a' * ((256 << 10) + 1))]),
                (413, 'less than 16 MB', [{**note, 'data': 'A' * (16 << 20)}]),
                (400, 'at most 6 files', [note] * 7), (400, 'Cannot read', [note, upload('x.bin', b'\0\1')])):
            with self.subTest(why):
                self.assertIn(why, self.post(sid, *items, text='Look', status=status))
        self.assertIn('Write a message first', self.post(sid, text=' ', status=400))
        with patch('imprint.redaction.redact_all', side_effect=RuntimeError('no model')):
            self.assertIn('Privacy Filter', self.post(sid, note, status=400))
        self.nothing_is_left()

    def test_files_that_cannot_be_written_or_stored_leave_nothing(self):
        sid = self.session()
        real = message_files._write

        def full(path, data):
            if path.name == '2.txt':
                raise OSError(28, 'No space left on device')
            real(path, data)
        with patch.object(message_files, '_write', full):
            error = self.post(sid, upload('a.txt', b'a'), upload('b.txt', b'b'), text='Look', status=409)
        self.assertIn('nothing was sent: No space left on device', error)
        self.nothing_is_left()
        with patch.object(agent_messages, 'copy_to_task', side_effect=RuntimeError('no Board')), self.assertRaises(RuntimeError):
            agent_messages.send(BOARD, 'Look', files=[upload('a.txt', b'a')])
        self.nothing_is_left()

    def test_a_session_that_ends_while_its_files_are_read_gets_none(self):
        self.session()
        with patch.object(agent_messages, 'running', side_effect=[agent_messages.running(BOARD), None]), \
                self.assertRaisesRegex(LookupError, 'has ended'):
            agent_messages.send(BOARD, '', files=[upload('a.txt', b'a')])
        self.nothing_is_left()

    def test_a_message_follows_the_conversation_its_server_learns_while_its_files_are_read(self):
        from imprint.hosted import attachments
        sid = self.session(board=None)
        check = attachments.check

        def learned(*given):
            agent_messages.follow(f'process:{sid}', BOARD)
            aa.set_board(BOARD)
            return check(*given)
        with patch.object(attachments, 'check', learned):
            message = self.post(sid, upload('a.txt', b'a'), text='Look')
        self.assertEqual([m['id'] for m in agent_messages.messages(BOARD)], [message['id']])
        self.assertEqual(self.api.get(f"/api/agents/{sid}/attachments/{message['attachments'][0]['id']}").status_code, 200)
        self.assertIn(str(self.paths(message)[0]), self.told())

    def test_a_message_follows_a_conversation_learned_as_it_is_stored(self):
        sid = self.session(board=None)
        with patch.object(agent_messages, 'copy_to_task', side_effect=lambda *_: aa.set_board(BOARD)):
            agent_messages.send(f'process:{sid}', 'Look', files=[upload('a.txt', b'a')])
        self.assertIn('a.txt', self.told())

    def test_a_session_that_ends_or_moves_while_its_files_are_written_gets_none(self):
        real = message_files.save

        def moved():
            aa._write('UPDATE agent_sessions SET place = ?', (json.dumps({'distro': DISTRO, 'home': '/home/me'}),))
        for change, why in ((aa.end_session, 'has ended'), (moved, 'changed while')):
            with self.subTest(why):
                self.session()

                def save(*given):
                    kept = real(*given)
                    change()
                    return kept
                with patch.object(message_files, 'save', save), patch.object(agent_messages, 'copy_to_task') as copied, \
                        self.assertRaisesRegex(LookupError, why):
                    agent_messages.send(BOARD, 'Look', files=[upload('a.txt', b'a')])
                copied.assert_not_called()
                self.nothing_is_left()
                aa.end_session()

    def test_a_text_that_is_not_text_is_refused_with_or_without_files(self):
        sid = self.session()
        for items in ((), (upload('a.txt', b'a'),)):
            with self.subTest(files=len(items)):
                self.assertIn('must be text', self.post(sid, *items, text=['example'], status=400))
        self.nothing_is_left()

    def test_a_session_that_could_not_open_the_files_is_refused_with_the_reason(self):
        note = upload('a.txt', b'a')
        sid = self.session()
        self.assertEqual(agents_live.live()['agents'][0]['attachments'], chat_attachments.capabilities(True))
        cases = [({'place': None}, 'claude-code', 'restart the session'),
                 ({'place': json.dumps({'container': True})}, 'claude-code', 'container'),
                 ({'place': json.dumps({'run': 'r1'})}, 'opencode', "Istaryo's sandbox"),
                 ({'place': json.dumps({'run': 'r1'})}, 'grok', "Istaryo's sandbox"),
                 ({'hosted_run': 'r1'}, 'claude-code', 'hosts that session')]
        for change, client, why in cases:
            with self.subTest(why, client=client):
                values = {'place': json.dumps({}), 'hosted_run': None, 'client': client, **change}
                aa._write('UPDATE agent_sessions SET place = ?, hosted_run = ?, client = ? WHERE id = ?', (*values.values(), sid))
                self.assertIn(why, self.post(sid, note, text='Look', status=409))
                if not values['hosted_run']:
                    self.assertIsNone(agents_live.live()['agents'][0]['attachments'])
        self.nothing_is_left()
        self.in_container.return_value = True
        self.assertIn('container', self.post(self.session(), note, status=409))
        self.in_container.return_value = False
        sid = self.session()
        aa._write('UPDATE agent_sessions SET place = ?, hosted_run = NULL, client = ? WHERE id = ?', ('{"run": "r1"}', 'codex-mcp-client', sid))
        self.post(sid, note)   # its sandbox reads the home folder

    def test_istaryos_sandbox_hides_the_folder(self):
        hidden = sandbox.script().partition("hidden='")[2].partition("'")[0].splitlines()
        self.assertIn(f'.imprint/{message_files.FOLDER}', hidden)


class PlaceTests(unittest.TestCase):
    def test_a_servers_own_record_says_where_its_client_runs(self):
        env = {'IMPRINT_WSL_DISTRO': DISTRO, 'IMPRINT_WSL_HOME': '/home/me', 'IMPRINT_DISPATCH_RUN': 'r1'}
        with patch.dict(os.environ, env), patch('os.path.exists', return_value=False):
            self.assertEqual(json.loads(aa._place()), {'distro': DISTRO, 'home': '/home/me', 'container': False, 'run': 'r1'})
        with patch.dict(os.environ, {name: '' for name in env}), patch('os.path.exists', side_effect=lambda path: path == '/.dockerenv'):
            self.assertEqual(json.loads(aa._place()), {'distro': None, 'home': None, 'container': True, 'run': None})


class InboxTests(FilesCase):
    def setUp(self):
        super().setUp()
        self.transcript = self.data / f'{CONVERSATION}.jsonl'
        self.transcript.write_text('', encoding='utf-8')
        self.sid = self.session()
        aa.record_transcript(CONVERSATION, 'claude-code', '/home/alex/code/shop', str(self.transcript))
        self.sent = []
        self.enterContext(patch('imprint.claude_inbox.address', return_value={'socket': '/s', 'token': None, 'relay': None}))
        self.enterContext(patch('imprint.claude_inbox.send', side_effect=lambda text, inbox: self.sent.append(text)))

    def test_the_inbox_gets_the_paths_once_and_the_transcript_settles_it(self):
        for text in ('Look at this', ''):
            with self.subTest(text):
                self.sent.clear()
                message = self.post(self.sid, upload('a.txt', b'a'), text=text)
                agent_messages.by_inbox(BOARD)
                [heard] = self.sent
                self.assertEqual(heard.count(f'- a.txt (text): {self.paths(message)[0]}'), 1)
                self.assertTrue(heard.startswith(text or 'The user sent a file'))
                agent_messages.by_inbox(BOARD)
                self.assertEqual((len(self.sent), agent_messages.messages(BOARD)[-1]['state']), (1, 'inbox'))
                line = json.dumps({'type': 'queue-operation', 'operation': 'enqueue', 'content': heard}) + '\n'
                with self.transcript.open('a', encoding='utf-8') as transcript:
                    transcript.write(line)
                agent_messages.by_inbox(BOARD)
                shown = agent_messages.messages(BOARD)[-1]
                self.assertEqual((shown['state'], shown['via']), ('delivered', 'inbox'))
                self.assertEqual(self.told(), '')
                self.assertEqual(agent_conversation.seen(line.encode(), [shown]), [message['id']])

    def test_a_session_resumed_where_it_cannot_open_the_files_is_told_that(self):
        elsewhere = json.dumps({'distro': DISTRO, 'home': '/home/me', 'container': False, 'run': None})
        contained = json.dumps({'distro': None, 'home': None, 'container': True, 'run': None})
        for place, why in ((elsewhere, 'another place'), (contained, 'runs in a container')):
            for by_inbox in (True, False):
                with self.subTest(why, by_inbox=by_inbox):
                    self.sent.clear()
                    message = self.post(self.sid, upload('a.txt', b'a'), text='Look at this')
                    aa.end_session()
                    self.sid = self.session()
                    aa._write('UPDATE agent_sessions SET place = ? WHERE id = ?', (place, self.sid))
                    if by_inbox:
                        agent_messages.by_inbox(BOARD)
                        [heard] = self.sent
                        with self.transcript.open('a', encoding='utf-8') as transcript:
                            transcript.write(json.dumps({'type': 'queue-operation', 'operation': 'enqueue', 'content': heard}) + '\n')
                        agent_messages.by_inbox(BOARD)
                    else:
                        heard = self.told()
                    self.assertIn('Look at this', heard)
                    self.assertRegex(heard, f'cannot open: a.txt. .*{why}')
                    self.assertNotIn(message_files.FOLDER, heard)
                    shown = agent_messages.messages(BOARD)[-1]
                    self.assertEqual((shown['id'], shown['state']), (message['id'], 'delivered'))
                    self.assertRegex(shown['note'], f'^Its files did not reach the agent. .*{why}')
                    self.assertEqual(self.told(), '')
                    aa.end_session()
                    self.sid = self.session()

    def test_a_session_resumed_where_it_was_gets_the_paths(self):
        message = self.post(self.sid, upload('a.txt', b'a'))
        aa.end_session()
        self.session()
        self.assertIn(str(self.paths(message)[0]), self.told())
        self.assertIsNone(agent_messages.messages(BOARD)[-1]['note'])

    def test_the_same_words_with_other_files_wait_for_their_own_delivery(self):
        for _ in range(2):
            self.post(self.sid, upload('a.txt', b'a'), text='Look')
        agent_messages.by_inbox(BOARD)
        self.transcript.write_text(json.dumps({'type': 'queue-operation', 'operation': 'enqueue', 'content': self.sent[0]}),
                                   encoding='utf-8')
        agent_messages.by_inbox(BOARD)
        self.assertEqual([m['state'] for m in agent_messages.messages(BOARD)], ['delivered', 'inbox'])


class ViewTests(FilesCase):
    def test_the_dashboard_fetches_a_file_as_the_agent_got_it(self):
        sid = self.session()
        png = picture()
        image, text, document = self.post(sid, upload('a.png', png, 'image/png'), upload('b.html', CREDENTIAL.encode(), 'text/html'),
                                          upload('c.rtf', RTF, 'application/rtf'))['attachments']

        def get(info, session=sid):
            return self.api.get(f"/api/agents/{session}/attachments/{info['id']}")
        self.assertEqual((get(image).content, get(image).headers['content-type'], get(image).headers['content-disposition']),
                         (png, 'image/png', 'inline'))
        self.assertEqual((get(text).text, get(text).headers['content-type']), (PLACEHOLDER, 'application/octet-stream'))
        self.assertIn("filename*=UTF-8''c.rtf.txt", get(document).headers['content-disposition'])
        for header, value in (('x-content-type-options', 'nosniff'), ('content-security-policy', "sandbox; frame-ancestors 'self'")):
            self.assertEqual(get(image).headers[header], value)
        self.assertEqual(get({'id': 'f' * 32}).status_code, 404)
        self.assertEqual(get(image, 'nobody').status_code, 404)
        aa.end_session()
        self.assertEqual(get(image).status_code, 200)

    def test_a_files_address_holds_once_its_session_is_named_and_others_start(self):
        sid = self.session(board=None, client='codex')
        message = self.post(sid, upload('a.txt', b'mine'))
        address = f"/api/agents/{sid}/attachments/{message['attachments'][0]['id']}"
        self.assertIn('a.txt', tasks_tool.notices(client='codex'))   # to a call that named no conversation
        self.assertEqual(self.api.get(address).content, b'mine')
        aa.set_board(BOARD)
        self.assertEqual(self.api.get(address).content, b'mine')
        agent_messages.follow(f'process:{sid}', BOARD)
        self.assertEqual(self.api.get(address).content, b'mine')
        self.assertEqual(self.told(), '')
        aa._write('UPDATE agent_sessions SET last_seen = ?', (time.time() - 31 * DAY,))
        other = self.session(board='conversation:another-0000')
        self.assertEqual(self.api.get(address).content, b'mine')
        self.assertEqual(self.api.get(address.replace(sid, other)).status_code, 404)

    def test_a_file_told_to_a_shared_process_keeps_its_address_only_on_that_process(self):
        from imprint import client_session
        client_session.forget()
        self.addCleanup(client_session.forget)
        sid = self.session(board=None, client='opencode')
        message = self.post(sid, upload('a.txt', b'mine'))
        self.assertIn('a.txt', tasks_tool.notices(client='opencode'))
        tasks_tool.call_begins('opencode', {client_session.OPENCODE_KEY: CONVERSATION}, 'tasks')
        self.addCleanup(client_session.ended)
        self.assertEqual(agent_messages.board_session_of(sid), BOARD)
        self.assertEqual(agent_messages.messages(BOARD), [])
        self.assertEqual(tasks_tool.notices(client='opencode'), '')
        address = f"/api/agents/{sid}/attachments/{message['attachments'][0]['id']}"
        self.assertEqual(self.api.get(address).content, b'mine')
        self.assertEqual(self.api.get(address.replace(sid, f'{sid}~{CONVERSATION}')).status_code, 404)

    def test_the_files_of_one_conversation_among_several_are_not_anothers(self):
        sid = self.session(client='opencode')
        message = agent_messages.send(BOARD, '', files=[upload('a.txt', b'mine')])
        aa.set_board('conversation:ses_another')
        for card, status in ((f'{sid}~{CONVERSATION}', 200), (f'{sid}~ses_another', 404), (sid, 404)):
            with self.subTest(card):
                answer = self.api.get(f"/api/agents/{card}/attachments/{message['attachments'][0]['id']}")
                self.assertEqual(answer.status_code, status)

    def test_the_task_copy_names_the_files_without_a_path_and_is_told_once(self):
        self.session()
        made = tasks.create('Fix the total', project='shop', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(made['id'], actor=tasks.agent(BOARD, name='grimforge', client='claude-code'), workspace='default')
        for text, copied in (('Look', 'Look\n\n[Files: `@user.txt`]'), (None, '[Files: `@user.txt`]')):
            with self.subTest(text):
                sent = agent_messages.send(BOARD, text, files=[upload('@user.txt', b'the bytes')])
                self.assertEqual(sent['task'], made['id'])
                state = tasks.get(made['id'], workspace='default')
                self.assertEqual((state['comments'][-1]['text'], state['comments'][-1]['to']), (copied, ['holder']))
                self.assertNotIn(message_files.FOLDER, json.dumps(state))
                told = self.told()
                self.assertEqual((told.count('@user.txt'), '[Files:' in told), (1, False))

    def test_a_paired_devices_message_carries_files_and_a_controllers_is_refused(self):
        sid = self.session()
        agent = {'id': sid, 'workspace': 'default'}
        body = {'attachments': [upload('a.txt', b'a')]}
        with self.assertRaisesRegex(live_link.LinkError, 'Files cannot be sent from here'):
            live_link.act(agent, 'message', body, 'Phone')
        self.nothing_is_left()
        message = live_link.act(agent, 'message', body, 'Tablet', files=True)['message']
        self.assertEqual((message['text'], [a['name'] for a in message['attachments']]), ('From Tablet', ['a.txt']))
        self.assertNotIn(message_files.FOLDER, json.dumps(message))
        self.assertIn(f'From Tablet\n  \n  The user sent a file: open it at its path.\n  - a.txt (text): {self.paths(message)[0]}', self.told())


    def test_no_view_of_the_conversation_or_a_prompt_shows_where_the_files_are(self):
        sid = self.session(client='codex-mcp-client')
        message = self.post(sid, upload('a.txt', b'a'), text='Look')
        path = str(self.paths(message)[0])
        told = self.told()
        self.assertIn(path, told)
        transcript = self.data / 'rollout.jsonl'
        items = [{'type': 'function_call_output', 'call_id': 'c1', 'output': told},
                 {'type': 'function_call_output', 'call_id': 'c2', 'output': 'x' * (agent_conversation.TOOL_CHARS - 40) + ' ' + path},
                 {'type': 'function_call', 'call_id': 'c3', 'name': 'shell', 'arguments': json.dumps({'command': ['cat', path]})}]
        transcript.write_text(''.join(json.dumps({'type': 'response_item', 'payload': item}) + '\n' for item in items), encoding='utf-8')
        prompt = {'id': 'p1', 'preview': json.dumps({'file_path': path})}
        with patch.object(agents_live, 'transcript_for', return_value=(str(transcript), 'codex')):
            page = asyncio.run(live_link.read_trail({'id': sid, 'client': 'codex'}, None, None))
        live = agents_live.live()
        live['agents'][0]['prompts'] = [prompt]
        with patch.object(agents_live, 'live', return_value=live):
            report = live_link._report()
        self.assertEqual(report['agents'][0]['prompts'], [{'id': 'p1', 'preview': '{"file_path": "[message files]/1.txt"}'}])
        self.assertEqual(live['agents'][0]['prompts'], [prompt])   # whoever answers it here sees the whole path
        self.assertIn('- a.txt (text): [message files]/1.txt', page['entries'][0]['text'])
        self.assertEqual([m['id'] for m in page['messages'] if m['seen_at']], [message['id']])
        for view in (page, report):
            for part in (message_files.FOLDER, str(self.home), '.imprint'):
                self.assertNotIn(part, json.dumps(view))

    def test_what_a_summary_or_an_extract_learns_names_the_files_without_their_paths(self):
        from imprint import cli_extract, cli_summarize
        path = f'{self.home}/.imprint/{message_files.FOLDER}/{"0b" * 16}/1.png'
        reply = (f'I opened {path} and we decided to keep the old layout because the new one hid the total. '
                 'The trade-off is a wider table, which is fine because it is intentional and by design, '
                 'and the person agreed to it after comparing both on the phone.')
        transcript = self.data / 'session.jsonl'
        transcript.write_text(''.join(json.dumps(record) + '\n' for record in (
            {'type': 'user', 'message': {'role': 'user', 'content': f'Look\n\n- screen.png (image): {path}'}},
            {'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': reply}]}})),
            encoding='utf-8')
        summarized = cli_summarize._extract_transcript_text(transcript, 10_000)
        with patch.object(cli_extract.vs, 'store') as store, patch.object(cli_extract.tagger, 'build_payload_tags', return_value={}), \
                patch('imprint.tag_backlog.marking', return_value=False):
            self.assertEqual(cli_extract.extract(str(transcript), 'p'), 1)
        extracted = store.call_args.kwargs['content']
        for learned in (summarized, extracted):
            self.assertIn(f'I opened {message_paths.SHOWN}/1.png and we decided', learned)
            for part in (message_files.FOLDER, str(self.home)):
                self.assertNotIn(part, learned)
        self.assertIn(f'- screen.png (image): {message_paths.SHOWN}/1.png', summarized)

    def test_a_path_is_cut_to_its_file_whatever_home_it_is_in(self):
        folder = f'.imprint/{message_files.FOLDER}/{"a" * 32}'
        windows = folder.replace('/', '\\')
        for given, shown in ((f'cat /home/me/{folder}/1.png now', 'cat [message files]/1.png now'),
                             (f'and/or see /Users/my name/{folder}/2.py.', 'and/or see [message files]/2.py.'),
                             (f'in C:\\Users\\My Name\\{windows}\\1.txt', 'in [message files]/1.txt'),
                             (json.dumps({'p': f'C:\\Users\\me\\{windows}\\1.txt'}), '{"p": "[message files]/1.txt"}'),
                             (f'ls ~/{folder}', 'ls [message files]'), (f'/home/me/{folder[:-20]}…', '[message files]…'),
                             (f'~/.imprint/{message_files.FOLDER}/<message id>',) * 2, ('/home/me/a.py',) * 2):
            with self.subTest(given):
                self.assertEqual(message_paths.hidden(given), shown)


class RemovalTests(FilesCase):
    def after(self, days):
        message_files.tidy(time.time() + days * DAY)

    def test_the_files_go_thirty_days_after_the_message_was_told_with_the_message(self):
        sid = self.session()
        message = self.post(sid, upload('a.txt', b'a'))
        folder = self.paths(message)[0].parent
        self.after(400)
        self.assertTrue(folder.exists())   # it waits, and its session runs
        self.assertIn('a.txt', self.told())
        aa._write('UPDATE agent_messages SET sent_at = ?, delivered_at = ?', (time.time() - 40 * DAY, time.time()))
        self.after(29)
        aa.end_session()
        self.session()                     # a new server forgets old messages, not one with files
        self.assertTrue(folder.exists())
        self.assertEqual(len(agent_messages.messages(BOARD)), 1)
        self.after(31)
        self.assertFalse(folder.exists())
        self.nothing_is_left()

    def test_a_deleted_workspaces_messages_go_with_their_files(self):
        """ADR 0704. A wipe leaves them, as it leaves chats."""
        self.post(self.session(), upload('notes.txt', b'made-up notes'), text='Read this')
        with aa.connection() as conn, conn:
            [(workspace,)] = conn.execute('SELECT DISTINCT workspace FROM agent_messages').fetchall()
        message_files.forget_workspace(f'{workspace}-2')
        self.assertEqual(len(agent_messages.messages(BOARD)), 1)
        self.assertEqual(len(list(self.here.glob('*'))), 1)
        message_files.forget_workspace(workspace)
        self.nothing_is_left()

    def test_a_message_that_waits_for_a_running_session_outlives_another_sessions_start(self):
        old = time.time() - 31 * DAY
        sid = self.session()
        self.post(sid, upload('a.txt', b'a'))
        aa.record_transcript(CONVERSATION, 'claude-code', '/home/alex/code/shop', '/t.jsonl')
        for change in ('agent_sessions SET last_seen', 'agent_messages SET sent_at', 'agent_transcripts SET recorded_at'):
            aa._write(f'UPDATE {change} = ?', (old,))
        self.session(board='conversation:another-0000')
        message_files.tidy()
        self.assertEqual([m['state'] for m in agent_messages.messages(BOARD)], ['waiting'])
        self.assertEqual(len(aa.transcripts([CONVERSATION])), 1)
        self.assertIn('a.txt', self.told())

        def known():
            self.session(board='conversation:third-00000')   # which forgets the old ones
            with aa.connection() as conn:
                return conn.execute('SELECT 1 FROM agent_sessions WHERE id = ?', (sid,)).fetchone() is not None
        self.assertTrue(known())   # told, but its page still shows the file
        aa._write('UPDATE agent_messages SET delivered_at = sent_at', ())
        message_files.tidy()
        self.assertFalse(known())

    def test_a_message_told_or_handed_on_while_removal_looks_keeps_its_files(self):
        def told():
            self.assertIn('a.txt', self.told())
            aa.end_session()
        for meanwhile in (told, lambda: agent_messages.follow(BOARD, 'conversation:its-main-0000')):
            self.session()
            message = agent_messages.send(BOARD, '', files=[upload('a.txt', b'a')])
            aa._write('UPDATE agent_messages SET sent_at = ? WHERE id = ?', (time.time() - 31 * DAY, message['id']))
            with patch.object(message_files, '_awaited', side_effect=lambda row: meanwhile()):
                message_files.tidy()
            self.assertTrue(self.paths(message)[0].exists())
            self.assertTrue((self.kept / message['id'] / message['attachments'][0]['id']).exists())

    def test_a_message_waits_while_a_server_that_may_serve_its_conversation_runs(self):
        """Live shows neither: nothing here says which conversations a server of several has (ADR 0551)."""
        other = '/home/alex/.grok/agent-host-daemon/daemon-cwd'
        for client, folder, waits in (('opencode', None, True), ('grok', None, True), ('Cursor', other, True),
                                      ('Cursor', None, False), ('claude-code', None, False)):
            with self.subTest(client, folder=folder):
                self.session(client=client)
                message = agent_messages.send(BOARD, '', files=[upload('a.txt', b'a')])
                folder_there = self.paths(message)[0].parent
                aa.set_board('conversation:called-later-00')   # the server it was sent through goes on with another
                self.after(400)
                self.assertTrue(folder_there.exists())
                aa.end_session()
                later = self.session(client=client, board='conversation:another-0000')   # one that may resume it
                if folder:
                    aa._write('UPDATE agent_sessions SET directory = ? WHERE id = ?', (folder, later))
                self.after(400)
                self.assertEqual(folder_there.exists(), waits)
                aa.end_session()
                self.after(400)
                self.assertFalse(folder_there.exists())

    def test_a_message_whose_session_ended_waits_no_longer_than_that(self):
        sid = self.session()
        self.post(sid, upload('a.txt', b'a'))
        aa.end_session()
        self.after(29)
        self.assertEqual(len(list(self.here.glob('*'))), 1)
        self.after(31)
        self.nothing_is_left()

    def test_what_a_crash_left_goes_but_not_a_message_being_sent_or_a_folder_of_another_name(self):
        for name, place in (('a' * 32, json.dumps({'distro': None, 'folder': str(self.here / ('a' * 32))})), ('b' * 32, None), ('c' * 32, '{"dis'), ('notes', None)):
            (self.kept / name).mkdir(parents=True)
            if place:
                (self.kept / name / message_files.PLACE).write_text(place, encoding='utf-8')
        (self.here / ('a' * 32)).mkdir(parents=True)
        message_files.tidy()
        self.assertEqual(len(list(self.kept.iterdir())), 4)
        self.after(1)
        self.assertEqual([p.name for p in self.kept.iterdir()], ['notes'])
        self.assertEqual(list(self.here.iterdir()), [])


@unittest.skipIf(sys.platform == 'win32', "the distribution's shell is this system's")
class WslTests(FilesCase):
    """A Windows server's session in a WSL distribution, whose commands run in this system's shell."""

    def setUp(self):
        super().setUp()
        self.linux = self.data / 'linux home'
        self.linux.mkdir()
        self.asked = []
        wsl.home.cache_clear()
        self.addCleanup(wsl.home.cache_clear)
        self.enterContext(patch.object(wsl, 'call', self.call))
        self.running = self.enterContext(patch.object(wsl_paths, 'running_distributions', return_value=[DISTRO]))
        self.known = self.enterContext(patch.object(wsl_paths, 'distributions', return_value=[DISTRO, 'Debian']))
        with patch.dict(os.environ, IMPRINT_WSL_DISTRO=DISTRO, IMPRINT_WSL_HOME=str(self.linux)):
            self.sid = self.session()
        self.inside = self.linux / '.imprint' / message_files.FOLDER
        self.enterContext(patch.object(wsl, 'native', side_effect=lambda path, distro: path))

    def call(self, distro, argv, timeout=30, cwd=None, given=b''):
        self.asked.append((distro, argv))
        done = subprocess.run(argv, input=given, capture_output=True, env={**os.environ, 'HOME': str(self.linux)}, check=False)
        return done.returncode, done.stdout.decode(), done.stderr.decode()

    def test_the_files_are_written_inside_the_distribution_and_told_by_its_paths(self):
        png = picture()
        message = self.post(self.sid, upload('../a.png', png, 'image/png'), upload('b.txt', f'k {CREDENTIAL}'.encode()), text='Look')
        folder = self.inside / message['id']
        self.assertEqual(self.paths(message), [folder / '1.png', folder / '2.txt'])
        self.assertEqual(((folder / '1.png').read_bytes(), (folder / '2.txt').read_text()), (png, f'k {PLACEHOLDER}'))
        self.assertEqual([stat.S_IMODE(p.stat().st_mode) for p in (folder, folder / '1.png', folder / '2.txt')], [0o700, 0o600, 0o600])
        self.assertFalse(self.here.exists())
        self.assertEqual({distro for distro, _ in self.asked}, {DISTRO})
        self.assertIn(f'- b.txt (text): {folder}/2.txt', self.told())

    def test_files_it_cannot_write_or_read_there_are_refused(self):
        note = upload('a.txt', b'a')
        (self.linux / '.imprint').write_text('in the way', encoding='utf-8')
        self.assertRegex(self.post(self.sid, note, status=409), 'nothing was sent: [^/]*(Not a directory|File exists)$')
        self.assertIn('nothing was sent', self.post(self.sid, note, status=409))
        self.nothing_is_left()
        (self.linux / '.imprint').unlink()
        aa._write('UPDATE agent_sessions SET place = ? WHERE id = ?', (json.dumps({'distro': DISTRO, 'home': '/root'}), self.sid))
        self.assertIn('another user', self.post(self.sid, note, status=409))
        with patch.object(wsl, 'call', side_effect=RuntimeError('wsl.exe did not answer')):
            wsl.home.cache_clear()
            self.assertIn('did not answer', self.post(self.sid, note, status=409))
        self.nothing_is_left()
        aa._write('UPDATE agent_sessions SET place = ? WHERE id = ?', (json.dumps({'distro': DISTRO, 'home': wsl.home(DISTRO)}), self.sid))
        with patch.object(wsl, 'call', side_effect=RuntimeError('wsl.exe did not answer')):   # nor to remove them
            self.assertIn('did not answer', self.post(self.sid, note, status=409))
        self.assertEqual([p.name for p in self.kept.glob('*/*')], [message_files.PLACE])
        self.after_all()
        self.nothing_is_left()
        self.assertEqual(list(self.inside.glob('*')), [])

    def test_a_paired_device_is_told_no_path_of_what_failed(self):
        call = self.call

        def vanishes(distro, argv, **given):
            answer = call(distro, argv, **given)
            if 'mkdir' in argv[2]:
                (self.inside / argv[4].rpartition('/')[2]).rmdir()
            return answer
        agent, body = {'id': self.sid, 'workspace': 'default'}, {'text': 'Look', 'attachments': [upload('a.txt', b'a')]}
        long = f"sh: 1: cannot create {self.inside}/{'a' * 32}/1.txt"
        for failing in ({'side_effect': vanishes}, {'return_value': (2, '', long)}, {'return_value': (2, '', f'{long}: Permission denied\n')},
                        {'side_effect': RuntimeError(f'Failed to translate {self.linux}')}):
            with self.subTest(failing), patch.object(wsl, 'call', **failing), \
                    patch.object(wsl, 'home', return_value=str(self.linux)), self.assertRaises(LookupError) as raised:
                live_link.act(agent, 'message', body, 'Tablet', files=True)
            said = str(raised.exception)
            self.assertRegex(said, 'nothing was sent: .+')
            for part in ('/', 'linux home', '.imprint', message_files.FOLDER, '1.txt'):
                self.assertNotIn(part, said)
        self.assertEqual(agent_messages.messages(BOARD), [])

    def test_files_are_not_written_into_a_project_there(self):
        project = self.linux / '.imprint'
        subprocess.run(['git', 'init', '-q', str(project)], check=True)
        real = self.linux / 'real'
        for linked in (False, True):
            with self.subTest(linked=linked):
                if linked:
                    project.rename(real)
                    project.symlink_to(real)
                aa._write('UPDATE agent_sessions SET directory = ? WHERE id = ?', (str(real if linked else project), self.sid))
                self.assertIn("inside that session's project", self.post(self.sid, upload('a.txt', b'a'), status=409))
                self.assertFalse(self.inside.exists())
                self.nothing_is_left()
        subprocess.run(['git', 'init', '-q', str(self.linux)], check=True)   # a home kept in git is no project
        aa._write('UPDATE agent_sessions SET directory = ? WHERE id = ?', (str(self.linux), self.sid))
        self.post(self.sid, upload('a.txt', b'a'))

    def test_a_session_resumed_with_another_home_there_is_not_told_the_paths(self):
        for home, told in ((self.linux, True), (self.data, False)):
            with self.subTest(told=told):
                message = self.post(self.sid, upload('a.txt', b'a'))
                aa.end_session()
                with patch.dict(os.environ, IMPRINT_WSL_DISTRO=DISTRO, IMPRINT_WSL_HOME=str(home)):
                    self.sid = self.session()
                self.assertEqual(str(self.paths(message)[0]) in self.told(), told)
                self.assertEqual(agent_messages.messages(BOARD)[-1]['note'] is None, told)

    def after_all(self):
        message_files.tidy(time.time() + 31 * DAY)

    def test_the_files_go_from_the_home_they_went_to_when_the_distribution_has_another(self):
        message = self.post(self.sid, upload('a.txt', b'a'))
        self.told()
        folder = self.inside / message['id']
        self.linux = self.data / 'other home'
        self.linux.mkdir()
        wsl.home.cache_clear()
        with patch.object(message_files, '_remove_inside', side_effect=RuntimeError('Permission denied')):
            self.after_all()
        self.assertEqual([p.name for p in self.kept.glob('*/*')], [message_files.PLACE])
        self.after_all()
        self.assertFalse(folder.exists())
        self.nothing_is_left()

    def test_a_stopped_distributions_files_wait_until_it_runs_and_an_unregistered_ones_do_not(self):
        for gone in (False, True):
            with self.subTest(unregistered=gone):
                message = self.post(self.sid, upload('a.txt', b'a'))
                self.told()
                folder, kept = self.inside / message['id'], self.kept / message['id']
                self.running.return_value = []
                self.asked.clear()
                self.after_all()
                self.assertEqual(([p.name for p in kept.iterdir()], folder.exists(), self.asked), ([message_files.PLACE], True, []))
                self.known.return_value = []   # WSL did not answer
                self.after_all()
                self.assertTrue(kept.exists())
                self.known.return_value = ['Debian'] if gone else [DISTRO, 'Debian']
                self.running.return_value = [] if gone else [DISTRO.lower()]
                self.after_all()
                self.assertEqual((kept.exists(), folder.exists()), (False, gone))
                self.running.return_value, self.known.return_value = [DISTRO], [DISTRO, 'Debian']


if __name__ == '__main__':
    unittest.main()
