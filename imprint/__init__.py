"""Imprint – public API surface."""

import os

# Istaryo often runs in the person's project, whose files must not decide what it does (ADR 0450).
# FastMCP would take its settings from the .env there, and Windows would run a git.exe from there.
# The agents Istaryo starts get neither variable (dispatch.dispatched._DROPPED_ENV).
OWN_ENV = {'FASTMCP_ENV_FILE': os.devnull, 'NODEFAULTCURRENTDIRECTORYINEXEPATH': '1'}
os.environ.update(OWN_ENV)

# ONNX Runtime starts a telemetry client that contacts Microsoft as it is imported, unless this is set (T-atpmn).
os.environ['ORT_DISABLE_TELEMETRY'] = '1'

# Before anything here can open a connection (ADR 0637).
from . import offline  # noqa: E402
if offline.enabled():
    offline.install()

def workspace_stats(workspace: str) -> dict:
    # Importing lightweight helpers must not require the whole model stack.
    from imprint.vectorstore import workspace_stats as stats
    return stats(workspace)

__all__ = ["workspace_stats"]
