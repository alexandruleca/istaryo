"""What the person decided when an agent asked is kept (ADR 0609)."""
import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing, redirect_stderr
from pathlib import Path
from unittest.mock import patch

from imprint import automode, permission_prompts as pp, person_decisions

from test_automode import StateCase
from test_permission_prompts import (CURSOR_OPTIONS, GITHUB_TOKEN, WHERE, acp_call, bash_payload, codex_payload, cursor_shell,
                                     question_payload)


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

    def test_decisions_page_by_time_and_one_is_deleted(self):
        self.assertEqual(self.kept(), [])
        self.assertFalse(person_decisions.forget(self.data, 'none'))
        for at in (1.0, 2.0, 3.0):
            person_decisions.keep(self.data, pp.describe(bash_payload()), {'decision': 'allow'}, at)
        first = person_decisions.listing(self.data, limit=2)
        self.assertEqual([d['at'] for d in first], [3.0, 2.0])
        self.assertEqual([d['at'] for d in person_decisions.listing(self.data, before=2.0)], [1.0])
        self.assertTrue(person_decisions.forget(self.data, first[0]['id']))
        self.assertEqual([d['at'] for d in self.kept()], [2.0, 1.0])

    def pages(self, limit):
        """Every page of ``limit``, each asked for with the last decision of the one before."""
        read, last = [], {}
        while page := person_decisions.listing(self.data, limit=limit, **last):
            read.append(page)
            last = {'before': page[-1]['at'], 'before_seq': page[-1]['seq']}
        return read

    def test_paging_returns_each_of_several_kept_at_one_time_once(self):
        for at in (4.0, 5.0, 5.0, 5.0, 5.0, 6.0):
            person_decisions.keep(self.data, pp.describe(bash_payload()), {'decision': 'allow'}, at)
        newest_first = [d['id'] for d in self.kept()]
        for limit in (1, 2, 3, 4):
            self.assertEqual([d['id'] for page in self.pages(limit) for d in page], newest_first)
        # The last one read was deleted from the list: the page after it is the same.
        first = person_decisions.listing(self.data, limit=3)
        person_decisions.forget(self.data, first[-1]['id'])
        rest = person_decisions.listing(self.data, before=first[-1]['at'], before_seq=first[-1]['seq'])
        self.assertEqual([d['id'] for d in rest], newest_first[3:])


class RouteTests(unittest.TestCase):
    def test_only_the_persons_dashboard_reads_and_deletes_them(self):
        from fastapi.testclient import TestClient
        from dashboard_client import dashboard_client
        from imprint.api import app
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        record = pp.describe(bash_payload())
        person_decisions.keep(data, record, {'decision': 'allow'}, 5.0)
        bare = TestClient(app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))
        self.assertEqual(bare.get('/api/agents/decisions').status_code, 403)
        self.assertEqual(bare.delete(f"/api/agents/decisions/{record['id']}").status_code, 403)
        client = dashboard_client(app)
        [kept] = client.get('/api/agents/decisions').json()['decisions']
        self.assertEqual(kept['id'], record['id'])
        twin = pp.describe(bash_payload())
        person_decisions.keep(data, twin, {'decision': 'allow'}, 5.0)
        [newest] = client.get('/api/agents/decisions?limit=1').json()['decisions']
        self.assertEqual(newest['id'], twin['id'])
        self.assertEqual(client.get('/api/agents/decisions', params={'before': newest['at'], 'before_seq': newest['seq']})
                         .json()['decisions'], [kept])
        self.assertEqual(client.delete(f"/api/agents/decisions/{record['id']}").json(), {'deleted': record['id']})
        self.assertEqual(client.delete(f"/api/agents/decisions/{record['id']}").status_code, 404)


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
