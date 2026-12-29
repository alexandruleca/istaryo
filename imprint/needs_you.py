"""What waits for the person, one row per reason (ADR 0241).

The dashboard's Needs-you list on Home and the Board: comments agents (or
Imprint) addressed to the person, Tasks no paired device will review,
Tasks assigned to the person, follow-ups of follow-ups that dispatched
work fed (Generation 2, ADRs 0227, 0259), Stale
Tasks whose work is on another device, Blocker cycles and Blockers whose
commits have yet to reach the base, Symptoms such as a recorded Dispatcher
switch-off, the Mend digest of each ended day (ADR 0315), agents
waiting for the person's answer on the Agents page, and Questions agents
asked on Tasks, answered right in the list, with those
Imprint answered by their recommendation, which the person may still
change (ADR 0256), and agents' requests to approve a project folder for
a workspace, approved or declined right in the list (ADR 0386), and
the copies to another workspace agents prepared (ADR 0678), and the
changes they ask to make in a connector (ADR 0702).

A row stays until its reason ends or the person dismisses it, and nothing
of a Cancelled Task waits (ADR 0265). A Done Task waits only while its work
has not landed: Needs you's Waiting to land group (ADR 0288). Dismissing a
comment marks it read; dismissing any other row records a read mark for the
version of its reason (since the person was assigned, since it reached
Review, the Stale claim, the landing reason), so it reaches paired devices
(``merge.py`` exchanges the user's ``read:`` marks) and the row comes back
only when that reason starts again, not on any other change to its Task.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from hashlib import sha256

from . import config, device, tasks
from .page_reading import once, page_reading

DISMISSED = 'read:dismissed:'
REASON_CHARS = 240
LINK_ROWS = 50


# The clients whose prompts and hosted sessions name themselves; a prompt without one is Claude Code's.
CLIENTS = {'claude-code': 'Claude Code', 'codex': 'Codex', 'cursor': 'Cursor', 'grok': 'Grok', 'opencode': 'OpenCode'}


def _row(kind: str, key: str, task: str | None, title: str, reason: str, since: float | None,
         workspace: str, project: str | None = None) -> dict:
    return {'kind': kind, 'id': key, 'task': task, 'title': title, 'reason': reason, 'since': since,
            'workspace': workspace, 'project': project}


def _short(text: str) -> str:
    text = ' '.join((text or '').split())
    return text if len(text) <= REASON_CHARS else text[:REASON_CHARS - 1] + '…'


def _comments(workspaces: list[str]) -> list[dict]:
    found = []
    for workspace in workspaces:
        for item in tasks.user_inbox(mark=False, workspace=workspace):
            who = tasks.label(item['by']) if item.get('by', {}).get('kind') != 'system' else 'Istaryo'
            found.append(_row('comment', item['id'], item['task'], item['title'],
                              _short(f"{who} wrote to you: {item['text']}"), item['at'], workspace,
                              item.get('project')))
    return found


def _reviewed_somewhere(workspace: str) -> bool:
    """Whether a device's Dispatcher, this one or a paired one, reviews this
    workspace's Tasks (ADR 0237); an earlier release's ``on`` counts."""
    from .dispatch import store
    if 'review' in store.roles(workspace) and store.review_branches(workspace):
        return True
    return any(d['on'] and d.get('review_branches', True) and 'review' in (d.get('roles') or [])
               for d in tasks.dispatching(workspace))


def mend_devices(workspace: str) -> list[dict]:
    """Where Mend decides for the person (ADR 0491). The list and its row
    marks share one reading. Local switches take precedence over our own
    announcement, which can still reflect an earlier choice."""
    def read() -> list[dict]:
        from . import board_device, satellite
        here = device.current()
        devices = []
        if not satellite.enabled() and board_device.enabled():
            from .dispatch import decisions
            if decisions.allowed(workspace):
                devices.append({'name': here['name'], 'here': True})
        devices.extend({'name': d['name'], 'here': False} for d in tasks.dispatching(workspace)
                       if d['device'] != here['id'] and d['decides'])
        return devices
    return once(('mend_devices', workspace), read)


def _versioned(kind: str, state: dict, version=None) -> str:
    """A row's key for one version of its reason, by default the Task's
    arrival in its status: a dismissed row returns when its reason starts
    again, not when a comment, a claim or a synced event changes the Task
    (ADR 0265)."""
    version = state['status_at'] if version is None else version
    return f"{kind}:{state['id']}:{version:.3f}" if isinstance(version, float) else f"{kind}:{state['id']}:{version}"


def _assigned_at(state: dict, workspace: str) -> float:
    """When the person was last assigned this Task: the version of its row.

    Prefer the projection field (ADR 0370). A Board written before that field
    still walks history once so dismissal keys stay correct."""
    since = state.get('user_assigned_at')
    if isinstance(since, (int, float)):
        return float(since)
    since = state['created_at']
    for event in tasks.history(state['id'], workspace=workspace):
        if event['kind'] == 'assigned' and 'user' in (event['data'].get('add') or []):
            since = event['recorded_at']
    return since


def _question(asked: dict, hours: float) -> dict:
    """What the list shows of a Question and offers to answer: ``until``,
    when its recommendation is assumed, only while a device would assume it
    (``hours`` is 0 when none would)."""
    answer = asked.get('answer') or {}
    waits = hours > 0 and asked.get('category') == 'decision' and not answer
    return {'id': asked['id'], 'text': asked['text'], 'options': asked['options'],
            'recommendation': asked.get('recommendation'), 'category': asked.get('category'),
            'assumed': answer.get('text') if answer.get('assumed') else None,
            'assumed_at': answer.get('at') if answer.get('assumed') else None,
            'until': asked['at'] + hours * 3600 if waits else None}


def _assumption_hours(workspace: str, asked: dict, memo: dict) -> float:
    """Hours until a decision's recommendation is assumed, or 0 when no
    device would assume it: only a device whose Dispatcher has Work on does,
    or Land for a landing Question (ADR 0256), so without one a decision
    waits for the person and the list promises no deadline. ``memo`` keeps
    the answer for each set of roles within one read."""
    from .tasks import questions
    roles = frozenset(questions.assumers(asked))
    if roles not in memo:
        try:
            memo[roles] = questions.wait_hours() if questions.assumed_here(workspace, asked) else 0.0
        except Exception:  # a broken setting must not empty the list
            memo[roles] = 0.0
    return memo[roles]


def _question_rows(open_states: list[dict], workspace: str) -> list[dict]:
    """A Question waiting on each Task, and one Imprint assumed after the wait
    that the person has not answered: each is answered in the list (ADR
    0256). One Mend settled is in the list of its decisions (ADR 0497)."""
    memo: dict = {}
    found = []
    for state in open_states:
        asked = tasks.pending_question(state)
        assumed = None if asked else tasks.assumption(state)
        if asked:
            hours = _assumption_hours(workspace, asked, memo)
            kind = asked['by'].get('kind')
            who = tasks.label(asked['by']) if kind == 'agent' else 'You' if kind == 'user' else 'Istaryo'
            row = _row('question', f"question:{state['id']}:{asked['id']}", state['id'], state['title'],
                       _short(f"{who} {'ask' if who == 'You' else 'asks'}: {asked['text']}"), asked['at'], workspace, state.get('project'))
            row['question'] = _question(asked, hours)
            found.append(row)
        elif assumed and 'why' not in assumed['answer']:
            row = _row('question', f"assumed:{state['id']}:{assumed['id']}", state['id'], state['title'],
                       _short(f"Nobody answered in time, so Istaryo assumed \"{assumed['answer']['text']}\" for: "
                              + assumed['text']), assumed['answer']['at'], workspace, state.get('project'))
            row['question'] = _question(assumed, 0.0)
            found.append(row)
    return found


def task_question(state: dict, workspace: str) -> dict | None:
    """The Question on one Task as the list offers it to answer (ADR 0256):
    one waiting, else one Imprint assumed that the person has not answered,
    or None. Ranyar's Task drawer answers it there (``read/task``). Like the
    list, it offers one on a Done Task only when it is about landing, and
    none on a Cancelled Task."""
    if state['status'] == 'cancelled':
        return None
    if state['status'] == 'done' and not (tasks.pending_question(state) or tasks.assumption(state) or {}).get('landing'):
        return None
    rows = _question_rows([state], workspace)
    return rows[0]['question'] if rows else None


def portable_rows(workspace: str) -> list[dict]:
    """Synced reasons only, without consulting a local Dispatcher or git."""
    with page_reading():
        found = _comments([workspace]) + _task_rows(workspace, portable=True)
        dismissed = set(_dismissed([r for r in found if r['kind'] != 'comment'], workspace))
        return sorted((r for r in found if r['id'] not in dismissed), key=lambda r: -(r['since'] or 0))


def _task_rows(workspace: str, *, portable: bool = False) -> list[dict]:
    from .dispatch import guards, store
    states = tasks.listing(workspace=workspace)
    open_states = [s for s in states if s['status'] not in ('done', 'cancelled')]
    landing_questions = [s for s in states if s['status'] == 'done'
                         and (tasks.pending_question(s) or tasks.assumption(s) or {}).get('landing')]
    found = _question_rows(open_states + landing_questions, workspace)
    found.extend(_blocker_cycle_rows(open_states, workspace))
    for state in open_states:
        if 'user' in state['assignees']:
            since = _assigned_at(state, workspace)
            found.append(_row('assigned', _versioned('assigned', state, since), state['id'], state['title'],
                              'Assigned to you.', since, workspace, state.get('project')))
    if not _reviewed_somewhere(workspace):
        for state in open_states:
            if state['status'] == 'review' and not state.get('holder') and 'user' not in state['assignees']:
                found.append(_row('review', _versioned('review', state), state['id'], state['title'],
                                  "Waiting for review, and no device's Dispatcher reviews this workspace: review it, "
                                  'or tick Review on a device.', state['status_at'], workspace, state.get('project')))
    generations = tasks.generations(workspace)
    for state in open_states:
        # A Feature's status follows its Tasks, so the person never moves one (ADR 0242).
        if state['status'] in ('ready', 'review', 'backlog') and not state.get('holder') \
                and state.get('kind') != 'feature' and 'user' not in state['assignees'] \
                and guards.waits_for_person(state['id'], generations):
            found.append(_row('fed', _versioned('fed', state), state['id'], state['title'],
                              'A Dispatched session working on a follow-up of your work made or moved it, so the '
                              'Dispatcher leaves it until you move or edit it.',
                              state['updated_at'], workspace, state.get('project')))
    for state in open_states:
        if not state.get('stale') or 'user' in state['assignees']:
            continue
        claimed = (state.get('previous_holder') or {}).get('since')  # the Stale claim: its version
        if guards.quiet_said(state, workspace):
            found.append(_row('stale', _versioned('quiet', state, claimed), state['id'], state['title'],
                              f'Stale, but held by a session still running on this device, and its work '
                              f'{guards.QUIET_WORK}: have that session push it or release the Task, or mark it '
                              'Ready for pickup.', state['updated_at'], workspace, state.get('project')))
            continue
        commit = tasks.handoff(state['id'], workspace=workspace).get('commit')
        marker = f'{commit[:12]} {guards.MISSING_WORK}' if commit else None
        if marker and any(e['kind'] == 'comment' and e['actor'] == 'system' and marker in e['data'].get('text', '')
                          for e in tasks.history(state['id'], workspace=workspace)):
            found.append(_row('stale', _versioned('stale', state, claimed), state['id'], state['title'],
                              'Stale, and its last commit is on another device: push it, or take it over there.',
                              state['updated_at'], workspace, state.get('project')))
    if portable:
        return found
    # One memo for Blockers and Waiting-to-land: each project folder (and its
    # branch listing) is resolved once per Needs-you read, never twice.
    git_memo: dict = {}
    from . import landing
    candidates = _blocker_candidates(workspace, open_states, {s['id']: s for s in states})
    # The Blocker checks below ask about these commits: landing asks git one question about
    # each, at a base commit they compare it with, which they share, and leaves the rest of
    # its answer to the background (ADR 0303).
    blocked_by: dict[str, list[dict]] = {}
    for state, asked, _ in candidates:
        for commit in asked.values():
            blocked_by.setdefault(commit, []).append(state)
    git_memo[landing.BLOCKER_COMMITS] = blocked_by
    # Done Blockers' landing answers, kept and refreshed in the background (ADR 0302):
    # a Blocker check takes them instead of asking git on every read.
    settled = landing.settled(landing.refresh(workspace, memo=git_memo))
    found += _blocker_rows(workspace, candidates, memo=git_memo, settled=settled)
    # Review-status merge refusals only; Done Tasks wait under Waiting to land (ADR 0288).
    found += _merge_rows(workspace, [s for s in open_states if s['status'] == 'review'])
    found += landing.rows(workspace, memo=git_memo)
    # Work paused while reviewed Tasks wait to land (ADR 0289): one row per gated
    # project, linking the person to Waiting to land; gone once the count drops.
    # paused → unlanded_counts → refresh hits the cache landing.rows just filled.
    if 'work' in store.roles(workspace):
        for pause in landing.paused(workspace):
            since = pause.get('since') or 0.0
            row = _row('dispatcher', f"unlanded:{workspace}:{pause['project']}:{pause['count']}",
                       None, pause['project'], pause['message'], since, workspace, pause['project'])
            # Needs-you filter `?needs=landing` shows the Waiting to land group.
            row['links'] = [{'label': 'Waiting to land', 'url': '/agents/?needs=landing#needs-you'}]
            found.append(row)
    return found


def _cyclic_components(blockers: dict[str, set[str]]) -> Iterator[set[str]]:
    """Find mutually reachable Tasks with iterative Kosaraju traversal."""
    dependents: dict[str, set[str]] = {task: set() for task in blockers}
    for task, prerequisites in blockers.items():
        for prerequisite in prerequisites:
            dependents[prerequisite].add(task)

    finished, seen = [], set()
    for task in blockers:
        visit = [(task, False)]
        while visit:
            current, expanded = visit.pop()
            if expanded:
                finished.append(current)
            elif current not in seen:
                seen.add(current)
                visit.append((current, True))
                visit.extend((blocker, False) for blocker in blockers[current] - seen)

    remaining = set(blockers)
    for task in reversed(finished):
        if task not in remaining:
            continue
        component, pending = {task}, [task]
        remaining.remove(task)
        while pending:
            connected = dependents[pending.pop()] & remaining
            component.update(connected)
            remaining.difference_update(connected)
            pending.extend(connected)
        if len(component) > 1 or task in blockers[task]:
            yield component


def _blocker_cycle_rows(open_states: list[dict], workspace: str) -> Iterator[dict]:
    """Show a stable row for each group of Tasks with circular Blocker links."""
    states = {state['id']: state for state in open_states}
    blockers = {task: set(state['blockers']) & states.keys() for task, state in states.items()}
    for members in sorted(map(sorted, _cyclic_components(blockers))):
        component = set(members)
        links = [(task, blocker) for task in members for blocker in sorted(blockers[task] & component)]
        key = sha256('\n'.join(f'{task} {blocker}' for task, blocker in links).encode()).hexdigest()[:16]
        connections = '; '.join(f'{task} waits on {blocker}' for task, blocker in links)
        task = members[0]
        # Synced dismissal keys use a letters-only prefix before the first colon.
        yield _row('blocker_cycle', f'blockercycle:{key}', task, states[task]['title'],
                   f"Circular Blocker links: {connections}. Break the circular links to resume work.",
                   None, workspace, states[task]['project'])


def _blocker_candidates(workspace: str, open_states: list[dict],
                        known: dict[str, dict]) -> list[tuple[dict, dict[str, str], dict[str, str]]]:
    """Open Tasks with Done Blockers to check: each with the commits of the
    Blockers whose row the person has not dismissed, which stays hidden until
    its reason starts again (ADR 0265), and each Blocker's row key."""
    from .dispatch import guards
    candidates = []
    for state in open_states:
        if state.get('kind') == 'feature':
            continue
        commits = guards.blocker_commits(state, workspace, known)
        if commits:
            candidates.append((state, commits, {blocker: _versioned(f'blocker:{blocker}', state) for blocker in commits}))
    keys = [f'{DISMISSED}{key}' for _, _, keyed in candidates for key in keyed.values()]
    shown = set(tasks.unseen('user', keys, workspace=workspace)) if keys else set()
    return [(state, {blocker: commit for blocker, commit in commits.items() if f'{DISMISSED}{keyed[blocker]}' in shown},
             keyed) for state, commits, keyed in candidates]


def _blocker_rows(workspace: str, candidates: list[tuple[dict, dict[str, str], dict[str, str]]],
                  *, memo: dict | None = None, settled: dict[str, bool] | None = None) -> list[dict]:
    """Done Blockers whose work has not reached their Task's base (ADR
    0254), of ``_blocker_candidates``. git runs on the device's projects: once
    per folder, base and commit for the whole list, and never over the
    network. ``memo`` is shared with Waiting-to-land in the same read."""
    from .dispatch import guards
    shared = {} if memo is None else memo
    found = []
    for state, asked, keyed in candidates:
        for blocker in guards.unlanded_blockers(state, workspace, memo=shared, commits=asked, settled=settled):
            found.append(_row('blocker', keyed[blocker], state['id'], state['title'],
                              f"Waiting for {blocker}'s work to reach this Task's base.",
                              state['updated_at'], workspace, state.get('project')))
    return found


_LINK = re.compile(r'https?://[^\s)>\]]+')
# What a passed Dispatched review writes to the person (dispatched.finish).
PASSED_NOTE = 'is ready to merge.'


def _merged_somewhere(workspace: str) -> bool:
    """Whether a device's Dispatcher, this one or a paired one, deploys or shepherds this workspace's Tasks."""
    from .dispatch import store
    if 'land' in store.roles(workspace):
        return True
    return any(d['on'] and {'land', 'deploy', 'shepherd'} & set(d.get('roles') or []) for d in tasks.dispatching(workspace))


def _merge_rows(workspace: str, in_review: list[dict]) -> list[dict]:
    """Reviewed Tasks still in Review that Deploy or the Shepherd may not
    merge, waiting for the person, with the link Imprint wrote (ADR 0270).
    Done Tasks wait under Waiting to land instead (ADR 0288)."""
    from .dispatch import deploy
    refusals = (deploy.DEFAULT_REFUSED, deploy.NO_REMOTE, deploy.NOT_HERE, deploy.TASK_BASE, deploy.BASE_GONE,
                deploy.FAILED)  # ADR 0274: a failed deploy, a Task's branch as base
    # A passed review's note waits too, when no device's Deploy or Shepherd would merge it.
    passed = () if _merged_somewhere(workspace) else (PASSED_NOTE,)
    found = []
    for state in in_review:
        note = None
        for comment in state.get('comments') or []:
            if (comment.get('by') or {}).get('kind') != 'system':
                continue
            text = comment.get('text') or ''
            if any(marker in text for marker in (*refusals, *passed)):
                note = comment
            elif text.startswith('Deployed '):
                note = None
        if note is None:
            continue
        if PASSED_NOTE in note['text']:
            reason = f"{note['text']} No device has Land on: merge it yourself."
        else:
            reason = 'Reviewed and ready to merge, but Istaryo ' + note['text'].replace('The Dispatcher on this device ', '', 1)
        row = _row('merge', f"merge:{state['id']}:{note['id']}", state['id'], state['title'], _short(reason),
                   note['at'], workspace, state.get('project'))
        row['links'] = [{'label': 'Pull request' if '/pull/' in url else 'Compare and merge', 'url': url}
                        for url in dict.fromkeys(_LINK.findall(note['text']))][:3]
        found.append(row)
    return found


def _agent_answer(agent: dict, workspace: str) -> dict:
    activity = agent.get('activity') or {}
    question = agent.get('question') or activity.get('question') or 'It is waiting for your answer.'
    since = agent.get('since') or activity.get('since')
    task = agent.get('task') or {}
    name = agent.get('name') or agent.get('client') or 'An agent'
    title = task.get('title') or name
    if agent.get('hosted'):
        name = CLIENTS.get(str(agent.get('client') or '').removesuffix('-hosted'), 'An agent')
        title = f"{name} (hosted) in {agent.get('project') or agent.get('directory') or 'a session'}"
    row = _row('answer', f"answer:{agent['id']}:{since or 0}", task.get('id'),
               title, _short(f"{name} asks: {question}"),
               since, agent.get('workspace') or workspace, agent.get('project') or task.get('project'))
    if agent.get('prompts'):  # its client's prompt, which the list answers (ADR 0249)
        row['prompt'] = agent['prompts'][0]
    return row


def _answers(workspace: str, report: dict | None = None) -> list[dict]:
    """Agents on this device waiting for the person's answer, from the
    Agents page's live state when it reports them (``needs_answer``):
    ``report`` when the caller has it, else their pending prompts and known transcript tails."""
    try:
        from . import agents_live
        report = agents_live.answer_report() if report is None else report
    except Exception as error:  # The list must not fail because a transcript could not be read.
        print(f'[imprint] needs-you could not read the live agents: {error}', file=sys.stderr, flush=True)
        return []
    found = [_agent_answer(agent, workspace) for agent in report.get('agents', [])
             if agent.get('state') == 'needs_answer']
    for prompt in report.get('prompts') or []:
        # A Claude Code, Codex or Cursor session without a running Imprint server of its own: the prompt alone.
        said = (prompt['questions'][0]['question'] if prompt.get('questions')
                else f"{prompt['tool']}: {prompt.get('description') or prompt.get('preview') or ''}")
        client = CLIENTS.get(prompt.get('client'), 'Claude Code')
        if prompt.get('hosted'):  # a session this device hosts, named by its project (ADR 0281)
            title = f"{client} (hosted) in {prompt.get('project') or prompt.get('cwd') or 'a session'}"
        else:
            title = f"{client} in {prompt.get('cwd') or 'a session'}"
        row = _row('answer', f"prompt:{prompt['id']}", None, title, _short(f'{client} asks: {said}'),
                   prompt.get('created_at'), workspace, prompt.get('project'))
        row['prompt'] = prompt
        found.append(row)
    return found


WORKSPACE_REQUEST = 'workspace:'


def _workspace_requests(workspace: str | None = None, *, shared: frozenset | None = None) -> list[dict]:
    """Agents' requests to approve a project folder for a workspace on this
    device (ADR 0386), each answered in the list: Approve, or Decline, which
    dismissing it does too. Device-wide, so they show whatever workspace is
    on show."""
    from . import workspace_policy
    try:
        requests = workspace_policy.use_requests()
    except Exception as error:  # the list must not fail because the policy could not be read
        print(f'[imprint] needs-you could not read workspace requests: {error}', file=sys.stderr, flush=True)
        return []
    found = []
    for request in requests:
        if shared is not None and request['workspace'] not in shared:
            continue
        who = request['client'] or 'An agent'
        # A local request shows even outside its workspace. On the link it
        # belongs only to the requested workspace and must not name any others.
        reason = f"{who} asks to approve this folder as a root of workspace '{request['workspace']}'"
        if shared is None:
            reason += " on this device and write .imprint/workspace.json there."
            if request['overlaps']:
                reason += f" It would share the folder with {', '.join(request['overlaps'])}."
        else:
            reason += '.'
        row = _row('workspace', f"{WORKSPACE_REQUEST}{request['id']}", None,
                   f"Use workspace {request['workspace']} for {request['folder']}",
                   _short(reason) if shared is None else reason, request['asked_at'], workspace or request['workspace'])
        row['approval'] = request
        found.append(row)
    return found


COPY_REQUEST = 'copy:'


def _copies(workspace: str | None = None, *, shared: frozenset | None = None) -> list[dict]:
    """The copies to another workspace that agents prepared (ADR 0678), and
    those that stopped before the end, each decided in the list. Device-wide,
    as a folder's request is; dismissing one declines it. On a live link only
    those from a ``shared`` workspace, and one into a workspace the other
    device does not share names neither it nor the list: that one is decided here."""
    from . import workspace_copies as copies
    from .workspace_copy_tool import said
    try:
        waiting = [copies.public(held) for held in copies.waiting()]
    except Exception as error:  # the list must not fail because the copies could not be read
        print(f'[imprint] needs-you could not read the copies agents asked for: {error}', file=sys.stderr, flush=True)
        return []
    found = []
    for held in waiting:
        if shared is not None and held['from'] not in shared:
            continue
        hidden = shared is not None and held['target_exists'] and held['to'] not in shared
        to = 'another workspace' if hidden else f"{'' if held['target_exists'] else 'a new '}workspace {held['to']}"
        who = CLIENTS.get(held['client'], held['client']) or 'Istaryo Chat'
        # Why one stopped can name a file or a workspace of this device.
        why = f": {held['result'].get('error')}" if shared is None else '.'
        reason = (f"The copy to {to} stopped{why}" if held['state'] == copies.FAILED else
                  f"{who} asks to copy {said(held['counts'], not hidden)} from {held['from']} to {to}.")
        row = _row('copy', f"{COPY_REQUEST}{held['id']}", None, f"Copy “{held['subject']}” to {to}",
                   _short(reason), held['changed_at'], workspace or held['from'])
        if not hidden:
            row['copy'] = held
        found.append(row)
    return found


CHANGE_REQUEST = 'change:'


def _changes(workspace: str | None = None, *, shared: frozenset | None = None) -> list[dict]:
    """The changes agents ask to make in a connector (ADR 0702), each decided
    in the list; dismissing one declines it. Device-wide, as a copy is. What
    it would change is not redacted: the person decides on it as it is."""
    from .connectors import changes
    try:
        waiting = [changes.public(row) for row in changes.waiting() if shared is None or row['workspace'] in shared]
    except Exception as error:  # the list must not fail because the changes could not be read
        print(f'[imprint] needs-you could not read the changes agents asked for: {type(error).__name__}', file=sys.stderr, flush=True)
        return []
    found = []
    for asked in waiting:
        who = CLIENTS.get(asked['client'], asked['client']) or 'An agent'
        row = _row('change', f"{CHANGE_REQUEST}{asked['id']}", None, f"{asked['tool']} in {asked['connector']}",
                   _short(f"{who} asks to change something in {asked['connector']}. Nothing happens until you approve it."),
                   asked['asked_at'], workspace or asked['workspace'])
        row['change'] = asked
        found.append(row)
    return found


def _timestamp(value) -> bool:
    return type(value) in (int, float) and abs(value) < 1e12


def _digest(digest: dict, text) -> dict:
    """Only the lines the person reads in a digest, never the underlying log or settings."""
    from .dispatch import mend_log

    def lines(key, fields, limit):
        source = digest.get(key)
        if not isinstance(source, list):
            return []
        found = []
        for item in source[:limit]:
            if not isinstance(item, dict):
                continue
            line = {k: text(item[k])[:500] if k in ('title', 'diagnosis', 'why') else item[k][:200]
                    for k in fields if isinstance(item.get(k), str)}
            if key != 'filed':
                if not _timestamp(item.get('at')):
                    continue
                line['at'] = item['at']
            if line.get('decision' if key == 'decisions' else 'id'):
                found.append(line)
        return found

    counts = digest.get('counts')
    kinds = ('mendings', 'diagnosed', 'undiagnosed', 'performed', 'refused', 'decided', 'decisions_refused', 'left')
    return {
        'day': digest.get('day') if isinstance(digest.get('day'), str) else '',
        'counts': {k: counts[k] for k in kinds if type(counts.get(k)) is int} if isinstance(counts, dict) else {},
        'more': digest.get('more') if type(digest.get('more')) is int else 0,
        'entries': lines('entries', ('id', 'task', 'diagnosis', 'outcome', 'decision'), mend_log.DIGEST_LINES),
        'decisions': lines('decisions', ('task', 'title', 'decision', 'why'), mend_log.DIGEST_DECISIONS),
        'filed': lines('filed', ('id', 'title', 'status'), 50),
    }


def _linked_copy(copy, text) -> dict | None:
    """What a paired phone reads to decide on a copy, or None when any part
    is not readable: nobody approves a list they see only in part."""
    from . import workspace_copies as copies
    if not isinstance(copy, dict) or copy.get('state') not in (copies.WAITING, copies.FAILED):
        return None
    items, counts, reaches = copy.get('items'), copy.get('counts'), copy.get('reaches')
    if (not all(isinstance(copy.get(key), str) and 0 < len(copy[key]) <= 200 for key in ('id', 'seal', 'subject', 'from', 'to'))
            or type(copy.get('target_exists')) is not bool or not isinstance(counts, dict)
            or not isinstance(items, list) or not 0 < len(items) <= copies.ITEMS
            or not isinstance(reaches, list) or not all(isinstance(name, str) for name in reaches)):
        return None
    listed = []
    for item in items:
        if (not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in ('kind', 'title', 'project'))
                or not all(type(item.get(key)) is int for key in ('n', 'memories', 'fits')) or type(item.get('whole')) is not bool):
            return None
        listed.append({key: item[key] for key in ('n', 'memories', 'fits', 'whole')}
                      | {key: text(item[key])[:200] for key in ('kind', 'title', 'project')})
    return {**{key: copy[key] for key in ('id', 'seal', 'state', 'from', 'to', 'target_exists')},
            'subject': text(copy['subject']), 'reaches': [text(name)[:100] for name in reaches[:20]], 'items': listed,
            'counts': {key: counts[key] for key in ('memories', 'existing', 'sources', 'facts', 'notes', 'artifacts')
                       if type(counts.get(key)) is int}}


_CHANGE_TEXTS = ('id', 'state', 'workspace', 'tool', 'client', 'seal', 'connector', 'service', 'account', 'address', 'host', 'says', 'note')
_CHANGE_TIMES = ('asked_at', 'changed_at', 'until')


def _linked_change(asked) -> dict | None:
    """What a phone reads to decide on a change in a connector, as it is, or
    None when any part is not readable: nobody approves what they see in part."""
    if (not isinstance(asked, dict) or asked.get('state') != 'waiting' or not all(isinstance(asked.get(key), str) for key in _CHANGE_TEXTS)
            or not all(_timestamp(asked.get(key)) for key in _CHANGE_TIMES) or asked.get('destructive') not in (True, False, None)
            or not _named(asked.get('arguments'), _readable) or not _named(asked.get('left_out'), lambda said: said is None or isinstance(said, str))):
        return None
    before = asked.get('before')
    if before is not None and not (isinstance(before, list) and len(before) == 2 and isinstance(before[0], str) and _timestamp(before[1])):
        return None
    return {key: asked[key] for key in (*_CHANGE_TEXTS, *_CHANGE_TIMES, 'destructive', 'arguments', 'left_out')} | {'before': before}


def _named(value, readable) -> bool:
    return isinstance(value, list) and all(isinstance(item, list) and len(item) == 2 and isinstance(item[0], str) and readable(item[1])
                                           for item in value)


def _readable(shown) -> bool:
    """An argument as ``changes.public`` gives it: one of the kinds the page knows, all the way down."""
    if not isinstance(shown, dict) or len(shown) != 1:
        return False
    [(kind, value)] = shown.items()
    if kind in ('text', 'value'):
        return isinstance(value, str)
    if kind == 'list':
        return isinstance(value, list) and all(map(_readable, value))
    return kind == 'fields' and _named(value, _readable)


def link_rows(rows_, workspaces: frozenset | None = None, *, sending: bool = False) -> list[dict]:
    """The device-only rows understood on both ends of a live link (ADR 0566).
    Select fields explicitly: a peer cannot supply local actions or Board rows."""
    from .redaction import redact
    text = redact if sending else str
    if not isinstance(rows_, list):
        return []
    found = []
    for item in rows_[:LINK_ROWS]:
        if not isinstance(item, dict) or not all(isinstance(item.get(k), str) and item[k].strip()
                                                 for k in ('id', 'workspace', 'title', 'reason')):
            continue
        kind, key, workspace = item.get('kind'), item['id'], item['workspace']
        if config.validate_workspace_name(workspace) or (workspaces is not None and workspace not in workspaces):
            continue
        if len(key) > 200 or (item.get('since') is not None and not _timestamp(item['since'])):
            continue
        row = _row(kind, key, None, text(item['title'])[:1000], _short(text(item['reason'])), item.get('since'), workspace)
        if kind == 'symptom' and key.startswith(('symptom:', 'mend-failed:')):
            if sending and text(key) != key:  # e.g. a folder name in a git isolation Symptom
                continue
            for field in ('task', 'project', 'symptom'):
                if isinstance(item.get(field), str) and item[field]:
                    row[field] = text(item[field])[:200]
            if isinstance(item.get('links'), list):
                row['links'] = [{'label': text(link['label'])[:100], 'url': link['url']} for link in item['links'][:3]
                                if isinstance(link, dict) and isinstance(link.get('label'), str)
                                and isinstance(link.get('url'), str) and link['url'].startswith('https://')
                                and text(link['url']) == link['url']]
        elif kind == 'digest' and key.startswith('mend-digest:'):
            if isinstance(item.get('digest'), dict):
                row['digest'] = _digest(item['digest'], text)
        elif kind == 'workspace' and key.startswith(WORKSPACE_REQUEST):
            approval = item.get('approval')
            if (not isinstance(approval, dict) or approval.get('workspace') != workspace
                    or not isinstance(approval.get('folder'), str) or not _timestamp(approval.get('asked_at'))):
                continue
            row['approval'] = {'workspace': workspace, 'folder': text(approval['folder']),
                               'client': text(approval['client']) if isinstance(approval.get('client'), str) else None,
                               'asked_at': approval['asked_at']}
        elif kind == 'copy' and key.startswith(COPY_REQUEST):
            if copy := _linked_copy(item.get('copy'), text):
                row['copy'] = copy
        elif kind == 'change' and key.startswith(CHANGE_REQUEST):
            change = _linked_change(item.get('change'))
            if change is None or change['workspace'] != workspace:
                continue
            row['change'] = change
        else:
            continue
        found.append(row)
    return found


def device_rows(workspaces: frozenset, changes: frozenset = frozenset()) -> list[dict]:
    """What only this device can report. Never send a peer its own rows back.
    ``changes``: the workspaces of which it may also show changes in connectors."""
    from . import board_device
    from .dispatch import mend_log, symptoms
    with page_reading():
        if not workspaces:
            return []
        found = [*_workspace_requests(shared=workspaces), *_copies(shared=workspaces), *_changes(shared=workspaces & changes)]
        if board_device.enabled():
            for name in sorted(workspaces):
                found.extend(symptoms.needs_you_rows(name))
                found.extend(mend_log.needs_you_rows(name))
        shown = _undismissed(found)
        shown.sort(key=lambda r: -(r['since'] or 0))
        return link_rows(shown, workspaces, sending=True)


def _readable_prompt(prompt) -> bool:
    """Keep the original choice indexes or show only the question. Dropping
    an unknown option could make the person send the wrong answer."""
    if (not isinstance(prompt, dict) or not isinstance(prompt.get('id'), str) or not prompt['id']
            or prompt.get('kind') not in ('permission', 'question')):
        return False
    for key in ('tool', 'preview', 'description', 'client', 'always', 'answered_from'):
        if prompt.get(key) is not None and not isinstance(prompt[key], str):
            return False
    for values in (prompt.get('suggestions'), prompt.get('allowlist') or []):
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            return False
    options = prompt.get('options')
    if options is None:
        options = []
    if not isinstance(options, list) or any(not isinstance(o, dict) or not isinstance(o.get('name'), str) for o in options):
        return False
    questions = prompt.get('questions')
    if not isinstance(questions, list):
        return False
    for question in questions:
        if (not isinstance(question, dict) or not isinstance(question.get('question'), str)
                or not isinstance(question.get('header') or '', str) or not isinstance(question.get('options'), list)):
            return False
        if not all(isinstance(o, dict) and isinstance(o.get('label'), str) for o in question['options']):
            return False
    return True


def _remote_rows(active: str, live: dict | None) -> Iterator[dict]:
    """Agents and device-only reasons of each linked device with a fresh report."""
    from . import agents_live, live_link
    # Home polls every 15 seconds, the orb and tray every 30. Keep the
    # reports coming between polls even with the Live page closed, at the
    # slow pace: a paired device must not read its agents every 3 seconds
    # for as long as a tray runs.
    live_link.want(45, slow=True)
    if live is None or 'devices' not in live:
        live = agents_live.with_devices(live or {})
    for peer in live['devices']:
        if not peer.get('online'):
            continue
        device = {'fingerprint': peer['fingerprint'], 'name': peer['name']}
        names = peer.get('workspace_map', {})
        allowed = peer.get('answer_workspaces')
        for agent in peer.get('agents', []):
            workspace = agent.get('workspace')
            if agent.get('state') != 'needs_answer' or not isinstance(workspace, str) or not workspace:
                continue
            row = _agent_answer(agent, active)
            if not _timestamp(row['since']):
                continue
            if not isinstance(row['project'], str):
                row['project'] = None
            prompt = row.pop('prompt', None) or (agent.get('activity') or {}).get('prompt')
            if _readable_prompt(prompt):
                row['prompt'] = prompt
            yield {**row, 'id': f"remote:{peer['fingerprint']}:{row['id']}", 'device': device,
                   'workspace': names.get(workspace, workspace), 'agent': agent['id'],
                   'answerable': isinstance(allowed, list) and workspace in allowed}
        for row in link_rows(peer.get('needs_you')):
            yield {**row, 'workspace': names.get(row['workspace'], row['workspace']),
                   'device': device, 'remote': True}


def _undismissed(found: list[dict]) -> list[dict]:
    """Read each dismissal on the Board it belongs to. Comments have their
    own read marks and a local folder request is declined when dismissed."""
    grouped: dict[str, list[dict]] = {}
    for row in found:
        if row['kind'] not in ('comment', 'workspace', 'copy', 'change'):
            grouped.setdefault(row['workspace'], []).append(row)
    known = config.get_known_workspaces()
    dismissed = {(name, key) for name, group in grouped.items() if name in known for key in _dismissed(group, name)}
    return [r for r in found if (r['workspace'], r['id']) not in dismissed]


def task_rows(workspace: str) -> list[dict]:
    """What waits for the person on the Tasks of ``workspace``, without what
    they dismissed: what Mend looks at first (``dispatch.waiting``, ADR 0494)."""
    found = [*_comments([workspace]), *_task_rows(workspace)]
    dismissed = set(_dismissed([r for r in found if r['kind'] != 'comment'], workspace))
    return [r for r in found if r['id'] not in dismissed]


def rows(workspace: str | None = None, *, live: dict | None = None) -> dict:
    """The Board on show, comments from every workspace, and what waits
    here and on linked devices. Reuse the caller's Live report when available."""
    with page_reading():
        return _rows(workspace, live)


def _rows(workspace: str | None, live: dict | None) -> dict:
    active = workspace or config.get_active_workspace()
    workspaces = [active, *(w for w in config.get_known_workspaces() if w != active)]
    from .dispatch import mend_log, symptoms, waiting
    from . import board_device
    found = [*_answers(active, live), *_workspace_requests(active), *_copies(active), *_changes(active)]
    board = board_device.enabled()
    if board:
        found.extend([*_comments(workspaces), *_task_rows(active),
                      *symptoms.needs_you_rows(active), *mend_log.needs_you_rows(active)])
    seen = {row['id'] for row in found}
    for row in _remote_rows(active, live):
        if row['id'] in seen or (not board and row['kind'] not in ('answer', 'workspace')):
            continue
        seen.add(row['id'])
        found.append(row)
    found = _undismissed(found)
    local = [r for r in found if not r.get('remote') and r['kind'] in waiting.ROWS]
    for name in {row['workspace'] for row in local}:
        waiting.mark(local, name)
    # Escalated Waiting-to-land first (ADR 0288), then newest.
    found.sort(key=lambda r: (0 if r.get('kind') == 'landing' and r.get('escalated') else 1, -(r['since'] or 0)))
    return {'workspace': active, 'rows': found, 'mend': {'devices': mend_devices(active)}}


def beyond(rows_: list[dict], waiting_ids) -> list[dict]:
    """The rows an agents-waiting count does not already hold: an agent
    waiting for the person's answer is one of the waiting agents too, and
    counts once (ADR 0241). Waiting-to-land rows under a day old stay on the
    list but do not count on the orb or tray (ADR 0288), nor does what Mend
    looks at first (ADR 0497)."""
    waiting_ids = set(waiting_ids)
    counted = {r['id'] for r in rows_ if r['kind'] == 'answer' and not r.get('device')
               and r['id'].split(':')[1] in waiting_ids}
    tasks_counted = {(r.get('workspace'), r['task']) for r in rows_ if r['id'] in counted and r.get('task')}
    return [r for r in rows_
            if r['id'] not in counted
            and not (isinstance(r.get('device'), dict) and (r.get('workspace'), r.get('task')) in tasks_counted)
            and not (r['kind'] == 'landing' and not r.get('escalated'))
            and (r.get('mend') or {}).get('state') != 'looking']


def entries(rows_: list[dict]) -> int:
    """How many entries the dashboard shows for these rows: one per Task of
    a workspace, and one per row without a Task (ADR 0248)."""
    return len({(r.get('workspace'), r.get('task') or r['id']) for r in rows_})


def _dismissed(rows_: list[dict], workspace: str) -> list[str]:
    keys = [f'{DISMISSED}{r["id"]}' for r in rows_]
    unseen = set(tasks.unseen('user', keys, workspace=workspace)) if keys else set()
    return [r['id'] for r, key in zip(rows_, keys) if key not in unseen]


def _checked(row_id) -> str:
    if not isinstance(row_id, str) or not row_id or len(row_id) > 200:
        raise ValueError('a row id is a short text')
    return row_id


def dismiss(row_id: str, workspace: str | None = None) -> bool:
    """Dismiss one row: a comment is marked read, an agent's workspace
    request declined; any other row is hidden until its reason starts again.
    True when it was shown."""
    return dismiss_many([row_id], workspace) == 1


def dismiss_many(row_ids: list[str], workspace: str | None = None) -> int:
    """Dismiss several rows of one workspace at once, as :func:`dismiss` does
    each: an entry of the list holding one Task's rows, or every row the
    person's filter shows. Returns how many were shown; every id is checked
    before any is dismissed. No count limit: the list grows with the Board,
    and "Dismiss all" must take every row it shows in one call (ADR 0248)."""
    active = workspace or config.get_active_workspace()
    if not isinstance(row_ids, list):
        raise ValueError('ids must be a list of row ids')
    ids = [_checked(row_id) for row_id in row_ids]
    comments = [i for i in ids if ':' not in i]  # a comment's id has no kind prefix
    requests = [i[len(WORKSPACE_REQUEST):] for i in ids if i.startswith(WORKSPACE_REQUEST)]
    copies = [i[len(COPY_REQUEST):] for i in ids if i.startswith(COPY_REQUEST)]
    changes = [i[len(CHANGE_REQUEST):] for i in ids if i.startswith(CHANGE_REQUEST)]
    others = [f'{DISMISSED}{i}' for i in ids if ':' in i and not i.startswith((WORKSPACE_REQUEST, COPY_REQUEST, CHANGE_REQUEST))]
    done = tasks.mark_user_read(comments, workspace=active) if comments else 0
    if others:
        done += len(tasks.take_unseen('user', others, workspace=active))
    return (done + sum(_decline(request) for request in requests) + sum(_decline_copy(copy) for copy in copies)
            + sum(_decline_change(change) for change in changes))


def _decline(request: str) -> bool:
    """Dismissing an agent's workspace request declines it (ADR 0386). True when it was waiting."""
    from . import workspace_policy
    try:
        workspace_policy.decline_request(request)
    except LookupError:
        return False
    return True


def _decline_copy(copy: str) -> bool:
    """Dismissing a copy an agent asked for declines it (ADR 0678). True when it was waiting."""
    from . import workspace_copies
    try:
        workspace_copies.decline(copy)
    except LookupError:
        return False
    return True


def _decline_change(change: str) -> bool:
    """Dismissing a change an agent asked for declines it (ADR 0702). True when it was waiting."""
    from .connectors import changes
    try:
        changes.decline(change)
    except LookupError:
        return False
    return True


def dismiss_rows(rows_: list[dict]) -> int:
    """Dismiss rows of any workspaces at once, each workspace's as
    :func:`dismiss_many` does: "Dismiss all" over a list that holds comments
    from other workspaces, in one call (ADR 0248). Each row is
    ``{id, workspace}``, a missing workspace the active one. Every id and
    workspace is checked before any row is dismissed; returns how many were
    shown."""
    if not isinstance(rows_, list):
        raise ValueError('rows must be a list of {id, workspace}')
    known = set(config.get_known_workspaces())
    by_workspace: dict[str, list[str]] = {}
    for row in rows_:
        if not isinstance(row, dict):
            raise ValueError('a row is {id, workspace}')
        workspace = row.get('workspace') or config.get_active_workspace()
        if not isinstance(workspace, str) or workspace not in known:
            raise ValueError(f'Unknown workspace {workspace!r}')
        by_workspace.setdefault(workspace, []).append(_checked(row.get('id')))
    return sum(dismiss_many(ids, workspace) for workspace, ids in by_workspace.items())
