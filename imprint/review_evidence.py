"""What a Task's review and its checks rest on, for the person to read (ADR 0660).

A read-only summary of what this device already keeps: the Task's events
(checkpoints, the reviewer's verdict, Land's notes) and what GitHub last said
about its pull request (``dispatch.seen_checks``). Every piece names the
revision it belongs to, where it came from and when it was seen, so a result
of one revision never reads as a result of another.

Nothing here asks GitHub or git, writes anything, or decides anything: the
review is the reviewer's, the merge is Land's or the person's, and what this
module calls ``passed`` is only a summary of their records. When a piece is
missing, too old or about another revision, the summary says that instead of
the better answer.
"""

from __future__ import annotations

import re
import sys
import time

from . import landing, tasks
from .dispatch import guards, pr_landing, prs, seen_checks
from .tasks import actors
from .tasks.platforms import label as platform_label, parts
from .tasks.state import _APPLY

# Where a piece came from, in the words the person reads.
FROM_CI = 'observed from CI'
FROM_GITHUB = 'observed on GitHub'
FROM_BOARD = 'recorded on the Board'
FROM_CHECKPOINT = 'reported in a checkpoint'
REPORTED = {'reviewer': 'reported by reviewer', 'worker': 'reported by worker', 'user': 'reported by you'}

# An open pull request is listed again every prs.TTL while the Dispatcher runs; one not
# seen for three of those is not known any more.
FRESH_FOR = 3 * prs.TTL
SHOWN_REPORTED = 12
SHOWN_EARLIER = 3
_MERGE_TESTED = 'GitHub may test a merge of the head and this base. Its answer does not name that commit.'
_OPEN_CHECKS = ('running', 'queued')
_SETTLED = ('passed', 'skipped', 'neutral')
_OS_LABELS = {'linux': 'Linux', 'windows': 'Windows', 'macos': 'macOS'}
# One line of a comment or checkpoint: "CHECK: <what ran> — passed (<platform>) <link>".
_CHECK = re.compile(r'^\s*(?:[-*]\s+)?\**CHECK:\**\s*(?P<what>\S.*?)\s+(?:—|–|--?)\s+'
                    r'(?P<outcome>passed|failed|skipped)\b(?:\s*\((?P<platform>[^()]{1,60})\))?'
                    r'(?:\s+(?P<url>https?://\S+))?', re.M)

# Why work that passed its review waits, and who can end the wait.
_HELD = {
    landing.CONFLICTS: 'a worker', landing.STACKED: 'a worker', landing.NOT_PUSHED: 'a worker',
    landing.MISSING_CHECKPOINT: 'you', landing.BASE_CI_RED: 'the base branch', landing.NO_FOLDER: 'you',
    landing.UNKNOWN: 'another device', landing.ON_FEATURE: 'the Feature', landing.CANCELLED_FEATURE: 'you',
}


def _same(a: str | None, b: str | None) -> bool:
    """Whether two commit ids, either of them shortened, name one commit."""
    a, b = (a or '').lower(), (b or '').lower()
    shared = min(len(a), len(b))
    return shared >= 7 and a[:shared] == b[:shared]


def _short(commit: str | None) -> str:
    return (commit or '')[:7]


def _plural(count: int, word: str) -> str:
    return f'{count} {word}' if count == 1 else f'{count} {word}s'


def _either(names: list[str]) -> str:
    return ' or '.join(filter(None, [', '.join(names[:-1]), names[-1]]))


def _listed(names: list[str], limit: int = 3) -> str:
    shown = ', '.join(names[:limit])
    return f'{shown} and {len(names) - limit} more' if len(names) > limit else shown


# ── The Board's side: revisions, verdicts and what sessions reported ────────

def reported_checks(text: str) -> list[dict]:
    """The checks a comment or checkpoint says its author ran."""
    found = []
    for line in _CHECK.finditer(text or ''):
        platform = (line['platform'] or '').strip()
        found.append({'name': line['what'].strip('` '), 'outcome': line['outcome'], 'platform': platform or None,
                      **seen_checks.platform_named(platform), 'url': (line['url'] or '').rstrip('.,;') or None})
    return found


class _Board:
    """One Task's events, read once from the oldest to the newest."""

    def __init__(self, history: list[dict]) -> None:
        self.work: dict | None = None  # the last commit a checkpoint named, never one of Land's
        self.commits: list[str] = []
        self.branches: list[str] = []
        self.verdicts: list[dict] = []
        self.worker: dict | None = None
        self.reported: list[dict] = []
        state = None
        for event in history:
            apply = _APPLY.get(event['kind'])
            if apply is None or (state is None and event['kind'] != 'created'):
                continue
            before = state['status'] if state else None
            state = apply(state, event)
            self._checkpoint(event)
            self._reports(event, in_review=before == 'review')
            if state['status'] != before:
                self._moved(event, before, state['status'])

    def _checkpoint(self, event: dict) -> None:
        data = event['data']
        if event['kind'] != 'checkpoint' or data.get('landing'):
            return
        if data.get('branch'):
            self.branches.append(data['branch'])
        if data.get('commit'):
            self.commits.append(data['commit'])
            self.work = {'commit': data['commit'], 'branch': data.get('branch'), 'at': event['recorded_at'],
                         'by': actors._who(event)}  # noqa: SLF001

    def _reports(self, event: dict, *, in_review: bool) -> None:
        if event['kind'] not in ('comment', 'checkpoint') or event['actor'] == 'system':
            return
        who = actors._who(event)  # noqa: SLF001
        worker = self.worker or {}
        role = ('user' if who['kind'] == 'user' else
                'reviewer' if in_review and who['session'] != worker.get('session') else 'worker')
        for check in reported_checks(event['data'].get('text') or ''):
            self.reported.append({**check, 'role': role, 'source': REPORTED[role], 'by': tasks.label(who)
                                  if role != 'user' else 'you', 'at': event['recorded_at'],
                                  'commit': (self.work or {}).get('commit')})

    def _moved(self, event: dict, before: str | None, after: str) -> None:
        who = actors._who(event)  # noqa: SLF001
        at = event['recorded_at']
        if before == 'done' and self.verdicts:
            self.verdicts[-1]['reopened_at'] = at
        if after == 'review':
            self.worker = who if who['kind'] == 'agent' else (self.work or {}).get('by')
            return
        if event['actor'] not in ('agent', 'user') or event['kind'] != 'moved':
            return
        own = who['kind'] == 'agent' and who['session'] == (self.worker or {}).get('session')
        if before == 'review' and after in ('done', 'ready', 'in_progress') and not own:
            self.verdicts.append({'outcome': 'passed' if after == 'done' else 'returned', 'at': at, 'by': who,
                                  'commit': (self.work or {}).get('commit'), 'worker': self.worker,
                                  'reopened_at': None})


# ── GitHub's side: the pull request and its checks ──────────────────────────

def _own_branches(task_id: str) -> tuple[str, str]:
    """How the names of a Task's own branch and of the one Land keeps for it start."""
    return f'task/{task_id[2:].lower()}-', f'land/{task_id}-'


def _pull(rows: list[dict], task_id: str, board: _Board, repo: str | None, base: str | None) -> dict | None:
    """The Task's pull request, as ``{'now': its newest row, 'rows': all of
    them, oldest first}``: the open one, else the last merged, ended or
    closed one. None when none was seen, or when the project's repository is
    not known and two repositories have one."""
    own = _own_branches(task_id)
    named = {branch for branch in board.branches
             if branch not in guards.MAINLINES and branch != base and not guards.is_feature_branch(branch)}
    pulls: dict[tuple[str, int], list[dict]] = {}
    for row in rows:
        if (row['branch'].startswith(own) or (repo and row['branch'] in named)) and (
                not repo or row['repo'] == repo.lower()):
            pulls.setdefault((row['repo'], row['number']), []).append(row)
    # Anybody may have worked on a branch the Task only names: it is the Task's
    # when GitHub showed it at a commit the Task has checkpointed.
    pulls = {key: held for key, held in pulls.items() if held[0]['branch'].startswith(own)
             or any(_same(row['head'], commit) for row in held for commit in board.commits)}
    if not pulls or (not repo and len({key[0] for key in pulls}) > 1):
        return None
    latest = [{'now': max(held, key=lambda row: (row['seen_at'], row['first_at'])), 'rows': held}
              for held in pulls.values()]
    order = {'OPEN': 0, 'MERGED': 1, 'ENDED': 2, 'CLOSED': 3}
    return min(latest, key=lambda pull: (order.get(pull['now']['state'], 4), -pull['now']['seen_at']))


def _overall(outcomes: list[str]) -> str:
    """One word for several checks: the one that matters most to whoever
    decides. ``passed`` needs one that passed and none that failed, still
    runs, is missing or is not understood."""
    for word in ('failed', 'running', 'queued', 'missing', 'unknown'):
        if word in outcomes:
            return 'running' if word == 'queued' else word
    if 'passed' in outcomes:
        return 'passed'
    if not outcomes:
        return 'missing'
    return 'skipped' if set(outcomes) == {'skipped'} else 'unknown'


def _counted(outcomes: list[str]) -> str:
    words = ('failed', 'running', 'queued', 'missing', 'unknown', 'passed', 'neutral', 'skipped')
    return ', '.join(f'{outcomes.count(word)} {word}' for word in words if word in outcomes)


def _checks(pull: dict | None, current: bool, fresh: bool) -> dict:
    """The pull request's checks as GitHub last showed them, on the revision they ran on."""
    if pull is None:
        return {'commit': None, 'outcome': 'missing', 'current': False, 'fresh': False, 'source': FROM_CI,
                'seen_at': None, 'items': [], 'text': 'None seen on this device', 'notes': []}
    row = pull['now']
    notes = []
    items = [dict(item) for item in row['checks']]
    # GitHub does not run a pull request's checks again when only its base changes.
    if any(other['head'] == row['head'] and other['base'] != row['base'] and other['first_at'] < row['first_at']
           for other in pull['rows']):
        for item in items:
            ran = item.get('ended_at') or item.get('started_at')
            if item['outcome'] in ('passed', 'neutral') and (ran is None or ran < row['first_at']):
                item['outcome'], item['before_base'] = 'missing', True
        if any(item.get('before_base') for item in items):
            notes.append(f"Some ran before the pull request's base became {row['base']}; they do not count for it.")
    before = [other for other in pull['rows'] if other['head'] != row['head'] and other['base'] == row['base']
              and other['first_at'] < row['first_at']]
    if before:
        last = max(before, key=lambda other: other['seen_at'])
        here = {(item['workflow'], item['name']) for item in items}
        absent = {(item['workflow'], item['name']): item for item in last['checks'] if item['outcome'] != 'skipped'
                  and (item['workflow'], item['name']) not in here}
        items += [{**item, 'outcome': 'missing', 'status': '', 'conclusion': '', 'url': '', 'started_at': None,
                   'ended_at': None} for item in absent.values()]
        if absent:
            notes.append(f"{_listed([name for _, name in absent])} ran on {_short(last['head'])} and "
                         f"{'has' if len(absent) == 1 else 'have'} not reported here.")
    outcomes = [item['outcome'] for item in items]
    text = _counted(outcomes) or 'GitHub names no checks for this revision'
    if not fresh:
        text += ', when last seen'
    if 'skipped' in outcomes:
        notes.append('A skipped check was left out by the workflow; it did not run.')
    return {'commit': row['head'], 'outcome': _overall(outcomes), 'current': current, 'fresh': fresh,
            'source': FROM_CI, 'seen_at': row['seen_at'], 'items': items, 'text': text, 'notes': notes}


def _os_name(entry: dict) -> str:
    words = [_OS_LABELS[entry['os']], entry['arch'] or '', '(emulated)' if entry['emulated'] else '']
    return ' '.join(word for word in words if word)


def _native(checks: dict, reported: list[dict], needs: str | None) -> dict:
    """Which operating systems the revision's checks ran on, as far as their
    names say. The Task's own platform is ``covered`` only by a check that
    passed there and is not known to have been emulated."""
    platforms: dict[tuple, list[str]] = {}
    unnamed = 0
    for item in checks['items']:
        if item['os']:
            platforms.setdefault((item['os'], item['arch'], item['emulated']), []).append(item['outcome'])
        elif item['outcome'] != 'missing':
            unnamed += 1
    found = [{'os': os_name, 'arch': arch, 'emulated': emulated, 'outcome': _overall(outcomes)}
             for (os_name, arch, emulated), outcomes in sorted(platforms.items(), key=lambda kept: str(kept[0]))]
    absent = [name for name in _OS_LABELS if not any(p['os'] == name and p['outcome'] == 'passed' for p in found)]
    text = '; '.join(f"{_os_name(p)}: {p['outcome']}" for p in found) or 'No check names a platform'
    if found and not checks['current']:
        text += f", on {_short(checks['commit'])}, not the current head"
    notes = []
    if found and absent:
        notes.append(f'No passed check names {_either([_OS_LABELS[name] for name in absent])}.')
    if unnamed:
        notes.append(f"{_plural(unnamed, 'check')} {'does' if unnamed == 1 else 'do'} not name a platform.")
    covered = None
    if need := parts(needs):
        def fits(entry: dict) -> bool:
            return (entry['os'] == need[0] and entry['outcome'] == 'passed' and not entry['emulated']
                    and (not need[1] or entry['arch'] == need[1]))
        covered = ('observed' if checks['current'] and any(fits(p) for p in found) else
                   'reported' if any(check['current'] and fits(check) for check in reported) else 'missing')
        said = {'observed': 'and a check passed there',
                'reported': 'and a pass is reported there, not observed from CI',
                'missing': 'and no check on this revision shows it'}[covered]
        notes.append(f'The Task needs {platform_label(needs)}, {said}.')
    return {'platforms': found, 'needs': needs, 'covered': covered, 'text': text, 'notes': notes}


def _approval(pull: dict | None) -> dict | None:
    """The reviews on GitHub itself. Its list says only that a pull request
    is approved, not at which commit. An approval belongs to the first
    revision it was seen on, and ``stale`` is None unless this device saw
    that revision without it first."""
    if pull is None:
        return None
    row, first, last = pull['now'], None, None
    for other in pull['rows']:  # oldest first
        if other['approved_at'] is None:
            first = None
            continue
        first, last = first or other, other
        if other is not row and other['decision'] != 'APPROVED':
            first = None
    if row['decision'] == 'APPROVED':
        given = first or row
        found = {'outcome': 'approved', 'commit': given['head'], 'at': given['approved_at'],
                 'stale': True if given['head'] != row['head'] else
                 False if given['approved_at'] > given['first_at'] else None}
    elif row['decision'] == 'CHANGES_REQUESTED':
        found = {'outcome': 'changes requested', 'commit': row['head'], 'at': row['seen_at'], 'stale': False}
    elif last:
        found = {'outcome': 'withdrawn', 'commit': last['head'], 'at': row['seen_at'], 'stale': True}
    else:
        return None
    seen = 'first seen ' if found['outcome'] == 'approved' else ''
    return {**found, 'source': FROM_GITHUB, 'text': f"GitHub: {found['outcome']}, {seen}on {_short(found['commit'])}"}


# ── The two together ───────────────────────────────────────────────────────

def _head(board: _Board, pull: dict | None, history: list[dict]) -> dict | None:
    """The Task's current revision: ``commit``, ``change`` (the revision a
    verdict must be about; None when that cannot be told) and ``on_pull``,
    whether GitHub's pull request is at it. The newer of the last checkpoint
    and the last observation counts."""
    work = board.work
    reported = work and {'commit': work['commit'], 'change': work['commit'], 'branch': work['branch'],
                         'source': FROM_CHECKPOINT, 'at': work['at'], 'on_pull': False}
    if pull is None:
        return reported and {**reported, 'text': _short(work['commit'])}
    row = pull['now']
    observed = {'commit': row['head'], 'change': row['head'], 'branch': row['branch'], 'source': FROM_GITHUB,
                'at': row['seen_at'], 'on_pull': True, 'text': _short(row['head'])}
    if work is None or _same(row['head'], work['commit']):
        return observed
    behind = {**(reported or {}), 'text': f"{_short(work['commit'])}, while GitHub last showed {_short(row['head'])}"}
    if row['branch'].startswith('land/'):
        noted = pr_landing.noted_head(history)
        prepared = pr_landing.prepared_head(noted, row['branch'])
        if noted and work['at'] > noted[0]['recorded_at']:
            return behind
        carried = work['commit'] if prepared and _same(prepared, row['head']) else None
        said = (f"Land's merge of {_short(carried)} with {row['base']}" if carried else
                'and no note of Land says which reviewed revision it carries')
        return {**observed, 'change': carried, 'text': f"{_short(row['head'])}, {said}"}
    newer = row['seen_at'] >= work['at'] if row['state'] == 'OPEN' else row['first_at'] > work['at']
    return observed if newer else behind


def _review(board: _Board, head: dict | None) -> dict | None:
    """The last verdict with the revision it was given on; ``stale`` once the
    Task is at another, or once it was reopened."""
    if not board.verdicts:
        return None
    verdict = board.verdicts[-1]
    commit, change = verdict['commit'], head and head['change']
    known = bool(commit and change)
    stale = bool(verdict['reopened_at']) or not known or not _same(commit, change)
    said = f"{verdict['outcome']} {_short(commit)}" if commit else f"{verdict['outcome']}, no revision recorded"
    return {'outcome': verdict['outcome'], 'commit': commit, 'at': verdict['at'], 'stale': stale,
            'source': FROM_BOARD, 'by': 'you' if verdict['by']['kind'] == 'user' else tasks.label(verdict['by']),
            'text': f'Stale · {said}' if stale else said[:1].upper() + said[1:],
            'reopened_at': verdict['reopened_at']}


def _earlier(board: _Board) -> list[dict]:
    return [{'outcome': v['outcome'], 'commit': v['commit'], 'at': v['at'],
             'by': 'you' if v['by']['kind'] == 'user' else tasks.label(v['by'])}
            for v in reversed(board.verdicts[:-1])][:SHOWN_EARLIER]


def _independence(state: dict, board: _Board) -> dict:
    """Who did the work and who reviewed it. ``provider`` stays unknown: a
    client's name does not say which model answered."""
    last = board.verdicts[-1] if board.verdicts else None
    if state['status'] == 'review':  # the review that runs now, if any
        holder = state.get('holder')
        worker, reviewer = board.worker, {'kind': 'agent', **holder} if holder else None
    else:
        worker = last['worker'] if last else board.worker or (board.work or {}).get('by')
        reviewer = last['by'] if last else None
    mine = actors.client_id((worker or {}).get('client'))
    theirs = actors.client_id((reviewer or {}).get('client'))
    if reviewer is None:
        relation, text = 'none', 'No reviewer recorded'
    elif reviewer['kind'] == 'user':
        relation, text = 'person', 'Reviewed by you'
    elif worker and worker.get('session') and worker['session'] == reviewer.get('session'):
        relation, text = 'same_session', f'The same session did the work and reviewed it ({mine or "client unknown"})'
    elif not mine or not theirs:
        unknown = 'an unknown client'
        relation, text = 'unknown', f'Worked by {mine or unknown}, reviewed by {theirs or unknown}'
    elif mine == theirs:
        relation, text = 'same_client', f'Another session of the same client ({mine})'
    else:
        relation, text = 'different_client', f'Worked by {mine}, reviewed by {theirs}'
    return {'worker_client': mine, 'reviewer_client': theirs, 'relation': relation, 'provider': 'unknown',
            'source': FROM_BOARD, 'text': f'{text} · provider unknown'}


# ── What comes next ────────────────────────────────────────────────────────

def _next(state: str, label: str, advice: str, owner: str, reason: str) -> dict:
    return {'state': state, 'label': label, 'advice': advice, 'owner': owner, 'reason': reason}


def _offline(found: dict) -> dict:
    return _next(
        'offline', 'Current status unavailable',
        f"The last report was for {_short(found['checks']['commit'])}. It is checked again when this device hears from "
        'GitHub. Do not infer the current revision from an old result.',
        'Istaryo', 'GitHub has not answered this device lately, or its Dispatcher is off.')


def _failing(found: dict, owner: str) -> dict:
    names = [item['name'] for item in found['checks']['items'] if item['outcome'] == 'failed']
    return _next(
        'failed', 'A check failed',
        f"{_listed(names)} failed on {_short(found['checks']['commit'])}. Read its log, then fix the change or run a "
        'flaky check again.',
        owner, 'Work with a failed check is not ready to merge.')


def _waiting_for_ci(found: dict) -> dict:
    items = found['checks']['items']
    names = [item['name'] for item in items if item['outcome'] in _OPEN_CHECKS]
    return _next(
        'running', 'CI is next', f'Wait for {_listed(names)}. No action is needed from the author.', 'CI',
        f"{len(names)} of {_plural(len(items), 'check')} on {_short(found['checks']['commit'])} not finished.")


def _new_revision(found: dict, owner: str) -> dict:
    """The verdict, or without one GitHub's approval, was about another revision than the current one."""
    head = found['head'] or {}
    given = found['review'] or {**found['approval'], 'reopened_at': None}
    commit = _short(given['commit'])
    if not commit:
        reason = 'The verdict names no revision.'
    elif given['reopened_at'] and _same(given['commit'], head.get('change')):
        reason = 'The Task was reopened after that verdict.'
    else:
        reason = f'The verdict was given on {commit}.'
    return _next(
        'new_commit', 'Review the new revision',
        f"The {given['outcome']} verdict and its test results refer to {commit or 'no named revision'}. Review the new "
        f"diff and wait for checks on {_short(head.get('commit'))}.",
        owner, reason)


def _in_review(state: dict, found: dict) -> dict:
    owner = tasks.label(state['holder']) if state.get('holder') else 'the reviewer'
    checks = found['checks']
    if checks['commit'] and not checks['fresh']:
        return _offline(found)
    if checks['current'] and checks['outcome'] == 'failed':
        return _failing(found, owner)
    if found['review'] and found['review']['stale']:
        return _new_revision(found, owner)
    if checks['current'] and checks['outcome'] == 'running':
        return _waiting_for_ci(found)
    commit = _short((found['head'] or {}).get('commit')) or 'this work'
    return _next(
        'review', 'Waiting for the review',
        f'No verdict on {commit} yet. The checks below are evidence for it, not a verdict.',
        owner, 'The Task is in Review.')


def _at_work(state: dict, found: dict) -> dict:
    owner = tasks.label(state['holder']) if state.get('holder') else 'the next worker'
    checks, review = found['checks'], found['review']
    if checks['current'] and checks['fresh'] and checks['outcome'] == 'failed':
        return _failing(found, owner)
    if review and review['outcome'] == 'returned' and not review['stale']:
        return _next(
            'working', 'Fix what the review found',
            f"The review returned {_short(review['commit'])}. Its findings are in the comments.",
            owner, 'The reviewer moved the Task back.')
    return _next(
        'working', 'Work continues',
        'The evidence below is about the revisions it names, not about work without a checkpoint.',
        owner, 'The Task is not in Review.')


def _unsettled(found: dict) -> dict | None:
    """What keeps a Done Task's review from standing for its current
    revision, or None when a verdict or an approval on GitHub does."""
    review, approval = found['review'], found['approval']
    if approval and approval['outcome'] == 'approved' and approval['stale'] is False:
        return None
    if review['stale'] if review else approval and approval['outcome'] == 'approved' and approval['stale']:
        return _new_revision(found, 'a reviewer')
    if approval and approval['outcome'] != 'approved':
        return _next(
            'approval_withdrawn', 'Look at the review on GitHub',
            f"GitHub shows the approval as {approval['outcome']}. Settle that before anything merges.",
            'you', 'A reviewer changed their answer on the pull request.')
    if not review:
        commit = _short((found['head'] or {}).get('commit')) or 'this work'
        return _next(
            'unreviewed', 'Decide without a review',
            f'No review of {commit} is recorded. Review it, or decide yourself.', 'you',
            'GitHub shows an approval, but not which revision it was for.' if approval else
            'It was marked Done without a review.')
    if review['outcome'] != 'passed':
        return _next(
            'unreviewed', 'Settle the review',
            f"The last verdict returned {_short(review['commit'])}, and the Task is Done.",
            'you', 'It was marked Done after a review that did not pass.')
    return None


def _unproven(found: dict, owner: str, reason: str | None) -> dict | None:
    """What keeps the pull request's checks from standing for the current
    revision, or None when every one of them passed on it."""
    checks, pull = found['checks'], found['pull']
    if not pull:
        return _next(
            'no_checks', 'Land is next' if owner == 'Land' else 'Decide without CI results',
            'This device has seen no pull request for the Task, so no CI result belongs to this revision.',
            owner, landing.ACTIONS.get(reason) or 'The review passed.')
    if not checks['fresh']:
        return _offline(found)
    if pull['state'] == 'MERGED':
        return _next(
            'merged', 'Merged on GitHub', 'Istaryo notes the landing once a device has fetched the base.',
            'Istaryo', 'No device has found the work on its base yet.')
    if pull['state'] != 'OPEN':
        return _next(
            'ended', 'The pull request is no longer open',
            'It was closed, or merged since this device last looked. Open it to see which.',
            'you', 'Nothing merges from a closed pull request.')
    if not checks['current']:
        head = _short((found['head'] or {}).get('commit'))
        return _next(
            'unknown', 'Wait for GitHub to show this revision',
            f"The checks below ran on {_short(checks['commit'])}, not on {head}.",
            'a worker', 'GitHub has not shown the checkpointed revision. It may not be pushed.')
    if checks['outcome'] == 'failed':
        return _failing(found, 'a worker')
    if checks['outcome'] == 'running':
        return _waiting_for_ci(found)
    if checks['outcome'] == 'passed':
        return None
    names = [item['name'] for item in checks['items'] if item['outcome'] in ('missing', 'unknown')]
    if names:
        advice = f'{_listed(names)} gave no result to rely on.'
    elif checks['items']:
        advice = 'Every check was skipped or neutral, so none shows that the change works.'
    else:
        advice = 'GitHub names no checks for this revision. None may be set up, or they have not started.'
    return _next('no_checks', 'Look at the checks', advice, 'you', 'A missing result is not a passed one.')


def _finished(state: dict, found: dict) -> dict:
    answer = state.get('landing') or {}
    reason = answer.get('reason')
    if answer.get('landed'):
        commit = f" as {_short(found['landed']['commit'])}" if found['landed'] else ''
        return _next(
            'landed', 'Landed',
            f"The work is on its base{commit}. The base's checks run on that commit, not on the reviewed revision.",
            'nobody', 'No step is left.')
    if unsettled := _unsettled(found):
        return unsettled
    if reason in _HELD:
        label = landing.label(reason)
        return _next(
            'held', label[:1].upper() + label[1:], answer.get('action') or landing.ACTIONS.get(reason, ''),
            _HELD[reason], 'The review passed, and this keeps the work from landing.')
    owner = 'Land' if reason == landing.WAITING_DEPLOY else 'you'
    if unproven := _unproven(found, owner, reason):
        return unproven
    checks = found['checks']
    advice = (f"The pull request's checks passed on {_short(checks['commit'])}. Confirm the scope and any native "
              'evidence it needs.')
    if found['native']['covered'] == 'missing':
        advice += ' It still needs evidence from the platform the Task names.'
    if found['pull']['draft']:
        advice += ' It is still a draft.'
    return _next(
        'passed', 'Land is next' if owner == 'Land' else 'Review it for merge', advice, owner,
        'The review and the checks are on the current revision, and '
        + ('Land may merge it.' if owner == 'Land' else 'the merge is yours.'))


def _landed(state: dict, runs: list[dict]) -> dict | None:
    """The commit that landed the Task, apart from the reviewed one, with the base's CI on it."""
    merged = state.get('landing_commit') or {}
    if not isinstance(merged.get('commit'), str):
        return None
    found = [run for run in runs if run['commit'] == merged['commit'].lower()]
    return {'commit': merged['commit'], 'reviewed': merged.get('reviewed'), 'source': FROM_BOARD,
            'checks': [{**run, 'source': FROM_CI} for run in found],
            'text': _short(merged['commit']) + (f"; {found[0]['name']} there: {found[0]['outcome']}" if found else
                                                '; no CI result seen on it')}


def _base(board_base: tuple | None, pull: dict | None, source: dict | None) -> dict | None:
    """What the work is to land on. ``commit`` is where its branch was made,
    never the base's tip. GitHub runs a pull request's checks on a merge of
    head and base, and its list does not name that commit."""
    name = pull['now']['base'] if pull else board_base[0] if board_base else (source or {}).get('base')
    if not name:
        return None
    made = board_base[1] if board_base and board_base[0] == name else None
    return {'branch': name, 'commit': made, 'source': FROM_GITHUB if pull else FROM_BOARD,
            'at': pull['now']['seen_at'] if pull else None, 'tested_merge': None,
            'notes': [_MERGE_TESTED] if pull else [],
            'text': f'{name}, branch made at {_short(made)}' if made else name}


def _summary(state: dict, history: list[dict], rows: list[dict], runs: list[dict], source: dict | None,
             now: float) -> dict | None:
    board = _Board(history)
    made_from = tasks.work.checkpoint_base(history)
    base_name = made_from[0] if made_from else (source or {}).get('base')
    repo = prs.github_repo(source['remote']) if source else None
    pull = _pull(rows, state['id'], board, repo, base_name)
    if state.get('kind') == 'feature' or state['status'] in ('backlog', 'cancelled') or not (
            board.work or pull or board.verdicts):
        return None
    head = _head(board, pull, history)
    fresh = bool(pull) and (pull['now']['state'] != 'OPEN' or now - pull['now']['seen_at'] <= FRESH_FOR)
    checks = _checks(pull, bool(head and head['on_pull']), fresh)
    change = head and head['change']
    reported = [{**check, 'current': _same(check['commit'], change)} for check in reversed(board.reported)]
    reported = sorted(reported, key=lambda check: not check['current'])[:SHOWN_REPORTED]
    found = {
        'head': head, 'base': _base(made_from, pull, source),
        'pull': pull and {key: pull['now'][key] for key in ('number', 'url', 'state', 'draft', 'merge_commit')},
        'review': _review(board, head), 'earlier': _earlier(board), 'approval': _approval(pull),
        'checks': checks, 'native': _native(checks, reported, state.get('platform')), 'reported': reported,
        'independence': _independence(state, board), 'landed': _landed(state, runs),
        'observed_at': pull['now']['seen_at'] if pull else None,
    }
    step = {'review': _in_review, 'done': _finished}.get(state['status'], _at_work)
    return {'next': step(state, found), **found}


def _unread(error: Exception) -> dict:
    return {'next': _next('unknown', 'The evidence could not be read', f'{type(error).__name__}: {error}'[:300], 'you',
                          'Look at the Task and its pull request themselves.')}


def summaries(listed: list[dict], histories: dict[str, list[dict]], workspace: str | None = None, *,
              now: float | None = None) -> dict[str, dict]:
    """The summary of each of these Tasks that has one, by Task id. The
    stores are read once for all of them. A summary that cannot be made says
    so in its place, and never keeps the page from showing the rest."""
    now = now or time.time()
    try:
        branches: list[str] = []
        prefixes: list[str] = []
        sources: dict[str, dict | None] = {}
        for state in listed:
            for event in histories.get(state['id'], []):
                if event['kind'] == 'checkpoint' and event['data'].get('branch'):
                    branches.append(event['data']['branch'])
            prefixes += _own_branches(state['id'])
            project = state.get('project') or ''
            if project not in sources:
                sources[project] = tasks.project_source(project, workspace=workspace)
        rows = seen_checks.pulls_of(list(dict.fromkeys(branches)), prefixes) if listed else []
        runs = seen_checks.runs_on([commit for state in listed if isinstance(
            commit := (state.get('landing_commit') or {}).get('commit'), str)])
    except Exception as error:  # noqa: BLE001 — a page that shows Tasks must not fail over their evidence
        print(f'[imprint] could not read review evidence: {type(error).__name__}: {error}', file=sys.stderr, flush=True)
        return {state['id']: _unread(error) for state in listed}
    found = {}
    for state in listed:
        try:
            made = _summary(state, histories.get(state['id'], []), rows, runs, sources[state.get('project') or ''], now)
        except Exception as error:  # noqa: BLE001 — as above
            print(f"[imprint] could not read {state['id']}'s review evidence: {type(error).__name__}: {error}",
                  file=sys.stderr, flush=True)
            made = _unread(error)
        if made:
            found[state['id']] = made
    return found


def summary(state: dict, history: list[dict], workspace: str | None = None, *, now: float | None = None) -> dict | None:
    """The summary for one Task's drawer, or None when there is nothing to summarise yet."""
    return summaries([state], {state['id']: history}, workspace, now=now).get(state['id'])


def attach(rows: list[dict], waiting: list[dict], workspace: str) -> None:
    """Give each Waiting to land row its Task's summary as ``evidence``, less
    the checks nobody has to look at: a list shows many Tasks and is read often."""
    if not waiting:
        return
    found = summaries(waiting, tasks.histories([state['id'] for state in waiting], workspace=workspace), workspace)
    for row in rows:
        made = found.get(row['task'])
        if made and 'checks' in made:
            items = [item for item in made['checks']['items'] if item['outcome'] not in _SETTLED]
            made = {**made, 'checks': {**made['checks'], 'items': items}}
        if made:
            row['evidence'] = made
