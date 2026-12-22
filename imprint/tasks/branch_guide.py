"""One starting point for the Board, manual checkpoints and the Dispatcher."""
from __future__ import annotations

from . import feature_branches
from .text import one_line


def _shared(state: dict, workspace: str | None) -> tuple[str, bool] | None:
    from ..dispatch import feature_work

    feature = state.get('feature')
    if not feature:
        return None
    entry = feature_work.destination(state)
    if entry:
        return entry['branch'], False
    from .view import get
    parent = get(feature, workspace=workspace)
    if not feature_branches.lands_as_branch(parent, state['project'], workspace):
        return None
    if state.get('feature_branch') or parent['status'] == 'cancelled':
        raise ValueError('The Feature branch is unavailable')
    entry = feature_branches.repo_entry(parent, state['project'])
    return feature_work.branch_name(feature, workspace, entry), not entry.get('branch')


def _project_upstream(project: str, workspace: str | None) -> str | None:
    from ..dispatch import folders, git, guards
    from .work import project_source

    with git.local_reads(3):
        folder = folders.resolve(project, workspace)
        if not folder['ok']:
            return (project_source(project, workspace) or {}).get('base')
        listing = git.branches(folder['path'])
        local = guards.project_base(folder, workspace, network=False, listing=listing)
        ref = git.upstream_ref(listing, local)
        remote = git.listed_remote(listing, local)
        return ref.removeprefix(f'refs/remotes/{remote}/') if ref and remote else local


def instructions(state: dict, workspace: str | None) -> list[str]:
    """Local reads only. A recorded base travels with a Task across checkouts."""
    from ..dispatch import git, guards
    from .work import clean_branch

    if state.get('kind') == 'feature':
        return []
    if (state.get('feature_branch') or {}).get('cancelled'):
        return ['The Feature was cancelled. Leave its branch in place.']
    try:
        recorded = guards.recorded_base(state['id'], workspace)
        if guards.is_task_branch(recorded):
            return [f'The recorded base {one_line(recorded)} belongs to another Task. Resolve it before landing.']
        shared = None if recorded else _shared(state, workspace)
        base = recorded or (shared[0] if shared else _project_upstream(state['project'], workspace))
        if not clean_branch(base) or guards.is_oid(base):
            return ['Base branch unknown. Check the project mapping and upstream before starting Git work.']
        guide = [f'Start from and land on {base}.']
        if shared and shared[1]:
            source = _project_upstream(state['project'], workspace)
            if clean_branch(source) and not guards.is_oid(source):
                guide.append(f'Create it from {source} on the project remote only if it does not exist yet.')
            else:
                guide.append('Resolve the project base before creating the shared branch.')
        return guide
    except (LookupError, ValueError, OSError, git.GitError):
        return ['Could not verify the Task base. Check the project mapping and Feature before starting Git work.']


def _shared_tip(folder: dict, listing: dict, base: str, name: str, *, first: bool) -> tuple[str, str]:
    """Find the shared ref on the project upstream and prove a new binding has common history."""
    from ..dispatch import git, guards
    from .work import _project_base

    remote = git.listed_remote(listing, base)
    upstream = git.upstream_ref(listing, base)
    if (not remote or not upstream or not _project_base(base) or guards.is_oid(base)
            or not _project_base(upstream.removeprefix(f'refs/remotes/{remote}/'))):
        raise ValueError(f'Check the project base and its upstream for {base}')
    ref = f'refs/remotes/{remote}/{name}'
    start = listing['remotes'].get(ref)
    if not start or ref in listing['symrefs']:
        raise ValueError(f'Fetch {name} from {remote} before recording it')
    if first:
        # Either side may have advanced since the Feature was cut.
        tip = git.listed_tip(listing, base)
        if start != tip:
            code, common, _ = git.result(folder['path'], 'merge-base', start, tip)
            if code or not guards.is_oid(common):
                raise ValueError(f'Could not verify shared history between {name} and {base}')
    return remote, start


def register(feature: str, project: str, name: str, workspace: str | None) -> dict:
    """Record a fetched branch for the person, without creating or changing any refs."""
    from ..dispatch import folders, git, guards
    from .actors import USER
    from .view import get
    from .work import clean_branch

    parent = get(feature, workspace=workspace)
    if parent['kind'] != 'feature':
        raise ValueError(f"{parent['id']} is not a Feature")
    if (not clean_branch(name) or not feature_branches.is_feature_branch(name)
            or not name.startswith(f"feature/{parent['id'][2:]}-")):
        raise ValueError(f"Use the full Feature branch name feature/{parent['id'][2:]}-<slug>")
    entry = feature_branches.repo_entry(parent, project)
    try:
        with git.local_reads(git.TIMEOUT):
            folder = folders.resolve(project, workspace)
            if not folder['ok']:
                raise ValueError(folder['reason'])
            listing = git.branches(folder['path'])
            base = entry.get('base') or guards.project_base(folder, workspace, network=False, listing=listing)
            _shared_tip(folder, listing, base, name, first=True)
    except git.GitError as error:
        raise ValueError(str(error)) from error
    return feature_branches.record(parent['id'], project, branch=name, base=base, actor=USER,
                                   workspace=workspace)


def manual_start(state: dict, branch: str, commit: str, listing: dict, folder: dict,
                 workspace: str | None) -> tuple[str, str, str] | None:
    """Prove the published Task includes the fetched shared tip before recording its base."""
    from ..dispatch import git, guards, worktrees

    shared = _shared(state, workspace)
    if not shared or not branch.startswith(worktrees.branch_prefix(state['id'])):
        return None
    name, first = shared
    base = (state.get('feature_branch') or {}).get('base') or guards.project_base(
        folder, workspace, network=False, listing=listing)
    remote, start = _shared_tip(folder, listing, base, name, first=first)
    ref = f'refs/remotes/{remote}/{branch}'
    if ref in listing['symrefs'] or listing['remotes'].get(ref) != commit:
        return None
    if not git.is_ancestor(folder['path'], start, commit):
        return None
    return name, base, start
