"""Answers written as JSON in the worker thread that made them.

FastAPI turns what a route returns into JSON on the event loop, also for a
route that runs in the thread pool: ``jsonable_encoder`` copies every value
in Python, then ``json.dumps`` writes it. That loop also answers
``/api/ping``, so a Board of 5 MB, asked for by three open windows, kept the
health check waiting and the dashboard said that the service is gone
(ADR 0676).
"""

from __future__ import annotations

import inspect
from functools import wraps

from fastapi import Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute


def _takes_response(endpoint) -> bool:
    """Whether the route sets headers on a ``Response`` it is handed, which
    FastAPI puts on the answer only when it writes that itself."""
    return any(parameter.annotation in (Response, 'Response') for parameter in inspect.signature(endpoint).parameters.values())


class WorkerJSONRoute(APIRoute):
    """A route in the thread pool answers with JSON written there. What JSON
    does not know, such as a date, goes to FastAPI's encoder as before, and
    so does a route with its own status, and one that runs on the loop."""

    def __init__(self, path, endpoint, **options):
        if (not inspect.iscoroutinefunction(endpoint) and options.get('status_code') is None
                and not hasattr(endpoint, 'writes_json') and not _takes_response(endpoint)):
            endpoint = _writing_json(endpoint)
        super().__init__(path, endpoint, **options)


def _writing_json(endpoint):
    @wraps(endpoint)
    def answer(*args, **kwargs):
        found = endpoint(*args, **kwargs)
        if not isinstance(found, (dict, list)):
            return found
        try:
            return JSONResponse(found)
        except (TypeError, ValueError):
            return found
    answer.writes_json = True
    return answer
