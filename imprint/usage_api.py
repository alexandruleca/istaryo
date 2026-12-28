"""The dashboard's answers about token use by Task (ADR 0661), and a Task's
budget (ADR 0663), which only the person changes: every write under
/api/tasks is a person action (dashboard_auth)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool

from . import shared_reads, task_budgets, usage_report
from .tasks_api import _body, _refused
from .worker_json import WorkerJSONRoute

router = APIRouter(route_class=WorkerJSONRoute)


@router.get("/api/tasks/{task_id}/usage")
def task_usage(task_id: str):
    """What a Task, or a Feature with its Tasks, used on this device, by role."""
    try:
        return task_budgets.with_budget(usage_report.of_task(task_id))
    except (ValueError, LookupError) as error:
        return _refused(error)


@router.put("/api/tasks/{task_id}/budget")
async def set_budget(task_id: str, request: Request):
    """The person sets what the Task may use on this device: ``unit``
    ("tokens" or "usd"), ``amount`` and whether new Dispatched sessions
    ``pause`` at the limit. Its usage report with the budget."""
    try:
        body = await _body(request)
        return await run_in_threadpool(task_budgets.set_for, task_id, body.get('unit'), body.get('amount'), body.get('pause', False))
    except (ValueError, LookupError) as error:
        return _refused(error)


@router.delete("/api/tasks/{task_id}/budget")
def remove_budget(task_id: str):
    try:
        return task_budgets.remove(task_id)
    except (ValueError, LookupError) as error:
        return _refused(error)


@router.get("/api/agents/usage")
def workspace_usage():
    """The last 7 days of the workspace on show, by Task and model, with what belongs to no Task."""
    from . import config
    return shared_reads.shared('usage', lambda: usage_report.of_workspace(config.get_active_workspace()))
