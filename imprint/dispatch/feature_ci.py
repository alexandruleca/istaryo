"""The full CI workflow of a Feature, never the Task's quick branch tests."""

from __future__ import annotations

from . import base_ci, ci_triggers, feature_pr, git, prs


def event_for(workflow: str, branch: str, base: str) -> str:
    """A pull request filters its target, a push filters its source."""
    for event, ref in [('push', branch), ('pull_request', base)]:
        if ci_triggers.starts(workflow, event, ref):
            return event
    raise ValueError('The full CI workflow runs on neither this branch nor a pull request into its base')


def check(path: str, remote: str, branch: str, base: str, head: str, feature: dict, *,
          passed: bool, group: list | None = None) -> dict:
    """A missing workflow differs from a configured workflow we cannot read."""
    result = {}
    try:
        names = git.run(path, 'ls-tree', '-r', '--name-only', head, '--', '.github/workflows').splitlines()
        workflows = [name for name in names if name in (base_ci.WORKFLOW, '.github/workflows/ci.yaml')]
        if not workflows:
            if any(name.endswith(('.yml', '.yaml')) for name in names):
                raise ValueError('No full ci.yml or ci.yaml identified among the repository workflows')
            return {'ci': 'none', 'detail': 'No CI configured. No CI ran.'}
        if len(workflows) != 1:
            raise ValueError('More than one full CI workflow is configured')
        workflow = workflows[0]
        event = event_for(git.run(path, 'show', f'{head}:{workflow}'), branch, base)
        url = git.run(path, 'remote', 'get-url', remote)
        repo = prs.github_repo(url)
        if not repo or not prs.available():
            raise ValueError('Reading full CI requires a GitHub remote and the GitHub CLI (gh)')
        if event == 'pull_request':
            result.update(feature_pr.ensure(url, repo, branch, base, head, feature, group or [], ready=passed))
        ci, detail = base_ci._verdict(repo, branch, head, event=event, workflow=workflow.split('/')[-1])
        return dict(result, ci=ci, detail=detail or f'Full CI on {head[:12]} is {ci}.')
    except (ImportError, ValueError, git.GitError, prs.GitHubError) as error:
        return dict(result, ci='unavailable', detail=f'Could not verify full CI. {error}'[:500])
