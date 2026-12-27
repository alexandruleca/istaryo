"""The dashboard's answers about token use by Task (ADR 0661)."""

from __future__ import annotations

from fastapi import APIRouter

from . import shared_reads, usage_report
from .tasks_api import _refused

router = APIRouter()


@router.get("/api/tasks/{task_id}/usage")
def task_usage(task_id: str):
    """What a Task, or a Feature with its Tasks, used on this device, by role."""
    try:
        return usage_report.of_task(task_id)
    except (ValueError, LookupError) as error:
        return _refused(error)


@router.get("/api/agents/usage")
def workspace_usage():
    """The last 7 days of the workspace on show, by Task and model, with what belongs to no Task."""
    from . import config
    return shared_reads.shared('usage', lambda: usage_report.of_workspace(config.get_active_workspace()))
