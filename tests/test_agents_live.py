"""Live (ADR 0233): what each running agent is doing, from session records,
the Board, the Dispatcher and the tails of the clients' own transcripts, by
rule and without any model."""
import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from imprint import agent_activity as aa, agents_live, config, live_transcripts as lt, tasks

GITHUB_TOKEN = 'ghp_' + 'A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8'


def iso(at: float) -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(at)) + f'.{int(at % 1 * 1000):03d}Z'


def claude(kind, at, **message):
    record = {'type': kind, 'timestamp': iso(at)}
    if message:
        record['message'] = message
    return record


def tool_use(call, name, input_, at, msg='m1', usage=None, stop='tool_use'):
    return claude('assistant', at, id=msg, model='claude-opus-5-5', stop_reason=stop,
                  usage=usage or {'input_tokens': 3, 'cache_creation_input_tokens': 100, 'cache_read_input_tokens': 1000,
                                  'output_tokens': 50, 'output_tokens_details': {'thinking_tokens': 20}},
                  content=[{'type': 'tool_use', 'id': call, 'name': name, 'input': input_}])


def result(call, at):
    return claude('user', at, role='user', content=[{'type': 'tool_result', 'tool_use_id': call, 'content': 'ok'}])


def prompt(text, at):
    return claude('user', at, role='user', content=text)


def answer(at, msg='m2', usage=None):
    return claude('assistant', at, id=msg, model='claude-opus-5-5', stop_reason='end_turn',
                  usage=usage or {'input_tokens': 2, 'cache_creation_input_tokens': 10, 'cache_read_input_tokens': 1200,
                                  'output_tokens': 30},
                  content=[{'type': 'text', 'text': 'Done.'}])


def codex(kind, at, payload=None, sub=None):
    record = {'type': kind, 'timestamp': iso(at), 'payload': dict(payload or {})}
    if sub:
        record['payload']['type'] = sub
    return record


def token_count(at, total_in, cached, out, last_in, window=475000, used=12.0):
    return codex('event_msg', at, {'info': {
        'total_token_usage': {'input_tokens': total_in, 'cached_input_tokens': cached, 'output_tokens': out,
                              'reasoning_output_tokens': 5, 'total_tokens': total_in + out},
        'last_token_usage': {'input_tokens': last_in}, 'model_context_window': window},
        'rate_limits': {'primary': {'used_percent': used, 'window_minutes': 10080, 'resets_at': 1795846230}}}, 'token_count')


DAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def cursor_stamp(at, hours=2):
    """Cursor's prompt time, as it writes it: local, to the minute, with its offset."""
    local = time.gmtime(at + hours * 3600)
    return (f'{DAYS[local.tm_wday]}, {MONTHS[local.tm_mon - 1]} {local.tm_mday}, {local.tm_year}, '
            f"{(local.tm_hour % 12) or 12}:{local.tm_min:02d} {'PM' if local.tm_hour >= 12 else 'AM'} (UTC+{hours})")


def cursor_prompt(text, at):
    return {'role': 'user', 'message': {'content': [{'type': 'text', 'text': f'<timestamp>{cursor_stamp(at)}</timestamp>\n<user_query>\n{text}\n</user_query>'}]}}


def cursor_step(*tools, text=None):
    """One step as Cursor writes it once its tools have run: text, then tool calls, no results."""
    content = ([{'type': 'text', 'text': text}] if text else []) + [{'type': 'tool_use', 'name': n, 'input': i} for n, i in tools]
    return {'role': 'assistant', 'message': {'content': content}}


CURSOR_END = {'type': 'turn_ended', 'status': 'success'}


def fold(records, client='claude', read_at=None):
    state = lt.State(client)
    for record in records:
        state.feed(record, read_at)
    return state


class ClassifyTests(unittest.TestCase):
    def test_each_tool_gets_its_label_by_rule(self):
        cases = [
            ('Edit', {'file_path': '/repo/imprint/ui/task-card.tsx'}, 'editing', 'Editing task-card.tsx'),
            ('Write', {'file_path': 'C:\\repo\\docs\\a.md'}, 'editing', 'Editing a.md'),
            ('Bash', {'command': 'cd ui && npm run build'}, 'building', 'Building'),
            ('Bash', {'command': 'npx next build'}, 'building', 'Building'),
            ('Bash', {'command': 'python -m unittest tests.test_tasks'}, 'testing', 'Testing'),
            ('Bash', {'command': 'npx playwright test tests/board.spec.ts'}, 'testing', 'Testing'),
            ('Bash', {'command': 'git status --short'}, 'running', 'Running'),
            ('Bash', {'command': "python3 - <<'EOF'\nimport unittest\nprint('pytest')\nEOF"}, 'running', 'Running'),
            ('Read', {'file_path': '/repo/a.py'}, 'reading', 'Reading code'),
            ('Grep', {'pattern': 'def live'}, 'reading', 'Reading code'),
            ('WebFetch', {'url': 'https://example.com'}, 'web', 'Searching the web'),
            ('Task', {'description': 'Find callers'}, 'delegating', 'Delegating'),
            ('mcp__imprint__search', {'query': 'x'}, 'imprint', 'Searching Istaryo Imprint'),
            ('mcp__imprint__store', {'content': 'x'}, 'imprint', 'Saving to Istaryo Imprint'),
            ('mcp__imprint__task_edit', {'action': 'claim'}, 'board', 'Updating the Board'),
            ('AskUserQuestion', {}, 'asking', 'Asking you'),
            ('TodoWrite', {}, 'other', 'Planning'),
            ('shell', {'command': ['bash', '-lc', 'go test ./...']}, 'testing', 'Testing'),
        ]
        for tool, payload, kind, label in cases:
            with self.subTest(tool=tool, payload=payload):
                found = lt.classify(tool, payload)
                self.assertEqual((found['kind'], found['label']), (kind, label))

    def test_codex_code_mode_calls_are_read_for_their_command_or_imprint_tool(self):
        self.assertEqual(lt.classify('exec', 'text((await tools.exec_command({cmd:`npm test`})).output)')['kind'], 'testing')
        self.assertEqual(lt.classify('exec', 'await tools.shell({command:["make","all"]})')['kind'], 'building')
        self.assertEqual(lt.classify('exec', 'const r=await tools.mcp__imprint__tasks({action:"next"})')['label'],
                         'Updating the Board')
        self.assertEqual(lt.classify('exec', 'text(await tools.write_stdin({session_id:4}))')['detail'], 'reading a running command')
        patch_text = '*** Begin Patch\n*** Update File: imprint/agents_live.py\n@@\n-a\n+b\n*** End Patch'
        self.assertEqual(lt.classify('apply_patch', patch_text)['label'], 'Editing agents_live.py')

    def test_commands_are_shortened_and_redacted(self):
        found = lt.classify('Bash', {'command': f'curl -H "Authorization: token {GITHUB_TOKEN}" https://api.github.com/user ' + 'x' * 200})
        self.assertNotIn(GITHUB_TOKEN, found['detail'])
        self.assertIn('[REDACTED', found['detail'])
        self.assertLessEqual(len(found['detail']), lt.DETAIL_CHARS)


class ClaudeStateTests(unittest.TestCase):
    def test_a_turn_runs_a_tool_finishes_it_and_waits_for_you(self):
        t = 1_800_000_000.0
        state = fold([prompt('Build it', t), tool_use('c1', 'Bash', {'command': 'npm run build'}, t + 5)])
        status, doing = agents_live.activity(state, {}, t + 20)
        self.assertEqual((status, doing['kind'], doing['since'], doing['long']), ('working', 'building', t + 5, False))
        self.assertTrue(agents_live.activity(state, {}, t + 5 + lt_long())[1]['long'])
        state.feed(result('c1', t + 30))
        self.assertEqual(agents_live.activity(state, {}, t + 31)[1]['label'], 'Thinking')
        state.feed(answer(t + 40))
        status, doing = agents_live.activity(state, {}, t + 60)
        self.assertEqual((status, doing['label'], doing['since']), ('waiting', 'Waiting for you', t + 40))
        status, doing = agents_live.activity(state, {}, t + 40 + agents_live.WAITING_MINUTES * 60 + 1)
        self.assertEqual((status, doing['label']), ('idle', 'Idle'))
        self.assertEqual([a['label'] for a in state.actions(t + 60)], ['Building'])

    def test_tokens_count_each_reply_once_though_its_blocks_repeat_its_usage(self):
        t = 1_800_000_000.0
        usage = {'input_tokens': 3, 'cache_creation_input_tokens': 100, 'cache_read_input_tokens': 1000, 'output_tokens': 50,
                 'output_tokens_details': {'thinking_tokens': 20}}
        state = fold([prompt('Go', t), tool_use('c1', 'Read', {'file_path': 'a'}, t + 1, msg='m1', usage=usage),
                      tool_use('c2', 'Read', {'file_path': 'b'}, t + 1, msg='m1', usage=usage),
                      result('c1', t + 2), result('c2', t + 2), answer(t + 3, msg='m2')])
        tokens = state.tokens()
        self.assertEqual((tokens['new_input'], tokens['cached_input'], tokens['output'], tokens['thinking']),
                         (3 + 100 + 2 + 10, 1000 + 1200, 50 + 30, 20))
        self.assertEqual(tokens['context'], 2 + 10 + 1200)
        self.assertEqual(tokens['cache_share'], round(2200 / (2200 + 115), 3))
        self.assertIsNone(tokens['window'])
        self.assertEqual(state.model, 'claude-opus-5-5')
        self.assertEqual(state.day_tokens(time.strftime('%Y-%m-%d', time.localtime(t)))['output'], 80)

    def test_an_interrupted_turn_waits_and_a_question_needs_your_answer(self):
        t = 1_800_000_000.0
        state = fold([prompt('Go', t), tool_use('c1', 'Bash', {'command': 'sleep 100'}, t + 1),
                      prompt('[Request interrupted by user for tool use]', t + 5)])
        self.assertEqual(agents_live.activity(state, {}, t + 6)[0], 'waiting')
        asking = fold([prompt('Plan it', t), tool_use('c1', 'AskUserQuestion', {'questions': []}, t + 2)])
        status, doing = agents_live.activity(asking, {}, t + 500)
        self.assertEqual((status, doing['label'], doing['rule']), ('needs_answer', 'Asks you to choose', 'choice'))


class NeedsAnswerTests(unittest.TestCase):
    """When a session needs the person's answer, by ADR 0246's rules."""

    def said(self, text, at):
        return claude('assistant', at, id='m9', model='claude-opus-5-5', stop_reason='end_turn',
                      usage={'input_tokens': 1, 'output_tokens': 1}, content=[{'type': 'text', 'text': text}])

    def test_a_pending_choice_question_shows_the_question_and_its_options(self):
        t = 1_800_000_000.0
        state = fold([prompt('Plan it', t), tool_use('c1', 'AskUserQuestion', {'questions': [
            {'question': 'Which database should it use?', 'header': 'Database',
             'options': [{'label': 'Postgres', 'description': 'x'}, {'label': 'SQLite', 'description': 'y'}]},
            {'question': 'And the cache?', 'options': []}]}, t + 2)])
        status, doing = agents_live.activity(state, {}, t + 3)
        self.assertEqual((status, doing['rule'], doing['hint']), ('needs_answer', 'choice', 'Answer it in its terminal'))
        self.assertEqual(doing['question'], 'Which database should it use? (and 1 more)')
        self.assertEqual(doing['options'], ['Postgres', 'SQLite'])
        plan = fold([prompt('Plan it', t), tool_use('c2', 'ExitPlanMode', {'plan': '1. Do it'}, t + 2)])
        self.assertEqual(agents_live.activity(plan, {}, t + 3)[1]['question'], 'Approve its plan?')

    def test_a_turn_that_ends_on_a_question_needs_your_answer_until_you_answer(self):
        t = 1_800_000_000.0
        state = fold([prompt('Fix it', t), self.said('Fixed the rounding.\n\nShould I also update the docs?', t + 5)])
        status, doing = agents_live.activity(state, {}, t + 3600)  # still asked, an hour later
        self.assertEqual((status, doing['rule'], doing['question'], doing['since']),
                         ('needs_answer', 'question', 'Should I also update the docs?', t + 5))
        state.feed(prompt('Yes please', t + 4000))
        self.assertEqual(agents_live.activity(state, {}, t + 4001)[0], 'working')
        state.feed(answer(t + 4010))
        self.assertEqual(agents_live.activity(state, {}, t + 4011)[0], 'waiting')

    def test_only_a_message_that_ends_by_asking_counts(self):
        cases = {
            'Done. Tests pass.': None,
            'Is this right? I went ahead anyway.': None,
            'I changed two files. Want me to push it?': 'Want me to push it?',
            '**Shall I merge it?**': 'Shall I merge it?',
            'Options:\n- A\n- B\n\nWhich one do you prefer? ': 'Which one do you prefer?',
            f'Use token {GITHUB_TOKEN}?': None,
        }
        for text, question in cases.items():
            with self.subTest(text=text):
                found = lt.ending_question(text)
                if text.startswith('Use token'):
                    self.assertNotIn(GITHUB_TOKEN, found)
                else:
                    self.assertEqual(found, question)

    def test_a_call_that_usually_needs_approval_may_be_waiting_for_permission(self):
        t = 1_800_000_000.0
        state = fold([prompt('Go', t), tool_use('c1', 'Edit', {'file_path': 'shop/cart.py'}, t + 1)])
        self.assertEqual(agents_live.activity(state, {}, t + 30)[0], 'working')
        status, doing = agents_live.activity(state, {}, t + 1 + lt_long())
        self.assertEqual((status, doing['rule'], doing['hint']),
                         ('needs_answer', 'permission', 'May be waiting for your permission in its terminal'))
        self.assertIn('cart.py', doing['question'])
        reading = fold([prompt('Go', t), tool_use('c1', 'Read', {'file_path': 'a.py'}, t + 1)])
        status, doing = agents_live.activity(reading, {}, t + 1 + lt_long())
        self.assertEqual((status, doing['long']), ('working', True))

    def test_codex_asks_by_request_user_input_and_by_its_last_message(self):
        t = 1_800_000_000.0
        state = fold([
            codex('event_msg', t, sub='task_started'),
            codex('response_item', t + 1, {'call_id': 'q1', 'name': 'request_user_input', 'arguments': json.dumps(
                {'questions': [{'question': 'Run the migration now?', 'options': [{'label': 'Yes'}, {'label': 'Later'}]}]})},
                  'function_call'),
        ], client='codex')
        status, doing = agents_live.activity(state, {}, t + 2)
        self.assertEqual((status, doing['question'], doing['options']), ('needs_answer', 'Run the migration now?', ['Yes', 'Later']))
        state.feed(codex('response_item', t + 3, {'call_id': 'q1', 'output': 'Yes'}, 'function_call_output'))
        state.feed(codex('event_msg', t + 4, {'message': 'Migrated. Should I drop the old table?'}, 'agent_message'))
        state.feed(codex('event_msg', t + 5, sub='task_complete'))
        status, doing = agents_live.activity(state, {}, t + 6)
        self.assertEqual((status, doing['question']), ('needs_answer', 'Should I drop the old table?'))
        state.feed(codex('event_msg', t + 7, sub='task_started'))
        self.assertEqual(agents_live.activity(state, {}, t + 8)[0], 'working')

def lt_long():
    return agents_live.LONG_TOOL + 1


class CursorStateTests(unittest.TestCase):
    """Cursor writes a step once its tools have run, with no time, result,
    model or usage (ADR 0262)."""

    def test_its_prompt_time_parses_to_the_minute_with_its_offset(self):
        from datetime import datetime, timezone
        utc = lambda *parts: datetime(*parts, tzinfo=timezone.utc).timestamp()  # noqa: E731
        self.assertEqual(lt.prompt_time('<timestamp>Sunday, Nov 29, 2026, 8:47 AM (UTC+2)</timestamp>'), utc(2026, 11, 29, 6, 47))
        self.assertEqual(lt.prompt_time('<timestamp>Sunday, Nov 29, 2026, 12:05 AM (UTC-5:30)</timestamp>'), utc(2026, 11, 29, 5, 35))
        self.assertEqual(lt.prompt_time('<timestamp>Monday, Jan 5, 2026, 12:30 PM (UTC)</timestamp>'), utc(2026, 1, 5, 12, 30))
        for text in (None, '', 'no time here', '<timestamp>Someday, Foo 40, 2026, 8:47 AM (UTC+2)</timestamp>'):
            self.assertIsNone(lt.prompt_time(text))

    def test_a_prompt_starts_a_turn_its_steps_are_finished_when_read_and_turn_ended_waits(self):
        t = 1_800_000_000.0
        state = fold([cursor_prompt('Run it', t)], 'cursor', read_at=t + 20)
        self.assertTrue(state.turn_running)
        self.assertEqual(state.turn_changed, t - t % 60)  # its <timestamp>, to the minute
        self.assertEqual(state.last_at, t + 20)  # no time of its own: when it was read
        session = {'started_at': t - 60}
        self.assertEqual(agents_live.activity(state, session, t + 25)[1]['label'], 'Thinking')
        state.feed(cursor_step(('Shell', {'command': 'sleep 20; echo finished', 'block_until_ms': 25000}), text='Running it.'), t + 41)
        self.assertEqual(state.pending, {})  # written once it ran: never in flight
        state.feed(cursor_step(('Read', {'path': '/w/notes.txt'}), ('Grep', {'path': '/w', 'pattern': 'beta'})), t + 43)
        status, doing = agents_live.activity(state, session, t + 44)
        self.assertEqual((status, doing['label'], doing['since']), ('working', 'Thinking', t + 43))
        self.assertEqual([(a['label'], a['detail'], a['running'], a['at']) for a in state.actions(t + 44)],
                         [('Reading code', 'beta', False, t + 43), ('Reading code', '/w/notes.txt', False, t + 43),
                          ('Running', 'sleep 20; echo finished', False, t + 41)])
        state.feed(cursor_step(text='DONE'), t + 44)
        state.feed(CURSOR_END, t + 44)
        self.assertFalse(state.turn_running)
        self.assertEqual(agents_live.activity(state, session, t + 60)[:2][0], 'waiting')
        self.assertEqual(agents_live.activity(state, session, t + 60)[1]['since'], t + 44)
        self.assertEqual(agents_live.activity(state, session, t + 44 + 16 * 60)[0], 'idle')
        self.assertIsNone(state.model)

    def test_a_turn_that_ends_on_a_question_needs_your_answer(self):
        t = 1_800_000_000.0
        state = fold([cursor_prompt('Go', t), cursor_step(text='Shall I push it?'), CURSOR_END], 'cursor', read_at=t + 5)
        status, doing = agents_live.activity(state, {'started_at': t}, t + 10)
        self.assertEqual((status, doing['question']), ('needs_answer', 'Shall I push it?'))

    def test_cursor_mcp_calls_read_as_the_servers_tools(self):
        # As a real run wrote them: discovery, then CallDynamicTool with the server, tool and arguments.
        t = 1_800_000_000.0
        call = lambda namespace, tool, arguments: ('CallDynamicTool', {'namespace': namespace, 'toolName': tool,  # noqa: E731
                                                                       'mcpDetails': {'description': 'x'}, 'arguments': arguments})
        state = fold([cursor_prompt('Go', t), cursor_step(('GetDynamicTools', {'namespace': 'imprint'})),
                      cursor_step(call('imprint', 'search', {'query': 'auth'}), call('imprint', 'task_edit', {'action': 'claim'}),
                                  call('github', 'list_prs', {}))], 'cursor', read_at=t + 9)
        self.assertEqual([(a['label'], a['detail']) for a in state.actions(t + 10)],
                         [('Using github', 'list_prs'), ('Updating the Board', 'task_edit'), ('Searching Istaryo Imprint', 'search')])
        self.assertEqual(lt.classify('GetDynamicTools', {'namespace': 'imprint'})['label'], 'Loading tools')

    def test_cursor_tools_get_the_existing_labels(self):
        self.assertEqual(lt.classify('Shell', {'command': 'pytest -q'})['label'], 'Testing')
        self.assertEqual(lt.classify('Read', {'path': '/w/a.py'})['kind'], 'reading')
        self.assertEqual(lt.classify('StrReplace', {'path': '/w/a.py'})['label'], 'Editing a.py')


class CodexStateTests(unittest.TestCase):
    def test_codex_turns_tokens_window_and_rate_limit(self):
        t = 1_800_000_000.0
        state = fold([
            codex('session_meta', t, {'cwd': '/repo', 'timestamp': iso(t)}),
            codex('event_msg', t + 1, sub='task_started'),
            codex('turn_context', t + 1, {'model': 'gpt-6.2-sol', 'cwd': '/repo'}),
            codex('response_item', t + 2, {'call_id': 'k1', 'name': 'exec', 'input': 'await tools.shell({command:["pytest"]})'},
                  'custom_tool_call'),
            token_count(t + 3, 1000, 800, 40, 900),
        ], client='codex')
        self.assertEqual(agents_live.activity(state, {}, t + 4)[1]['kind'], 'testing')
        state.feed(codex('response_item', t + 5, {'call_id': 'k1', 'output': 'ok'}, 'custom_tool_call_output'))
        state.feed(token_count(t + 6, 1500, 1200, 70, 1400))
        state.feed(codex('event_msg', t + 7, sub='task_complete'))
        self.assertEqual(agents_live.activity(state, {}, t + 8)[0], 'waiting')
        tokens = state.tokens()
        self.assertEqual((tokens['new_input'], tokens['cached_input'], tokens['output']), (300, 1200, 70))
        self.assertEqual((tokens['context'], tokens['window']), (1400, 475000))
        self.assertEqual(tokens['rate_limit']['used_percent'], 12.0)
        self.assertEqual(state.model, 'gpt-6.2-sol')
        self.assertEqual(state.day_tokens(time.strftime('%Y-%m-%d', time.localtime(t))),
                         {'new_input': 300, 'cached_input': 1200, 'output': 70})


class TailTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 't.jsonl'
        lt.forget()
        self.addCleanup(lt.forget)

    def write(self, text, mode='a'):
        with open(self.path, mode, encoding='utf-8') as handle:
            handle.write(text)

    def test_only_new_bytes_are_read_and_a_line_still_being_written_waits(self):
        t = 1_800_000_000.0
        self.write(json.dumps(prompt('Go', t)) + '\n', 'w')
        state = lt.read(str(self.path), 'claude')
        self.assertTrue(state.turn_running)
        line = json.dumps(tool_use('c1', 'Edit', {'file_path': 'x.py'}, t + 1))
        self.write(line[:40])  # the client is still writing it
        with patch.object(lt.State, 'feed', wraps=state.feed) as feed:
            lt.read(str(self.path), 'claude')
            feed.assert_not_called()
            self.write(line[40:] + '\n')
            lt.read(str(self.path), 'claude')
            self.assertEqual(feed.call_count, 1)
        self.assertEqual(list(state.pending.values())[0]['label'], 'Editing x.py')

    def test_a_cursor_line_still_being_written_waits_and_records_take_the_files_last_write(self):
        t = float(int(time.time()) - 600)
        line = json.dumps(cursor_prompt('Go', t))
        self.write(line[:30], 'w')
        state = lt.read(str(self.path), 'cursor')
        self.assertFalse(state.turn_running)
        self.write(line[30:] + '\n')
        os.utime(self.path, (t + 30, t + 30))
        state = lt.read(str(self.path), 'cursor')
        self.assertEqual((state.turn_running, state.last_at), (True, t + 30))

    def test_a_file_that_shrank_is_read_again_from_its_start(self):
        t = 1_800_000_000.0
        self.write(json.dumps(prompt('Go', t)) + '\n' + json.dumps(answer(t + 1)) + '\n', 'w')
        self.assertFalse(lt.read(str(self.path), 'claude').turn_running)
        self.write(json.dumps(prompt('Again', t + 2)) + '\n', 'w')
        state = lt.read(str(self.path), 'claude')
        self.assertTrue(state.turn_running)
        self.assertEqual(state.tokens()['output'], 0)

    def test_a_large_file_is_first_read_from_near_its_end_and_says_so(self):
        t = 1_800_000_000.0
        filler = json.dumps(prompt('x' * 200, t)) + '\n'
        self.write(filler * 50 + json.dumps(answer(t + 1)) + '\n', 'w')
        with patch.object(lt, 'INITIAL_BYTES', 1000):
            state = lt.read(str(self.path), 'claude')
        self.assertTrue(state.tokens()['partial'])
        self.assertEqual(state.tokens()['output'], 30)


class LiveCase(unittest.TestCase):
    """A data folder, a home with transcripts and the Board."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.data, self.home = root / 'data', root / 'home'
        self.data.mkdir()
        self.home.mkdir()
        for patcher in (patch.dict(os.environ, {'IMPRINT_DATA_DIR': str(self.data), 'IMPRINT_WORKSPACE': ''}),
                        patch.object(agents_live.Path, 'home', return_value=self.home),
                        patch.object(tasks.actors, '_device', return_value='device-a'),
                        patch.object(aa, '_session_id', None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop('CLAUDE_CONFIG_DIR', None)
        aa.close()
        self.addCleanup(aa.close)
        lt.forget()
        self.addCleanup(lt.forget)
        for cache in (agents_live._found, agents_live._cursor_owners, agents_live._looked, agents_live._firsts, agents_live._projects):
            cache.clear()

    def session(self, client, directory, board=None, name=None, started=None, *, workspace='default'):
        aa._session_id = None
        sid = aa.start_session(directory, workspace)
        aa.name_client(client, '1.0')
        if board:
            aa.set_board(board, name)
        if started is not None:
            aa._write('UPDATE agent_sessions SET started_at = ? WHERE id = ?', (started, sid))
        aa._session_id = None
        return sid

    def transcript(self, path: Path, records):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(''.join(json.dumps(r) + '\n' for r in records), encoding='utf-8')
        return path

    def cursor_transcript(self, folder_name, conversation, records):
        return self.transcript(self.home / '.cursor' / 'projects' / folder_name / 'agent-transcripts' / conversation
                               / f'{conversation}.jsonl', records)

    def cursor_start(self, conversation, folder, at, path=None):
        """The hook's record of a Cursor conversation's sessionStart (no path yet), or of its stop."""
        from imprint import hook_entry
        hook_entry.remember_transcript({'session_id': conversation, 'conversation_id': conversation, 'cursor_version': '2026.11.22',
                                        'hook_event_name': 'stop' if path else 'sessionStart', 'workspace_roots': [folder],
                                        'transcript_path': str(path) if path else None})
        aa._write('UPDATE agent_transcripts SET recorded_at = ? WHERE conversation = ?', (at, conversation))

    def end(self, sid, at):
        aa._write('UPDATE agent_sessions SET ended_at = ?, last_seen = ? WHERE id = ?', (at, at, sid))



class LiveTests(LiveCase):
    def test_a_claude_code_session_shows_its_task_activity_and_tokens(self):
        now = time.time()
        folder = '/home/alex/code/shop'
        self.session('claude-code', folder, board='conversation:c0nv1', name='grimforge')
        made = tasks.create('Fix the total', project='shop', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(made['id'], actor=tasks.agent('conversation:c0nv1', name='grimforge', client='claude-code'),
                    workspace='default')
        tasks.checkpoint(made['id'], 'Half way.', next_step='Run the tests',
                         actor=tasks.agent('conversation:c0nv1', name='grimforge', client='claude-code'), workspace='default')
        self.transcript(self.home / '.claude' / 'projects' / '-home-alex-code-shop' / 'c0nv1.jsonl',
                        [prompt('Fix it', now - 30), tool_use('c1', 'Bash', {'command': 'pytest -q'}, now - 10)])
        with patch.object(agents_live, '_runs', return_value=[]):
            report = agents_live.live(now)
        [agent] = report['agents']
        self.assertEqual((agent['name'], agent['client'], agent['project'], agent['model']),
                         ('grimforge', 'claude-code', 'shop', 'claude-opus-5-5'))
        self.assertEqual((agent['state'], agent['activity']['label']), ('working', 'Testing'))
        self.assertEqual((agent['task']['id'], agent['task']['role'], agent['task']['next']), (made['id'], 'working', 'Run the tests'))
        self.assertEqual(agent['tokens']['context'], 1103)
        self.assertEqual(report['counts'], {'needs_answer': 0, 'waiting': 0, 'working': 1, 'idle': 0, 'others': 0})
        self.assertEqual(report['today'][0]['client'], 'claude-code')

    def background_subagent(self, now, *records):
        """A session whose subagent in the background asked to run the tests, up
        to when the hook's time was up; its transcript, to write what follows."""
        from imprint import permission_prompts
        projects = self.home / '.claude' / 'projects' / '-home-alex-code-shop'
        self.session('claude-code', '/home/alex/code/shop', board='conversation:c0nv1', name='grimforge')
        main = self.transcript(projects / 'c0nv1.jsonl', [prompt('Fix it', now - 90), tool_use('a', 'Agent', {'prompt': 'Test it'}, now - 80),
                                                          result('a', now - 79), *records])
        call = {'command': 'npm test', 'description': 'Run the tests'}
        asking = self.transcript(projects / 'c0nv1' / 'subagents' / 'agent-a1.jsonl',
                                 [prompt('Test it', now - 70), tool_use('b', 'Bash', call, now - 60)])
        with patch.object(permission_prompts, 'BACKGROUND_WAIT_SECONDS', 0.05), patch.dict(os.environ, {'CLAUDE_CODE_ENTRYPOINT': 'cli'}):
            self.assertIsNone(permission_prompts.wait(
                {'session_id': 'c0nv1', 'transcript_path': str(main), 'tool_name': 'Bash', 'tool_input': call, 'agent_id': 'a1'},
                self.data, poll=0.01))
        return asking

    def card(self):
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(time.time())['agents']
            [asks] = agents_live.answer_report(time.time())['agents'] or [None]
        self.assertEqual(asks and asks['question'], agent['question'])  # Needs you lists it as long as Live says it
        return agent

    def test_live_says_that_a_background_subagent_waits_in_the_terminal_until_its_call_has_a_result(self):
        from imprint import permission_prompts
        now = time.time()
        asking = self.background_subagent(now)
        agent = self.card()
        self.assertEqual((agent['state'], agent['question'], agent['prompts']),
                         ('needs_answer', 'A subagent in the background waits in the terminal: Bash: Run the tests', []))
        self.assertEqual((agent['activity']['rule'], agent['activity']['hint']),
                         ('subagent', 'Answer it in its terminal; it stays here until the call has ended'))
        self.assertNotIn('prompt', agent['activity'])  # nothing here can answer it
        with open(asking, 'a', encoding='utf-8') as transcript:
            transcript.write(json.dumps(result('b', time.time())) + '\n')
        self.assertEqual((self.card()['state'], self.card()['question']), ('working', None))
        self.assertEqual(permission_prompts.left_to_terminal(self.data), [])

    def test_a_subagent_is_found_when_its_hook_names_the_transcript_by_another_path(self):
        self.background_subagent(time.time())
        [left] = (self.data / 'prompts').glob('*.terminal.json')  # as a hook in WSL does for a server on Windows
        left.write_text(json.dumps({**json.loads(left.read_text(encoding='utf-8')), 'transcript': '/elsewhere/c0nv1.jsonl'}), encoding='utf-8')
        self.assertEqual(self.card()['activity']['rule'], 'subagent')

    def test_a_question_of_the_main_conversation_comes_before_its_subagents(self):
        now = time.time()
        self.background_subagent(now, tool_use('q', 'AskUserQuestion', {'questions': [{'question': 'Which day?'}]}, now - 70))
        self.assertEqual(self.card()['question'], 'Which day?')

    def test_what_an_earlier_run_of_the_conversation_left_to_its_terminal_is_not_shown(self):
        self.background_subagent(time.time())
        aa._write('UPDATE agent_sessions SET started_at = ?', (time.time() + 1,))
        self.assertEqual(self.card()['question'], None)

    def asking_session(self, conversation, workspace, now):
        sid = self.session('claude-code', '/home/alex/code/shop', board=f'conversation:{conversation}',
                           name='quill', workspace=workspace)
        question = tool_use('c1', 'AskUserQuestion', {'questions': [{'question': 'Which day?'}]}, now - 10)
        self.transcript(self.home / '.claude' / 'projects' / '-home-alex-code-shop' / f'{conversation}.jsonl',
                        [prompt('Go', now - 30), question])
        return sid

    def test_a_session_holding_a_task_on_another_board_keeps_it_off_live_and_needs_you(self):
        from imprint import live_link, needs_you
        now = time.time()
        config.register_workspace('private')
        sid = self.asking_session('shop', 'default', now)
        # Live reads both Boards because another session is pinned to private.
        self.session('claude-code', '/home/alex/code/other', board='conversation:other', workspace='private')
        actor = tasks.agent('conversation:shop', name='quill', client='claude-code')
        made = tasks.create('Private release plan', project='shop', acceptance=['x'], status='ready', workspace='private')
        tasks.claim(made['id'], actor=actor, workspace='private')
        tasks.checkpoint(made['id'], 'Half way.', next_step='Check private dates', actor=actor, workspace='private')

        report = agents_live.live(now)
        answers = agents_live.answer_report(now)
        [answer] = answers['agents']
        self.assertEqual((answer['id'], answer['workspace'], answer['task']), (sid, 'default', None))
        [row] = needs_you._answers('default', answers)
        self.assertEqual((row['kind'], row['task'], row['title']), ('answer', None, 'quill'))
        card = next(a for a in report['agents'] if a['id'] == sid)
        self.assertIsNone(card['task'])
        shared = live_link.shared(report, frozenset({'default'}))
        self.assertEqual([a['id'] for a in shared['agents']], [sid])
        sent = json.dumps(shared)
        answer_row = json.dumps(row)
        for detail in (made['id'], made['title'], 'Check private dates'):
            self.assertNotIn(detail, sent)
            self.assertNotIn(detail, answer_row)

    def test_a_task_disappears_when_its_session_switches_workspace_and_returns_when_it_switches_back(self):
        config.register_workspace('private')
        sid = self.session('claude-code', '/home/alex/code/shop', board='conversation:shop')
        made = tasks.create('Fix the total', project='shop', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(made['id'], actor=tasks.agent('conversation:shop', client='claude-code'), workspace='default')
        [card] = agents_live.live()['agents']
        self.assertEqual(card['task']['id'], made['id'])
        with patch.object(aa, '_session_id', sid):
            aa.record_call('use_workspace', time.time(), 1, ok=True, workspace='private')
            [card] = agents_live.live()['agents']
            self.assertEqual((card['workspace'], card['task']), ('private', None))
            aa.record_call('use_workspace', time.time(), 1, ok=True, workspace='default')
            [card] = agents_live.live()['agents']
            self.assertEqual((card['workspace'], card['task']['id']), ('default', made['id']))

    def test_a_session_holding_tasks_on_two_boards_shows_only_its_own_workspaces_task(self):
        now = time.time()
        config.register_workspace('private')
        # Both sessions hold a Task on both Boards, so neither order of reading them can favour both cards.
        expected = {}
        for pin in ('default', 'private'):
            sid = self.asking_session(pin, pin, now)
            actor = tasks.agent(f'conversation:{pin}', client='claude-code')
            for workspace in ('default', 'private'):
                made = tasks.create(f'{pin} in {workspace}', project='shop', acceptance=['x'], status='ready', workspace=workspace)
                tasks.claim(made['id'], actor=actor, workspace=workspace)
                if workspace == pin:
                    expected[sid] = made['id']
        for report in (agents_live.live(now), agents_live.answer_report(now)):
            self.assertEqual({a['id']: a['task']['id'] for a in report['agents']}, expected)

    def test_a_session_without_a_workspace_shows_no_task_from_the_active_board(self):
        self.session('claude-code', '/home/alex/code/shop', board='conversation:shop', workspace=None)
        made = tasks.create('Fix the total', project='shop', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(made['id'], actor=tasks.agent('conversation:shop', client='claude-code'), workspace='default')
        [card] = agents_live.live()['agents']
        self.assertEqual((card['workspace'], card['task']), (None, None))

    def test_a_dispatched_review_shows_as_reviewing(self):
        now = time.time()
        self.session('claude-code', '/home/alex/code/shop', board='conversation:r3v')
        made = tasks.create('Fix the total', project='shop', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(made['id'], actor=tasks.agent('conversation:r3v', client='claude-code'), workspace='default')
        with patch.object(agents_live, '_runs', return_value=[{'id': 'run1', 'role': 'review', 'conversation': 'r3v', 'session': None}]):
            [agent] = agents_live.live(now)['agents']
        self.assertEqual((agent['task']['role'], agent['dispatched']), ('reviewing', {'run': 'run1', 'role': 'review', 'children': None}))

    def test_sessions_without_a_conversation_id_are_matched_one_to_one_by_start_time(self):
        now = time.time()
        folder = '/home/alex/code/shop'
        early = self.session('claude-code', folder, started=now - 600)
        late = self.session('claude-code', folder, started=now - 300)
        projects = self.home / '.claude' / 'projects' / '-home-alex-code-shop'
        self.transcript(projects / 'aaa.jsonl', [prompt('First', now - 590), answer(now - 580)])
        self.transcript(projects / 'bbb.jsonl', [prompt('Second', now - 280), tool_use('c1', 'Edit', {'file_path': 'a.py'}, now - 5)])
        self.transcript(projects / 'old.jsonl', [prompt('Long ago', now - 9000)])
        with patch.object(agents_live, '_runs', return_value=[]):
            agents = {a['id']: a for a in agents_live.live(now)['agents']}
        self.assertEqual(agents[early]['state'], 'waiting')
        self.assertEqual(agents[late]['activity']['label'], 'Editing a.py')

    def test_claude_codes_configured_profile_holds_its_conversations(self):
        now = time.time()
        folder = '/home/alex/code/shop'
        profile = self.home / 'claude profile'
        self.session('claude-code', folder, board='conversation:c0nv1')
        self.transcript(profile / 'projects' / '-home-alex-code-shop' / 'c0nv1.jsonl',
                        [prompt('Fix it', now - 30), tool_use('c1', 'Bash', {'command': 'pytest -q'}, now - 10)])
        with patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(profile)}), \
                patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(now)['agents']
            wsl = agents_live._claude_projects('\\\\wsl.localhost\\Ubuntu\\home\\alex')
        self.assertEqual((agent['state'], agent['activity']['label']), ('working', 'Testing'))
        self.assertEqual(wsl, '\\\\wsl.localhost\\Ubuntu\\home\\alex\\.claude\\projects')

    def test_a_codex_session_uses_the_path_its_hook_recorded(self):
        now = time.time()
        folder = '/home/alex/code/shop'
        self.session('codex-mcp-client', folder, started=now - 100)
        rollout = self.transcript(self.data.parent / 'elsewhere' / 'rollout.jsonl', [
            codex('session_meta', now - 95, {'cwd': folder, 'timestamp': iso(now - 95)}),
            codex('event_msg', now - 90, sub='task_started'), token_count(now - 50, 500, 400, 20, 450)])
        aa.record_transcript('019a-codex', 'codex', folder, str(rollout))
        aa._write('UPDATE agent_transcripts SET recorded_at = ?', (now - 98,))
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(now)['agents']
        self.assertEqual((agent['client'], agent['state'], agent['tokens']['window']), ('codex', 'working', 475000))

    def test_a_session_without_a_transcript_shows_its_recent_imprint_call_then_idles(self):
        now = time.time()
        sid = self.session('cursor-vscode', '/home/alex/code/shop')
        aa._write('INSERT INTO agent_calls (session_id, tool, started_at, duration_ms, ok) VALUES (?, ?, ?, ?, ?)',
                  (sid, 'search', now - 10, 5, 1))
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(now)['agents']
            self.assertEqual((agent['state'], agent['activity']['label'], agent['transcript']), ('working', 'Searching Istaryo Imprint', False))
            [agent] = agents_live.live(now + 600)['agents']
        self.assertEqual(agent['state'], 'idle')

    def test_cursor_sessions_are_matched_one_to_one_through_their_hooks_sessionstart(self):
        from imprint import hook_entry
        now = float(int(time.time()))
        folder = '/home/alex/code/shop'
        early = self.session('Cursor', folder, started=now - 400)
        late = self.session('Cursor', folder, started=now - 120)
        for conversation, at in (('c-early', now - 401), ('c-late', now - 121)):
            hook_entry.remember_transcript({'session_id': conversation, 'conversation_id': conversation, 'cursor_version': '2026.11.22',
                                            'hook_event_name': 'sessionStart', 'workspace_roots': [folder], 'transcript_path': None})
            aa._write('UPDATE agent_transcripts SET recorded_at = ? WHERE conversation = ?', (at, conversation))
        late_path = self.cursor_transcript('home-alex-code-shop', 'c-late', [cursor_prompt('Go', now - 60)])
        os.utime(late_path, (now - 50, now - 50))
        with patch.object(agents_live, '_runs', return_value=[]):
            agents = {a['id']: a for a in agents_live.live(now)['agents']}
        self.assertEqual((agents[early]['transcript'], agents[early]['state']), (False, 'idle'))  # no turn yet
        self.assertEqual((agents[late]['client'], agents[late]['transcript'], agents[late]['state'], agents[late]['activity']['label']),
                         ('cursor', True, 'working', 'Thinking'))
        early_path = self.cursor_transcript('home-alex-code-shop', 'c-early', [cursor_prompt('Go', now - 30), cursor_step(text='Done.'), CURSOR_END])
        os.utime(early_path, (now - 20, now - 20))
        agents_live._looked.clear()
        with patch.object(agents_live, '_runs', return_value=[]):
            report = agents_live.live(now)
            found = agents_live.waiting(now)
        agents = {a['id']: a for a in report['agents']}
        self.assertEqual((agents[early]['state'], agents[early]['activity']['since']), ('waiting', now - 20))
        self.assertEqual((agents[early]['model'], agents[early]['tokens'], report['today']), (None, None, []))
        self.assertEqual(agents_live._found, {early: str(early_path), late: str(late_path)})
        self.assertEqual([(a['id'], a['client']) for a in found['agents']], [(early, 'cursor')])
        self.assertEqual(agents_live.transcript_for(early), (str(early_path), 'cursor'))  # its conversation panel (ADR 0276)

    def test_an_earlier_cursor_session_that_prompts_after_a_later_one_started_keeps_its_own_transcript(self):
        # The review's case: A's first prompt comes as B starts, B's transcript is not written yet.
        now = float(int(time.time()))
        folder = '/home/alex/code/shop'
        t = now - 600
        t -= (t + 120) % 60  # A's prompt, to the minute, falls on B's start
        a = self.session('Cursor', folder, started=t)
        b = self.session('Cursor', folder, started=t + 120)
        self.cursor_start('c-a', folder, t + 5)
        self.cursor_start('c-b', folder, t + 119)
        a_path = self.cursor_transcript('home-alex-code-shop', 'c-a', [cursor_prompt('A first', t + 120)])
        os.utime(a_path, (t + 125, t + 125))
        with patch.object(agents_live, '_runs', return_value=[]):
            agents = {x['id']: x for x in agents_live.live(now)['agents']}
        self.assertEqual(agents_live._found, {a: str(a_path)})
        self.assertEqual((agents[a]['transcript'], agents[b]['transcript']), (True, False))
        b_path = self.cursor_transcript('home-alex-code-shop', 'c-b', [cursor_prompt('B first', t + 200), cursor_step(text='ok'), CURSOR_END])
        os.utime(b_path, (t + 210, t + 210))
        self.cursor_start('c-b', folder, t + 119, path=b_path)  # its stop names the path
        agents_live._looked.clear()
        with patch.object(agents_live, '_runs', return_value=[]):
            agents_live.live(now)
        self.assertEqual(agents_live._found, {a: str(a_path), b: str(b_path)})

    def test_a_new_cursor_session_never_takes_an_ended_ones_record_and_gets_its_own_from_its_hook(self):
        # The review's case (T-4mwga): A ended, B's server started in the same folder, and Live polled before B's sessionStart.
        now = float(int(time.time()))
        folder = '/home/alex/code/shop'
        a = self.session('Cursor', folder, started=now - 150)
        self.cursor_start('c-a', folder, now - 149)
        a_path = self.cursor_transcript('home-alex-code-shop', 'c-a', [cursor_prompt('A', now - 140), cursor_step(text='ok'), CURSOR_END])
        os.utime(a_path, (now - 130, now - 130))
        self.cursor_start('c-a', folder, now - 149, path=a_path)
        with patch.object(agents_live, '_runs', return_value=[]):
            self.assertTrue(agents_live.live(now - 60)['agents'][0]['transcript'])
            self.end(a, now - 20)
            b = self.session('Cursor', folder, started=now - 5)  # B's MCP handshake, before its hook ran
            [agent] = agents_live.live(now)['agents']
            self.assertEqual((agent['id'], agent['transcript']), (b, False))  # A's record stays A's
            self.cursor_start('c-b', folder, now - 4)  # B's sessionStart
            self.assertFalse(agents_live.live(now + 1)['agents'][0]['transcript'])  # not written yet
            b_path = self.cursor_transcript('home-alex-code-shop', 'c-b', [cursor_prompt('B', now), cursor_step(text='ok'), CURSOR_END])
            os.utime(b_path, (now + 5, now + 5))
            self.cursor_start('c-b', folder, now - 4, path=b_path)  # its stop names it
            [agent] = agents_live.live(now + 10)['agents']
        self.assertEqual((agent['id'], agent['transcript'], agent['state']), (b, True, 'waiting'))
        self.assertEqual(agents_live._found[b], str(b_path))

    def test_a_cursor_card_matched_through_another_runs_record_switches_to_its_own_once_its_hook_runs(self):
        # Before B's own record, the only record near its start is a Cursor run's without Imprint's server.
        now = float(int(time.time()))
        folder = '/home/alex/code/shop'
        b = self.session('Cursor', folder, started=now - 60)
        theirs = self.cursor_transcript('home-alex-code-shop', 'c-theirs', [cursor_prompt('Theirs', now - 110)])
        self.cursor_start('c-theirs', folder, now - 120, path=theirs)
        with patch.object(agents_live, '_runs', return_value=[]):
            agents_live.live(now)
            self.assertEqual(agents_live._found, {b: str(theirs)})  # inferred, so provisional
            mine = self.cursor_transcript('home-alex-code-shop', 'c-b', [cursor_prompt('Mine', now - 30)])
            self.cursor_start('c-b', folder, now - 59, path=mine)
            agents_live.live(now)
        self.assertEqual(agents_live._found, {b: str(mine)})

    def test_a_new_cursor_handshake_cannot_take_a_late_hook_already_paired_in_live(self):
        now = time.time()
        folder = '/home/alex/code/shop'
        a = self.session('Cursor', folder, started=now - 160)
        a_path = self.cursor_transcript('home-alex-code-shop', 'c-a', [cursor_prompt('A', now - 130)])
        self.cursor_start('c-a', folder, now - 130, path=a_path)
        with patch.object(agents_live, '_runs', return_value=[]):
            self.assertTrue(agents_live.live(now - 126)['agents'][0]['transcript'])
            b = self.session('Cursor', folder, started=now - 125)
            agents = {s['id']: s for s in agents_live.live(now)['agents']}
        self.assertEqual((agents[a]['transcript'], agents[b]['transcript']), (True, False))
        self.assertEqual(agents_live._found, {a: str(a_path)})

    def test_cursor_matching_includes_an_ended_session_from_before_midnight(self):
        midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        folder = '/home/alex/code/shop'
        a = self.session('Cursor', folder, started=midnight - 150)
        a_path = self.cursor_transcript('home-alex-code-shop', 'c-a', [cursor_prompt('A', midnight - 140)])
        self.cursor_start('c-a', folder, midnight - 149, path=a_path)
        self.end(a, midnight - 20)
        b = self.session('Cursor', folder, started=midnight + 5)
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(midnight + 6)['agents']
        self.assertEqual((agent['id'], agent['transcript']), (b, False))
        self.assertEqual(agents_live._found, {a: str(a_path)})

    def test_a_cursor_card_inferred_by_first_prompt_lets_it_go_once_its_own_record_arrives(self):
        now = float(int(time.time()))
        folder = '/home/alex/code/shop'
        b = self.session('Cursor', folder, started=now - 60)
        other = self.cursor_transcript('home-alex-code-shop', 'c-other', [cursor_prompt('Theirs', now - 50)])  # no record
        with patch.object(agents_live, '_runs', return_value=[]):
            agents_live.live(now)
            self.assertEqual(agents_live._found, {b: str(other)})
            self.cursor_start('c-b', folder, now - 59)  # B's sessionStart: its own transcript is not written yet
            [agent] = agents_live.live(now)['agents']
            self.assertEqual((agent['transcript'], agents_live._found), (False, {}))
            mine = self.cursor_transcript('home-alex-code-shop', 'c-b', [cursor_prompt('Mine', now - 20)])
            self.cursor_start('c-b', folder, now - 59, path=mine)
            agents_live.live(now)
        self.assertEqual(agents_live._found, {b: str(mine)})

    def test_a_cursor_session_without_a_hook_record_leaves_the_conversations_the_hook_recorded(self):
        now = float(int(time.time()))
        folder = '/home/alex/code/shop'
        sid = self.session('Cursor', folder, started=now - 300)
        self.cursor_start('c-other', folder, now - 3600)  # another Cursor run in the folder, without Imprint's server
        other = self.cursor_transcript('home-alex-code-shop', 'c-other', [cursor_prompt('Theirs', now - 290)])
        os.utime(other, (now - 280, now - 280))
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(now)['agents']
        self.assertEqual((agent['transcript'], agents_live._found), (False, {}))
        mine = self.cursor_transcript('home-alex-code-shop', 'c-mine', [cursor_prompt('Mine', now - 200)])
        os.utime(mine, (now - 190, now - 190))
        agents_live._looked.clear()
        with patch.object(agents_live, '_runs', return_value=[]):
            agents_live.live(now)
        self.assertEqual(agents_live._found, {sid: str(mine)})

    def test_the_process_cursor_starts_only_to_list_tools_takes_no_transcript(self):
        # A real run: Cursor started its Imprint server for 0.2 s, then again for the session.
        now = float(int(time.time()))
        folder = '/home/alex/code/shop'
        t = now - 300
        t -= t % 60  # the first prompt, to the minute, falls on the probe's start
        probe = self.session('Cursor', folder, started=t + 1)
        aa._write('UPDATE agent_sessions SET ended_at = ?, last_seen = ? WHERE id = ?', (t + 1.2, t + 1.1, probe))
        sid = self.session('Cursor', folder, started=t + 9)
        path = self.cursor_transcript('home-alex-code-shop', 'c-mine', [cursor_prompt('Mine', t + 30)])
        os.utime(path, (t + 40, t + 40))
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(now)['agents']
        self.assertEqual((agent['id'], agent['transcript'], agents_live._found), (sid, True, {sid: str(path)}))
        self.assertIsNone(agents_live._resolve([dict(aa.connected_sessions(seen_since=0)[-1], board_session=f'process:{probe}')],
                                               {}, [], now).get(probe))  # nor in History

    def test_a_cursor_first_prompt_still_being_written_is_read_again_once_whole(self):
        now = float(int(time.time()))
        sid = self.session('Cursor', '/home/alex/code/shop', started=now - 300)
        path = self.home / '.cursor' / 'projects' / 'home-alex-code-shop' / 'agent-transcripts' / 'c-mine' / 'c-mine.jsonl'
        path.parent.mkdir(parents=True)
        line = json.dumps(cursor_prompt('Mine', now - 240))
        path.write_text(line[:40], encoding='utf-8')
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(now)['agents']
        self.assertEqual((agent['transcript'], agents_live._cursor_first(str(path))), (False, None))
        path.write_text(line + '\n', encoding='utf-8')
        agents_live._looked.clear()
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(now)['agents']
        self.assertEqual((agent['transcript'], agents_live._found), (True, {sid: str(path)}))
        self.assertEqual(agents_live._cursor_first(str(path)), (now - 240) - (now - 240) % 60)

    def test_a_cursor_session_without_a_hook_record_takes_its_folders_transcript_by_first_prompt(self):
        now = float(int(time.time()))
        sid = self.session('Cursor', '/home/alex/code/shop', started=now - 900)
        self.cursor_transcript('home-alex-code-shop', 'c-before', [cursor_prompt('Older', now - 4000), cursor_step(text='x'), CURSOR_END])
        path = self.cursor_transcript('home-alex-code-shop', 'c-mine', [cursor_prompt('Mine', now - 600),
                                                                         cursor_step(('Shell', {'command': 'make'}))])
        os.utime(path, (now - 5, now - 5))
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(now)['agents']
        self.assertEqual(agents_live._found[sid], str(path))  # the folder's transcript begun after it, nearest its start
        self.assertEqual((agent['state'], agent['activity']['label'], agent['actions'][0]['label']), ('working', 'Thinking', 'Building'))

    def test_a_resumed_cursor_conversation_shows_no_time_before_its_session(self):
        now = float(int(time.time()))
        sid = self.session('Cursor', '/home/alex/code/shop', started=now - 100)
        aa.record_transcript('c-old', 'cursor', '/home/alex/code/shop', '')
        aa._write('UPDATE agent_transcripts SET recorded_at = ?', (now - 95,))
        path = self.cursor_transcript('home-alex-code-shop', 'c-old', [cursor_prompt('Long ago', now - 7200), cursor_step(text='ok'), CURSOR_END])
        os.utime(path, (now - 7000, now - 7000))
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(now)['agents']
        self.assertEqual(agents_live._found[sid], str(path))
        self.assertEqual((agent['state'], agent['activity']['since']), ('idle', now - 100))  # ended long before

    def host_conversation(self, conversation, folder, records, *, recorded, written):
        """A conversation of Cursor's agent host: the hook records it in its own folder, and its transcript."""
        from imprint.transcripts import folder_name
        self.cursor_start(conversation, folder, recorded)
        path = self.cursor_transcript(folder_name(folder), conversation, records)
        os.utime(path, (written, written))
        return path

    def test_an_agent_hosts_one_server_shows_each_conversation_under_way_in_its_own_folder(self):
        # Cursor 3 runs every agent in its agent host (grok-agents), whose one Istaryo server runs in the host's own folder.
        now = float(int(time.time()))
        host = self.session('Cursor', str(self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd'), started=now - 600)
        shop = self.host_conversation('c-shop', '/home/alex/code/shop', [cursor_prompt('Go', now - 60), cursor_step(('Shell', {'command': 'ls'}))],
                                      recorded=now - 500, written=now - 10)
        api = self.host_conversation('c-api', '/home/alex/code/api', [cursor_prompt('Go', now - 200), cursor_step(text='Done.'), CURSOR_END],
                                     recorded=now - 400, written=now - 120)
        self.host_conversation('c-old', '/home/alex/code/old', [cursor_prompt('Go', now - 7200), cursor_step(text='Done.'), CURSOR_END],
                               recorded=now - 7300, written=now - 3 * 3600)
        with patch.object(agents_live, '_runs', return_value=[]):
            agents = {a['id']: a for a in agents_live.live(now)['agents']}
        further = f'{host}~c-api'
        self.assertEqual(set(agents), {host, further})  # c-old was over before the host started
        main = agents[host]  # the server's own card shows the conversation at work
        self.assertEqual((main['client'], main['directory'], main['project'], main['state'], main['activity']['label'], main['transcript']),
                         ('cursor', '/home/alex/code/shop', 'shop', 'working', 'Thinking', True))
        other = agents[further]
        self.assertEqual((other['directory'], other['project'], other['state'], other['board_session']),
                         ('/home/alex/code/api', 'api', 'waiting', 'conversation:c-api'))
        self.assertNotIn('served_by', other)  # a message names its conversation (ADR 0551)
        # Its hooks have named no conversation: a message to the server's process could reach either.
        self.assertEqual((main['board_session'], main['served_by']), (f'process:{host}', host))
        self.assertEqual((agents_live.host_board(host), agents_live.host_board(further)), (f'process:{host}', 'conversation:c-api'))
        self.assertEqual(agents_live.transcript_for(host), (str(shop), 'cursor'))
        self.assertEqual(agents_live.transcript_for(further), (str(api), 'cursor'))  # its conversation panel

    def test_once_its_hooks_name_conversations_each_card_of_a_host_goes_by_its_own(self):
        from imprint import workspace_policy
        now = float(int(time.time()))
        api = self.home.parent / 'code' / 'api'
        api.mkdir(parents=True)
        workspace_policy.use_workspace('default', str(api))  # the card shows a Task of its own workspace's Board
        # The hook named c-api to the server last, while c-shop is the one at work.
        host = self.session('Cursor', str(self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd'), board='conversation:c-api',
                            started=now - 600)
        self.host_conversation('c-shop', '/home/alex/code/shop', [cursor_prompt('Go', now - 60), cursor_step(('Shell', {'command': 'ls'}))],
                               recorded=now - 500, written=now - 10)
        self.host_conversation('c-api', str(api), [cursor_prompt('Go', now - 200), cursor_step(text='Done.'), CURSOR_END],
                               recorded=now - 400, written=now - 120)
        made = tasks.create('Fix the API', project='api', acceptance=['x'], status='ready', workspace='default')
        tasks.choose_name('conversation:c-api', 'quill', client='cursor', workspace='default')
        tasks.claim(made['id'], actor=tasks.agent('conversation:c-api', name='quill', client='cursor'), workspace='default')
        with patch.object(agents_live, '_runs', return_value=[]):
            agents = {a['id']: a for a in agents_live.live(now)['agents']}
        main, other = agents[host], agents[f'{host}~c-api']
        self.assertEqual((main['directory'], main['board_session'], main['task']), ('/home/alex/code/shop', 'conversation:c-shop', None))
        self.assertEqual((other['board_session'], other['name'], other['task']['id']), ('conversation:c-api', 'quill', made['id']))
        self.assertFalse('served_by' in main or 'served_by' in other)
        self.assertEqual(agents_live.host_boards(host), {'conversation:c-shop', 'conversation:c-api'})

    def test_the_editors_server_is_a_host_too_and_a_host_that_serves_no_conversation_shows_no_card(self):
        now = float(int(time.time()))
        editor = self.session('cursor-vscode', str(self.home), started=now - 600)
        with patch.object(agents_live, '_runs', return_value=[]):
            self.assertEqual(agents_live.live(now)['agents'], [])
        self.host_conversation('c-shop', '/home/alex/code/shop', [cursor_prompt('Go', now - 60), cursor_step(text='Done.'), CURSOR_END],
                               recorded=now - 70, written=now - 30)
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(now)['agents']
        self.assertEqual((agent['id'], agent['client'], agent['project'], agent['state']), (editor, 'cursor', 'shop', 'waiting'))
        # Its hooks have named no conversation, so its server cannot tell a message to this one from another's (ADR 0551).
        self.assertEqual((agent['board_session'], agent['served_by']), (f'process:{editor}', editor))

    def test_a_cursor_cli_sessions_conversation_stays_on_its_own_card_beside_an_agent_host(self):
        now = float(int(time.time()))
        host = self.session('Cursor', str(self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd'), started=now - 600)
        cli = self.session('Cursor', '/home/alex/code/shop', started=now - 300)
        own = self.host_conversation('c-cli', '/home/alex/code/shop', [cursor_prompt('Go', now - 60), cursor_step(text='Done.'), CURSOR_END],
                                     recorded=now - 299, written=now - 30)
        api = self.host_conversation('c-api', '/home/alex/code/api', [cursor_prompt('Go', now - 60), cursor_step(text='Done.'), CURSOR_END],
                                     recorded=now - 200, written=now - 20)
        with patch.object(agents_live, '_runs', return_value=[]):
            agents = {a['id']: a for a in agents_live.live(now)['agents']}
        self.assertEqual(set(agents), {host, cli})
        self.assertEqual((agents[cli]['directory'], agents_live._found[cli]), ('/home/alex/code/shop', str(own)))
        self.assertEqual((agents[host]['directory'], agents_live._found[host]), ('/home/alex/code/api', str(api)))

    def paired(self, report, *workspaces):
        """A paired device's live link that shares ``workspaces``, as ``Link.shares`` judges an agent (ADR 0251)."""
        from imprint import live_link

        class Paired:
            shares = live_link.Link.shares

            def __init__(self):
                self.workspaces = frozenset(workspaces)

            async def _read_report(self):
                return report
        return Paired()

    def trail(self, link, card):
        import asyncio
        from imprint import live_link
        return asyncio.run(live_link._trail(link, {'agent': card}))

    def test_a_shared_trail_cannot_follow_a_cursor_host_into_a_private_conversation(self):
        import asyncio
        from imprint import agent_messages, live_link, notices, remote_control, remote_forward, remote_host, workspace_policy

        now = float(int(time.time()))
        ours, private = self.home / 'ours', self.home / 'private'
        for folder, workspace in ((ours, 'default'), (private, 'private')):
            folder.mkdir()
            workspace_policy.use_workspace(workspace, str(folder))
        daemon = str(self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd')
        host = self.session('Cursor', daemon, board='conversation:c-ours', started=now - 600)
        remote_control.set_for_person(daemon, 'on')
        self.host_conversation('c-ours', str(ours), [cursor_prompt('Our request', now - 90), cursor_step(text='Our reply'), CURSOR_END],
                               recorded=now - 500, written=now - 60)
        records = [cursor_prompt('Private request', now - 100), cursor_step(text='Private reply')]
        secret = self.host_conversation('c-private', str(private), records + [CURSOR_END], recorded=now - 400, written=now - 80)
        report = agents_live.live(now)
        link = self.paired(report, 'default')
        link._channel = object()
        notices.leave_stamp('c-private', 'PostToolUse')
        agent_messages.send('conversation:c-private', 'Private message')
        agent_messages.send('conversation:c-ours', 'Our message')
        further = json.dumps(self.trail(self.paired(report, 'private'), f'{host}~c-private'))
        self.assertIn('Private reply', further)
        self.assertIn('Private message', further)
        self.assertNotIn('Our ', further)
        body = {'agent': host}
        controller = {'name': 'Phone', 'workspaces': ['default']}
        join = remote_host.Join(None, 1, 'controller', 'phone', '')
        forwarded = {'controller': controller, 'workspaces': ['default'], 'op': 'trail', 'body': body}
        read = live_link.read_trail

        def private_turn():
            self.transcript(secret, records)
            changed = agents_live.live(now)
            main = next(a for a in changed['agents'] if a['id'] == host)
            self.assertEqual((main['workspace'], main['board_session']), ('private', 'conversation:c-private'))

        async def switch(agent, *args, **kwargs):
            # The caller has checked the shared card. A turn starts elsewhere on the same host.
            self.assertEqual((agent['id'], agent['workspace']), (host, 'default'))
            private_turn()
            try:
                return await read(agent, *args, **kwargs)
            finally:
                self.transcript(secret, records + [CURSOR_END])
                agents_live.live(now)

        with (patch.object(join, '_controller', return_value=controller), patch.object(live_link, '_report', return_value=report),
              patch.object(remote_forward, 'granted', return_value=link.workspaces)):
            for caller, request in (('peer', lambda: live_link._trail(link, body)),
                                    ('controller', lambda: join._answer('trail', body)),
                                    ('forwarded', lambda: remote_forward.serve(link, forwarded))):
                with self.subTest(caller=caller):
                    page = json.dumps(asyncio.run(request()))
                    for text in ('Our request', 'Our reply', 'Our message'):
                        self.assertIn(text, page)
                    self.assertNotIn('Private', page)
                    with patch.object(live_link, 'read_trail', switch), self.assertRaisesRegex(live_link.LinkError, 'not shared'):
                        asyncio.run(request())

        # If Live switches during the folder check itself, the path and messages must stay together.
        owner = agents_live.conversation_workspace

        def switch_during_check(folder):
            with patch.object(agents_live, 'conversation_workspace', owner):
                private_turn()
            return owner(folder)

        with patch.object(agents_live, 'conversation_workspace', switch_during_check):
            page = json.dumps(self.trail(link, host))
        self.assertEqual(agents_live.host_board(host), 'conversation:c-private')
        self.assertIn('Our reply', page)
        self.assertIn('Our message', page)
        self.assertNotIn('Private', page)

    def test_a_hosts_process_address_does_not_authorize_a_new_conversations_folder(self):
        # Before any hook names a conversation to the server, the Board session never changes.
        from imprint import live_link, workspace_policy
        now = float(int(time.time()))
        ours, private = self.home / 'ours', self.home / 'private'
        for folder, workspace in ((ours, 'default'), (private, 'private')):
            folder.mkdir()
            workspace_policy.use_workspace(workspace, str(folder))
        host = self.session('Cursor', str(self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd'), started=now - 600)
        self.host_conversation('c-ours', str(ours), [cursor_prompt('Our request', now - 60), CURSOR_END],
                               recorded=now - 500, written=now - 40)
        report = agents_live.live(now)
        link = self.paired(report, 'default')
        self.assertIn('Our request', json.dumps(self.trail(link, host)))
        self.host_conversation('c-private', str(private), [cursor_prompt('Private request', now - 30)],
                               recorded=now - 30, written=now - 10)
        changed = agents_live.live(now)
        main = next(a for a in changed['agents'] if a['id'] == host)
        self.assertEqual(main['board_session'], report['agents'][0]['board_session'])
        self.assertEqual(main['workspace'], 'private')
        with self.assertRaisesRegex(live_link.LinkError, 'not shared'):
            self.trail(link, host)

    def test_a_hosts_conversations_in_a_private_project_are_never_shared_under_the_hosts_workspace(self):
        # A host started in default serves conversations in a project this device assigned to private (ADR 0549):
        # a device paired for default sees neither card nor reads either conversation (ADR 0251).
        from imprint import live_link, workspace_policy
        now = float(int(time.time()))
        folder = self.home.parent / 'code' / 'secret'
        folder.mkdir(parents=True)
        workspace_policy.use_workspace('private', str(folder))
        self.assertEqual(workspace_policy.resolve(str(folder), session=True)['workspace'], 'private')
        host = self.session('Cursor', str(self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd'), started=now - 600)
        self.host_conversation('c-main', str(folder), [cursor_prompt('Private request', now - 60), cursor_step(('Shell', {'command': 'ls'}))],
                               recorded=now - 500, written=now - 10)
        self.host_conversation('c-more', str(folder), [cursor_prompt('Another private request', now - 200),
                                                       cursor_step(text='Private reply'), CURSOR_END],
                               recorded=now - 400, written=now - 120)
        with patch.object(agents_live, '_runs', return_value=[]):
            report = agents_live.live(now)
        further = f'{host}~c-more'
        cards = {a['id']: a for a in report['agents']}
        self.assertEqual(set(cards), {host, further})
        self.assertEqual(live_link.shared(report, frozenset({'default'}))['agents'], [])
        for card in (host, further):
            with self.subTest(card=card), self.assertRaisesRegex(live_link.LinkError, 'not shared'):
                self.trail(self.paired(report, 'default'), card)
        # A device paired for private sees both and reads them.
        for card, said in ((host, 'Private request'), (further, 'Private reply')):
            self.assertEqual((cards[card]['directory'], cards[card]['workspace']), (str(folder), 'private'))
            self.assertIn(said, json.dumps(self.trail(self.paired(report, 'private'), card)))
        self.assertEqual({a['id'] for a in live_link.shared(report, frozenset({'private'}))['agents']}, {host, further})

    def test_a_hosts_private_card_shows_no_task_its_conversation_holds_on_the_servers_board(self):
        # Each conversation chose a name on both Boards and explicitly claimed on default's Board, and
        # the card is shared by its folder's workspace, private, so the Task stays off it (ADRs 0251, 0549).
        from imprint import live_link, workspace_policy
        now = float(int(time.time()))
        folder = self.home.parent / 'code' / 'secret'
        folder.mkdir(parents=True)
        workspace_policy.use_workspace('private', str(folder))
        host = self.session('Cursor', str(self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd'), board='conversation:c-main',
                            started=now - 600)
        self.host_conversation('c-main', str(folder), [cursor_prompt('Go', now - 60), cursor_step(('Shell', {'command': 'ls'}))],
                               recorded=now - 500, written=now - 10)
        self.host_conversation('c-more', str(folder), [cursor_prompt('Go', now - 200), cursor_step(text='Done.'), CURSOR_END],
                               recorded=now - 400, written=now - 120)
        held = {}
        for name in ('c-main', 'c-more'):
            for workspace in ('private', 'default'):
                tasks.choose_name(f'conversation:{name}', f'{workspace}-{name}', client='cursor', workspace=workspace)
            made = tasks.create(f'Default Board task of {name}', project='secret', acceptance=['x'], status='ready', workspace='default')
            actor = tasks.agent(f'conversation:{name}', client='cursor')
            tasks.claim(made['id'], actor=actor, workspace='default')
            tasks.checkpoint(made['id'], 'Half way.', next_step=f'Default next step of {name}', actor=actor, workspace='default')
            held[name] = made
        with patch.object(agents_live, '_runs', return_value=[]):
            report = agents_live.live(now)
        further = f'{host}~c-more'
        cards = {a['id']: a for a in report['agents']}
        self.assertEqual({card: (cards[card]['workspace'], cards[card]['task']) for card in (host, further)},
                         {host: ('private', None), further: ('private', None)})
        self.assertEqual((cards[host]['name'], cards[further]['name']), ('private-c-main', 'private-c-more'))
        private = live_link.shared(report, frozenset({'private'}))
        self.assertEqual({a['id'] for a in private['agents']}, {host, further})
        sent = json.dumps(private)
        for made in held.values():
            for told in (made['id'], made['title']):
                self.assertNotIn(told, sent)
        self.assertNotIn('Default next step', sent)
        self.assertEqual(live_link.shared(report, frozenset({'default'}))['agents'], [])
        # Waiting for an answer, for Needs you and automode, they keep the same rule.
        asking = [{'id': f'p-{name}', 'kind': 'permission', 'tool': 'Shell', 'description': 'ls', 'client': 'cursor',
                   'session': name, 'created_at': now - 5} for name in ('c-main', 'c-more')]
        with patch.object(agents_live, '_runs', return_value=[]), patch.object(agents_live, 'prompts', return_value=asking):
            answers = agents_live.answer_report(now)
        self.assertEqual({a['id']: (a['state'], a['workspace'], a['task']) for a in answers['agents']},
                         {host: ('needs_answer', 'private', None), further: ('needs_answer', 'private', None)})

    def test_a_host_that_serves_no_conversation_but_holds_a_task_keeps_its_servers_workspace_and_no_transcript(self):
        # The Task is the server's own claim, on the server's own Board; a conversation of a private project
        # recorded before the host started is not its, and its transcript does not ride on the card.
        from imprint import live_link, workspace_policy
        now = float(int(time.time()))
        folder = self.home.parent / 'code' / 'secret'
        folder.mkdir(parents=True)
        workspace_policy.use_workspace('private', str(folder))
        self.host_conversation('c-before', str(folder), [cursor_prompt('Private request', now - 7200), cursor_step(text='Private reply'),
                                                         CURSOR_END], recorded=now - 7300, written=now - 3 * 3600)
        host = self.session('Cursor', str(self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd'), started=now - 600)
        made = tasks.create('Held by the server', project='shop', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(made['id'], actor=tasks.agent(f'process:{host}', client='cursor'), workspace='default')
        with patch.object(agents_live, '_runs', return_value=[]):
            report = agents_live.live(now)
        [card] = report['agents']
        self.assertEqual((card['id'], card['workspace'], card['task']['id'], card['transcript']), (host, 'default', made['id'], False))
        self.assertEqual(card['served_by'], host)  # no message to its process reaches a conversation (ADR 0551)
        self.assertIsNone(agents_live.transcript_for(host))
        self.assertEqual([a['id'] for a in live_link.shared(report, frozenset({'default'}))['agents']], [host])
        self.assertNotIn('Private', json.dumps(self.trail(self.paired(report, 'default'), host)))

    def test_a_host_serving_no_conversation_and_holding_only_another_boards_task_shows_no_card(self):
        config.register_workspace('private')
        host = self.session('Cursor', str(self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd'), workspace='private')
        made = tasks.create('Held elsewhere', project='shop', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(made['id'], actor=tasks.agent(f'process:{host}', client='cursor'), workspace='default')
        self.assertEqual(agents_live.live()['agents'], [])

    def test_a_hosts_conversation_whose_folder_no_workspace_claims_stays_on_this_device(self):
        # Its folder's project file asks for default, which this device never approved: who owns it is unknown, so no
        # paired device sees it, though a session of its own there would take workspace.unassigned or the active one.
        from imprint import live_link, workspace_policy
        now = float(int(time.time()))
        loose, ours = self.home.parent / 'code' / 'loose', self.home.parent / 'code' / 'ours'
        (loose / '.imprint').mkdir(parents=True)
        (loose / '.imprint' / 'workspace.json').write_text('{"workspace": "default"}', encoding='utf-8')
        ours.mkdir(parents=True)
        workspace_policy.use_workspace('default', str(ours))
        self.assertEqual(workspace_policy.resolve(str(loose), session=True)['reason'], 'default')
        host = self.session('Cursor', str(self.home / '.grok' / 'agent-host-daemon' / 'daemon-cwd'), started=now - 600)
        self.host_conversation('c-loose', str(loose), [cursor_prompt('Unclaimed request', now - 60), cursor_step(('Shell', {'command': 'ls'}))],
                               recorded=now - 500, written=now - 10)
        self.host_conversation('c-ours', str(ours), [cursor_prompt('Go', now - 200), cursor_step(text='Our reply'), CURSOR_END],
                               recorded=now - 400, written=now - 120)
        with patch.object(agents_live, '_runs', return_value=[]):
            report = agents_live.live(now)
        further = f'{host}~c-ours'
        cards = {a['id']: a for a in report['agents']}
        self.assertEqual([a['id'] for a in live_link.shared(report, frozenset({'default'}))['agents']], [further])
        with self.assertRaisesRegex(live_link.LinkError, 'not shared'):
            self.trail(self.paired(report, 'default'), host)
        self.assertEqual((cards[host]['directory'], cards[host]['workspace']), (str(loose), None))
        # A folder this device assigned to default is shared as default.
        self.assertEqual((cards[further]['directory'], cards[further]['workspace']), (str(ours), 'default'))
        self.assertIn('Our reply', json.dumps(self.trail(self.paired(report, 'default'), further)))

    def test_paired_devices_holders_are_listed_apart(self):
        now = time.time()
        made = tasks.create('Elsewhere', project='shop', acceptance=['x'], status='ready', workspace='default')
        with patch.object(tasks.actors, '_device', return_value='device-b'):
            tasks.claim(made['id'], actor=tasks.agent('conversation:far', name='quill', client='codex'), workspace='default')
        with patch.object(agents_live, '_runs', return_value=[]):
            report = agents_live.live(now)
        self.assertEqual(report['agents'], [])
        self.assertEqual([(o['name'], o['device'], o['task']) for o in report['others']], [('quill', 'device-b', made['id'])])
        self.assertEqual(report['counts']['others'], 1)

    def test_waiting_lists_only_the_agents_waiting_for_you(self):
        now = time.time()
        self.session('claude-code', '/home/alex/code/shop', board='conversation:w8', name='quill')
        self.session('claude-code', '/home/alex/code/shop', board='conversation:b5y', name='anvil')
        projects = self.home / '.claude' / 'projects' / '-home-alex-code-shop'
        self.transcript(projects / 'w8.jsonl', [prompt('Go', now - 100), answer(now - 60)])
        self.transcript(projects / 'b5y.jsonl', [prompt('Go', now - 100), tool_use('c1', 'Bash', {'command': 'make'}, now - 5)])
        with patch.object(agents_live, '_runs', return_value=[]):
            found = agents_live.waiting(now)
        self.assertEqual(found['count'], 1)
        [agent] = found['agents']
        self.assertEqual(agent['name'], 'quill')
        self.assertAlmostEqual(agent['since'], now - 60, places=2)  # transcripts keep milliseconds

    def test_agents_that_need_your_answer_sort_first_and_count_as_waiting_for_you(self):
        now = time.time()
        self.session('claude-code', '/home/alex/code/shop', board='conversation:w8', name='quill')
        self.session('claude-code', '/home/alex/code/shop', board='conversation:q7', name='anvil')
        projects = self.home / '.claude' / 'projects' / '-home-alex-code-shop'
        self.transcript(projects / 'w8.jsonl', [prompt('Go', now - 100), answer(now - 60)])
        self.transcript(projects / 'q7.jsonl', [prompt('Go', now - 100), NeedsAnswerTests.said(None, 'Ship it now?', now - 90)])
        with patch.object(agents_live, '_runs', return_value=[]):
            report = agents_live.live(now)
            found = agents_live.waiting(now)
        self.assertEqual([(a['name'], a['state']) for a in report['agents']], [('anvil', 'needs_answer'), ('quill', 'waiting')])
        self.assertEqual((report['agents'][0]['question'], report['counts']['needs_answer']), ('Ship it now?', 1))
        self.assertEqual([(a['name'], a['question']) for a in found['agents']], [('anvil', 'Ship it now?'), ('quill', None)])

    def test_without_tokens_a_session_that_ended_is_neither_found_nor_read_nor_forgotten(self):
        now = time.time()
        self.session('claude-code', '/home/alex/code/shop', board='conversation:w8', name='quill')
        ended = self.session('claude-code', '/home/alex/code/shop', board='conversation:e1', name='anvil')
        aa._write('UPDATE agent_sessions SET ended_at = ?, last_seen = ? WHERE id = ?', (now - 30, now - 30, ended))
        projects = self.home / '.claude' / 'projects' / '-home-alex-code-shop'
        self.transcript(projects / 'w8.jsonl', [prompt('Go', now - 100), answer(now - 60)])
        self.transcript(projects / 'e1.jsonl', [prompt('Go', now - 200), answer(now - 150)])
        with patch.object(agents_live, '_runs', return_value=[]):
            full = agents_live.live(now)
            self.assertIn(ended, agents_live._found)  # found for today's tokens
            read, real = [], lt.read
            with patch.object(lt, 'read', side_effect=lambda path, *rest: read.append(path) or real(path, *rest)):
                lean = agents_live.live(now, tokens=False)
                found = agents_live.waiting(now, report=lean)
        self.assertEqual([Path(p).name for p in read], ['w8.jsonl'])
        self.assertEqual((lean['agents'], lean['today']), (full['agents'], []))
        self.assertEqual([a['name'] for a in found['agents']], ['quill'])
        self.assertIn(ended, agents_live._found)  # a full Live later need not look for it again

    def test_needs_you_reuses_live_paths_without_looking_for_unmatched_sessions(self):
        from imprint import needs_you

        now = time.time()
        folder = '/home/alex/code/shop'
        unresolved = self.session('claude-code', folder, started=now - 100)
        projects = self.home / '.claude' / 'projects' / '-home-alex-code-shop'
        path = self.transcript(projects / 'unrecorded.jsonl',
                               [prompt('Go', now - 100), NeedsAnswerTests.said(None, 'Ship it?', now - 90)])

        with patch.object(agents_live, '_candidates', side_effect=AssertionError('transcript discovery')):
            self.assertEqual(needs_you._answers('default'), [])
        self.assertNotIn(unresolved, agents_live._looked)

        full = agents_live.live(now)
        expected = needs_you._answers('default', full)
        self.assertEqual(len(expected), 1)
        self.assertEqual(agents_live._found[unresolved], str(path))
        with patch.object(agents_live, '_candidates', side_effect=AssertionError('transcript discovery')), \
                patch.object(agents_live, '_runs', side_effect=AssertionError('dispatcher runs')):
            self.assertEqual(needs_you._answers('default'), expected)
            with path.open('a', encoding='utf-8') as transcript:
                transcript.write(json.dumps(prompt('Yes', now)) + '\n')
            self.assertEqual(needs_you._answers('default'), [])

    def test_live_calls_no_model(self):
        with patch('imprint.tagger.build_payload_tags', side_effect=AssertionError('model')), \
                patch('imprint.embeddings.embed_document', side_effect=AssertionError('model')), \
                patch.object(agents_live, '_runs', return_value=[]):
            self.session('claude-code', '/home/alex/code/shop', board='conversation:z')
            agents_live.live()


class HistoryTests(LiveCase):
    """History's sessions with names, Tasks, tokens and outcomes (ADR 0233)."""

    def finished(self, client='claude-code', directory='/home/alex/code/shop', board=None, name=None, started=None):
        sid = self.session(client, directory, board=board, name=name, started=started)
        aa._write('UPDATE agent_sessions SET ended_at = last_seen WHERE id = ?', (sid,))
        return sid

    def page(self, **filters):
        sessions = aa.page_sessions(50, **filters)
        return {s['id']: s for s in agents_live.history([*sessions['running'], *sessions['sessions']])}

    def test_a_finished_sessions_totals_are_read_once_and_kept(self):
        now = time.time()
        sid = self.finished(board='conversation:d0ne1', name='quill')
        self.transcript(self.home / '.claude' / 'projects' / '-home-alex-code-shop' / 'd0ne1.jsonl',
                        [prompt('Go', now - 300), answer(now - 290)])
        first = self.page()[sid]
        self.assertEqual((first['agent_name'], first['model'], first['project']), ('quill', 'claude-opus-5-5', 'shop'))
        self.assertEqual(first['tokens'], {'new_input': 12, 'cached_input': 1200, 'output': 30})
        with patch.object(agents_live.live_transcripts, 'summarize', side_effect=AssertionError('read again')):
            again = self.page()[sid]
        self.assertEqual(again['tokens'], first['tokens'])
        self.assertEqual(again['model'], 'claude-opus-5-5')

    def test_a_session_without_a_transcript_keeps_no_totals_and_is_not_looked_for_again(self):
        sid = self.finished(client='cursor-vscode')
        self.assertIsNone(self.page()[sid]['tokens'])
        with patch.object(agents_live, '_resolve', side_effect=AssertionError('looked again')):
            self.assertIsNone(self.page()[sid]['tokens'])

    def test_a_finished_cursor_session_keeps_no_totals_and_links_its_learned_conversation(self):
        from imprint import source_snapshots
        now = time.time()
        sid = self.finished(client='Cursor', started=now - 600)
        aa.record_transcript('ab12cd34-ef56', 'cursor', '/home/alex/code/shop', '')
        aa._write('UPDATE agent_transcripts SET recorded_at = ?', (now - 598,))
        self.transcript(self.home / '.cursor' / 'projects' / 'home-alex-code-shop' / 'agent-transcripts' / 'ab12cd34-ef56'
                        / 'ab12cd34-ef56.jsonl', [cursor_prompt('Go', now - 590), cursor_step(text='Done.'), CURSOR_END])
        with source_snapshots._db() as conn:
            conn.execute("INSERT INTO heads VALUES ('default', 'shop', 'conversation/ab12cd34', 'v1', 0, '{}', x'00')")
        row = self.page()[sid]
        self.assertEqual((row['tokens'], row['model']), (None, None))
        self.assertEqual(row['conversation'], {'source': 'conversation/ab12cd34', 'project': 'shop'})
        with patch.object(agents_live, '_resolve', side_effect=AssertionError('looked again')):
            self.assertEqual(self.page()[sid]['conversation']['source'], 'conversation/ab12cd34')

    def saved(self, sid):
        with aa.connection() as conn:
            return conn.execute('SELECT transcript, totals_at FROM agent_sessions WHERE id = ?', (sid,)).fetchone()

    def test_a_finished_cursor_session_takes_no_record_from_after_its_end_when_history_opens_before_live(self):
        # The review's case (T-4mwga): A ran from 300 s to 200 s ago without a record; B began 100 s ago with its own.
        now = float(int(time.time()))
        folder = '/home/alex/code/shop'
        a = self.session('Cursor', folder, started=now - 300)
        self.end(a, now - 200)
        b = self.session('Cursor', folder, started=now - 100)
        self.cursor_start('c-b', folder, now - 99)
        b_path = self.cursor_transcript('home-alex-code-shop', 'c-b', [cursor_prompt('B', now - 90), cursor_step(text='ok'), CURSOR_END])
        self.cursor_start('c-b', folder, now - 99, path=b_path)
        self.assertIsNone(self.page()[a]['transcript'])
        self.assertEqual((self.saved(a)['transcript'], self.saved(a)['totals_at'] is not None), (None, True))
        with patch.object(agents_live, '_runs', return_value=[]):
            [agent] = agents_live.live(now)['agents']
        self.assertEqual((agent['id'], agent['transcript'], agents_live._found[b]), (b, True, str(b_path)))

    def test_history_never_saves_a_running_sessions_transcript_on_a_finished_one(self):
        # No hook ran: B, still running, began while A ran, and its first prompt falls within A's lifespan.
        now = float(int(time.time()))
        folder = '/home/alex/code/shop'
        a = self.session('Cursor', folder, started=now - 300)
        self.end(a, now - 60)
        b = self.session('Cursor', folder, started=now - 200)
        b_path = self.cursor_transcript('home-alex-code-shop', 'c-b', [cursor_prompt('B', now - 190)])
        self.assertIsNone(self.page()[a]['transcript'])
        self.assertIsNone(self.saved(a)['transcript'])
        self.assertEqual(agents_live._found[b], str(b_path))

    def test_a_finished_codex_session_takes_no_rollout_begun_after_its_end(self):
        # A Codex run without Imprint's server began in the folder 100 s after A ended.
        now = time.time()
        folder = '/home/alex/code/shop'
        a = self.session('codex-mcp-client', folder, started=now - 300)
        self.end(a, now - 200)
        rollout = self.transcript(self.data.parent / 'elsewhere' / 'rollout.jsonl', [
            codex('session_meta', now - 95, {'cwd': folder, 'timestamp': iso(now - 95)}), token_count(now - 50, 500, 400, 20, 450)])
        aa.record_transcript('019b-codex', 'codex', folder, str(rollout))
        aa._write('UPDATE agent_transcripts SET recorded_at = ?', (now - 98,))
        row = self.page()[a]
        self.assertEqual((row['transcript'], row['tokens'], self.saved(a)['transcript']), (None, None, None))

    def test_history_opened_first_reserves_the_running_codex_rollout_before_matching_finished_sessions(self):
        midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        now = midnight + 3600  # Both sessions are visible to today's Live pass.
        folder = '/home/alex/code/shop'
        b = self.session('codex-mcp-client', folder, started=now - 180)
        a = self.session('codex-mcp-client', folder, started=now - 100)
        self.end(a, now - 60)
        rollout = self.transcript(self.data.parent / 'elsewhere' / 'rollout.jsonl', [
            codex('session_meta', now - 108, {'cwd': folder, 'timestamp': iso(now - 108)}),
            token_count(now - 80, 500, 400, 20, 450)])
        aa.record_transcript('019b-codex', 'codex', folder, str(rollout))
        aa._write('UPDATE agent_transcripts SET recorded_at = ?', (now - 108,))

        page = aa.page_sessions()
        rows = {s['id']: s for s in agents_live.history([*page['running'], *page['sessions']], now)}
        self.assertEqual((rows[a]['transcript'], rows[a]['tokens'], self.saved(a)['transcript']), (None, None, None))
        self.assertEqual(agents_live._found[b], str(rollout))

    def test_project_and_agent_filters_combine_with_client_and_text_and_page(self):
        a = self.finished(directory='/home/alex/code/shop', board='conversation:a1', name='quill')
        b = self.finished(directory='/home/alex/code/site', board='conversation:b1', name='quill')
        c = self.finished(client='codex-mcp-client', directory='/home/alex/code/shop', board='conversation:c1', name='anvil')
        self.assertEqual(set(self.page(project='shop')), {a, c})
        self.assertEqual(set(self.page(agent='quill')), {a, b})
        self.assertEqual(set(self.page(project='shop', agent='quill', client='claude-code')), {a})
        self.assertEqual(set(self.page(project='nowhere')), set())
        first = aa.page_sessions(1, project='shop')
        second = aa.page_sessions(1, before=first['next'], project='shop')
        self.assertEqual({s['id'] for s in first['sessions'] + second['sessions']}, {a, c})
        self.assertEqual(aa.options(), {'projects': ['shop', 'site'], 'agents': ['anvil', 'quill']})

    def test_rows_link_their_tasks_their_outcome_and_their_learned_conversation(self):
        from imprint import source_snapshots
        sid = self.finished(board='conversation:abcdef123456', name='quill')
        made = tasks.create('Fix the total', project='shop', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(made['id'], actor=tasks.agent('conversation:abcdef123456', name='quill', client='claude-code'), workspace='default')
        self.assertIsNone(self.page()[sid]['conversation'])
        with source_snapshots._db() as conn:
            conn.execute("INSERT INTO heads VALUES ('default', 'shop', 'conversation/abcdef12', 'v1', 0, '{}', x'00')")
        with patch.object(agents_live, '_dispatch_runs', return_value=[{'conversation': 'abcdef123456', 'session': None,
                                                                        'outcome': 'review', 'role': 'work'}]):
            row = self.page()[sid]
        self.assertEqual(row['tasks'], [made['id']])
        self.assertEqual((row['outcome'], row['dispatched_role']), ('review', 'work'))
        self.assertEqual(row['conversation'], {'source': 'conversation/abcdef12', 'project': 'shop'})


class WslFolderTests(unittest.TestCase):
    def test_a_wsl_session_served_by_windows_is_found_in_its_distributions_home(self):
        directory = '\\\\wsl.localhost\\Ubuntu-26.04\\home\\alex\\code\\shop'
        home, folder = agents_live._home(directory)
        self.assertEqual((home, folder), ('\\\\wsl.localhost\\Ubuntu-26.04\\home\\alex', '/home/alex/code/shop'))
        self.assertEqual(agents_live._join(home, '.claude', 'projects', '-home-alex-code-shop', 'c1.jsonl'),
                         '\\\\wsl.localhost\\Ubuntu-26.04\\home\\alex\\.claude\\projects\\-home-alex-code-shop\\c1.jsonl')
        agents_live._projects.clear()
        self.assertEqual(agents_live._project(directory), 'shop')
        self.assertEqual(agents_live._home('\\\\wsl.localhost\\Ubuntu\\opt\\work'), (None, None))

    def test_a_wsl_cursor_session_is_found_in_its_distributions_cursor_folder(self):
        directory = '\\\\wsl.localhost\\Ubuntu-26.04\\home\\alex\\code\\my_shop'
        with patch.object(agents_live.Path, 'is_file', return_value=True):
            self.assertEqual(agents_live._cursor_path(directory, 'c1'),
                             '\\\\wsl.localhost\\Ubuntu-26.04\\home\\alex\\.cursor\\projects\\home-alex-code-my-shop'
                             '\\agent-transcripts\\c1\\c1.jsonl')
            self.assertIsNone(agents_live._cursor_path(directory, '../c1'))


class HookTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict(os.environ, {'IMPRINT_DATA_DIR': directory.name})
        env.start()
        self.addCleanup(env.stop)
        aa.close()
        self.addCleanup(aa.close)

    def test_session_start_records_the_transcript_and_bad_payloads_are_ignored(self):
        from imprint import hook_entry
        hook_entry.remember_transcript({'session_id': 'c1', 'cwd': '/home/alex/code/shop',
                                        'transcript_path': '/home/alex/.claude/projects/-home-alex-code-shop/c1.jsonl'})
        hook_entry.remember_transcript({'session_id': 7, 'transcript_path': None})
        hook_entry.remember_transcript({'session_id': 'c2', 'transcript_path': '/home/alex/.codex/sessions/r.jsonl'})
        found = {t['conversation']: t for t in aa.transcripts(['c1', 'c2'])}
        self.assertEqual(found['c1']['client'], 'claude-code')
        self.assertEqual(found['c1']['cwd'], '/home/alex/code/shop')
        self.assertEqual(found['c2']['client'], 'codex')
        first = found['c1']['recorded_at']
        hook_entry.remember_transcript({'session_id': 'c1', 'transcript_path': '/moved/c1.jsonl'})
        again = aa.transcripts(['c1'])[0]
        self.assertEqual((again['path'], again['recorded_at']), ('/moved/c1.jsonl', first))

    def test_a_cursor_conversation_is_recorded_at_sessionstart_and_its_stop_names_the_transcript(self):
        from imprint import hook_entry
        base = {'session_id': 'k1', 'conversation_id': 'k1', 'cursor_version': '2026.11.22', 'workspace_roots': ['/home/alex/code/shop']}
        hook_entry.remember_transcript({**base, 'hook_event_name': 'sessionStart', 'transcript_path': None})
        [started] = aa.transcripts(['k1'])
        self.assertEqual((started['client'], started['cwd'], started['path']), ('cursor', '/home/alex/code/shop', ''))
        path = '/home/alex/.cursor/projects/home-alex-code-shop/agent-transcripts/k1/k1.jsonl'
        hook_entry.remember_transcript({**base, 'hook_event_name': 'stop', 'transcript_path': path})
        hook_entry.remember_transcript({**base, 'hook_event_name': 'sessionStart', 'transcript_path': None})
        [stopped] = aa.transcripts(['k1'])
        self.assertEqual((stopped['client'], stopped['path'], stopped['recorded_at']), ('cursor', path, started['recorded_at']))
        hook_entry.remember_transcript({'session_id': 'n1', 'transcript_path': None})  # not Cursor: nothing to record
        self.assertEqual(aa.transcripts(['n1']), [])


def remote_agent(id_, state='working', **over):
    """An agent as a linked device's Live report carries it."""
    return {'id': id_, 'board_session': f'conversation:{id_}', 'name': 'anvil', 'client': 'codex', 'client_version': '0.9',
            'model': 'gpt-6.2-sol', 'directory': '/home/hunter/code/shop', 'project': 'shop', 'workspace': 'default', 'pid': 7,
            'started_at': 1000.0, 'last_seen': 2000.0, 'state': state,
            'activity': {'kind': 'testing', 'label': 'Testing', 'detail': 'pytest -q', 'since': 1900.0, 'long': False},
            'question': None, 'since': None, 'task': None, 'dispatched': None, 'actions': [], 'tokens': None, 'transcript': True,
            'last_call_at': None, 'messages': [], 'prompts': [], **over}


class DevicesTests(unittest.TestCase):
    """Linked devices' agents on Live (ADR 0251, T-gcx0k): what /api/agents/live
    adds to this device's report from the live link's state."""

    NOW = 5000.0

    @staticmethod
    def local(others=()):
        return {'now': DevicesTests.NOW, 'device': 'device-a', 'agents': [], 'others': list(others), 'prompts': [],
                'counts': {'needs_answer': 0, 'waiting': 0, 'working': 0, 'idle': 0, 'others': len(others)}, 'today': []}

    @staticmethod
    def holder(device, task, name='anvil'):
        return {'name': name, 'client': 'codex', 'device': device, 'task': task, 'title': 'Upload retries', 'project': 'shop',
                'status': 'in_progress', 'next': None, 'progress_at': None, 'stalling': False}

    @staticmethod
    def peer(fingerprint, name, agents=None, online=True, at=NOW - 2, **over):
        report = None if agents is None else {'now': at, 'device': fingerprint, 'agents': agents, 'counts': {}}
        return {'fingerprint': fingerprint, 'name': name, 'online': online, 'since': 100.0, 'seen_at': DevicesTests.NOW - 1,
                'report': report, 'report_at': None if agents is None else at, 'watched': False, 'version': 1, 'error': '',
                **over}

    def test_an_online_devices_agents_keep_lives_shape_and_take_their_holders_out_of_others(self):
        task = {'id': 'T-cccc3', 'title': 'Upload retries', 'status': 'in_progress', 'role': 'working', 'stalling': False,
                'next': 'Retry on 503', 'checkpoint_at': None}
        agents = [remote_agent('b1', task=task), remote_agent('b2', 'waiting')]
        report = self.local([self.holder('bbbbbbbb', 'T-cccc3'), self.holder('bbbbbbbb', 'T-hidden', 'quill'),
                             self.holder('cccccccc', 'T-dddd4', 'tinker')])
        out = agents_live.with_devices(report, [self.peer('bbbbbbbb', 'buildbox', agents)], now=self.NOW)
        [device] = out['devices']
        self.assertEqual({k: device[k] for k in ('fingerprint', 'name', 'online', 'seen_at', 'report_at', 'truncated', 'error')},
                         {'fingerprint': 'bbbbbbbb', 'name': 'buildbox', 'online': True, 'seen_at': self.NOW - 1,
                          'report_at': self.NOW - 2, 'truncated': 0, 'error': None})
        self.assertEqual(device['agents'], agents)  # Live's own shape, unchanged
        self.assertEqual(device['counts'], {'needs_answer': 0, 'waiting': 1, 'working': 1, 'idle': 0})
        # The holder shown as an agent leaves the Board-derived line; one in a workspace the link does not
        # share, and another device's, stay. "On other devices" counts both.
        self.assertEqual([o['task'] for o in out['others']], ['T-hidden', 'T-dddd4'])
        self.assertEqual(out['counts']['others'], 4)
        self.assertEqual(out['agents'], [])  # this device's own agents are untouched

    def test_an_offline_unreported_or_stale_device_shows_no_agents_and_keeps_its_holders(self):
        holders = [self.holder('bbbbbbbb', 'T-b'), self.holder('cccccccc', 'T-c'), self.holder('dddddddd', 'T-d')]
        task = {'id': 'T-b', 'title': 'x', 'status': 'in_progress', 'role': 'working', 'stalling': False, 'next': None,
                'checkpoint_at': None}
        peers = [self.peer('bbbbbbbb', 'buildbox', [remote_agent('b1', task=task)], online=False, error='The link closed'),
                 self.peer('cccccccc', 'anvil-box'),  # online, its first report not here yet
                 self.peer('dddddddd', 'Attic', [remote_agent('d1', task={**task, 'id': 'T-d'})], at=self.NOW - 60)]
        out = agents_live.with_devices(self.local(holders), peers, now=self.NOW)
        self.assertEqual([(d['name'], d['online'], d['agents'], d['report_at']) for d in out['devices']],
                         [('anvil-box', True, [], None), ('Attic', True, [], None), ('buildbox', False, [], None)])
        self.assertEqual(out['devices'][2]['error'], 'The link closed')
        self.assertEqual([o['task'] for o in out['others']], ['T-b', 'T-c', 'T-d'])
        self.assertEqual(out['counts']['others'], 3)
        # No linked device at all: Live as before, with an empty list.
        alone = agents_live.with_devices(self.local(holders), [], now=self.NOW)
        self.assertEqual((alone['devices'], len(alone['others']), alone['counts']['others']), ([], 3, 3))

    def test_what_another_release_sends_malformed_is_left_out_or_emptied(self):
        agents = [
            'not an agent', {'id': ''}, remote_agent('x1', state='sleeping'), remote_agent('x2', activity={'label': 'No since'}),
            remote_agent('ok', name={'a': 1}, client=None, project=7, started_at='then',
                         task={'id': 'T-1', 'title': 'Remote Task', 'role': ['working']},
                         activity={'kind': 3, 'label': ['x'], 'since': 1500.0, 'options': ['Yes', 2], 'question': {'q': 1}},
                         actions=[{'label': 'Editing', 'at': 'now'}, 'nope'], tokens={'context': 'lots'},
                         messages=[{'id': 'm1', 'text': 'hi', 'sent_at': 1.0}, {'id': 'm2', 'text': {'t': 1}, 'sent_at': 2.0}],
                         dispatched='run9', future_field={'kept': True}),
        ]
        [device] = agents_live.with_devices(self.local(), [self.peer('bbbbbbbb', 'buildbox', agents)],
                                            now=self.NOW)['devices']
        [agent] = device['agents']
        self.assertEqual((agent['id'], agent['name'], agent['client'], agent['project'], agent['started_at']),
                         ('ok', None, 'unknown', '', 1500.0))
        self.assertEqual(agent['activity'], {'kind': 'other', 'label': 'Working', 'detail': '', 'since': 1500.0, 'long': False,
                                             'options': ['Yes'], 'question': None})
        self.assertEqual((agent['task'], agent['tokens'], agent['dispatched']), (None, None, None))
        self.assertEqual(agent['actions'], [{'label': 'Editing', 'kind': 'other', 'detail': '', 'at': None, 'running': False}])
        self.assertEqual([m['id'] for m in agent['messages']], ['m1'])
        self.assertEqual(agent['future_field'], {'kept': True})  # what a newer release adds passes through
        # A rate limit is the other device's account: never counted in this device's summary.
        tokens = {'context': 1, 'window': 'big', 'new_input': 1, 'cached_input': 1, 'output': 1, 'thinking': 0, 'cache_share': None,
                  'partial': False, 'rate_limit': {'used_percent': 90, 'window_minutes': 300, 'resets_at': None}}
        [device] = agents_live.with_devices(self.local(), [self.peer('bbbbbbbb', 'buildbox', [remote_agent('t', tokens=tokens)])],
                                            now=self.NOW)['devices']
        self.assertEqual(device['agents'][0]['tokens'], {**tokens, 'window': None, 'rate_limit': None})
        self.assertEqual(device['truncated'], 0)
        [device] = agents_live.with_devices(
            self.local(), [self.peer('bbbbbbbb', 'buildbox', [], report={'agents': [], 'truncated': 12}, report_at=self.NOW)],
            now=self.NOW)['devices']
        self.assertEqual(device['truncated'], 12)

    def test_each_device_says_whether_a_session_starts_on_it_from_here_and_why_not(self):
        """ADR 0698: that device's switch, and a start's key an earlier
        release does not read. A phone runs none, so it says nothing."""
        with patch.dict(os.environ, IMPRINT_DEVICE_NAME='desk'):
            out = agents_live.with_devices(self.local(), [
                self.peer('aaaa', 'a-open', start_workspaces=['default'], start_keys=True),
                self.peer('bbbb', 'b-earlier', start_workspaces=['default']),
                self.peer('cccc', 'c-closed', start_workspaces=[], start_keys=True),
                self.peer('dddd', 'd-asleep', online=False, start_workspaces=[]),
                self.peer('eeee', 'e-phone', start_workspaces=[], satellite=True)], now=self.NOW)
        self.assertEqual([device['start'] for device in out['devices']], [
            {'state': 'ready', 'why': None, 'keys': True},
            {'state': 'ready', 'why': None, 'keys': False},
            {'state': 'refused', 'keys': True, 'why': (
                "c-closed doesn't let this device start sessions there. On c-closed, open Devices, then What desk may do here, "
                'and turn on Let desk start sessions here. If it has no such switch, update Istaryo there.')},
            {'state': 'offline', 'keys': False, 'why': 'd-asleep is offline. Open Istaryo there to start a session on it.'},
            None])



if __name__ == '__main__':
    unittest.main()
