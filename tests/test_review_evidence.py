"""A Task's review evidence names the revision behind every piece, and reading it changes nothing (ADR 0660).

GitHub is a stub at ``github._run`` behind the real gate, so what the summary
shows was recorded where the Dispatcher reads it. ``self.now`` is the clock.
"""

import contextlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from imprint import agent_activity, landing, needs_you, review_evidence, tasks, tasks_api
from imprint.dispatch import base_ci, github, pr_landing, prs, seen_checks, store
from imprint.page_reading import page_reading

REPO = 'octo/shop'
REMOTE = f'https://github.com/{REPO}.git'
A, B, C = 'a' * 40, 'b' * 40, 'c' * 40
WORKER = tasks.agent('work-1', 'Loch', 'claude-code')
REVIEWER = tasks.agent('review-1', 'Ness', 'codex')


def check(name: str, conclusion: str = 'SUCCESS', *, status: str = 'COMPLETED', ended: str = '2026-12-01T10:00:00Z') -> dict:
    return {'__typename': 'CheckRun', 'name': name, 'workflowName': 'CI', 'status': status, 'conclusion': conclusion,
            'startedAt': ended, 'completedAt': ended if conclusion else None,
            'detailsUrl': f'https://github.com/{REPO}/actions/runs/7/job/1'}


LINUX = check('test (ubuntu-latest)')
WINDOWS = check('test (windows-latest)')
RUNNING = check('test (ubuntu-latest)', '', status='IN_PROGRESS')


class EvidenceCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / 'data'
        env = patch.dict(os.environ, {'IMPRINT_DATA_DIR': str(self.data), 'IMPRINT_WORKSPACE': 'default'})
        env.start()
        self.addCleanup(env.stop)
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        for forget in (prs.reset, github._said_held.clear, landing.reset):
            forget()
            self.addCleanup(forget)
        self.now = 1_900_000_000.0
        self.open: list[dict] = []
        self.any: list[dict] = []
        self.runs: list[dict] = []
        self.asked: list[tuple] = []
        for stub in (patch('time.time', side_effect=lambda: self.now), patch.object(github, '_run', side_effect=self.gh),
                     patch.object(prs, 'available', return_value=True)):
            stub.start()
            self.addCleanup(stub.stop)
        self.said = io.StringIO()
        quiet = contextlib.redirect_stderr(self.said)
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        tasks.record_project_source('shop', REMOTE, 'dev')
        self.task = tasks.create('Sort the table', project='shop', status='ready', acceptance=['sorted'])['id']
        self.branch = f'task/{self.task[2:]}-sort'

    def gh(self, args, body, timeout):
        self.asked.append(tuple(args))
        if tuple(args) == ('api', 'rate_limit'):
            raise github.GitHubError('gh: not asked here')
        if args[:2] == ['pr', 'list'] or tuple(args[:2]) == ('pr', 'list'):
            return json.dumps(self.any if '--head' in args else self.open)
        if args[0] == 'api':
            return json.dumps({'workflow_runs': self.runs})
        raise AssertionError(args)

    def pull(self, head: str, checks: list[dict], *, number: int = 4, base: str = 'dev', decision: str = '',
             branch: str | None = None, state: str = 'OPEN', **more) -> dict:
        return {'number': number, 'url': f'https://github.com/{REPO}/pull/{number}', 'state': state, 'isDraft': False,
                'isCrossRepository': False, 'reviewDecision': decision, 'baseRefName': base,
                'headRefName': branch or self.branch, 'headRefOid': head, 'statusCheckRollup': checks, 'mergeCommit': None,
                'body': '', **more}

    def seen(self, *pulls: dict, after: float = 60) -> None:
        """The Dispatcher lists the open pull requests ``after`` seconds later."""
        self.now += after
        self.open = list(pulls)
        prs.reset()
        prs.open_pulls(REPO)

    def worked(self, commit: str = A, text: str = 'Sorted it.', *, branch: str | None = None) -> None:
        """The worker checkpoints ``commit`` and hands the Task to review."""
        self.now += 60
        tasks.claim(self.task, actor=WORKER)
        tasks.checkpoint(self.task, text, branch=branch or self.branch, commit=commit, actor=WORKER)
        tasks.move(self.task, 'review', actor=WORKER)

    def reviewed(self, status: str = 'done', actor: dict = REVIEWER, *comments: str) -> None:
        self.now += 60
        for text in comments:
            tasks.comment(self.task, text, actor=actor)
        tasks.move(self.task, status, actor=actor)

    def found(self, **landing_answer) -> dict:
        state = tasks.get(self.task)
        if landing_answer:
            state['landing'] = {'landed': False, 'reason': None, 'action': None, **landing_answer}
        return review_evidence.summary(state, tasks.history(self.task))


class NextActionTest(EvidenceCase):
    def test_nothing_is_shown_before_there_is_work(self):
        self.assertIsNone(self.found())

    def test_running_checks_name_ci_as_the_next_owner(self):
        self.worked()
        self.seen(self.pull(A, [RUNNING, check('lint')]))
        found = self.found()
        self.assertEqual((found['next']['state'], found['next']['owner']), ('running', 'CI'))
        self.assertIn('Wait for test (ubuntu-latest)', found['next']['advice'])
        self.assertEqual(found['checks']['outcome'], 'running')
        self.assertEqual(found['checks']['commit'], A)

    def test_a_queued_check_counts_as_running(self):
        self.worked()
        self.seen(self.pull(A, [check('lint'), check('build', '', status='QUEUED')]))
        self.assertEqual(self.found()['checks']['outcome'], 'running')

    def test_all_passed_on_the_reviewed_revision_goes_to_whoever_merges(self):
        self.worked()
        self.seen(self.pull(A, [LINUX, WINDOWS]))
        self.reviewed()
        yours = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual((yours['next']['state'], yours['next']['owner']), ('passed', 'you'))
        self.assertEqual(self.found(reason=landing.WAITING_DEPLOY)['next']['owner'], 'Land')
        self.assertFalse(yours['review']['stale'])
        self.assertEqual(yours['review']['commit'], A)

    def test_a_failed_check_is_never_ready(self):
        self.worked()
        self.seen(self.pull(A, [LINUX, check('test (windows-latest)', 'FAILURE')]))
        self.reviewed()
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual(found['next']['state'], 'failed')
        self.assertIn('test (windows-latest)', found['next']['advice'])

    def test_a_branch_without_ci_is_missing_a_result_and_not_passed(self):
        self.worked()
        self.seen(self.pull(A, []))
        self.reviewed()
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual((found['checks']['outcome'], found['next']['state']), ('missing', 'no_checks'))
        self.assertIn('names no checks', found['next']['advice'])

    def test_no_pull_request_means_no_ci_result_for_the_revision(self):
        self.worked()
        self.reviewed()
        found = self.found(reason=landing.WAITING_DEPLOY)
        self.assertEqual((found['next']['state'], found['next']['owner']), ('no_checks', 'Land'))
        self.assertIsNone(found['checks']['commit'])

    def test_a_hold_names_who_ends_it(self):
        self.worked()
        self.reviewed()
        found = self.found(reason=landing.CONFLICTS, action='Merge the base first.')
        self.assertEqual((found['next']['state'], found['next']['owner']), ('held', 'a worker'))
        self.assertEqual(found['next']['advice'], 'Merge the base first.')

    def test_done_without_a_review_is_said(self):
        self.worked()
        self.seen(self.pull(A, [LINUX]))
        self.now += 60
        tasks.move(self.task, 'in_progress', actor=tasks.USER)
        tasks.move(self.task, 'done', actor=tasks.USER)
        self.assertEqual(self.found(reason=landing.WAITING_MERGE)['next']['state'], 'unreviewed')

    def test_a_returned_task_goes_back_to_the_worker(self):
        self.worked()
        self.reviewed('ready')
        found = self.found()
        self.assertEqual((found['next']['state'], found['next']['owner']), ('working', 'the next worker'))
        self.assertEqual(found['review']['outcome'], 'returned')

    def test_a_landed_task_keeps_the_reviewed_and_the_landing_commit_apart(self):
        self.worked()
        self.seen(self.pull(A, [LINUX]))
        self.reviewed()
        base_ci_run = {'head_sha': C, 'head_branch': 'dev', 'event': 'push', 'status': 'completed', 'conclusion': 'success',
                       'html_url': f'https://github.com/{REPO}/actions/runs/9'}
        self.runs = [base_ci_run]
        base_ci._verdict(REPO, 'dev', C)
        tasks.comment(self.task, 'Deployed it.', actor={'kind': 'system'},
                      dispatch={'run': 'r1', 'role': 'land', 'outcome': 'deployed', 'started': True, 'landing': {'reviewed': A, 'commit': C}})
        found = self.found(landed=True)
        self.assertEqual(found['next']['state'], 'landed')
        self.assertEqual((found['landed']['commit'], found['landed']['reviewed'], found['review']['commit']), (C, A, A))
        run = found['landed']['checks'][0]
        self.assertEqual((run['trigger'], run['outcome'], run['source']), ('push', 'passed', 'observed from CI'))


class RevisionTest(EvidenceCase):
    def test_a_new_head_makes_the_verdict_stale_with_its_own_revision(self):
        self.worked()
        self.seen(self.pull(A, [LINUX, WINDOWS]))
        self.reviewed()
        self.seen(self.pull(B, [RUNNING]))
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual(found['next']['state'], 'new_commit')
        self.assertIn('refer to aaaaaaa', found['next']['advice'])
        self.assertIn('wait for checks on bbbbbbb', found['next']['advice'])
        self.assertEqual((found['review']['stale'], found['review']['commit']), (True, A))
        self.assertEqual((found['checks']['commit'], found['checks']['outcome']), (B, 'running'))

    def test_a_new_head_never_takes_over_the_old_heads_green_result(self):
        self.worked()
        self.seen(self.pull(A, [LINUX, WINDOWS]))
        self.reviewed()
        self.seen(self.pull(B, [LINUX, WINDOWS]))  # green too, but nobody reviewed it
        self.assertEqual(self.found(reason=landing.WAITING_MERGE)['next']['state'], 'new_commit')
        self.seen(self.pull(B, []))
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual(found['checks']['outcome'], 'missing')
        self.assertEqual({item['outcome'] for item in found['checks']['items']}, {'missing'})

    def test_a_check_that_has_not_reported_on_the_new_head_is_missing(self):
        self.worked()
        self.seen(self.pull(A, [LINUX, WINDOWS]))
        self.worked_again(B)
        self.seen(self.pull(B, [LINUX]))
        self.reviewed()
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertFalse(found['review']['stale'])
        self.assertEqual((found['checks']['outcome'], found['next']['state']), ('missing', 'no_checks'))
        self.assertIn('test (windows-latest) ran on aaaaaaa', ' '.join(found['checks']['notes']))

    def worked_again(self, commit: str) -> None:
        self.now += 60
        tasks.move(self.task, 'ready', actor=REVIEWER)
        self.worked(commit)

    def test_a_checkpoint_newer_than_githubs_answer_is_the_current_head(self):
        self.worked()
        self.seen(self.pull(A, [LINUX]))
        self.worked_again(B)
        self.reviewed()
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual((found['head']['commit'], found['head']['source']), (B, 'reported in a checkpoint'))
        self.assertEqual((found['checks']['commit'], found['checks']['current']), (A, False))
        self.assertEqual(found['next']['state'], 'unknown')

    def test_an_earlier_verdict_stays_with_its_revision(self):
        self.worked()
        self.worked_again(B)
        self.reviewed()
        found = self.found()
        self.assertEqual((found['review']['outcome'], found['review']['commit']), ('passed', B))
        self.assertEqual([(v['outcome'], v['commit']) for v in found['earlier']], [('returned', A)])

    def test_reopening_a_task_makes_its_verdict_stale(self):
        self.worked()
        self.reviewed()
        self.now += 60
        tasks.move(self.task, 'review', actor=tasks.USER)
        found = self.found()
        self.assertTrue(found['review']['stale'])
        self.assertEqual(found['next']['state'], 'new_commit')

    def test_results_from_before_the_base_changed_do_not_count(self):
        self.worked()
        self.seen(self.pull(A, [LINUX]))
        self.reviewed()
        self.seen(self.pull(A, [LINUX], base='release'))
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual((found['base']['branch'], found['checks']['outcome']), ('release', 'missing'))
        self.assertNotEqual(found['next']['state'], 'passed')

    def test_an_old_answer_is_not_the_current_status(self):
        self.worked()
        self.seen(self.pull(A, [LINUX]))
        self.reviewed()
        self.now += review_evidence.FRESH_FOR + 1
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual(found['next']['state'], 'offline')
        self.assertIn('Do not infer', found['next']['advice'])
        self.assertFalse(found['checks']['fresh'])
        self.assertIn('when last seen', found['checks']['text'])

    def test_lands_merge_carries_the_reviewed_revision_only_as_its_note_says(self):
        self.worked()
        self.reviewed()
        land = f'land/{self.task}-sort'
        self.now += 60
        tasks.comment(self.task, f'Imprint opened pull request #9 for this Task into dev (head {land}) (prepared {C}) '
                                 f'{pr_landing.WAITS}: https://github.com/{REPO}/pull/9', actor={'kind': 'system'})
        self.seen(self.pull(C, [LINUX], number=9, branch=land))
        carried = self.found(reason=landing.WAITING_MERGE)
        self.seen(self.pull(B, [LINUX], number=9, branch=land))
        pushed = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual((carried['head']['commit'], carried['head']['change'], carried['review']['stale']), (C, A, False))
        self.assertEqual(carried['next']['state'], 'passed')
        self.assertEqual((pushed['head']['change'], pushed['next']['state']), (None, 'new_commit'))

    def test_head_base_merge_and_landing_commits_stay_apart(self):
        base = 'd' * 40
        self.now += 60
        tasks.claim(self.task, actor=WORKER)
        tasks.release(self.task, actor=WORKER)
        self.now += 60
        starter = tasks.agent('dispatch:r1', None, 'claude-code')
        tasks.claim(self.task, actor=starter)
        tasks.checkpoint(self.task, f'Started on {self.branch}, made from dev at {base}.', branch=self.branch, actor=starter)
        tasks.release(self.task, actor=starter)
        self.worked()
        self.seen(self.pull(A, [LINUX], mergeCommit={'oid': C}))
        found = self.found()
        self.assertEqual((found['head']['commit'], found['base']['commit'], found['pull']['merge_commit']), (A, base, C))
        self.assertIsNone(found['base']['tested_merge'])
        self.assertIn('does not name that commit', found['base']['notes'][0])

    def test_a_closed_or_merged_pull_request_is_not_ready(self):
        self.worked()
        self.seen(self.pull(A, [LINUX]))
        self.reviewed()
        self.seen()  # no longer among the open ones
        self.assertEqual(self.found(reason=landing.WAITING_MERGE)['next']['state'], 'ended')
        self.any = [self.pull(A, [LINUX], state='MERGED', mergeCommit={'oid': C})]
        self.now += 60
        prs.find(REMOTE, self.branch, refresh=True)
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual((found['next']['state'], found['pull']['merge_commit']), ('merged', C))


class ApprovalTest(EvidenceCase):
    def test_a_withdrawn_approval_is_not_an_approval(self):
        self.worked()
        self.seen(self.pull(A, [LINUX], decision='REVIEW_REQUIRED'))
        self.reviewed()
        self.seen(self.pull(A, [LINUX], decision='APPROVED'))
        self.assertEqual(self.found(reason=landing.WAITING_MERGE)['approval']['outcome'], 'approved')
        self.seen(self.pull(A, [LINUX], decision='CHANGES_REQUESTED'))
        self.assertEqual(self.found(reason=landing.WAITING_MERGE)['next']['state'], 'approval_withdrawn')
        self.seen(self.pull(A, [LINUX], decision='REVIEW_REQUIRED'))
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual((found['approval']['outcome'], found['next']['state']), ('withdrawn', 'approval_withdrawn'))

    def test_an_approval_stays_with_the_revision_it_was_first_seen_on(self):
        self.worked()
        self.seen(self.pull(A, [LINUX]))
        self.seen(self.pull(A, [LINUX], decision='APPROVED'))
        self.seen(self.pull(B, [LINUX], decision='APPROVED'))
        self.now += 1
        tasks.move(self.task, 'in_progress', actor=tasks.USER)
        tasks.move(self.task, 'done', actor=tasks.USER)
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual((found['approval']['commit'], found['approval']['stale']), (A, True))
        self.assertEqual(found['next']['state'], 'new_commit')

    def test_an_approval_already_there_says_not_which_revision(self):
        self.worked()
        self.seen(self.pull(A, [LINUX], decision='APPROVED'))
        self.now += 1
        tasks.move(self.task, 'in_progress', actor=tasks.USER)
        tasks.move(self.task, 'done', actor=tasks.USER)
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertIsNone(found['approval']['stale'])
        self.assertEqual(found['next']['state'], 'unreviewed')

    def test_the_summary_moves_nothing_whatever_it_finds(self):
        self.worked()
        self.seen(self.pull(A, [LINUX], decision='APPROVED'))
        before = tasks.history(self.task)
        self.found()
        self.assertEqual(tasks.history(self.task), before)
        self.assertEqual(tasks.get(self.task)['status'], 'review')


class LabelTest(EvidenceCase):
    def test_reported_and_observed_checks_carry_different_labels(self):
        self.worked(text='Sorted.\nCHECK: tests/test_sort.py — passed (Windows 11 x64)')
        self.seen(self.pull(A, [LINUX]))
        self.reviewed('done', REVIEWER, 'Read it all.\n- CHECK: `npm test` — failed (macOS arm64) https://ci.example/9\n'
                                        'CHECK: sort by hand -- skipped')
        found = self.found()
        self.assertEqual(found['checks']['source'], 'observed from CI')
        self.assertEqual([(c['name'], c['outcome'], c['source'], c['commit'], c['current']) for c in found['reported']], [
            ('sort by hand', 'skipped', 'reported by reviewer', A, True),
            ('npm test', 'failed', 'reported by reviewer', A, True),
            ('tests/test_sort.py', 'passed', 'reported by worker', A, True)])
        self.assertEqual((found['reported'][1]['os'], found['reported'][1]['arch'], found['reported'][1]['url']),
                         ('macos', 'arm64', 'https://ci.example/9'))

    def test_a_reported_pass_never_stands_in_for_ci(self):
        self.worked()
        self.seen(self.pull(A, []))
        self.reviewed('done', REVIEWER, 'CHECK: the whole suite — passed (Linux)')
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual((found['checks']['outcome'], found['next']['state']), ('missing', 'no_checks'))

    def test_reports_about_an_older_revision_say_so(self):
        self.worked(text='CHECK: tests — passed')
        self.reviewed('ready')
        self.worked(B)
        reported = self.found()['reported']
        self.assertEqual([(c['commit'], c['current']) for c in reported], [(A, False)])

    def test_missing_skipped_pending_and_unknown_are_told_apart(self):
        said = {name: seen_checks.check_facts(entry)['outcome'] for name, entry in {
            'passed': check('a'), 'failed': check('a', 'TIMED_OUT'), 'skipped': check('a', 'SKIPPED'),
            'neutral': check('a', 'NEUTRAL'), 'running': RUNNING, 'queued': check('a', '', status='QUEUED'),
            'cancelled': check('a', 'CANCELLED'), 'stale': check('a', 'STALE'), 'new word': check('a', 'SOMETHING'),
            'status': {'context': 'deploy', 'state': 'PENDING'}, 'expected': {'context': 'deploy', 'state': 'EXPECTED'},
        }.items()}
        self.assertEqual(said, {
            'passed': 'passed', 'failed': 'failed', 'skipped': 'skipped', 'neutral': 'neutral', 'running': 'running',
            'queued': 'queued', 'cancelled': 'unknown', 'stale': 'unknown', 'new word': 'unknown', 'status': 'queued',
            'expected': 'missing'})
        overall = review_evidence._overall
        self.assertEqual([overall(o) for o in ([], ['skipped'], ['passed', 'skipped'], ['passed', 'unknown'],
                                               ['passed', 'queued'], ['running', 'failed'], ['neutral'])],
                         ['missing', 'skipped', 'passed', 'unknown', 'running', 'failed', 'unknown'])

    def test_a_linux_only_pull_request_names_what_it_does_not_cover(self):
        tasks.edit(self.task, platform='windows-x64')
        self.worked()
        self.seen(self.pull(A, [LINUX, check('lint')]))
        self.reviewed()
        found = self.found(reason=landing.WAITING_MERGE)
        self.assertEqual([(p['os'], p['outcome']) for p in found['native']['platforms']], [('linux', 'passed')])
        self.assertEqual(found['native']['covered'], 'missing')
        notes = ' '.join(found['native']['notes'])
        self.assertIn('No passed check names Windows or macOS.', notes)
        self.assertIn('1 check does not name a platform.', notes)
        self.assertIn('still needs evidence', found['next']['advice'])

    def test_a_platform_is_covered_by_a_native_check_only(self):
        tasks.edit(self.task, platform='linux-arm64')
        self.worked()
        self.seen(self.pull(A, [check('test (linux arm64, qemu)'), check('test (ubuntu-latest)')]))
        self.assertEqual(self.found()['native']['covered'], 'missing')
        self.now += 60
        tasks.comment(self.task, 'CHECK: tests — passed (Linux arm64)', actor=REVIEWER)
        self.assertEqual(self.found()['native']['covered'], 'reported')
        self.seen(self.pull(A, [check('test (ubuntu-24.04-arm)')]))
        self.assertEqual(self.found()['native']['covered'], 'observed')

    def test_independence_names_both_clients_and_never_guesses_the_provider(self):
        for reviewer, relation in ((REVIEWER, 'different_client'), (tasks.agent('other', 'Bo', 'claude-code'), 'same_client'),
                                   (tasks.agent('other', 'Bo', None), 'unknown'), (tasks.USER, 'person')):
            with self.subTest(relation):
                self.worked()
                self.reviewed('ready', reviewer)
                found = self.found()['independence']
                self.assertEqual((found['relation'], found['worker_client'], found['provider']),
                                 (relation, 'claude-code', 'unknown'))


class ReadingTest(EvidenceCase):
    def fingerprint(self) -> list:
        """Every row of every store in the data folder."""
        found = []
        for path in sorted(self.data.rglob('*.sqlite3')):
            with contextlib.closing(sqlite3.connect(path)) as conn:
                for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name").fetchall():
                    found.append((path.name, name, conn.execute(f'SELECT * FROM "{name}"').fetchall()))
        return found

    def test_reading_asks_github_nothing_and_writes_nothing(self):
        self.worked()
        self.seen(self.pull(A, [LINUX]))
        self.reviewed()
        self.found()
        before, self.asked[:] = self.fingerprint(), []
        with page_reading():
            state, history = tasks.get(self.task), tasks.history(self.task)
            self.assertTrue(review_evidence.summary(state, history))
            rows = [{'task': self.task}]
            review_evidence.attach(rows, [state], 'default')
        self.assertIn('evidence', rows[0])
        self.assertEqual(self.asked, [])
        self.assertEqual(self.fingerprint(), before)

    def test_reading_makes_no_store_where_there_is_none(self):
        self.worked()
        store._db_path().unlink(missing_ok=True)
        self.assertEqual(seen_checks.pulls_of([self.branch], [self.branch]), [])
        self.assertFalse(store._db_path().exists())

    def test_the_task_page_and_waiting_to_land_both_carry_it(self):
        self.worked()
        self.seen(self.pull(A, [LINUX, check('lint', 'FAILURE')]))
        self.reviewed()
        app = FastAPI()
        app.include_router(tasks_api.router)
        with TestClient(app, base_url='http://127.0.0.1') as client:
            answer = client.get(f'{tasks_api.router.prefix}/{self.task}').json()
        self.assertEqual(answer['evidence']['checks']['commit'], A)
        waits = {self.task: {'landed': False, 'reason': landing.WAITING_MERGE, 'since': self.now}}
        with patch.object(landing, 'refresh', return_value=waits):
            row = next(r for r in needs_you.rows()['rows'] if r['kind'] == 'landing')
        self.assertEqual(row['evidence']['next']['state'], 'failed')
        self.assertEqual([item['name'] for item in row['evidence']['checks']['items']], ['lint'])

    def test_a_summary_that_cannot_be_read_says_so_and_keeps_the_list(self):
        self.worked()
        self.reviewed()
        rows = [{'task': self.task}]
        with patch.object(review_evidence, '_checks', side_effect=KeyError('gone')):
            review_evidence.attach(rows, [tasks.get(self.task)], 'default')
        self.assertEqual(rows[0]['evidence']['next']['state'], 'unknown')
        self.assertIn('could not read', self.said.getvalue())


class RecordingTest(EvidenceCase):
    def rows(self) -> list[dict]:
        return seen_checks.pulls_of([self.branch], [])

    def test_each_head_and_base_keeps_its_own_row(self):
        for head, base in ((A, 'dev'), (B, 'dev'), (B, 'release')):
            self.seen(self.pull(head, [LINUX], base=base))
        self.assertEqual([(r['head'], r['base'], r['seen_at'] - r['first_at']) for r in self.rows()],
                         [(A, 'dev', 0), (B, 'dev', 0), (B, 'release', 0)])

    def test_a_check_keeps_its_facts(self):
        self.seen(self.pull(A, [check('test (macos-15, arm64)')]))
        [item] = self.rows()[0]['checks']
        self.assertEqual({key: item[key] for key in ('name', 'workflow', 'status', 'conclusion', 'os', 'arch', 'emulated',
                                                     'trigger')},
                         {'name': 'test (macos-15, arm64)', 'workflow': 'CI', 'status': 'completed', 'conclusion': 'success',
                          'os': 'macos', 'arch': 'arm64', 'emulated': None, 'trigger': None})
        self.assertIn('/actions/runs/7', item['url'])

    def test_a_forks_branch_of_the_same_name_is_not_the_tasks(self):
        self.seen(self.pull(A, [LINUX], isCrossRepository=True))
        self.assertEqual(self.rows(), [])

    def test_another_repositorys_branch_of_the_same_name_is_not_the_tasks(self):
        self.worked()
        prs.reset()
        self.open = [self.pull(A, [LINUX])]
        prs.open_pulls('octo/other')
        self.assertIsNone(self.found()['pull'])

    def test_a_shared_branch_counts_only_at_a_commit_of_the_task(self):
        self.worked(branch='sorting')
        self.seen(self.pull(B, [LINUX], branch='sorting'))
        self.assertIsNone(self.found()['pull'])
        self.seen(self.pull(A, [LINUX], branch='sorting', number=5))
        self.assertEqual(self.found()['pull']['number'], 5)

    def test_the_base_branchs_own_pull_request_is_never_the_tasks(self):
        self.worked(branch='dev')
        self.seen(self.pull(A, [LINUX], branch='dev', base='main'))
        self.assertIsNone(self.found()['pull'])

    def test_an_answer_a_page_read_got_is_kept_by_the_next_other_reader(self):
        self.open = [self.pull(A, [LINUX])]
        with page_reading():
            prs.open_pulls(REPO)
            self.assertEqual(self.rows(), [])
        self.now += 30
        prs.open_pulls(REPO)
        self.assertEqual(len([a for a in self.asked if a[0] == 'pr']), 1)
        self.assertEqual([row['seen_at'] for row in self.rows()], [self.now - 30])

    def test_a_store_that_cannot_be_written_does_not_stop_the_dispatcher(self):
        self.open = [self.pull(A, [LINUX])]
        with patch.object(store, '_connect', side_effect=sqlite3.OperationalError('database is locked')):
            seen_checks.remember(REPO, self.open)
        self.assertIn('database is locked', self.said.getvalue())

    def test_old_revisions_are_forgotten(self):
        self.seen(self.pull(A, [LINUX]))
        self.seen(self.pull(B, [LINUX]), after=seen_checks.KEPT + 1)
        self.assertEqual([row['head'] for row in self.rows()], [B])


if __name__ == '__main__':
    unittest.main()
