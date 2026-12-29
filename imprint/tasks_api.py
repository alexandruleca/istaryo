"""The dashboard's /api/tasks: the workspace's Board on the Agents page
(ADRs 0208-0212). Every change here is the user's; the rules are the tasks
module's, which refuses what breaks them."""
from __future__ import annotations

import sqlite3
import sys

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from . import config, decision_diary, tasks, tasks_tool
from .page_reading import page_reading
from .tasks import decided
from .worker_json import WorkerJSONRoute

router = APIRouter(prefix="/api/tasks", route_class=WorkerJSONRoute)

# A null platform clears it: any platform can do the work (ADR 0438).
EDITABLE = ('title', 'description', 'project', 'priority', 'acceptance', 'position', 'kind', 'platform', 'external')


def _refused(error: Exception) -> JSONResponse:
    status = 404 if isinstance(error, LookupError) else 403 if isinstance(error, PermissionError) else 400
    return JSONResponse({"error": str(error)}, status_code=status)


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise ValueError("A JSON object is required.")
    return body


def _list(body: dict, key: str) -> list:
    value = body.get(key) or []
    if not isinstance(value, list):
        raise ValueError(f"{key} must be a list")
    return value


def _keep_why(workspace, question: str, why: str) -> bool:
    """Keep the person's reason beside their answer. The answer is given by
    now, so a failure is said, not raised."""
    try:
        return not why or decided.explain(str(workspace or '') or None, question, why, answering=True) is not None
    except Exception as error:  # noqa: BLE001 - the answer matters more than its reason
        print(f'Istaryo could not keep the reason for an answer: {type(error).__name__}: {error}', file=sys.stderr)
        return False


@router.get("/board")
def board(project: str = "", feature: str = "", tag: str = "", status: str = "", priority: str = "",
          assignee: str = "", holder: str = "", text: str = "", archived: bool = False):
    """The Board by status, filtered, with the values every filter offers.
    Each Task is a card (``tasks.card``): ``/api/tasks/{id}`` has all of it."""
    try:
        found = tasks_tool.filters(project=project, feature=feature, tag=tag, status=status, priority=priority,
                                   assignee=assignee, holder=holder, text=text)
        with page_reading():
            shown = tasks.listing(archived=archived, **found)
            every = tasks.listing(archived=archived) if found else shown
        workspace = config.get_active_workspace()
        mode = tasks.autonomy()
    except (ValueError, LookupError) as error:
        return _refused(error)
    # A Feature's status follows its Tasks, so it has no column: the Features tab shows it (ADR 0242).
    shown = [state for state in shown if state['kind'] != 'feature']
    from . import landing
    landing.attach(shown, workspace)  # Done Tasks carry landed / not landed (ADR 0288)
    columns = {name: [] for name in tasks.STATUSES}
    for state in shown:
        columns[state['status']].append(tasks.card(state))
    return {'workspace': workspace, 'columns': columns, 'total': len(shown), 'options': tasks.board_options(every),
            'autonomy': mode}


@router.get("/found")
def found(text: str = "", archived: bool = False):
    """The Done and Cancelled Tasks ``text`` is in, by id: their cards leave
    out the description and criteria the Board's search looks through."""
    text = text.strip()
    if not text:
        return {'ids': []}
    with page_reading():
        return {'ids': [state['id'] for state in tasks.listing(text=text, archived=archived)
                        if state['status'] in ('done', 'cancelled')]}


@router.get("/features")
def features(project: str = "", archived: bool = False):
    """Every Feature with its progress and its Tasks in working order, for
    the Features tab (ADR 0242)."""
    try:
        from .dispatch import feature_status
        workspace = config.get_active_workspace()
        with page_reading():
            found = tasks.features(project=project or None, archived=archived, workspace=workspace)
            feature_status.attach(found, workspace)
    except (ValueError, LookupError) as error:
        return _refused(error)
    return {'workspace': workspace, 'features': [
        {**entry, 'feature': tasks.card(entry['feature']), 'tasks': [tasks.card(task, commits=True) for task in entry['tasks']]}
        for entry in found]}


@router.get("/progress")
def progress(project: str = "", feature: str = ""):
    """How far each project and Feature is, and how long is left at the
    pace of the last 14 days."""
    try:
        with page_reading():
            return tasks.progress(project=project or None, feature=feature or None)
    except (ValueError, LookupError) as error:
        return _refused(error)


@router.get("/stats")
def stats(project: str = ""):
    """How many Tasks were new, started, went to review and landed in the
    last 24 hours, 7 days and 30 days."""
    from . import shared_reads, task_flow
    return shared_reads.shared(f"task-stats:{project}", lambda: task_flow.flow(project=project or None))


@router.get("/inbox")
def inbox():
    """Comments agents addressed to the user, unread, and the Tasks waiting
    in Review: what the dashboard notifies about (ADR 0212)."""
    from . import board_device
    active = config.get_active_workspace()
    if not board_device.enabled():
        return {'workspace': active, 'comments': [], 'review': []}
    try:
        # Comments from every workspace, each saying which (a Dispatcher's switch-off or hand-off
        # elsewhere still tells); Tasks in Review from the workspace on show.
        with page_reading():
            comments = [{**comment, 'workspace': workspace}
                        for workspace in [active, *(w for w in config.get_known_workspaces() if w != active)]
                        for comment in tasks.user_inbox(mark=False, workspace=workspace)]
            review = tasks.listing(status='review')
    except (ValueError, LookupError) as error:
        return _refused(error)
    return {'workspace': active, 'comments': comments, 'review': review}


@router.get("/needs-you")
def needs_you():
    """What waits for the person, each row with its reason (ADR 0241): the
    list on Home and atop the Board."""
    from . import needs_you as listing, shared_reads
    try:
        return shared_reads.shared('needs-you', listing.rows)
    except (ValueError, LookupError) as error:
        return _refused(error)


@router.post("/needs-you/dismiss")
async def needs_you_dismiss(request: Request):
    """Dismiss one row (``id``), several of one workspace (``ids``) or any
    rows of any workspaces (``rows``: ``{id, workspace}`` each): a comment is
    marked read, any other row is hidden until its Task changes; the mark
    reaches paired devices (ADRs 0241, 0248)."""
    from . import needs_you as listing
    try:
        body = await _body(request)
        if 'rows' in body:
            return {'dismissed': listing.dismiss_rows(body['rows'])}
        workspace = str(body.get('workspace') or '') or None
        if 'ids' in body:
            return {'dismissed': listing.dismiss_many(body['ids'], workspace=workspace)}
        return {'dismissed': listing.dismiss(str(body.get('id') or ''), workspace=workspace)}
    except (ValueError, LookupError) as error:
        return _refused(error)


@router.post("/inbox/read")
async def inbox_read(request: Request):
    try:
        body = await _body(request)
        workspace = str(body.get('workspace') or '') or None
        return {'read': tasks.mark_user_read(_list(body, 'ids'), workspace=workspace)}
    except (ValueError, LookupError) as error:
        return _refused(error)


@router.put("/autonomy")
async def set_autonomy(request: Request):
    try:
        body = await _body(request)
        return {'autonomy': tasks.set_autonomy(str(body.get('value') or ''))}
    except ValueError as error:
        return _refused(error)


@router.get("/dispatch")
def dispatch_status():
    """This device's Dispatcher for the active workspace (ADR 0220): the
    Board's strip, from the clients' last check. Client probes share the
    2 s budget (ADR 0369)."""
    return _dispatch_status(refresh=False)


@router.post("/dispatch/refresh")
def dispatch_refresh():
    """The strip's status after checking the clients again (ADR 0222), which
    runs each client, so only as a POST (ADR 0367). Client probes share the
    2 s budget so a first open cannot wait on every CLI (ADR 0369)."""
    return _dispatch_status(refresh=True)


def _dispatch_status(*, refresh: bool):
    from . import remote_dispatch, shared_reads
    from .dispatch import status

    def compute():
        workspace = config.get_active_workspace()
        found = status.status(workspace, projects=False, refresh=refresh,
                              client_check_seconds=status.CLI_CLIENT_CHECK_SECONDS)
        try:
            with page_reading():
                found['paired'] = remote_dispatch.devices(workspace)
        except (sqlite3.Error, OSError, ValueError) as error:  # this device's own strip shows without them
            print(f"[imprint] could not read the paired devices' Dispatchers: {error}", file=sys.stderr, flush=True)
        return found
    try:
        return shared_reads.shared(f'dispatch refresh={refresh}', compute)
    except (ValueError, LookupError, OSError) as error:
        return _refused(error)


@router.get("/dispatch/github")
def dispatch_github():
    """This device's gh calls in the last hour and the GitHub budget left,
    as the gate last read it (ADR 0326): Settings' Dispatcher section."""
    from .dispatch import github
    try:
        return github.summary()
    except (ValueError, OSError) as error:
        return _refused(error)


@router.put("/dispatch")
async def dispatch_switch(request: Request):
    """Switch this device's Dispatcher for the active workspace; the person's
    choice, made on the Board (agents have no tool for it). ``roles`` sets
    exactly the roles on (ADR 0237); ``role_clients`` pins a client per
    session-starting role; ``mend_decides`` lets Mend decide for the person
    (ADR 0491); ``on`` and ``refine`` are the older switches, kept as
    shortcuts. With ``roles``, ``until_tasks``, ``until_commits`` or
    ``until_date`` marks the switch temporary (a stopgap, ADR 0331).

    It answers with the switch alone, and switches in a worker thread: on a
    busy device the whole status takes seconds, and built on the event loop
    it held every other request, the dashboard's ping included (ADR 0337)."""
    try:
        body = await _body(request)
    except ValueError as error:
        return _refused(error)
    return await run_in_threadpool(_switch_dispatch, body)


def _switch_dispatch(body: dict):
    from .dispatch import loop, status, store
    try:
        given = [key for key in ('on', 'refine', 'keep', 'mend_decides') if key in body]
        if any(not isinstance(body[key], bool) for key in given):
            raise ValueError('on, refine, keep and mend_decides are true or false')
        roles = body.get('roles')
        if roles is not None and (not isinstance(roles, list) or not all(isinstance(r, str) for r in roles)):
            raise ValueError('roles is a list of role names')
        role_clients = body.get('role_clients')
        if role_clients is not None and (not isinstance(role_clients, dict)
                                         or not all(isinstance(k, str) and isinstance(v, str)
                                                    for k, v in role_clients.items())):
            raise ValueError('role_clients is a map of role name to client name or ""')
        if not given and roles is None and role_clients is None:
            raise ValueError('give roles, role_clients, on, refine, keep or mend_decides')
        until = {key: body.get(key) for key in ('until_tasks', 'until_commits', 'until_date') if body.get(key)}
        if until and roles is None:
            raise ValueError('until_tasks, until_commits and until_date mark a roles change temporary: give roles')
        workspace = config.get_active_workspace()
        # Every part of the change or none, as for a paired device's (``remote_dispatch.change``).
        with store.changing(), tasks.changing(workspace):
            if roles is not None:
                status.set_roles(workspace, roles, **until)  # until_*: a stopgap (ADR 0331)
            if role_clients is not None:
                status.set_role_clients(workspace, role_clients)
            if 'on' in body:
                status.switch(workspace, body['on'])
            if 'refine' in body:
                status.switch_refining(workspace, body['refine'])  # Backlog refinement (ADR 0230)
            if 'keep' in body:
                tasks.set_keep_to_device(body['keep'], workspace=workspace)  # this device keeps to itself (ADR 0272)
            if 'mend_decides' in body:
                status.set_mend_decides(workspace, body['mend_decides'])
    except (ValueError, LookupError, PermissionError) as error:
        return _refused(error)
    except (sqlite3.Error, OSError) as error:
        return JSONResponse({"error": f"The change could not be made, and nothing was changed: {error}"}, status_code=503)
    loop.poke()  # once more: a pass during the change saw what was there before it
    return status.switch_state(workspace)


@router.get("/dispatch/devices/{fingerprint}")
def dispatch_elsewhere(fingerprint: str):
    """A paired device's Dispatcher in the active workspace, asked for over the
    live link (ADR 0681): that device's switches, limits and today's counts.
    It needs the launch secret as a change does. ``GET /dispatch`` lists the
    devices under ``paired``, with the reason when one cannot be asked."""
    return _elsewhere(fingerprint)


@router.put("/dispatch/devices/{fingerprint}")
async def dispatch_elsewhere_change(fingerprint: str, request: Request):
    """Change it: one or more of ``roles``, ``role_clients``, ``mend_decides``,
    ``keep`` and ``limits``, whole or not at all; what it is after it. 503 with
    ``state`` when that device cannot be asked now, 409 with its reason when it
    refuses, and 504 with ``unanswered`` when no answer came, so the change may
    have been made."""
    try:
        body = await _body(request)
    except ValueError as error:
        return _refused(error)
    return await run_in_threadpool(_elsewhere, fingerprint, body)


def _elsewhere(fingerprint: str, wanted: dict | None = None):
    from . import live_link, remote_dispatch
    try:
        return remote_dispatch.ask(fingerprint, config.get_active_workspace(), wanted)
    except remote_dispatch.NotNow as error:
        return JSONResponse({"error": str(error), "state": error.state}, status_code=503)
    except live_link.Refused as error:
        return JSONResponse({"error": str(error)}, status_code=409)
    except live_link.LinkError as error:
        return JSONResponse({"error": str(error), "unanswered": True}, status_code=504)
    except (ValueError, LookupError, OSError) as error:
        return _refused(error)


@router.get("/mend-log")
def mend_log_page(offset: int = 0, limit: int = 20):
    """This device's Mend log for the workspace on show, newest first, one
    page at a time (ADR 0315): the Agents page's Mend tab."""
    from .dispatch import mend_log
    try:
        return mend_log.page(config.get_active_workspace(), offset=offset, limit=limit)
    except (ValueError, LookupError, OSError) as error:
        return _refused(error)


@router.get("/decisions")
def decisions(offset: int = 0, limit: int = 20):
    """What Mend settled for the person in the workspace on show, on any
    paired device, newest first and one page at a time, each with its reason,
    what it changed and how the person may change it (ADR 0497)."""
    from .tasks import settled
    try:
        return settled.decisions(config.get_active_workspace(), offset=offset, limit=limit)
    except (ValueError, LookupError) as error:
        return _refused(error)


@router.post("/{task_id}/decisions/{decision}")
async def change_decision(task_id: str, decision: str, request: Request):
    """The person changes one of Mend's decisions: ``how`` is ``answer``
    (with ``option`` or ``text``), ``undo``, ``take`` or ``follow_up`` (with
    ``text``). Agents have no tool for it."""
    from .tasks import settled
    try:
        body = await _body(request)
        return await run_in_threadpool(settled.change, task_id, decision, str(body.get('how') or ''),
                                       option=body.get('option'), text=str(body.get('text') or ''))
    except (ValueError, LookupError, PermissionError) as error:
        return _refused(error)


@router.post("/{task_id}/mend")
def mend(task_id: str):
    """The person's "Mend this Task" (ADR 0314): a mending of the Task on
    this device now, with or without a symptom, watched by this server's
    Dispatcher. Agents have no tool for it."""
    from .dispatch import dispatched, loop
    try:
        run = loop.mend_now(task_id, config.get_active_workspace())
    except (ValueError, LookupError, PermissionError) as error:
        return _refused(error)
    except (dispatched.Cancelled, RuntimeError, OSError) as error:
        return JSONResponse({"error": str(error)}, status_code=503)
    return {'run': {key: run.get(key) for key in ('id', 'task', 'client', 'role', 'started_at', 'worktree')}}


@router.post("/dispatch/{run_id}/stop")
def dispatch_stop(run_id: str):
    """Stop a running Dispatched session, as `istaryo tasks dispatch stop`
    does, and say what came of it. A stop that ended nothing is an error."""
    from . import session_stops
    try:
        result = session_stops.stop(run_id)
    except LookupError as error:
        return _refused(error)
    if result['outcome'] in (session_stops.REFUSED, session_stops.FAILED):
        return JSONResponse({"error": result['detail'], "outcome": result['outcome']}, status_code=409)
    return result


@router.post("")
async def create(request: Request):
    try:
        body = await _body(request)
        # In a thread: an issue's repository is asked for once at GitHub (ADR 0667).
        made = await run_in_threadpool(
                            tasks.create, str(body.get('title') or ''), project=str(body.get('project') or ''),
                            description=str(body.get('description') or ''),
                            status=tasks.status_ref(body['status']) if body.get('status') else 'backlog',
                            priority=str(body.get('priority') or 'P2'), acceptance=_list(body, 'acceptance'),
                            tags=_list(body, 'tags'), assignees=_list(body, 'assignees'),
                            feature=str(body.get('feature') or '') or None, blockers=_list(body, 'blockers'),
                            kind=str(body.get('kind') or 'task'), platform=body.get('platform'),
                            external=body.get('external'), new_work=body.get('new_work') is True)
    except (ValueError, LookupError, PermissionError) as error:
        return _refused(error)
    return {'task': made, 'existing': made.pop('existing', False)}  # already on the Board for that issue (ADR 0667)


def _evidence(state: dict, history: list[dict]) -> dict | None:
    """What the Task's review and checks rest on, read from this device's records (ADR 0660)."""
    from . import review_evidence
    from .page_reading import page_reading
    with page_reading():
        return review_evidence.summary(state, history)


@router.get("/{task_id}")
def details(task_id: str):
    """One Task with its Generation (ADR 0259), its history, its handoff and the Tasks it links to."""
    try:
        state = {**tasks.get(task_id), 'generation': tasks.generation(task_id)}
        from . import landing
        landing.attach([state])
        tasks_tool.with_platform_note(state)
        history = tasks.history(task_id)
        return {'task': state, 'history': history, 'handoff': tasks.handoff(task_id),
                'related': tasks.related(task_id), 'evidence': _evidence(state, history)}
    except (ValueError, LookupError) as error:
        return _refused(error)


@router.delete("/{task_id}")
def delete(task_id: str):
    try:
        return tasks.delete(task_id)
    except (ValueError, LookupError, PermissionError) as error:
        return _refused(error)


@router.post("/{task_id}/{action}")
async def change(task_id: str, action: str, request: Request):
    """move, edit, append, comment, tags, assignees, link, block (a Question
    with ``options``), answer (a Question, ADR 0256), unblock, release, pickup (Ready for pickup, ADR 0266), branch or dispatch (a Feature, ADR
    0258), as the user."""
    try:
        body = await _body(request) if action not in ('unblock', 'release', 'pickup') else {}
        if action == 'move':
            position = body.get('position')
            state = tasks.move(task_id, tasks.status_ref(str(body.get('status') or '')),
                               position=float(position) if position is not None else None)
        elif action == 'edit':
            fields = {key: body[key] for key in EDITABLE if key in body}
            state = await run_in_threadpool(tasks.edit, task_id, **fields)
        elif action == 'append':
            state = tasks.append(task_id, str(body.get('text') or ''))
        elif action == 'comment':
            state = tasks.comment(task_id, str(body.get('text') or ''), to=_list(body, 'to'),
                                  ask=body.get('ask') is True, answers=str(body.get('answers') or ''))
            # Replying reads what was written to the person on this Task (ADR 0241).
            unread = [c['id'] for c in tasks.user_inbox(mark=False) if c['task'] == state['id']]
            if unread:
                tasks.mark_user_read(unread)
        elif action == 'tags':
            state = tasks.tag(task_id, add=_list(body, 'add'), remove=_list(body, 'remove'))
        elif action == 'assignees':
            state = tasks.assign(task_id, add=_list(body, 'add'), remove=_list(body, 'remove'))
        elif action == 'link':
            links = {'add_blockers': _list(body, 'add_blockers'), 'remove_blockers': _list(body, 'remove_blockers')}
            if 'feature' in body:
                links['feature'] = str(body.get('feature') or '')
            state = tasks.link(task_id, **links)
        elif action == 'block':
            if body.get('options') is not None:
                state = tasks.block(task_id, str(body.get('reason') or ''), options=_list(body, 'options'),
                                    recommendation=body.get('recommendation'), category=str(body.get('category') or ''))
            else:
                state = tasks.block(task_id, str(body.get('reason') or ''))
        elif action == 'answer':
            # The person's answer to its Question (ADR 0256), from Needs you or the Task. Their reason, if
            # they gave one, is kept with the decision on this device and reaches no agent (ADR 0705).
            why = decision_diary.reason(body.get('why'))
            option = body.get('option')
            done = tasks.answer(task_id, str(body.get('text') or ''), option=option,
                                question=str(body.get('question') or '') or None,
                                workspace=str(body.get('workspace') or '') or None)
            return {'task': done['task'], 'reopened': done['reopened'], 'follow_up': done['follow_up'],
                    'decision': done['question'], 'why_kept': _keep_why(body.get('workspace'), done['question'], why)}
        elif action == 'unblock':
            state = tasks.unblock(task_id)
        elif action == 'release':
            state = tasks.release(task_id)
        elif action == 'pickup':
            done = tasks.ready_for_pickup(task_id)
            return {'task': done['task'], 'read': done['read']}
        elif action == 'branch':
            from .dispatch import feature_status
            state = await run_in_threadpool(feature_status.change, task_id, body)
            return {'task': state}
        elif action == 'dispatch':
            state = tasks.dispatch_feature(task_id, body.get('on'))
        else:
            return JSONResponse({"error": f"Unknown action {action!r}"}, status_code=404)
        state = {**state, 'generation': tasks.generation(state['id'])}
    except (ValueError, LookupError, PermissionError) as error:
        return _refused(error)
    return {'task': state}
