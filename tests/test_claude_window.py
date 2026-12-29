"""A Claude Code window that goes on in another conversation, as its hooks tell
it, and the MCP server that is told nothing (ADR 0699)."""
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import agent_activity as activity
from imprint import (agent_messages, agents_live, artifacts, checkout_edits, claude_window, client_session, hook_entry,
                     imprint_graph, live_transcripts, notices, processes, remote_control, tasks, tasks_tool)
from imprint.artifacts import comment_notices, comments  # noqa: F401 - the notices register as they are imported

ONE, TWO, THREE = (f'{letter * 8}-1111-4111-8111-111111111111' for letter in 'abc')
WINDOW, OTHER_WINDOW = 4242, 5151
# What Windows puts between a hook and the shell that ran it: a venv's python.exe, and Git's second bash.exe.
BELOW_THE_SHELL = (8, 9)[:1 + (sys.prefix != sys.base_prefix)] if sys.platform == 'win32' else ()


def board(conversation):
    return f'conversation:{conversation}'


class WindowTests(unittest.TestCase):
    """This process is the MCP server of one window, and plays its hooks."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / 'shop'
        self.folder.mkdir()
        self.started = {WINDOW: 'linux:100', OTHER_WINDOW: 'linux:200'}
        self.above_hook = None
        for change in (patch.dict(os.environ, {'IMPRINT_DATA_DIR': str(self.root / 'data'), 'IMPRINT_WORKSPACE': 'default',
                                               'CLAUDE_CONFIG_DIR': str(self.root / '.claude')}),
                       patch.object(activity, '_session_id', None), patch.object(activity, '_client', None),
                       patch.object(claude_window, '_client_of_server', return_value=WINDOW),
                       patch.object(processes, 'client_started', side_effect=self.started.get),
                       patch.object(processes, 'ancestors', side_effect=lambda limit: self.above_hook[:limit]),
                       patch.object(tasks_tool, '_moves', []), patch.object(tasks_tool, '_active_at', {}),
                       patch.object(tasks_tool, '_poke_seen', {})):
            change.start()
            self.addCleanup(change.stop)
        for key in ('IMPRINT_DISPATCH_RUN', 'IMPRINT_CLIENT_SESSION', 'IMPRINT_HOSTED_SESSION', 'IMPRINT_WSL_DISTRO', 'CLAUDE_PID',
                    'IMPRINT_REMOTE_SESSIONS', 'CLAUDE_CODE_MESSAGING_SOCKET'):
            os.environ.pop(key, None)
        os.environ['CLAUDE_CODE_SESSION_ID'] = ONE
        activity.close()
        self.addCleanup(activity.close)
        self.addCleanup(imprint_graph._close_all)
        for forget in (client_session.forget, live_transcripts.forget, agents_live._found.clear, agents_live._looked.clear):
            forget()
            self.addCleanup(forget)
        self.hook('startup', ONE)
        self.sid = self.server(ONE)
        tasks_tool.follow_window()  # as the renewals do from the start

    def server(self, conversation):
        """A server that runs beside the others, in its own window."""
        sid = activity.start_session(str(self.folder), 'default')
        activity.name_client('claude-code', '2.1.358')
        activity.set_board(board(conversation))
        return sid

    def another_server(self, conversation):
        own = activity._session_id
        sid = self.server(conversation)
        activity._session_id = own
        return sid

    def transcript(self, conversation, project='shop'):
        return self.root / '.claude' / 'projects' / f'-home-user-{project}' / f'{conversation}.jsonl'

    def payload(self, source, conversation, project='shop'):
        return {'session_id': conversation, 'hook_event_name': 'SessionStart', 'source': source, 'cwd': str(self.folder),
                'transcript_path': str(self.transcript(conversation, project))}

    @contextlib.contextmanager
    def hook_process(self, conversation, pid=WINDOW, above=None, **env):
        """What Claude Code gives a hook: the current conversation, and its own process."""
        self.above_hook = [7, pid] if above is None else above
        with (patch.dict(os.environ, {'CLAUDE_CODE_SESSION_ID': conversation, 'CLAUDE_PID': str(pid), **env}),
              patch.object(activity, '_session_id', None)):
            yield

    def hook(self, source, conversation, project='shop', **process):
        """The SessionStart hook runs. Returns what it tells the person."""
        payload = self.payload(source, conversation, project)
        with self.hook_process(conversation, **process):
            hook_entry.remember_transcript(payload)
            return hook_entry.follow_window(payload)

    def call(self):
        """The agent's next call of one of Istaryo's tools: what its reply carries beside the answer."""
        tasks_tool.call_begins('claude-code', {}, 'tasks')
        try:
            return tasks_tool.notices(client='claude-code')
        finally:
            client_session.ended()

    def waiting(self, conversation):
        path = notices.folder() / f'{conversation}.notice'
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else ''

    def remote(self, sid=None):
        with activity.connection() as conn:
            row = conn.execute('SELECT * FROM agent_remote_control WHERE session_id = ?', (sid or self.sid,)).fetchone()
        return row['conversation'], row['enabled_by']

    def holding(self, conversation=ONE, name='quill', title='Fix the total'):
        """A Task the window's agent holds under the name it chose."""
        if name == 'quill':
            tasks_tool.choose_name(name, actor=tasks_tool.actor('claude-code', 'default'), workspace='default')
        task = tasks.create(title, project='shop', workspace='default')['id']
        claimed = tasks.claim(task, actor=tasks.agent(board(conversation), name=name, client='claude-code'), workspace='default')
        return task, claimed['token']

    def holder(self, task):
        return (tasks.get(task, workspace='default')['holder'] or {}).get('session')


class AfterClearTests(WindowTests):
    def test_the_session_shows_once_under_its_new_conversation_and_takes_messages(self):
        now = time.time()
        for conversation, model in ((ONE, 'claude-opus-5-5'), (TWO, 'claude-opus-5-6')):
            path = self.transcript(conversation)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({'type': 'assistant', 'timestamp': '2026-12-29T10:00:00Z', 'message': {
                'role': 'assistant', 'model': model, 'content': [{'type': 'text', 'text': 'Done.'}]}}) + '\n', encoding='utf-8')
        shown = lambda: [(card['id'], card['board_session'], card['model']) for card in agents_live.live(now)['agents']]  # noqa: E731
        self.assertEqual(shown(), [(self.sid, board(ONE), 'claude-opus-5-5')])
        self.assertEqual(agents_live.conversation(self.sid)['conversation'], ONE)
        agent_messages.send(board(ONE), 'Use the blue label')
        self.hook('clear', TWO)
        tasks_tool.follow_window()  # as the renewals do every two seconds, without a call
        self.assertEqual(shown(), [(self.sid, board(TWO), 'claude-opus-5-6')])
        self.assertEqual(agents_live.conversation(self.sid)['conversation'], TWO)
        self.assertIn('Use the blue label', self.waiting(TWO))  # where the hooks of the new conversation look
        self.assertEqual(self.waiting(ONE), '')
        agent_messages.send(agent_messages.board_session_of(self.sid), 'And a red border')
        told = self.call()
        self.assertIn('Use the blue label', told)
        self.assertIn('And a red border', told)
        self.assertEqual(self.call(), '')
        with self.assertRaises(LookupError):
            agent_messages.send(board(ONE), 'to a conversation nobody is in')

    def test_a_message_a_hook_told_just_before_is_not_told_again(self):
        agent_messages.send(board(ONE), 'Use the blue label')
        tasks_tool.refresh_prompt_notices()
        self.assertIn('blue', notices.take(notices.files(board(ONE)), 'PostToolUse'))
        self.hook('clear', TWO)
        self.assertEqual(self.call(), '')
        self.assertEqual([m['state'] for m in agent_messages.messages(board(ONE))], ['delivered'])

    def test_remote_control_stays_as_it_was(self):
        for action, by in (('on', 'agent'), ('off', None)):
            with self.subTest(action):
                remote_control.for_caller(action)
                now = {'on': TWO, 'off': THREE}[action]
                self.assertIsNone(self.hook('clear', now))
                tasks_tool.follow_window()
                self.assertEqual(self.remote(), (now, by))
                self.assertEqual(remote_control.chosen(activity._db_path(), now), action == 'on')  # what a permission hook asks
                self.assertEqual(remote_control.for_caller('status'), action == 'on')

    def test_claims_the_name_and_unread_comments_go_along(self):
        task, token = self.holding()
        tasks.comment(task, 'Also round it up', workspace='default')
        tasks.comment(task, 'I start with the tax', actor=tasks.agent(board(ONE), name='quill'), workspace='default')
        self.assertIn('Also round it up', self.call())
        tasks.comment(task, 'And test it', workspace='default')
        with activity.connection() as conn, conn:
            conn.execute("INSERT INTO checkout_edits (session, checkout, path, server, workspace, name, client, task, at, expires_at)"
                         " VALUES (?, '/shop', 'total.py', ?, 'default', 'quill', 'claude-code', ?, 1, ?)",
                         (board(ONE), self.sid, task, time.time() + 60))
        self.hook('clear', TWO)
        told = self.call()
        self.assertIn('And test it', told)
        for old in ('Also round it up', 'I start with the tax', 'took over', 'lost'):
            self.assertNotIn(old, told)
        self.assertEqual(self.holder(task), board(TWO))
        self.assertEqual(tasks_tool.actor()['name'], 'quill')
        self.assertEqual([card['name'] for card in agents_live.live()['agents']], ['quill'])
        self.assertEqual(client_session.served(), [TWO])
        self.assertEqual(list(checkout_edits.shown(time.time())), [board(TWO)])
        tasks.checkpoint(task, 'half of it', actor=tasks_tool.actor('claude-code', 'default'), workspace='default')
        # The proof of the claim is still good, for a session that is resumed elsewhere.
        tasks.claim(task, actor=tasks.agent(board(THREE)), token=token, workspace='default')
        self.assertEqual(self.holder(task), board(THREE))

    def test_what_it_was_to_hear_of_its_claims_is_still_told(self):
        task, _ = self.holding()
        tasks.move(task, 'cancelled', workspace='default')
        self.hook('clear', TWO)
        self.assertIn(f'The person moved {task}', self.call())
        self.assertNotIn(task, self.call())

    def test_comments_on_what_it_published_are_still_told_and_those_of_a_later_agent_are_not(self):
        def published(title):
            return artifacts.create(title=title, description='Three plans and what each costs a month, for the shop owner to compare.',
                                    files={'index.html': '<!DOCTYPE html><h1>Plans</h1>'}, workspace='default',
                                    actor=tasks.agent(board(ONE), name='quill', client='claude-code'))['id']
        own = published('Pricing page')
        self.hook('clear', TWO)
        self.call()
        later = published('Opening hours')  # by the agent of a window that opened the first conversation again
        for page in (own, later):
            comments.add(page, None, 'Bigger heading', workspace='default')
        told = self.call()
        self.assertIn(own, told)
        self.assertNotIn(later, told)
        self.assertEqual(self.call(), '')

    def test_the_agent_that_did_the_work_still_does_not_mark_it_done(self):
        task, _ = self.holding()
        tasks.edit(task, acceptance=['It adds up'], workspace='default')
        tasks.move(task, 'review', actor=tasks_tool.actor('claude-code', 'default'), workspace='default')
        self.hook('clear', TWO)
        self.call()
        with self.assertRaisesRegex(PermissionError, 'did the work'):
            tasks.move(task, 'done', actor=tasks_tool.actor('claude-code', 'default'), workspace='default')
        tasks.move(task, 'done', actor=tasks.agent(board(THREE), client='claude-code'), workspace='default')

    def test_the_new_conversation_starts_with_its_name_and_what_is_unread(self):
        task, _ = self.holding()
        tasks.comment(task, 'Also round it up', workspace='default')
        self.hook('clear', TWO)
        before = tasks_tool.session_start(str(self.folder), 'default', TWO, 'shop', 'claude-code')  # in the hook, first
        tasks_tool.follow_window()
        after = tasks_tool.session_start(str(self.folder), 'default', TWO, 'shop', 'claude-code')
        for text in (before, after):
            self.assertIn('You have 1 unread comment', text)
            self.assertIn('You are quill on this Board.', text)
        self.assertIn('Choose the name', tasks_tool.session_start(str(self.folder), 'default', THREE, 'shop', 'claude-code'))

    def test_the_window_can_go_back_and_clear_again(self):
        task, _ = self.holding()
        remote_control.for_caller('on')
        for source, conversation in (('clear', TWO), ('clear', THREE), ('resume', ONE), ('fork', TWO)):
            self.assertIsNone(self.hook(source, conversation))
            self.call()
            self.assertEqual((self.holder(task), tasks_tool.session()), (board(conversation),) * 2)
            self.assertEqual(self.remote(), (conversation, 'agent'))
            self.assertEqual(tasks_tool.actor()['name'], 'quill')

    def test_a_server_that_missed_a_step_still_follows(self):
        task, _ = self.holding()
        self.hook('clear', TWO)
        self.hook('clear', THREE)
        self.call()
        self.assertEqual(self.holder(task), board(THREE))

    def test_a_window_cleared_before_its_server_first_looked(self):
        remote_control.for_caller('on')
        client_session.forget()
        self.hook('clear', TWO)
        tasks_tool.follow_window()
        self.assertEqual(self.remote(), (TWO, 'agent'))

    def test_a_compaction_changes_nothing(self):
        self.assertIsNone(self.hook('compact', ONE))
        self.call()
        self.assertEqual(tasks_tool.session(), board(ONE))

    def test_a_busy_store_is_asked_again(self):
        task, _ = self.holding()
        self.hook('clear', TWO)
        for busy in (patch.object(activity, 'move_on', side_effect=sqlite3.OperationalError('database is locked')),
                     patch.object(tasks, 'hand_over', side_effect=sqlite3.OperationalError('database is locked'))):
            with busy, self.assertRaises(sqlite3.OperationalError):
                tasks_tool.follow_window()
            self.assertEqual(tasks_tool.session(), board(TWO))
            self.assertEqual(self.holder(task), board(ONE))
        tasks_tool.follow_window()
        self.assertEqual(self.holder(task), board(TWO))

    def test_the_tokens_used_before_still_count_today(self):
        now = time.time()
        stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now))
        for conversation, used in ((ONE, 100), (TWO, 7)):
            path = self.transcript(conversation)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({'type': 'assistant', 'timestamp': stamp, 'requestId': conversation, 'message': {
                'id': conversation, 'role': 'assistant', 'model': 'claude-opus-5-6', 'content': [{'type': 'text', 'text': 'Done.'}],
                'usage': {'input_tokens': 0, 'output_tokens': used}}}) + '\n', encoding='utf-8')
        output = lambda: sum(entry['output'] for entry in agents_live.live(now)['today'])  # noqa: E731
        self.assertEqual(output(), 100)
        self.hook('clear', TWO)
        tasks_tool.follow_window()
        self.assertEqual(output(), 107)

    def test_a_server_started_later_in_the_window_is_where_the_window_is(self):
        """``/mcp reconnect`` after ``/clear``: its environment names the new conversation."""
        self.hook('clear', TWO)
        activity.end_session()
        client_session.forget()
        os.environ['CLAUDE_CODE_SESSION_ID'] = TWO
        os.environ['IMPRINT_REMOTE_SESSIONS'] = 'all'
        self.sid = self.server(TWO)
        self.call()
        self.assertEqual((tasks_tool.session(), client_session.served()), (board(TWO), [TWO]))
        self.assertEqual(self.remote(), (TWO, 'setting'))


class AnotherConversationTests(WindowTests):
    """``/resume`` opens a conversation that is not the window's own."""

    def test_claims_and_messages_stay_with_the_conversation_they_were_for(self):
        task, _ = self.holding()
        remote_control.for_caller('on')
        agent_messages.send(board(ONE), 'Use the blue label')
        self.assertIsNone(self.hook('resume', TWO))
        self.assertNotIn('blue', self.call())
        self.assertEqual(tasks_tool.session(), board(TWO))
        self.assertEqual(self.remote(), (TWO, 'agent'))  # the window's switch, as in ADR 0527
        self.assertEqual(self.holder(task), board(ONE))
        self.assertIsNone(tasks_tool.actor()['name'])
        self.assertEqual([card['name'] for card in agents_live.live()['agents']], [None])
        self.assertEqual(client_session.served(), [TWO, ONE])
        with patch.object(tasks, 'renew', return_value=0) as renew:
            tasks_tool.renew_now()
        self.assertEqual([call.args[0] for call in renew.call_args_list], [board(TWO), board(ONE)])
        self.hook('resume', ONE)
        self.assertIn('blue', self.call())
        self.assertEqual(client_session.served(), [ONE, TWO])

    def test_the_switch_goes_off_and_says_so_for_another_project(self):
        remote_control.for_caller('on')
        told = self.hook('resume', TWO, project='bakery')
        self.assertIn('turned Remote control off', told)
        self.assertIn('another project', told)
        tasks_tool.follow_window()
        self.assertEqual(self.remote(), (TWO, None))
        self.assertFalse(remote_control.chosen(activity._db_path(), TWO))
        self.hook('resume', ONE)
        tasks_tool.follow_window()
        self.assertEqual(self.remote(), (ONE, None))  # it does not come back by itself

    def test_nothing_goes_along_to_another_project_by_clear_either(self):
        task, _ = self.holding()
        agent_messages.send(board(ONE), 'Use the blue label')
        self.hook('clear', TWO, project='bakery')
        self.assertNotIn('blue', self.call())
        self.assertEqual(self.holder(task), board(ONE))

    def test_the_switch_goes_off_when_another_session_has_the_conversation_open(self):
        other = self.another_server(TWO)
        remote_control.for_caller('on')
        self.assertIn('another session has this conversation open', self.hook('resume', TWO))
        tasks_tool.follow_window()
        self.assertEqual(self.remote(), (TWO, None))
        self.assertEqual(self.remote(other), (TWO, None))

    def test_a_switch_that_was_off_is_not_talked_about(self):
        self.assertIsNone(self.hook('resume', TWO, project='bakery'))

    def test_a_step_the_server_missed_still_turns_it_off(self):
        remote_control.for_caller('on')
        self.hook('resume', TWO, project='bakery')
        self.hook('resume', ONE)
        tasks_tool.follow_window()
        self.assertEqual(self.remote(), (ONE, None))

    def test_what_another_window_may_own_stays(self):
        """The conversation is open in two windows, and one of them clears."""
        self.another_server(ONE)
        task, _ = self.holding()
        agent_messages.send(board(ONE), 'Use the blue label')
        self.hook('clear', TWO)
        self.assertNotIn('blue', self.call())
        self.assertEqual(self.holder(task), board(ONE))

    def test_the_last_server_of_one_window_takes_everything_along(self):
        """Two of Istaryo's servers in one window, as with an entry of the person's and one of the project's."""
        second = self.another_server(ONE)
        task, _ = self.holding()
        self.hook('clear', TWO)
        self.call()
        self.assertEqual(self.holder(task), board(ONE))
        client_session.forget()
        activity._session_id = second
        self.call()
        self.assertEqual(self.holder(task), board(TWO))

    def test_a_conversation_opened_again_elsewhere_is_another_agent(self):
        self.hook('clear', TWO)
        self.call()
        later = self.holding(ONE, name='anvil')[0]  # in a window of its own
        tasks.move(later, 'cancelled', workspace='default')
        self.hook('clear', THREE)
        self.assertNotIn(later, self.call())


class CertainLinkTests(WindowTests):
    """The step is taken only when the hook surely ran in this server's window."""

    def unmoved(self):
        remote_control.for_caller('on')
        task, _ = self.holding()
        agent_messages.send(board(ONE), 'Use the blue label')
        yield
        tasks_tool.follow_window()
        self.assertEqual(tasks_tool.session(), board(ONE))
        self.assertEqual(self.remote(), (ONE, 'agent'))
        self.assertEqual(self.holder(task), board(ONE))
        self.assertEqual([m['text'] for m in agent_messages.messages(board(ONE))], ['Use the blue label'])

    def check(self, *steps, **process):
        held = self.unmoved()
        next(held)
        for source, conversation in steps:
            self.hook(source, conversation, **process)
        next(held, None)

    def test_another_window_in_the_same_folder(self):
        self.check(('startup', TWO), ('clear', THREE), pid=OTHER_WINDOW)

    def test_a_later_process_with_the_same_id(self):
        held = self.unmoved()
        next(held)
        self.started[WINDOW] = 'linux:900'
        self.hook('startup', TWO)
        self.hook('clear', THREE)
        self.started[WINDOW] = 'linux:100'
        next(held, None)

    def test_a_client_started_inside_the_window_that_names_no_process(self):
        """An older Claude Code: its hooks inherit the outer window's process."""
        self.check(('startup', TWO), ('clear', THREE), above=[*BELOW_THE_SHELL, 7, 6001, 6000, WINDOW])

    def test_the_same_where_the_shell_gives_way_to_the_hook(self):
        self.check(('startup', TWO), ('clear', THREE), above=[*BELOW_THE_SHELL, 6001, 6000, WINDOW])

    def test_a_hook_of_another_conversation_than_its_environment_names(self):
        self.check(('clear', TWO), CLAUDE_CODE_SESSION_ID=THREE)

    def test_a_claude_code_that_names_no_process(self):
        self.check(('clear', TWO), CLAUDE_PID='')

    def test_sessions_istaryo_runs_itself(self):
        self.check(('clear', TWO), IMPRINT_DISPATCH_RUN='run1')

    def test_a_process_whose_start_cannot_be_read(self):
        held = self.unmoved()
        next(held)
        del self.started[WINDOW]
        self.hook('clear', TWO)
        next(held, None)

    def test_a_window_whose_beginning_was_not_seen_keeps_no_switch(self):
        """Its server knows a conversation; whether the new one follows from it is not known."""
        remote_control.for_caller('on')
        task, _ = self.holding()
        (notices.folder() / f'window-{WINDOW}').unlink()
        self.assertIn('If Remote control was on for this window, Istaryo turned it off', self.hook('clear', TWO))
        tasks_tool.follow_window()
        self.assertEqual(self.remote(), (TWO, None))
        self.assertEqual(self.holder(task), board(ONE))

    def test_a_store_that_cannot_be_asked_turns_it_off(self):
        remote_control.for_caller('on')
        with patch.object(activity, 'record_move', side_effect=sqlite3.OperationalError('database is locked')):
            self.assertIn('could not check', self.hook('clear', TWO))
        tasks_tool.follow_window()
        self.assertEqual(self.remote(), (TWO, None))

    def test_the_file_is_kept_while_the_window_runs(self):
        path = notices.folder() / f'window-{WINDOW}'
        self.call()
        os.utime(path, (1, 1))
        client_session.announce()
        self.assertGreater(path.stat().st_mtime, time.time() - 60)

    def test_a_client_inside_wsl_is_named_with_its_distribution(self):
        inside = {'IMPRINT_WSL_DISTRO': 'Ubuntu', 'IMPRINT_CLIENT_SESSION': TWO, 'CLAUDE_CODE_SESSION_ID': ''}
        self.hook('startup', TWO, above=[8, 7, WINDOW], **inside)  # the launcher comes first
        self.assertTrue((notices.folder() / f'window-Ubuntu-{WINDOW}').exists())
        self.assertEqual(json.loads((notices.folder() / f'window-{WINDOW}').read_text(encoding='utf-8'))['conversation'], ONE)


class HookTests(WindowTests):
    def test_the_hook_says_that_the_switch_went_off_beside_the_context(self):
        remote_control.for_caller('on')
        payload, out = self.payload('resume', TWO, 'bakery'), io.StringIO()
        with (self.hook_process(TWO), patch('sys.argv', ['hook_entry.py', 'session-start', str(self.root / 'data')]),
              patch.object(hook_entry, 'read_payload', return_value=payload), contextlib.redirect_stdout(out)):
            self.assertEqual(hook_entry.main(), 0)
        said = json.loads(out.getvalue())
        self.assertIn('turned Remote control off', said['systemMessage'])
        self.assertIn('Istaryo Imprint memory is available', said['hookSpecificOutput']['additionalContext'])
        self.assertEqual(activity.transcripts([TWO])[0]['path'], payload['transcript_path'])


class ServersClientTests(unittest.TestCase):
    """Whose child a server is. Its own CLAUDE_PID is one its client was started with."""

    def test_the_process_that_started_it(self):
        with patch.dict(os.environ, {'CLAUDE_PID': '1', 'IMPRINT_WSL_DISTRO': ''}):
            with patch('sys.platform', 'linux'), patch.object(os, 'getppid', return_value=77):
                self.assertEqual(claude_window._client_of_server(), 77)
            above = [30, 20, 10]
            for prefix, client in (('venv', 20), ('base', 30)):  # a venv's python.exe starts the real one
                with (patch('sys.platform', 'win32'), patch('sys.prefix', prefix), patch('sys.base_prefix', 'base'),
                      patch.object(processes, 'ancestors', side_effect=lambda limit: above[:limit])):
                    self.assertEqual(claude_window._client_of_server(), client)

    def test_how_near_the_client_of_a_hook_is(self):
        """By platform: over the shell; over Git's two and a venv's python.exe; over the launcher and the shell."""
        venv, base = ('venv', 'base'), ('base', 'base')
        for platform, prefixes, distribution, near in (('linux', venv, '', 2), ('darwin', base, '', 2), ('win32', venv, '', 4),
                                                       ('win32', base, '', 3), ('win32', venv, 'Ubuntu', 3)):
            for away in (near, near + 1):
                above = [*range(100, 99 + away), WINDOW]
                with (self.subTest(platform=platform, distribution=distribution, away=away),
                      patch.dict(os.environ, {'CLAUDE_CODE_SESSION_ID': ONE, 'CLAUDE_PID': str(WINDOW), 'IMPRINT_WSL_DISTRO': distribution,
                                              'IMPRINT_DISPATCH_RUN': '', 'IMPRINT_HOSTED_SESSION': ''}),
                      patch('sys.platform', platform), patch('sys.prefix', prefixes[0]), patch('sys.base_prefix', prefixes[1]),
                      patch.object(processes, 'ancestors', side_effect=lambda limit: above[:limit]),
                      patch.object(processes, 'client_started', return_value='linux:1')):
                    self.assertEqual(claude_window._of_hook(ONE) is not None, away == near)

    def test_the_process_that_started_the_launcher_inside_wsl(self):
        with patch.dict(os.environ, {'IMPRINT_WSL_DISTRO': 'Ubuntu', 'IMPRINT_CLIENT_PARENT': '812'}):
            self.assertEqual((claude_window._client_of_server(), claude_window._key(812)), (812, 'Ubuntu-812'))

    @unittest.skipUnless(os.path.exists('/proc/self/stat'), 'reads /proc')
    def test_a_process_inside_wsl_is_the_same_one_from_both_sides(self):
        with patch.dict(os.environ, {'IMPRINT_WSL_DISTRO': 'Ubuntu', 'IMPRINT_CLIENT_PROC': '/proc'}):
            self.assertEqual(processes.client_started(os.getpid()), processes.started(os.getpid()))
            os.environ['IMPRINT_CLIENT_PROC'] = ''
            self.assertIsNone(processes.client_started(os.getpid()))


if __name__ == '__main__':
    unittest.main()
