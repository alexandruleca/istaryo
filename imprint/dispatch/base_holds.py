"""Whether a Task's base already holds its work, before a session redoes a merge (T-8eqj8).

``guards.landing`` says whether a commit is in a base. That is enough for a
Done Task. A Task still open can name a commit that is in the base without
any work of its own there, such as the base commit a session started from, or
one whose landing was reverted since. ``through`` asks for the Task's own
commits as well.
"""

from __future__ import annotations

import sys
import time

from .. import tasks
from ..tasks.actors import SYSTEM
from . import folders, git, guards

# How far back along the Task's branch its own commits are looked for.
WALK = 200
# Starts the one comment to the person.
SKIPPED = 'The Dispatcher starts no Work on this Task: its work is already in the base'
# When ``landed`` last fetched a base, by (folder, remote, base), and the Tasks whose work it
# found in that base then. Such a Task is skipped on every pass, so its base is fetched once a
# ``guards.FETCH_EVERY``. Any other Task may start, which takes a base fetched now.
_fetched: dict[tuple[str, str, str], float] = {}
_held: set[tuple[tuple[str, str, str], str]] = set()


def through(path: str, state: dict, work: str, tip: str, *, branch: str | None, made: str | None,
            remote_url: str | None = None) -> str | None:
    """The commit through which ``tip`` holds the Task's own work up to
    ``work``, or None when it does not, when nothing shows that those commits
    are the Task's own, or when a later commit reverts them. ``made`` is the
    commit the Task's branch was made from. Raises ``git.GitError``."""
    found = guards.landing(path, state, work, tip, branch=branch, remote_url=remote_url, made=made)
    if not found:
        return None
    kind, landed = found
    line = git.run(path, 'rev-list', '--first-parent', f'--max-count={WALK}', work).split()
    if kind == 'ancestor' and landed != git.tip_of(path, work) and landed != work:
        own = landed  # the landing Istaryo recorded for this reviewed commit
    elif git.run(path, 'rev-list', '--first-parent', '--no-merges', '--max-count=1', work, f'^{tip}'):
        # Commits of the Task's own that landed as others: a squash, a rebase or a pick.
        start = git.run(path, 'merge-base', tip, work)
        if start in line and git.tree_id(path, start) == git.tree_id(path, work):
            return None  # together they change nothing, which any base holds
        own = landed
    else:
        own = next((commit for commit in line if guards.in_history(path, commit, tip)), None)
        if own is None or (made and guards.in_history(path, own, made)):
            return None
        landed = git.landing_merge(path, own, tip)
        if not landed:
            # On the base's own line, it can be a commit the branch only took in: the Task must be named.
            named = git.naming_log(path, f'{made}..{own}' if made else own, _names(state, branch),
                                   since=state.get('created_at'))
            if not named:
                return None
            landed = own
    later = git.naming_log(path, f'{own}..{tip}', [*_names(state, branch), own, landed])
    return None if later and guards._reverts(later[0][1]) else landed


def _names(state: dict, branch: str | None) -> list[str]:
    return guards._evidence_needles(state['id'], branch)


def _sent_back(state: dict, workspace: str) -> bool:
    """Whether the Task left Review or Done without the person asking for more.
    Until it was there, a landed checkpoint is a part of its work, and the rest
    waits for a session. The person's own move to Ready is a request for work."""
    moves = [event for event in tasks.history(state['id'], workspace=workspace) if event['kind'] == 'moved']
    if not any(event['data'].get('status') in ('review', 'done') for event in moves):
        return False
    return not (moves[-1]['actor'] == 'user' and moves[-1]['data'].get('status') == 'ready')


def landed(state: dict, workspace: str) -> dict | None:
    """Where the work of a Task that would go to a Work session already is:
    its ``base``, as ``<remote>/<branch>`` fetched now, or less than a
    ``guards.FETCH_EVERY`` ago when the last check found the work there, and
    the commit ``through`` which it got there. None when it is not there and
    whenever this device cannot tell, so Work starts as it would without this
    check."""
    from . import deploy
    try:
        if not state.get('checkpoints') or not _sent_back(state, workspace):
            return None
        target = deploy._target(state, workspace)
        if not target:
            return None
        path, base, remote = target
        handoff = tasks.handoff(state['id'], workspace=workspace)
        branch = handoff.get('branch')
        if branch in guards.MAINLINES or branch == base:
            branch = None  # its tip is everybody's work
        if not handoff.get('commit'):
            return None
        there, now = (path, remote, base), time.monotonic()
        held = (there, state['id'])
        if held not in _held or now - _fetched[there] >= guards.FETCH_EVERY:
            _held.discard(held)
            git.fetch_branch(path, remote, base)
            _fetched[there] = now
        tip = git.tip_of(path, f'refs/remotes/{remote}/{base}')
        guards.fetch_work(state['id'], folders.resolve(state['project'], workspace), workspace, handoff)
        work = guards.work_commit(path, handoff['commit'], branch, remote=remote)
        if not tip or not work:
            return None
        for ref in (f'refs/heads/{branch}', f'refs/remotes/{remote}/{branch}') if branch else ():
            newer = git.tip_of(path, ref)
            if newer and git.is_ancestor(path, work, newer):
                work = newer
        code, url, _ = git.result(path, 'remote', 'get-url', remote)
        found = through(path, state, work, tip, branch=branch, made=guards.made_from(state['id'], workspace),
                        remote_url=url.strip() if code == 0 else None)
        if not found:
            _held.discard(held)
            return None
        _held.add(held)
        return {'base': f'{remote}/{base}', 'through': found}
    except Exception as error:  # Work starts as before when the check itself fails
        print(f"[imprint] dispatcher could not check whether the base holds {state['id']}'s work: {error}",
              file=sys.stderr, flush=True)
        return None


def skip(state: dict, workspace: str) -> str | None:
    """Why Work does not start on a Ready Task, or None. The person is told
    once for each time the Task became Ready."""
    held = landed(state, workspace)
    if not held:
        return None
    from . import deploy
    task = state['id']
    if not deploy._said(task, workspace, SKIPPED, since_moved=True):
        tasks.comment(task, f"{SKIPPED}. {held['base']} holds it through {held['through'][:12]}, so a session would "
                      'only merge it again. If nothing is left to do, move the Task to Done. If a review or a comment '
                      'names something still to fix, create a new Task for it or fix it yourself. To have a session '
                      f'work on this Task anyway, run `istaryo tasks dispatch run {task}`.',
                      to=['user'], actor=SYSTEM, workspace=workspace)
    return f"its work is already in {held['base']}"
