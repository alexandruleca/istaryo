"""Mend repairs: ask through mend_repair; Imprint re-checks (ADR 0313 / T-eanp8)."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import agent_activity, processes, server, session_env, tasks, workspace_policy
from imprint.dispatch import git, guards, mending, repairs, store
from imprint.tasks.actors import SYSTEM

from gone_process import gone_pid as _gone_pid
from test_dispatch_symptoms import BoardCase


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(['git', '-C', str(cwd), *args], capture_output=True, text=True, check=True).stdout.strip()


def _commit(cwd: Path, path: str, text: str, message: str) -> str:
    (cwd / path).parent.mkdir(parents=True, exist_ok=True)
    (cwd / path).write_text(text)
    _git(cwd, 'add', path)
    _git(cwd, 'commit', '-qm', message)
    return _git(cwd, 'rev-parse', 'HEAD')


class RepairCase(BoardCase):
    def setUp(self):
        super().setUp()
        self.run_id = 'mend-repair-1'
        store.add({
            'id': self.run_id, 'workspace': 'default', 'task': self.task, 'title': 'pass_over',
            'project': 'shop', 'client': 'claude-code', 'role': 'mend',
            'started_at': time.time(), 'pid': os.getpid(),
            'refs': json.dumps({'symptom': {'kind': 'pass_over', 'id': 's1', 'task': self.task,
                                            'workspace': 'default', 'project': 'shop'},
                               'skip_claim': True}),
        })
        self.env = patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': self.run_id})
        self.env.start()
        self.addCleanup(self.env.stop)

    def ask(self, repair, **kwargs):
        return repairs.request(repair, workspace='default', **kwargs)


class GateTests(RepairCase):
    def test_only_a_running_mending_may_ask(self):
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': ''}, clear=False):
            os.environ.pop('IMPRINT_DISPATCH_RUN', None)
            with self.assertRaises(repairs.RepairError):
                repairs.request('comment_instructions', task=self.task, instructions='1. do it')
        store.update(self.run_id, ended_at=time.time(), outcome='mended')
        with self.assertRaises(repairs.RepairError):
            self.ask('comment_instructions', task=self.task, instructions='1. do it')

    def test_unknown_repair_is_refused_at_the_gate(self):
        with self.assertRaises(repairs.RepairError):
            self.ask('merge_branch')

    def test_the_refusal_says_which_check_failed(self):
        # T-ensf0: a Cursor CLI mending whose server never got the run was told only
        # that it was no running mending, and could not tell why.
        def refusal():
            with self.assertRaises(repairs.RepairError) as raised:
                self.ask('comment_instructions', task=self.task, instructions='1. do it')
            message = str(raised.exception)
            self.assertTrue(message.startswith('mend_repair is only for a running mending session: '), message)
            return message
        os.environ.pop('IMPRINT_DISPATCH_RUN', None)
        self.assertIn("this Istaryo server's environment has no IMPRINT_DISPATCH_RUN", refusal())
        self.assertIn('`istaryo connect <client>`', refusal())
        os.environ['IMPRINT_DISPATCH_RUN'] = 'gone-run'
        self.assertIn('run gone-run is not one of the Dispatcher runs on this device', refusal())
        store.add({'id': 'work-run-1', 'workspace': 'default', 'task': self.task, 'title': 'work',
                   'project': 'shop', 'client': 'cursor', 'role': 'work', 'started_at': time.time()})
        os.environ['IMPRINT_DISPATCH_RUN'] = 'work-run-1'
        self.assertIn('run work-run-1 is a work run, not a mending', refusal())
        os.environ['IMPRINT_DISPATCH_RUN'] = self.run_id
        store.update(self.run_id, ended_at=time.time(), outcome='mended')
        self.assertIn(f'run {self.run_id} has ended', refusal())
        self.assertEqual(mending.list_log(workspace='default'), [])  # a refusal at the gate logs nothing

    def test_a_cursor_cli_mending_reaches_the_check_through_its_forwarded_run(self):
        # Cursor CLI gives its server only what Istaryo's entry forwards (ADR 0264):
        # the expanded run id reaches the repair's own check, which decides.
        store.update(self.run_id, client='cursor')
        os.environ['IMPRINT_DISPATCH_RUN'] = self.run_id
        session_env.drop_unexpanded(os.environ)
        refused = self.ask('comment_instructions', task=self.task, instructions='merge the base somehow')
        self.assertFalse(refused['performed'])
        self.assertIn('numbered', refused['reason'])
        self.assertTrue(self.ask('comment_instructions', task=self.task, instructions='1. Merge the base')['performed'])
        # Outside a Dispatched run the reference stays unexpanded: no run, and the refusal says so.
        os.environ['IMPRINT_DISPATCH_RUN'] = '${env:IMPRINT_DISPATCH_RUN}'
        session_env.drop_unexpanded(os.environ)
        with self.assertRaisesRegex(repairs.RepairError, 'no IMPRINT_DISPATCH_RUN'):
            self.ask('comment_instructions', task=self.task, instructions='1. Merge the base')


class CommentInstructionsTests(RepairCase):
    def test_numbered_instructions_are_commented(self):
        result = self.ask('comment_instructions', task=self.task,
                          instructions='1. Fetch origin/dev\n2. Re-run the review')
        self.assertTrue(result['performed'])
        comments = [c['text'] for c in tasks.get(self.task)['comments']]
        self.assertTrue(any('1. Fetch origin/dev' in text for text in comments))
        logged = mending.list_log(workspace='default')
        self.assertTrue(any(e['outcome'] == 'performed' and 'comment_instructions' in (e.get('detail') or '')
                            for e in logged))

    def test_unnumbered_text_is_refused(self):
        result = self.ask('comment_instructions', task=self.task, instructions='just fix it somehow')
        self.assertFalse(result['performed'])
        self.assertIn('numbered', result['reason'])


class LiveHolderTests(RepairCase):
    def test_live_interactive_holder_blocks_task_repairs(self):
        agent = tasks.agent('conversation:live-holder', name='forge', client='codex')
        tasks.claim(self.task, actor=agent, pid=os.getpid())
        for repair, kwargs in (
            ('comment_instructions', {'instructions': '1. step'}),
            ('release_claim', {}),
            ('remove_blocker', {'blocker': 'T-other'}),
            ('repoint_handoff', {}),
        ):
            with self.subTest(repair=repair):
                result = self.ask(repair, task=self.task, **kwargs)
                self.assertFalse(result['performed'], result)
                self.assertIn('live interactive', result['reason'])
        logged = [e for e in mending.list_log(workspace='default') if e['outcome'] == 'refused']
        self.assertEqual(len(logged), 4)
        self.assertEqual({entry['run_id'] for entry in logged}, {self.run_id})

        mending.finish_mending(store.get(self.run_id), tasks.get(self.task), 'mend-test', exit_code=0)
        comment = tasks.get(self.task)['comments'][-1]
        self.assertIn('Refused repairs', comment['text'])
        self.assertEqual(comment['to'], ['holder'])


class ReleaseClaimTests(RepairCase):
    def test_stale_claim_with_gone_process_is_released(self):
        agent = tasks.agent('conversation:gone-holder', name='anvil', client='codex')
        tasks.claim(self.task, actor=agent, pid=_gone_pid())
        state = tasks.get(self.task)
        self.assertTrue(state.get('stale'))
        result = self.ask('release_claim', task=self.task, evidence='holder process ended')
        self.assertTrue(result['performed'], result)
        after = tasks.get(self.task)
        self.assertFalse(after.get('stale'))
        self.assertIsNone(after.get('holder'))
        self.assertEqual(after['status'], state['status'])

    def test_stale_claim_with_live_process_is_refused(self):
        agent = tasks.agent('conversation:slow-holder', name='bellows', client='codex')
        # Claim with a dead pid so the Board marks it Stale, then pretend the process is alive
        # when Mend re-checks (timeout-stale with a still-running holder).
        tasks.claim(self.task, actor=agent, pid=_gone_pid())
        self.assertTrue(tasks.get(self.task).get('stale'))
        with patch.object(repairs, '_process_alive', return_value=True):
            result = self.ask('release_claim', task=self.task)
        self.assertFalse(result['performed'], result)
        self.assertIn('still alive', result['reason'])
        self.assertTrue(tasks.get(self.task).get('stale'))


class RerunCiTests(RepairCase):
    def test_failed_run_is_rerun_once_and_second_is_refused(self):
        views = [
            json.dumps({'databaseId': 99, 'status': 'completed', 'conclusion': 'failure',
                        'url': 'https://github.com/o/r/actions/runs/99', 'name': 'ci'}),
        ]

        def fake_gh(*args, **kwargs):
            if args[:2] == ('run', 'view'):
                return views[0]
            if args[:2] == ('run', 'rerun'):
                return ''
            raise AssertionError(args)

        with patch.object(repairs.prs, 'available', return_value=True), \
             patch.object(repairs.prs, '_gh', side_effect=fake_gh):
            first = self.ask('rerun_ci', run_id='99')
            self.assertTrue(first['performed'], first)
            second = self.ask('rerun_ci', run_id='99')
            self.assertFalse(second['performed'], second)
            self.assertIn('already re-run', second['reason'])

    def test_live_holder_on_explicit_or_mending_task_blocks_rerun(self):
        agent = tasks.agent('conversation:ci-holder', name='ci-holder', client='codex')
        other = tasks.create('Other work', project='shop', status='ready', acceptance=['done'])['id']
        tasks.claim(other, actor=agent, pid=os.getpid())
        with patch.object(repairs.prs, '_gh') as gh:
            explicit = self.ask('rerun_ci', task=other, run_id='99')
            tasks.claim(self.task, actor=agent, pid=os.getpid())
            implicit = self.ask('rerun_ci', run_id='99')
            gh.assert_not_called()
        for result in (explicit, implicit):
            self.assertFalse(result['performed'])
            self.assertIn('live interactive', result['reason'])

    def test_overlapping_views_issue_one_rerun(self):
        calls = []
        interleaved = []

        def fake_gh(*args, **kwargs):
            calls.append(args[:2])
            if args[:2] == ('run', 'view'):
                if len(calls) == 1:
                    interleaved.append(self.ask('rerun_ci', run_id='99'))
                return json.dumps({'databaseId': 99, 'status': 'completed', 'conclusion': 'failure'})
            return ''

        with patch.object(repairs.prs, 'available', return_value=True), \
             patch.object(repairs.prs, '_gh', side_effect=fake_gh):
            outer = self.ask('rerun_ci', run_id='00099')
        self.assertTrue(interleaved[0]['performed'])
        self.assertFalse(outer['performed'])
        self.assertEqual(calls.count(('run', 'rerun')), 1)

    def test_holder_who_claims_during_ci_lookup_blocks_submission(self):
        agent = tasks.agent('conversation:ci-late-holder', name='late-holder', client='codex')

        def fake_gh(*args, **kwargs):
            self.assertEqual(args[:2], ('run', 'view'))
            tasks.claim(self.task, actor=agent, pid=os.getpid())
            return json.dumps({'databaseId': 99, 'status': 'completed', 'conclusion': 'failure'})

        with patch.object(repairs.prs, 'available', return_value=True), \
             patch.object(repairs.prs, '_gh', side_effect=fake_gh):
            result = self.ask('rerun_ci', run_id='99')
        self.assertFalse(result['performed'])
        self.assertIn('live interactive', result['reason'])

    def test_uncertain_submission_keeps_reservation(self):
        def fake_gh(*args, **kwargs):
            if args[:2] == ('run', 'view'):
                return json.dumps({'databaseId': 99, 'status': 'completed', 'conclusion': 'cancelled'})
            raise repairs.prs.GitHubError('timed out')

        with patch.object(repairs.prs, 'available', return_value=True), \
             patch.object(repairs.prs, '_gh', side_effect=fake_gh) as gh:
            first = self.ask('rerun_ci', run_id='99')
            second = self.ask('rerun_ci', run_id='99')
        self.assertFalse(first['performed'])
        self.assertIn('reservation kept', first['reason'])
        self.assertFalse(second['performed'])
        self.assertEqual(sum(call.args[:2] == ('run', 'rerun') for call in gh.call_args_list), 1)

    def test_successful_run_is_refused(self):
        with patch.object(repairs.prs, 'available', return_value=True), \
             patch.object(repairs.prs, '_gh', return_value=json.dumps({
                 'databaseId': 7, 'status': 'completed', 'conclusion': 'success', 'url': '', 'name': 'ci'})):
            result = self.ask('rerun_ci', run_id='7')
        self.assertFalse(result['performed'])
        self.assertIn('success', result['reason'])


class RemoveBlockerTests(RepairCase):
    def setUp(self):
        super().setUp()
        self.repo = self.root / 'code' / 'shop'
        # BoardCase already made the shop folder; turn it into a git repo.
        if not (self.repo / '.git').exists():
            _git(self.repo, 'init', '-q', '-b', 'dev')
            _git(self.repo, 'config', 'user.name', 'Alex Example')
            _git(self.repo, 'config', 'user.email', 'alex@example.test')
            _commit(self.repo, 'README.md', 'start\n', 'start')

    def test_landed_blocker_is_removed(self):
        blocker = tasks.create('Landed work', project='shop', status='ready',
                               acceptance=['landed'])['id']
        agent = tasks.agent('conversation:blocker-worker', name='smith', client='codex')
        tasks.claim(blocker, actor=agent)
        _git(self.repo, 'checkout', '-qb', f'task/{blocker[2:]}-work')
        tip = _commit(self.repo, 'done.txt', 'yes\n', f'{blocker} land me')
        _git(self.repo, 'checkout', '-q', 'dev')
        _git(self.repo, 'merge', '--ff-only', '-q', f'task/{blocker[2:]}-work')
        tasks.checkpoint(blocker, 'done', branch=f'task/{blocker[2:]}-work', commit=tip, actor=agent)
        tasks.move(blocker, 'review', actor=agent)
        tasks.move(blocker, 'done')
        tasks.link(self.task, add_blockers=[blocker])
        guards._blockers_landed.clear()
        result = self.ask('remove_blocker', task=self.task, blocker=blocker, evidence='on base')
        self.assertTrue(result['performed'], result)
        self.assertNotIn(blocker, tasks.get(self.task).get('blockers', []))

    def test_blocker_not_landed_is_refused(self):
        blocker = tasks.create('Unlanded work', project='shop', status='ready',
                               acceptance=['still open'])['id']
        agent = tasks.agent('conversation:open-blocker', name='tongs', client='codex')
        tasks.claim(blocker, actor=agent)
        tip = 'b' * 40
        tasks.checkpoint(blocker, 'done on another machine', branch=f'task/{blocker[2:]}-work',
                         commit=tip, actor=agent)
        tasks.move(blocker, 'review', actor=agent)
        tasks.move(blocker, 'done')
        tasks.link(self.task, add_blockers=[blocker])
        guards._blockers_landed.clear()
        result = self.ask('remove_blocker', task=self.task, blocker=blocker)
        self.assertFalse(result['performed'], result)
        self.assertIn('not proven', result['reason'])
        self.assertIn(blocker, tasks.get(self.task).get('blockers', []))


class RepointHandoffTests(RepairCase):
    NOTE = 'refs/notes/semantic-release-v1.0.0-dev.16'

    def setUp(self):
        super().setUp()
        self.bare = self.root / 'remote.git'
        _git(self.root, 'init', '-q', '--bare', str(self.bare))
        self.repo = self.root / 'code' / 'shop'
        if (self.repo / '.git').exists():
            shutil.rmtree(self.repo / '.git')
        _git(self.repo, 'init', '-q', '-b', 'dev')
        _git(self.repo, 'config', 'user.name', 'Alex Example')
        _git(self.repo, 'config', 'user.email', 'alex@example.test')
        _commit(self.repo, 'README.md', 'start\n', 'start')
        _git(self.repo, 'remote', 'add', 'origin', str(self.bare))
        _git(self.repo, 'push', '-q', '-u', 'origin', 'dev')

    def unpushed_checkpoint(self):
        branch = f'task/{self.task[2:]}-work'
        _git(self.repo, 'checkout', '-qb', branch)
        pushed = _commit(self.repo, 'a.txt', 'pushed', f'{self.task} pushed tip')
        _git(self.repo, 'push', '-q', '-u', 'origin', branch)
        recorded = _commit(self.repo, 'b.txt', 'local only', f'{self.task} never pushed')
        agent = tasks.agent('conversation:repoint', name='quench', client='codex')
        tasks.claim(self.task, actor=agent)
        tasks.checkpoint(self.task, 'review merge on Outpost', branch=branch, commit=recorded, actor=agent)
        tasks.release(self.task, actor=agent)
        return branch, pushed, recorded

    def test_unpushed_recorded_commit_is_repointed_to_remote_tip(self):
        branch, pushed, _ = self.unpushed_checkpoint()
        result = self.ask('repoint_handoff', task=self.task, evidence='commit only on Outpost')
        self.assertTrue(result['performed'], result)
        handoff = tasks.handoff(self.task)
        self.assertEqual(handoff.get('commit'), pushed)
        self.assertEqual(handoff.get('branch'), branch)

    def test_checkpoint_object_from_another_device_can_be_absent_locally(self):
        branch, pushed, _ = self.unpushed_checkpoint()
        tasks.system_checkpoint(self.task, 'different device', branch=branch, commit='a' * 40)
        result = self.ask('repoint_handoff', task=self.task)
        self.assertTrue(result['performed'], result)
        self.assertEqual(tasks.handoff(self.task)['commit'], pushed)

    def clone_with_unfetched_note(self, pushed):
        _git(self.bare, 'config', 'user.name', 'Release')
        _git(self.bare, 'config', 'user.email', 'release@example.test')
        _git(self.bare, 'notes', f'--ref={self.NOTE}', 'add', '-m', 'release', pushed)
        note = _git(self.bare, 'rev-parse', self.NOTE)
        self.repo.rename(self.root / 'author')
        # A local clone would copy even objects outside the normal fetch refspec.
        _git(self.root, 'clone', '-q', '--no-local', '-b', 'dev', str(self.bare), str(self.repo))
        self.assertEqual(_git(self.repo, 'ls-remote', 'origin', self.NOTE), f'{note}\t{self.NOTE}')
        with self.assertRaises(subprocess.CalledProcessError):
            _git(self.repo, 'cat-file', '-t', note)
        return note

    def test_unfetched_release_note_allows_repoint_to_pushed_tip(self):
        _, pushed, _ = self.unpushed_checkpoint()
        note = self.clone_with_unfetched_note(pushed)
        _git(self.bare, 'update-ref', 'refs/notes/alias', note)
        _git(self.bare, 'notes', '--ref=other', 'add', '-m', 'other', pushed)
        other = _git(self.bare, 'rev-parse', 'refs/notes/other')
        _git(self.repo, 'config', 'fetch.prune', 'true')
        _git(self.repo, 'update-ref', 'refs/remotes/origin/old', pushed)
        refs = _git(self.repo, 'show-ref')
        fetch_head = self.repo / '.git' / 'FETCH_HEAD'
        fetch_head.write_bytes(b'previous fetch\n')

        with patch.object(git, 'result', wraps=git.result) as calls:
            result = self.ask('repoint_handoff', task=self.task)
        self.assertTrue(result['performed'], result)
        self.assertEqual(tasks.handoff(self.task)['commit'], pushed)
        fetches = [call for call in calls.call_args_list if call.args[1] == 'fetch']
        self.assertEqual(len(fetches), 1)
        self.assertCountEqual(fetches[0].kwargs['stdin'].splitlines(), [note, other])
        self.assertEqual(_git(self.repo, 'show-ref'), refs)
        self.assertEqual(fetch_head.read_bytes(), b'previous fetch\n')

    def test_successful_fetch_without_the_advertised_note_cannot_prove_absence(self):
        _, pushed, recorded = self.unpushed_checkpoint()
        note = self.clone_with_unfetched_note(pushed)
        with patch.object(repairs, '_fetch_missing', return_value=None):
            result = self.ask('repoint_handoff', task=self.task)
        self.assertFalse(result['performed'])
        self.assertIn(f'origin advertises {self.NOTE} at {note}', result['reason'])
        self.assertEqual(tasks.handoff(self.task)['commit'], recorded)

    def test_checkpoint_reachable_only_through_unfetched_notes_is_refused(self):
        branch, pushed, _ = self.unpushed_checkpoint()
        recorded = self.clone_with_unfetched_note(pushed)
        _git(self.bare, 'notes', f'--ref={self.NOTE}', 'append', '-m', 'next release', pushed)
        tasks.system_checkpoint(self.task, 'old note', branch=branch, commit=recorded)

        result = self.ask('repoint_handoff', task=self.task)
        self.assertFalse(result['performed'])
        self.assertIn('already on a reachable remote (origin)', result['reason'])
        self.assertEqual(tasks.handoff(self.task)['commit'], recorded)

    def test_unpushed_branch_cannot_supply_a_replacement_tip(self):
        branch, _, recorded = self.unpushed_checkpoint()
        local = branch + '-local'
        _git(self.repo, 'branch', local)
        tasks.system_checkpoint(self.task, 'local branch', branch=local, commit=recorded)

        result = self.ask('repoint_handoff', task=self.task)
        self.assertFalse(result['performed'])
        self.assertIn(f'{local} has no tip on origin', result['reason'])
        self.assertEqual(tasks.handoff(self.task)['commit'], recorded)

    def test_missing_checkpoint_with_hundreds_of_tips_sharing_history(self):
        branch, pushed, _ = self.unpushed_checkpoint()
        tasks.system_checkpoint(self.task, 'different device', branch=branch, commit='a' * 40)
        # Give the second remote 478 distinct children of the pushed tip in one import.
        commits = ''.join(
            f'commit refs/heads/topic/{n}\ncommitter Alex <alex@example.test> {1_700_000_000 + n} +0000\n'
            f'data 3\ntip\nfrom {pushed}\n\n' for n in range(478)
        )
        subprocess.run(['git', '-C', str(self.repo), 'fast-import', '--quiet'],
                       input=commits.encode(), check=True)
        backup = self.root / 'backup.git'
        _git(self.root, 'init', '-q', '--bare', str(backup))
        _git(self.repo, 'remote', 'add', 'backup', str(backup))
        _git(self.repo, 'push', '-q', 'backup', 'refs/heads/topic/*:refs/heads/topic/*')

        with patch.object(git, 'result', wraps=git.result) as calls:
            result = self.ask('repoint_handoff', task=self.task)
        self.assertTrue(result['performed'], result)
        self.assertEqual(tasks.handoff(self.task)['commit'], pushed)
        commands = [call.args[1:] for call in calls.call_args_list]
        self.assertIn(('ls-remote', 'backup'), commands)
        self.assertIn(('ls-remote', 'origin'), commands)
        self.assertLessEqual(calls.call_count, 24)  # includes project and upstream lookup

    def test_commit_reachable_on_second_remote_is_refused(self):
        branch, _, recorded = self.unpushed_checkpoint()
        backup = self.root / 'backup.git'
        _git(self.root, 'init', '-q', '--bare', str(backup))
        _git(self.repo, 'remote', 'add', 'backup', str(backup))
        _commit(self.repo, 'c.txt', 'descendant', 'advance the backup tip')
        _git(self.repo, 'push', '-q', 'backup', branch)
        result = self.ask('repoint_handoff', task=self.task)
        self.assertFalse(result['performed'])
        self.assertIn('already on a reachable remote (backup)', result['reason'])
        self.assertEqual(tasks.handoff(self.task)['commit'], recorded)

    def test_abbreviated_checkpoint_reachable_through_an_annotated_tag_is_refused(self):
        branch, pushed, recorded = self.unpushed_checkpoint()
        tasks.system_checkpoint(self.task, 'short id', branch=branch, commit=recorded[:12])
        _commit(self.repo, 'c.txt', 'descendant', 'release')
        _git(self.repo, 'tag', '-a', 'release', '-m', 'release')
        # Advertise only the tag object, without a separate peeled entry.
        refs = {f'refs/heads/{branch}': pushed, 'refs/tags/release': _git(self.repo, 'rev-parse', 'release')}
        with patch.object(repairs, '_remote_refs', return_value=refs):
            result = self.ask('repoint_handoff', task=self.task)
        self.assertFalse(result['performed'])
        self.assertIn('already on a reachable remote (origin)', result['reason'])
        self.assertEqual(tasks.handoff(self.task)['commit'], recorded[:12])

    def test_unresolved_abbreviation_cannot_prove_absence(self):
        branch, _, _ = self.unpushed_checkpoint()
        tasks.system_checkpoint(self.task, 'short id', branch=branch, commit='a' * 12)
        result = self.ask('repoint_handoff', task=self.task)
        self.assertFalse(result['performed'])
        self.assertIn('could not prove', result['reason'])
        self.assertEqual(tasks.handoff(self.task)['commit'], 'a' * 12)

    def test_a_remote_named_like_an_option_is_refused_and_never_asked(self):
        """git would read the name as an option to ls-remote (ADR 0394)."""
        branch, _, recorded = self.unpushed_checkpoint()
        mark = self.root / 'ran'
        _git(self.repo, 'config', f'remote.--u=touch {mark}; false.url', 'x')
        result = self.ask('repoint_handoff', task=self.task)
        self.assertFalse(result['performed'])
        self.assertIn('git would read as an option', result['reason'])
        self.assertFalse(mark.exists())
        self.assertEqual(tasks.handoff(self.task)['commit'], recorded)

    def test_missing_remote_tip_is_unknown(self):
        _, _, recorded = self.unpushed_checkpoint()
        listed = repairs._remote_refs

        def refs(path, remote):
            return {**listed(path, remote), 'refs/heads/unknown': 'a' * 40}

        with patch.object(repairs, '_remote_refs', side_effect=refs):
            result = self.ask('repoint_handoff', task=self.task)
        self.assertFalse(result['performed'])
        self.assertIn('could not prove', result['reason'])
        self.assertIn('origin', result['reason'])
        self.assertIn('refs/heads/unknown', result['reason'])
        self.assertIn('a' * 40, result['reason'])
        self.assertEqual(tasks.handoff(self.task)['commit'], recorded)

    def test_shallow_history_cannot_prove_absence(self):
        _, pushed, recorded = self.unpushed_checkpoint()
        (self.repo / '.git' / 'shallow').write_text(pushed + '\n', encoding='ascii')
        result = self.ask('repoint_handoff', task=self.task)
        self.assertFalse(result['performed'])
        self.assertIn('shallow', result['reason'])
        self.assertEqual(tasks.handoff(self.task)['commit'], recorded)

    def test_missing_parent_below_an_available_tip_cannot_prove_absence(self):
        branch, _, recorded = self.unpushed_checkpoint()
        _commit(self.repo, 'c.txt', 'descendant', 'advance the tip')
        _git(self.repo, 'push', '-q', 'origin', branch)
        (self.repo / '.git' / 'objects' / recorded[:2] / recorded[2:]).rename(self.root / 'missing')
        result = self.ask('repoint_handoff', task=self.task)
        self.assertFalse(result['performed'])
        self.assertIn('could not prove', result['reason'])
        self.assertEqual(tasks.handoff(self.task)['commit'], recorded)

    def test_new_checkpoint_during_remote_lookup_is_kept(self):
        branch, pushed, _ = self.unpushed_checkpoint()
        listed = repairs._remote_refs
        agent = tasks.agent('conversation:next-holder', name='new-holder', client='codex')

        for release in (True, False):
            with self.subTest(release=release):
                def refs(path, remote):
                    tasks.claim(self.task, actor=agent, pid=os.getpid())
                    tasks.checkpoint(self.task, 'new checkpoint', branch=branch, commit=pushed, actor=agent)
                    if release:
                        tasks.release(self.task, actor=agent)
                    return listed(path, remote)

                with patch.object(repairs, '_remote_refs', side_effect=refs):
                    result = self.ask('repoint_handoff', task=self.task)
                self.assertFalse(result['performed'])
                self.assertIn('handoff changed' if release else 'live interactive', result['reason'])
                self.assertEqual(tasks.handoff(self.task)['last_checkpoint']['text'], 'new checkpoint')
                if release:
                    newer = _commit(self.repo, 'restore.txt', 'local', 'another local checkpoint')
                    tasks.system_checkpoint(self.task, 'local checkpoint', branch=branch, commit=newer)

    def test_commit_already_on_remote_is_refused(self):
        branch = f'task/{self.task[2:]}-work'
        _git(self.repo, 'checkout', '-qb', branch)
        tip = _commit(self.repo, 'a.txt', 'on remote\n', f'{self.task} work')
        _git(self.repo, 'push', '-q', '-u', 'origin', branch)
        agent = tasks.agent('conversation:repoint-ok', name='temper', client='codex')
        tasks.claim(self.task, actor=agent)
        tasks.checkpoint(self.task, 'already pushed', branch=branch, commit=tip, actor=agent)
        tasks.release(self.task, actor=agent)
        result = self.ask('repoint_handoff', task=self.task)
        self.assertFalse(result['performed'], result)
        self.assertIn('already on a reachable remote', result['reason'])


class DiagnosisMergeTests(RepairCase):
    def test_refusals_join_the_finished_diagnosis(self):
        self.ask('comment_instructions', task=self.task, instructions='no numbers here')
        run = store.get(self.run_id)
        with patch.object(mending, 'diagnosis_from', return_value='The diagnosis'):
            outcome, detail = mending.finish_mending(run, tasks.get(self.task), 'mend-test', exit_code=0)
        self.assertEqual(outcome, 'mended')
        logged = mending.list_log(workspace='default')
        final = next(e for e in logged if e['outcome'] == 'mended')
        self.assertIn('Refused repairs', final['diagnosis'])
        self.assertIn('comment_instructions', final['diagnosis'])

        comment = tasks.get(self.task)['comments'][-1]['text']
        self.assertIn('The diagnosis', comment)
        self.assertIn('Refused repairs', comment)

    def test_refused_repair_without_diagnosis_still_fails(self):
        self.assertTrue(self.ask('comment_instructions', task=self.task, instructions='1. Read CI')['performed'])
        self.ask('comment_instructions', task=self.task, instructions='no numbers here')
        run = store.get(self.run_id)
        outcome, detail = mending.finish_mending(run, tasks.get(self.task), 'mend-test', exit_code=0)
        self.assertEqual(outcome, 'failed')
        self.assertEqual(detail, 'ended without a diagnosis')
        self.assertEqual([entry['outcome'] for entry in mending.list_log(workspace='default')],
                         ['failed', 'refused', 'performed'])
        self.assertIn('Refused repairs', tasks.get(self.task)['comments'][-1]['text'])


class SkillDocsTests(unittest.TestCase):
    def test_builtin_skill_describes_mend_repair(self):
        text = (Path(__file__).resolve().parent.parent /
                'imprint/builtin_skills/imprint-dispatch/SKILL.md').read_text(encoding='utf-8')
        self.assertIn('mend_repair', text)
        self.assertIn('remove_blocker', text)

    def test_claude_md_lists_mend_repair(self):
        text = (Path(__file__).resolve().parent.parent / 'CLAUDE.md').read_text(encoding='utf-8')
        self.assertIn('mend_repair', text)
        self.assertIn(f'expose all {len(asyncio.run(server.mcp.list_tools()))}', text)


if __name__ == '__main__':
    unittest.main()
