"""What the person decided when an agent asked is kept (ADR 0609), also in Claude Code's own dialog (ADR 0684)."""
import io
import itertools
import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing, redirect_stderr
from pathlib import Path
from unittest.mock import patch

from imprint import automode, permission_prompts as pp, person_decisions

from test_automode import StateCase
from test_permission_prompts import (CURSOR_OPTIONS, GITHUB_TOKEN, QUESTIONS, WHERE, DataCase, acp_call, bash_payload,
                                     codex_payload, cursor_shell, line, question_payload, tool_result, tool_use)

# What Claude Code 2.1.358 writes beside a call's result, by what was answered in its dialog.
ONCE = {'permissionDecision': {'decision': 'accept', 'source': 'user_temporary', 'grantScope': 'once', 'reasonCode': 'unknown'}}
SESSION = {'permissionDecision': {**ONCE['permissionDecision'], 'grantScope': 'session'}}
ALWAYS = {'permissionDecision': {'decision': 'accept', 'source': 'user_permanent', 'reasonCode': 'unknown'}}
REFUSED = "The user doesn't want to proceed with this tool use. The tool use was rejected (eg. if it was a file edit, " \
          'the new_string was NOT written to the file). '
STOP = REFUSED + 'STOP what you are doing and wait for the user to tell you how to proceed.'
INTERRUPT = {'type': 'user', 'message': {'role': 'user', 'content': [
    {'type': 'text', 'text': '[Request interrupted by user for tool use]'}]}}


def refused(words):
    return {'toolUseResult': f'Error: {REFUSED}To tell you how to proceed, the user said:\n{words}', 'toolDenialKind': 'user-rejected',
            'userFeedback': words, 'feedbackTyped': True, 'permissionDecision': {'decision': 'reject', 'source': 'user_reject'}}


def answers(given, **outcome):
    return {**ONCE, 'toolUseResult': {**QUESTIONS, 'answers': given, 'annotations': {}, **outcome}}


class KeepTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def answered(self, record, given, **options):
        path = pp.folder(self.data) / f"{record['id']}.json"
        pp._write(path, record)
        pp.answer(self.data, record['id'], given, settle=0, **options)
        kept = pp.take(path, record)
        self.assertIsNotNone(kept)
        return kept

    def kept(self):
        return person_decisions.listing(self.data)

    def test_each_answer_to_a_permission_prompt_is_kept_with_what_was_asked(self):
        for given in ({'decision': 'allow'}, {'decision': 'allow_always'}, {'decision': 'deny', 'message': 'use pnpm here'}):
            self.answered(pp.describe(bash_payload()), given)
        denied, always, allowed = self.kept()
        self.assertEqual([d['decision'] for d in (allowed, always, denied)], ['allow', 'allow_always', 'deny'])
        self.assertEqual(denied['message'], 'use pnpm here')
        self.assertEqual((denied['client'], denied['tool'], denied['preview'], denied['cwd'], denied['session']),
                         ('claude-code', 'Bash', 'npm test', '/home/alex/shop', 'c0nv1'))
        self.assertEqual(always['suggestions'], ["Allow Bash(npm test:*) in this project's local settings"])

    def test_an_answer_to_a_question_keeps_its_options_and_own_words(self):
        self.answered(pp.describe(question_payload()), {'decision': 'answer', 'answers': [
            {'text': 'Green, it is our brand'}, {'options': [0, 2]}]})
        [kept] = self.kept()
        self.assertEqual(kept['kind'], 'question')
        self.assertEqual([o['label'] for o in kept['questions'][0]['options']], ['Blue', 'Red'])
        self.assertEqual(kept['answers'], [{'options': [], 'text': 'Green, it is our brand'}, {'options': [0, 2], 'text': ''}])

    def test_other_clients_are_kept_and_asking_in_the_terminal_is_no_decision(self):
        self.answered(pp.codex_describe(codex_payload(self.data / 'r.jsonl')), {'decision': 'allow'})
        self.answered(pp.cursor_describe(cursor_shell()), {'decision': 'deny'}, remote_device='Pixel', remote_agent='a1')
        self.answered(pp.cursor_describe(cursor_shell()), {'decision': 'terminal'})
        hosted = pp.hosted_permission(WHERE, acp_call('`ls`', 'execute', 'Not in allowlist: ls'), CURSOR_OPTIONS)
        self.answered(hosted, {'decision': 'allow_always'})
        latest, *before = self.kept()
        self.assertEqual((latest['client'], latest['decision']), (hosted['client'], 'allow_always'))
        self.assertEqual([(d['client'], d['decision'], d['answered_from']) for d in before],
                         [('cursor', 'deny', 'Pixel'), ('codex', 'allow', None)])

    def test_a_secret_the_person_typed_is_redacted_in_what_is_kept_only(self):
        kept = self.answered(pp.describe(bash_payload()), {'decision': 'deny', 'message': f'use {GITHUB_TOKEN}'})
        self.answered(pp.describe(question_payload()), {'decision': 'answer', 'answers': [
            {'text': GITHUB_TOKEN}, {'options': [0]}]})
        self.assertIn(GITHUB_TOKEN, kept['message'])  # the agent gets what they said
        self.assertNotIn(GITHUB_TOKEN, json.dumps(self.kept()))
        self.assertEqual(json.dumps(self.kept()).count('[REDACTED:'), 2)

    def test_a_store_that_cannot_be_written_leaves_the_answer_as_it_was(self):
        (self.data / person_decisions.FILE).mkdir()
        said = io.StringIO()
        with redirect_stderr(said):
            self.assertEqual(self.answered(pp.describe(bash_payload()), {'decision': 'allow'}), {'decision': 'allow'})
        self.assertIn('could not keep this decision', said.getvalue())

    def test_any_failure_to_keep_an_answer_still_delivers_it(self):
        for place, failure in ((person_decisions, 'keep'), (pp, '_own_words')):
            said = io.StringIO()
            with patch.object(place, failure, side_effect=TypeError('not a record')), redirect_stderr(said):
                self.assertEqual(self.answered(pp.describe(bash_payload()), {'decision': 'allow'}), {'decision': 'allow'})
            self.assertIn('could not keep this decision: TypeError: not a record', said.getvalue())
        self.assertEqual(self.kept(), [])

    def test_a_busy_store_holds_the_answer_only_briefly(self):
        person_decisions.keep(self.data, pp.describe(bash_payload()), {'decision': 'allow'}, 1.0)
        with closing(sqlite3.connect(self.data / person_decisions.FILE)) as other, redirect_stderr(io.StringIO()):
            other.execute('BEGIN EXCLUSIVE')
            started = time.monotonic()
            self.assertEqual(self.answered(pp.describe(bash_payload()), {'decision': 'allow'}), {'decision': 'allow'})
            self.assertLess(time.monotonic() - started, 5)

    def test_decisions_are_listed_newest_first_and_one_is_deleted(self):
        self.assertEqual(self.kept(), [])
        self.assertFalse(person_decisions.forget(self.data, 'none'))
        for at in (1.0, 3.0, 2.0):
            person_decisions.keep(self.data, pp.describe(bash_payload()), {'decision': 'allow'}, at)
        self.assertEqual([d['at'] for d in self.kept()], [3.0, 2.0, 1.0])
        self.assertTrue(person_decisions.forget(self.data, self.kept()[0]['id']))
        self.assertEqual([d['at'] for d in self.kept()], [2.0, 1.0])

    # ── Why (ADR 0703) ─────────────────────────────────────────────

    def test_a_reason_beside_an_allow_is_kept_and_never_reaches_the_agent(self):
        payload = bash_payload()
        kept = self.answered(pp.describe(payload), {'decision': 'allow', 'why': f' the tests are safe, {GITHUB_TOKEN} '})
        self.assertNotIn('safe', json.dumps(pp.output(payload, kept)))
        self.answered(pp.describe(question_payload()), {'decision': 'answer', 'why': 'our brand', 'answers': [
            {'options': [0]}, {'options': [0]}]})
        question, request = self.kept()
        self.assertEqual((question['message'], question['explained_at']), ('our brand', None))
        self.assertRegex(request['message'], r'^the tests are safe, \[REDACTED:')

    def test_the_agent_reads_why_it_was_refused(self):
        payload = bash_payload()
        kept = self.answered(pp.describe(payload), {'decision': 'deny', 'why': 'use pnpm here'})
        self.assertEqual(pp.output(payload, kept)['hookSpecificOutput']['decision']['message'],
                         f'{pp.DENIED} They said: use pnpm here')
        self.answered(pp.describe(payload), {'decision': 'deny', 'message': 'not now', 'why': 'use pnpm here'})
        self.assertEqual([d['message'] for d in self.kept()], ['not now', 'use pnpm here'])

    def test_a_reason_is_optional_text_and_none_is_kept_with_a_choice_left_to_the_terminal(self):
        record = pp.describe(bash_payload())
        self.assertEqual(pp.check_answer(record, {'decision': 'allow', 'why': '  '}), {'decision': 'allow'})
        with self.assertRaisesRegex(ValueError, 'A reason is text'):
            pp.check_answer(record, {'decision': 'allow', 'why': ['a']})
        self.assertEqual(pp.check_answer(pp.cursor_describe(cursor_shell()), {'decision': 'terminal', 'why': 'a'}),
                         {'decision': 'terminal'})
        hosted = pp.hosted_permission(WHERE, acp_call('`ls`', 'execute', 'Not in allowlist: ls'), CURSOR_OPTIONS)
        self.answered(hosted, {'decision': 'deny', 'why': 'not here'})
        self.assertEqual([(d['decision'], d['message']) for d in self.kept()], [('deny', 'not here')])

    def test_a_reason_is_given_changed_and_taken_away_later(self):
        record = pp.describe(bash_payload())
        self.assertIsNone(person_decisions.explain(self.data, record['id'], 'too early', 2.0))
        person_decisions.keep(self.data, record, {'decision': 'allow'}, 1.0)
        versions = [person_decisions.version(self.data)]
        for why in ('safe', 'quite safe', ''):  # within one tick of a coarse clock
            self.assertIsNotNone(person_decisions.explain(self.data, record['id'], why, 2.0))
            self.assertEqual(self.kept()[0]['message'], why or None)
            versions.append(person_decisions.version(self.data))
        self.assertEqual(len(set(versions)), 4)
        self.assertIsNone(person_decisions.explain(self.data, 'none', 'safe', 3.0))
        self.assertEqual(person_decisions.version(self.data), versions[-1])


class TerminalTests(DataCase):
    numbers = itertools.count()

    def ends(self, *records, to=None):
        """What the prompt's transcript gets once the hook has begun to wait."""
        def write(*_):
            with open(to or self.transcript, 'a', encoding='utf-8') as handle:
                handle.writelines(line(record) for record in records)
        return patch.object(pp, '_notify', side_effect=write)

    def asks(self, payload, *calls, to=None):
        with open(to or self.transcript, 'a', encoding='utf-8') as handle:
            handle.writelines(line(tool_use(call, payload['tool_name'], payload['tool_input'])) for call in calls)

    def answered(self, fields, payload=None):
        """The decisions kept once the terminal's dialog left this line for the asking call."""
        payload = payload or bash_payload(self.transcript)
        call = f'c{next(self.numbers)}'
        self.asks(payload, call)
        with self.ends({**tool_result(call), **fields}):
            self.assertIsNone(pp.wait(payload, self.data, wait_seconds=5, poll=0.02))
        self.assertEqual(self.records(), [])
        kept = person_decisions.listing(self.data)
        for decision in kept:
            person_decisions.forget(self.data, decision['id'])
        return kept

    def test_what_the_person_chose_in_the_terminal_is_kept_as_from_there(self):
        for fields, decision, message in ((ONCE, 'allow', None), (SESSION, 'allow_session', None), (ALWAYS, 'allow_always', None),
                                          (refused('use pnpm here'), 'deny', 'use pnpm here')):
            with self.subTest(decision=decision):
                [kept] = self.answered({**fields, 'timestamp': '2099-01-02T03:04:05.000Z'})
                self.assertEqual((kept['decision'], kept['message'], kept['answered_in'], kept['answered_from']),
                                 (decision, message, 'terminal', None))
                self.assertEqual((kept['client'], kept['tool'], kept['preview'], kept['session'], kept['cwd']),
                                 ('claude-code', 'Bash', 'npm test', 'c0nv1', '/home/alex/shop'))
                self.assertEqual(kept['at'], 4071006245.0)

    def test_an_allowed_command_that_failed_is_an_allow(self):
        result = tool_result('c1')
        result['message']['content'][0].update(content=f'Exit code 3\n{REFUSED}', is_error=True)
        payload = bash_payload(self.transcript)
        self.asks(payload, 'c1')
        with self.ends({**result, **ONCE, 'toolUseResult': f'Error: Exit code 3\n{REFUSED}'}):
            pp.wait(payload, self.data, wait_seconds=5, poll=0.02)
        self.assertEqual([d['decision'] for d in person_decisions.listing(self.data)], ['allow'])

    def test_answers_to_questions_are_kept_by_place_with_what_was_typed(self):
        for given, kept in (
                ({'Which colour?': 'Red', 'Which extras?': 'Tests, Types, Lint, and more'}, [([1], ''), ([0, 2], 'Lint, and more')]),
                ({'Which colour?': 'Blue, but darker', 'Which extras?': 'Docs'}, [([], 'Blue, but darker'), ([1], '')]),
                ({'Which extras?': 'none of them'}, [([], ''), ([], 'none of them')])):
            with self.subTest(given=given):
                [decision] = self.answered(answers(given), question_payload(self.transcript))
                self.assertEqual((decision['kind'], decision['decision'], decision['answered_in']), ('question', 'answer', 'terminal'))
                self.assertEqual([(a['options'], a['text']) for a in decision['answers']], kept)

    def test_a_label_with_a_comma_is_one_option(self):
        payload = question_payload(self.transcript)
        payload['tool_input'] = {'questions': [{'question': 'Which?', 'multiSelect': True, 'options': [
            {'label': 'Red'}, {'label': 'Red, dark'}, {'label': 'Blue'}]}]}
        [decision] = self.answered(answers({'Which?': 'Red, dark, Blue'}), payload)
        self.assertEqual(decision['answers'], [{'options': [1, 2], 'text': ''}])

    def test_what_is_not_certainly_the_persons_answer_is_not_kept(self):
        by_person = {'toolUseResult': 'User rejected tool use', 'toolDenialKind': 'user-rejected'}
        for name, fields in {
                'No without a reason, or Esc': {**by_person, 'toolDenialBeforeRun': True, 'toolDenialByPerson': True},
                'stopped while it ran': {**by_person, 'toolCallEnded': 'stopped_during_run'},
                'skipped with its turn': {'toolDenialKind': 'cancelled'},
                'the session ended': {'toolDenialKind': 'interrupted'},
                'a mode allowed it': {'permissionDecision': {'decision': 'accept', 'source': 'config', 'reasonType': 'mode'}},
                'a hook allowed it': {'permissionDecision': {'decision': 'accept', 'source': 'hook'}},
                'a rule saved before': {'permissionDecision': {'decision': 'accept', 'source': 'user_permanent', 'reasonType': 'rule'}},
                'a scope not known': {'permissionDecision': {**ONCE['permissionDecision'], 'grantScope': 'project'}},
                'a version that did not say': {}}.items():
            with self.subTest(name):
                self.assertEqual(self.answered(fields), [])
        for name, fields in {'the person was away': answers({'Which colour?': 'Red'}, afkTimeoutMs=60000),
                             'nothing was answered': answers({}), 'no answers': ONCE}.items():
            with self.subTest(name):
                self.assertEqual(self.answered(fields, question_payload(self.transcript)), [])

    def test_a_prompt_that_an_interrupt_ended_is_not_kept(self):
        payload = bash_payload(self.transcript)
        self.asks(payload, 'c1')
        with self.ends(INTERRUPT, {**tool_result('c1'), **ONCE}):
            self.assertIsNone(pp.wait(payload, self.data, wait_seconds=5, poll=0.02))
        self.assertEqual(person_decisions.listing(self.data), [])

    def test_a_result_that_may_be_an_identical_calls_is_not_kept(self):
        payload = bash_payload(self.transcript)
        self.asks(payload, 'c1', 'c2')
        with self.ends({**tool_result('c1'), **refused('not now')}):
            self.assertIsNone(pp.wait(payload, self.data, wait_seconds=5, poll=0.02))
        self.assertEqual(person_decisions.listing(self.data), [])
        with self.ends({**tool_result('c2'), **ONCE}):  # asked after the first was over: the only one left
            self.assertIsNone(pp.wait(payload, self.data, wait_seconds=5, poll=0.02))
        self.assertEqual([d['decision'] for d in person_decisions.listing(self.data)], ['allow'])

    def test_a_result_just_after_an_identical_prompt_was_answered_from_istaryo_is_not_kept(self):
        payload = bash_payload(self.transcript)
        twin = pp.describe(payload, now=time.time() - 5)
        pp._mark_answered(pp.folder(self.data) / f"{twin['id']}.json", twin)
        self.asks(payload, 'c1')
        with self.ends({**tool_result('c1'), **ONCE}):
            self.assertIsNone(pp.wait(payload, self.data, wait_seconds=5, poll=0.02))
        self.assertEqual(person_decisions.listing(self.data), [])

    def test_a_result_of_another_command_with_the_same_tool_is_not_kept(self):
        self.asks(bash_payload(command='npm run lint'), 'c1')
        with self.ends({**tool_result('c1'), **ONCE}):
            self.assertIsNone(pp.wait(bash_payload(self.transcript), self.data, wait_seconds=5, poll=0.02))
        self.assertEqual(person_decisions.listing(self.data), [])

    def test_two_results_in_one_line_are_not_kept(self):
        payload = bash_payload(self.transcript)
        self.asks(payload, 'c1', 'c2')
        both = {**tool_result('c1'), **ONCE}
        both['message']['content'] += tool_result('c2')['message']['content']
        with self.ends(both):
            self.assertIsNone(pp.wait(payload, self.data, wait_seconds=5, poll=0.02))
        self.assertEqual(person_decisions.listing(self.data), [])

    def test_a_subagents_prompt_is_read_from_its_own_transcript_only(self):
        folder = self.root / 'c0nv1' / 'subagents'
        folder.mkdir(parents=True)
        own, other = folder / 'agent-a1.jsonl', folder / 'agent-b2.jsonl'
        asked = bash_payload(self.transcript, agent_id='a1')
        self.asks(asked, 's1', to=own)
        with self.ends({**tool_result('s1'), **refused('leave it')}, to=own):
            self.assertIsNone(pp.wait(asked, self.data, wait_seconds=5, poll=0.02))
        [kept] = person_decisions.listing(self.data)
        self.assertEqual(kept['message'], 'leave it')
        for payload in (asked, bash_payload(self.transcript)):  # neither this subagent's call nor the main agent's
            self.asks(asked, 's2', to=other)
            with self.ends({**tool_result('s2'), **ONCE}, to=other):
                self.assertIsNone(pp.wait(payload, self.data, wait_seconds=5, poll=0.02))
        self.assertEqual(person_decisions.listing(self.data), [kept])

    def test_a_secret_typed_in_the_terminal_is_redacted(self):
        [denied] = self.answered(refused(f'use {GITHUB_TOKEN}'))
        [answered] = self.answered(answers({'Which colour?': GITHUB_TOKEN}), question_payload(self.transcript))
        self.assertNotIn(GITHUB_TOKEN, json.dumps([denied, answered]))
        self.assertIn('[REDACTED:', denied['message'])
        self.assertIn('[REDACTED:', answered['answers'][0]['text'])

    def test_a_store_that_cannot_be_written_ends_the_hook_as_before(self):
        (self.data / person_decisions.FILE).mkdir()
        payload = bash_payload(self.transcript)
        self.asks(payload, 'c1')
        said = io.StringIO()
        with self.ends({**tool_result('c1'), **ONCE}), redirect_stderr(said):
            self.assertIsNone(pp.wait(payload, self.data, wait_seconds=5, poll=0.02))
        self.assertIn('could not keep this decision', said.getvalue())
        self.assertEqual(self.records(), [])

    def test_what_was_kept_before_reads_as_answered_from_istaryo(self):
        person_decisions.keep(self.data, pp.describe(bash_payload()), {'decision': 'allow'}, 1.0)
        with closing(sqlite3.connect(self.data / person_decisions.FILE)) as conn, conn:
            for column in ('answered_in', 'explained_at'):
                conn.execute(f'ALTER TABLE decisions DROP COLUMN {column}')
        self.assertEqual([(d['answered_in'], d['explained_at']) for d in person_decisions.listing(self.data)], [('istaryo', None)])
        [new] = self.answered(ONCE)[:1]
        self.assertEqual(new['answered_in'], 'terminal')


class AutomodeTests(StateCase):
    def test_what_automode_allows_is_not_the_persons_decision(self):
        from test_automode import B, NOW
        automode.turn_on(B, 'Pixel', 1, NOW)
        record = self.prompt()
        self.assertEqual(self.tick(record), [record['id']])
        kept = pp.take(pp.folder(self.data) / f"{record['id']}.json", record)
        self.assertEqual(kept['decision'], 'allow')
        self.assertEqual(person_decisions.listing(self.data), [])


if __name__ == '__main__':
    unittest.main()
