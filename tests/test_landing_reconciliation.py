"""An audited nested-squash landing uses GitHub facts and disposable Git repositories."""

import copy
import json
import time
from unittest.mock import patch

from imprint import landing, tasks, tasks_tool
from imprint.dispatch import deploy, folders, git, guards, prs, store, symptoms
from test_dispatch_landed import _commit, _git
from test_tasks import TasksTestCase


class ReconciliationTests(TasksTestCase):
    def setUp(self):
        super().setUp()
        self.repo = self.data / 'repo'
        self.repo.mkdir()
        self.path = str(self.repo)
        _git(self.repo, 'init', '-q', '-b', 'dev')
        _git(self.repo, 'config', 'user.name', 'Test')
        _git(self.repo, 'config', 'user.email', 'test@example.test')
        self.base = _commit(self.repo, 'README.md', 'start\n', 'start')
        self.branch = 'feature/search-tabs'
        self.intermediate = 'feature/search'
        _git(self.repo, 'checkout', '-qb', self.branch)
        _commit(self.repo, 'README.md', 'original contribution\n', 'contribution')
        self.work = _commit(self.repo, 'shared.txt', 'other contribution\n', 'shared branch contribution')
        self.head = _commit(self.repo, 'README.md', 'improved contribution\n', 'improve before first PR')
        _git(self.repo, 'checkout', '-qb', self.intermediate, self.base)
        _git(self.repo, 'merge', '--squash', '-q', self.branch)
        _git(self.repo, 'commit', '-qm', 'Intermediate squash (#41)')
        self.squash = _git(self.repo, 'rev-parse', 'HEAD')
        self.make_release_chain()
        self.tip = _commit(self.repo, 'README.md', 'later incompatible improvements\n', 'later improvements')
        _git(self.data, 'init', '-q', '--bare', 'remote.git')
        _git(self.repo, 'remote', 'add', 'origin', str(self.data / 'remote.git'))
        _git(self.repo, 'push', '-q', '-u', 'origin', '--all')
        self.folder = {'ok': True, 'path': self.path, 'project': 'shop', 'branch': 'dev', 'commit': self.tip}
        self.urls = [pr['url'] for pr in self.evidence]
        self.actor = tasks.agent('worker', name='worker', client='codex')
        self.real_evidence = prs.landing_evidence
        self.task = tasks.create('Historical shared contribution', project='shop', status='ready',
                                 acceptance=['Contribution shipped'])['id']
        tasks.claim(self.task, actor=self.actor)
        tasks.checkpoint(self.task, 'Reviewed work', branch=self.branch, commit=self.work, actor=self.actor)
        tasks.move(self.task, 'done', actor=tasks.USER)
        # A live landing claim is left exactly as it is by reconciliation.
        tasks.claim(self.task, actor=self.actor, landing=True)
        original_run = git.run

        def run(path, *args, **kwargs):
            if args == ('remote', 'get-url', 'origin'):
                return 'git@github.com:example/shop.git'
            return original_run(path, *args, **kwargs)

        for mock in (patch.object(folders, 'resolve', return_value=self.folder),
                     patch.object(git, 'run', side_effect=run),
                     patch.object(prs, 'landing_evidence', side_effect=lambda url, number:
                                  copy.deepcopy(next(pr for pr in self.evidence if f'/pull/{number}' in pr['url']))),
                     patch.object(prs, 'available', return_value=True),
                     patch.object(prs, 'pull_request', side_effect=lambda *a, **k: self.evidence[0])):
            mock.start()
            self.addCleanup(mock.stop)
        landing.reset()
        guards._landing_cache.clear()
        self.addCleanup(landing.reset)
        self.addCleanup(guards._landing_cache.clear)

    def make_release_chain(self):
        self.release_head = _commit(self.repo, 'release.txt', 'release\n', 'prepare release')
        _git(self.repo, 'checkout', '-q', 'dev')
        _git(self.repo, 'merge', '--squash', '-q', self.intermediate)
        _git(self.repo, 'commit', '-qm', 'Release 2.0 (#58)')
        self.release = _git(self.repo, 'rev-parse', 'HEAD')
        self.evidence = [self.pr(41, self.branch, self.head, self.intermediate, self.squash),
                         self.pr(58, self.intermediate, self.release_head, 'dev', self.release)]

    def pr(self, number, branch, head, target, merge):
        return {'url': f'https://github.com/example/shop/pull/{number}', 'state': 'MERGED',
                'isCrossRepository': False, 'headRefName': branch, 'headRefOid': head,
                'baseRefName': target, 'mergeCommit': {'oid': merge}}

    def reconcile(self, **over):
        args = {'commit': self.work, 'target': 'dev', 'pull_requests': self.urls,
                'actor': self.actor, 'workspace': 'default', **over}
        return tasks.reconcile_landing(self.task, **args)

    def answer(self, state):
        with patch.object(guards, 'recorded_base', return_value=None), \
                patch.object(store, 'roles', return_value={'land'}):
            return landing._compute_one(state, 'default', memo={})

    def test_nested_squashes_reconcile_without_replay_and_all_consumers_agree(self):
        before, handoff = tasks.get(self.task), tasks.handoff(self.task)
        local_branches = _git(self.repo, 'for-each-ref', '--format=%(refname) %(objectname)', 'refs/heads')
        self.assertFalse(git.is_ancestor(self.path, self.work, self.tip))
        self.assertFalse(git.is_ancestor(self.path, self.squash, self.tip))
        # The existing comparisons cannot establish this historical shared landing.
        self.assertIsNone(guards.landing(self.path, before, self.work, self.tip,
                                        remote_url='git@github.com:example/shop.git', made=self.base))
        self.assertFalse(self.answer(before)['landed'])
        self.assertTrue(deploy.waiting(tasks.history(self.task)))
        with patch.object(symptoms, '_setting', return_value=0.001):
            self.assertTrue(symptoms._not_landed('default', {self.task: self.answer(before)},
                                               now=time.time() + 100, show_unknown=True, show_merge_waits=True))
        result = self.reconcile()
        self.assertEqual(result['landing_commit']['commit'], self.release)
        self.assertEqual(result['landing_commit']['reviewed'], self.work)
        after = tasks.handoff(self.task)
        for key in ('branch', 'commit', 'last_checkpoint', 'checkpoints', 'files', 'previous_holder'):
            self.assertEqual(after.get(key), handoff.get(key), key)
        for key in ('status', 'holder', 'last_checkpoint', 'checkpoints', 'comments'):
            self.assertEqual(result[key], before[key], key)
        self.assertEqual(_git(self.repo, 'rev-parse', 'HEAD'), self.tip)
        self.assertEqual(_git(self.repo, 'rev-parse', self.branch), self.head)
        self.assertEqual(_git(self.repo, 'for-each-ref', '--format=%(refname) %(objectname)', 'refs/heads'),
                         local_branches)
        self.assertEqual(guards.landing(self.path, result, self.work, self.tip), ('ancestor', self.release))
        self.assertFalse(deploy.waiting(tasks.history(self.task)))
        self.assertTrue(deploy._deployed_since_moved(tasks.history(self.task)))
        self.assertTrue(self.answer(result)['landed'])
        dependent = tasks.create('Next work', project='shop', blockers=[self.task])
        self.assertEqual(deploy.unlanded(dependent, 'default', at=(self.path, 'dev', 'origin')), [])
        with patch.object(symptoms, '_setting', return_value=0.001):
            self.assertEqual(symptoms._not_landed('default', {self.task: self.answer(result)},
                                                now=time.time() + 100, show_unknown=True, show_merge_waits=True), [])
        events = [event for event in tasks.history(self.task) if event['kind'] == 'landing_reconciled']
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['data']['requested_by']['session'], 'worker')
        self.assertEqual(events[0]['data']['reconciled_landing']['pull_requests'],
                         [{'url': pr['url'], 'head': pr['headRefOid'], 'branch': pr['headRefName'],
                           'target': pr['baseRefName'], 'commit': pr['mergeCommit']['oid']}
                          for pr in self.evidence])
        count = len(tasks.history(self.task))
        self.reconcile()
        self.assertEqual(len(tasks.history(self.task)), count)
        self.assertEqual(len([e for e in tasks.history(self.task) if e['kind'] == 'landing_reconciled']), 1)

    def test_invalid_evidence_never_records_a_landing(self):
        invalid = [
            ('wrong repository', lambda: self.urls.__setitem__(0, self.urls[0].replace('example/shop', 'other/shop'))),
            ('wrong target', lambda: self.evidence[-1].update(baseRefName='main')),
            ('unmerged', lambda: self.evidence[0].update(state='OPEN')),
            ('different source revision', lambda: self.evidence[0].update(headRefOid=self.base)),
            ('absent landing', lambda: self.evidence[-1].update(mergeCommit={'oid': 'f' * 40})),
            ('source branch mismatch', lambda: self.evidence[0].update(headRefName='other')),
            ('missing source branch', lambda: self.evidence[-1].update(headRefName=None)),
            ('missing target branch', lambda: self.evidence[-1].update(baseRefName='')),
            ('broken release chain', lambda: self.evidence[-1].update(headRefOid=self.base)),
            ('fork', lambda: self.evidence[0].update(isCrossRepository=True)),
            ('wrong returned repository', lambda: self.evidence[0].update(url='https://github.com/other/shop/pull/41')),
            ('conflicting unlanded work', lambda: self.evidence[0].update(mergeCommit={'oid': self.base})),
            ('landing absent from target', lambda: self.evidence[-1].update(mergeCommit={'oid': self.release_head})),
        ]
        original = copy.deepcopy(self.evidence)
        for title, change in invalid:
            with self.subTest(title=title):
                self.evidence = copy.deepcopy(original)
                self.urls = [pr['url'] for pr in original]
                change()
                with self.assertRaises((ValueError, git.GitError)):
                    self.reconcile()
                self.assertNotIn('landing_commit', tasks.get(self.task))

    def test_requested_source_and_target_are_checked(self):
        for args in ({'commit': self.head}, {'target': 'main'}, {'commit': self.work[:12]},
                     {'pull_requests': []}, {'pull_requests': self.urls * 2}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.reconcile(**args)

    def test_altered_contents_at_each_squash_are_rejected(self):
        for pr in self.evidence:
            with self.subTest(pr=pr['url']):
                original = pr['mergeCommit']['oid']
                _git(self.repo, 'checkout', '-q', '--detach', original)
                altered = _commit(self.repo, 'README.md', 'altered squash contents\n', 'alter squash')
                pr['mergeCommit']['oid'] = altered
                with self.assertRaisesRegex(ValueError, 'does not contain the pull request changes'):
                    self.reconcile()
                self.assertNotIn('landing_commit', tasks.get(self.task))
                pr['mergeCommit']['oid'] = original

    def test_final_ancestry_uses_the_freshly_fetched_target(self):
        # The local remote-tracking ref still advertises the old landed tip.
        _git(self.data / 'remote.git', 'update-ref', 'refs/heads/dev', self.base)
        self.assertEqual(_git(self.repo, 'rev-parse', 'origin/dev'), self.tip)
        with self.assertRaisesRegex(ValueError, 'must be on the fetched target'):
            self.reconcile()
        self.assertEqual(_git(self.repo, 'rev-parse', 'origin/dev'), self.base)
        self.assertNotIn('landing_commit', tasks.get(self.task))

    def test_later_target_changes_keep_the_verified_record_idempotent(self):
        record = self.reconcile()['landing_commit']
        newer = _commit(self.repo, 'shared.txt', 'subsequent refactoring\n', 'refactor after reconciliation')
        _git(self.repo, 'push', '-q', 'origin', 'dev')
        self.assertEqual(guards.recorded_landing(self.path, tasks.get(self.task), self.work, newer), self.release)
        self.assertEqual(self.reconcile()['landing_commit'], record)
        self.assertEqual(len([e for e in tasks.history(self.task) if e['kind'] == 'landing_reconciled']), 1)

    def test_a_new_reviewed_revision_is_not_settled_by_the_old_record(self):
        self.reconcile()
        tasks.move(self.task, 'ready', actor=tasks.USER)
        tasks.claim(self.task, actor=self.actor)
        tasks.checkpoint(self.task, 'New work', branch=self.branch, commit=self.head, actor=self.actor)
        tasks.move(self.task, 'done', actor=tasks.USER)
        self.assertTrue(deploy.waiting(tasks.history(self.task)))
        self.assertFalse(deploy._deployed_since_moved(tasks.history(self.task)))
        self.assertIsNone(guards.recorded_landing(self.path, tasks.get(self.task), self.head, self.tip))

    def test_concurrent_checkpoint_invalidates_verification(self):
        original = prs.landing_evidence

        def changed(url, number):
            result = original(url, number)
            if number == 58:
                tasks.edit(self.task, project='another-project', actor=tasks.USER)
            return result

        with patch.object(prs, 'landing_evidence', side_effect=changed), self.assertRaisesRegex(ValueError, 'changed'):
            self.reconcile()
        self.assertNotIn('landing_commit', tasks.get(self.task))

    def test_synced_evidence_reprojects_after_an_older_release_ignored_it(self):
        from imprint.tasks import store as task_store
        self.reconcile()
        records = [{'type': 'event', **event} for event in tasks.history(self.task)]
        tasks.sync_import(records, workspace='work')
        self.assertEqual(tasks.get(self.task, workspace='work')['landing_commit']['commit'], self.release)
        # A previous release stored the event but projected without understanding it.
        with task_store._writing('work') as conn:
            uid = task_store._uid(conn, self.task)
            state = task_store._state(conn, uid)
            state.pop('landing_commit')
            conn.execute('UPDATE tasks SET state = ? WHERE uid = ?', (json.dumps(state), uid))
            conn.execute('PRAGMA user_version = 6')
        task_store._prepared.clear()
        self.assertEqual(tasks.get(self.task, workspace='work')['landing_commit']['commit'], self.release)

    def test_tool_routes_the_supported_action_and_mend_cannot_invoke_it(self):
        with patch.object(tasks_tool, '_mending', return_value=True), self.assertRaises(PermissionError):
            tasks_tool.change('reconcile_landing', self.task, actor=self.actor, commit=self.work,
                              target='dev', pull_requests=self.urls)
        with patch.object(tasks_tool, '_mending', return_value=False):
            reply = tasks_tool.change('reconcile_landing', self.task, actor=self.actor, commit=self.work,
                                      target='dev', pull_requests=self.urls, workspace='default')
        self.assertIn(self.release, reply)

    def test_github_evidence_is_fresh_and_uses_the_gate(self):
        with patch.object(prs, '_gh', return_value=json.dumps(self.evidence[0])) as gh:
            self.assertEqual(self.real_evidence('git@github.com:example/shop.git', 41), self.evidence[0])
        args, kwargs = gh.call_args
        self.assertEqual(args[:6], ('pr', 'view', '41', '--repo', 'example/shop', '--json'))
        self.assertIs(kwargs['optional'], False)
        with patch.object(prs, '_gh', return_value='not JSON'), self.assertRaises(prs.GitHubError):
            self.real_evidence('git@github.com:example/shop.git', 41)


class ChangedBranchReconciliationTests(ReconciliationTests):
    """Run the same invariants over four squashes and two intermediate name changes."""

    def make_release_chain(self):
        _git(self.repo, 'checkout', '-qb', 'feature/results', self.base)
        _git(self.repo, 'merge', '--squash', '-q', self.intermediate)
        _git(self.repo, 'commit', '-qm', 'Results squash (#42)')
        results = _git(self.repo, 'rev-parse', 'HEAD')
        _git(self.repo, 'checkout', '-qb', 'feature/results-v2')
        results_head = _commit(self.repo, 'results.txt', 'results\n', 'prepare results')
        _git(self.repo, 'checkout', '-qb', 'release/2.0', self.base)
        _git(self.repo, 'merge', '--squash', '-q', 'feature/results-v2')
        _git(self.repo, 'commit', '-qm', 'Release preparation squash (#43)')
        preparation = _git(self.repo, 'rev-parse', 'HEAD')
        _git(self.repo, 'checkout', '-qb', 'release/2.1')
        self.release_head = _commit(self.repo, 'release.txt', 'release\n', 'prepare release')
        _git(self.repo, 'checkout', '-q', 'dev')
        _git(self.repo, 'merge', '--squash', '-q', 'release/2.1')
        _git(self.repo, 'commit', '-qm', 'Release 2.1 (#58)')
        self.release = _git(self.repo, 'rev-parse', 'HEAD')
        self.evidence = [self.pr(41, self.branch, self.head, self.intermediate, self.squash),
                         self.pr(42, self.intermediate, self.squash, 'feature/results', results),
                         self.pr(43, 'feature/results-v2', results_head, 'release/2.0', preparation),
                         self.pr(58, 'release/2.1', self.release_head, 'dev', self.release)]

    def test_unrelated_intermediate_head_is_rejected(self):
        # Identical content and the reviewed revision cannot replace ancestry
        # from the preceding squash at this hop.
        head = self.evidence[2]['headRefOid']
        unrelated = _git(self.repo, 'commit-tree', f'{head}^{{tree}}', '-p', self.head,
                         '-m', 'Same contents without the preceding squash')
        self.evidence[2]['headRefOid'] = unrelated
        with self.assertRaisesRegex(ValueError, 'Source revision is absent'):
            self.reconcile()
        self.assertNotIn('landing_commit', tasks.get(self.task))

    def test_missing_intermediate_pull_request_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Source revision is absent'):
            self.reconcile(pull_requests=[self.urls[0], *self.urls[2:]])
        self.assertNotIn('landing_commit', tasks.get(self.task))
