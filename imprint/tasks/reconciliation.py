"""Verify an existing GitHub squash chain and record its landing, without merging."""

from __future__ import annotations

import re

from .actors import SYSTEM, _actor
from .store import _append, _project, _state, _uid, _writing
from .view import _view, get
from .work import handoff


MAX_HOPS = 10
_PR = re.compile(r'https://github\.com/([^/]+/[^/]+)/pull/([1-9][0-9]*)/?')
_OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})')


def reconcile_landing(task: str, *, commit: str, target: str, pull_requests: list[str],
                      actor: dict | None = None, workspace: str | None = None) -> dict:
    """Record only a Done Task's exact Handoff revision, verified through merged PRs.

    GitHub supplies each immutable head/merge pair; Git checks the source, each
    intermediate squash, its contents and the final commit on a freshly fetched
    project base. Network work finishes before the atomic Board write.
    """
    from ..dispatch import folders, git, guards, prs

    if not isinstance(commit, str) or not _OID.fullmatch(commit):
        raise ValueError('commit must be the full reviewed Handoff commit ID')
    if not isinstance(pull_requests, list) or not 1 <= len(pull_requests) <= MAX_HOPS:
        raise ValueError(f'Provide 1 to {MAX_HOPS} pull_requests in landing order')
    urls = [_PR.fullmatch(url) if isinstance(url, str) else None for url in pull_requests]
    if not all(urls) or len({url.rstrip('/').lower() for url in pull_requests}) != len(pull_requests):
        raise ValueError('pull_requests must be distinct GitHub pull request URLs')
    before = get(task, workspace=workspace)
    progress = handoff(task, workspace=workspace)
    if before['status'] != 'done' or before.get('kind') == 'feature':
        raise ValueError('Reconcile a reviewed Done Task, not a Feature')
    if progress.get('commit') != commit or not progress.get('branch'):
        raise ValueError('Source revision must match the Task Handoff exactly')
    folder = folders.resolve(before['project'], workspace)
    if not folder.get('ok'):
        raise ValueError(folder.get('reason') or 'Project repository unavailable')
    path = folder['path']
    if target != guards.project_base(folder, workspace, network=False):
        raise ValueError('target must be the project base on this device')
    remote = guards.remote_of(folder, target, strict=True)
    if not remote:
        raise ValueError('The target has no upstream remote')
    remote_url = git.run(path, 'remote', 'get-url', remote)
    repo = prs.github_repo(remote_url)
    if not repo or any(match[1].lower() != repo.lower() for match in urls):
        raise ValueError('Every pull request must belong to the project repository')
    tip = git.fetch_branch(path, remote, target) or git.tip_of(path, f'refs/remotes/{remote}/{target}')
    if not tip:
        raise ValueError('The target could not be fetched')

    def present(oid) -> str:
        if not isinstance(oid, str) or not _OID.fullmatch(oid):
            raise ValueError('GitHub evidence lacks a full source or landing commit ID')
        if not git.has_commit(path, oid):
            git.run(path, 'fetch', '--no-tags', remote, oid, timeout=git.NETWORK_TIMEOUT, network=True)
        if not git.has_commit(path, oid):
            raise ValueError(f'Evidence commit {oid} is absent from the repository')
        return oid

    source, branch = present(commit), progress['branch']
    evidence = []
    for match in urls:
        pr = prs.landing_evidence(remote_url, int(match[2]))
        if not isinstance(pr, dict) or pr.get('state') != 'MERGED' or pr.get('isCrossRepository') is not False:
            raise ValueError('Every pull request must be merged within the project repository')
        url = pr.get('url')
        if not isinstance(url, str) or url.rstrip('/').lower() != match[0].rstrip('/').lower():
            raise ValueError('GitHub returned evidence from another repository or pull request')
        head_branch = pr.get('headRefName')
        if not isinstance(head_branch, str) or not head_branch:
            raise ValueError('GitHub evidence lacks the source branch')
        if not evidence and head_branch != branch:
            raise ValueError('The first pull request source branch must match the Task Handoff')
        head = present(pr.get('headRefOid'))
        merged = pr.get('mergeCommit')
        merge = present(merged.get('oid') if isinstance(merged, dict) else None)
        if not git.is_ancestor(path, source, head):
            raise ValueError('Source revision is absent from the pull request head')
        # Intermediate branch names may change; only the preceding merge's
        # ancestry in this immutable head establishes continuity.
        parent = git.tip_of(path, f'{merge}^1')
        code, start, _ = git.result(path, 'merge-base', head, parent or merge)
        if code or not git.holds_changes(path, merge, head, since=start):
            raise ValueError('The landing commit does not contain the pull request changes')
        branch = pr.get('baseRefName')
        if not isinstance(branch, str) or not branch:
            raise ValueError('GitHub evidence lacks the target branch')
        evidence.append({'url': pr['url'], 'head': head, 'branch': head_branch,
                         'target': branch, 'commit': merge})
        source = merge
    if branch != target or not git.is_ancestor(path, source, tip):
        raise ValueError('The final landing commit must be on the fetched target')
    record = {'reviewed': commit, 'commit': source, 'repository': repo, 'target': target,
              'target_tip': tip, 'pull_requests': evidence}

    with _writing(workspace) as conn:
        uid = _uid(conn, task)
        current = _state(conn, uid)
        # A concurrent checkpoint, move or project change invalidates our snapshot.
        for key in ('project', 'status', 'kind', 'last_checkpoint', 'checkpoints'):
            if current.get(key) != before.get(key):
                raise ValueError('The Task changed during verification; read it and try again')
        existing = current.get('landing_commit') or {}
        identity = ('reviewed', 'commit', 'repository', 'target', 'pull_requests')
        if any(existing.get(key) != record[key] for key in identity):
            _append(conn, uid, 'landing_reconciled', {'reconciled_landing': record,
                    'text': f'Verified existing landing of {commit} as {source} on {repo}:{target}.',
                    'requested_by': _actor(actor)}, _actor(SYSTEM))
            _project(conn, uid)
        view = _view(conn)
    return view.public(view.by_uid[uid])
