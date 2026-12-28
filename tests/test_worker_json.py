"""Answers become JSON in the worker thread that made them, not on the loop
that also answers the health check (ADR 0677)."""
import datetime
import json
import threading
import unittest
from unittest.mock import patch

import fastapi.routing
from fastapi import APIRouter, FastAPI, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.testclient import TestClient

from imprint.worker_json import WorkerJSONRoute


class WorkerJsonTests(unittest.TestCase):
    def setUp(self):
        self.router = APIRouter(route_class=WorkerJSONRoute)
        self.encoded = []  # what FastAPI's own encoder was given, on the loop

    def get(self, path='/answer'):
        app = FastAPI()
        app.include_router(self.router)
        real = fastapi.routing.serialize_response

        async def serialize(**options):
            self.encoded.append(options['response_content'])
            return await real(**options)
        with patch.object(fastapi.routing, 'serialize_response', serialize), TestClient(app) as client:
            return client.get(path)

    def test_a_dict_or_list_is_written_in_the_thread_that_made_it(self):
        threads = []

        class Watched(dict):
            def items(self):
                threads.append(threading.get_ident())
                return super().items()

        for value in ({'title': 'Größe', 'count': 3, 'none': None}, [{'a': 1}, 2.5]):
            with self.subTest(value=value):
                router = self.router = APIRouter(route_class=WorkerJSONRoute)
                self.encoded.clear()
                made = []

                @router.get('/answer')
                def answer():
                    made.append(threading.get_ident())
                    return Watched(value) if isinstance(value, dict) else value
                with patch('imprint.worker_json.JSONResponse', side_effect=lambda found: (
                        threads.append(threading.get_ident()), JSONResponse(found))[1]):
                    response = self.get()
                self.assertEqual(response.json(), value)
                self.assertEqual(response.headers['content-type'], 'application/json')
                self.assertEqual(self.encoded, [])
                self.assertEqual(set(threads), set(made))
                threads.clear()

    def test_it_writes_the_same_bytes_as_fastapi(self):
        value = {'title': 'Größe – 1/2', 'times': [1766900000.123456, 0.1], 'nested': {'a': [True, None]}}
        plain = APIRouter()
        for router in (self.router, plain):
            router.add_api_route('/answer', lambda: value)
        ours = self.get()
        self.router = plain
        theirs = self.get()
        self.assertEqual(ours.content, theirs.content)
        self.assertEqual(len(self.encoded), 1)  # the plain router's

    def test_what_json_does_not_know_goes_to_fastapis_encoder(self):
        day = datetime.date(2026, 12, 28)

        @self.router.get('/answer')
        def answer():
            return {'day': day, 'tags': {'one'}}
        self.assertEqual(self.get().json(), {'day': '2026-12-28', 'tags': ['one']})
        self.assertEqual(len(self.encoded), 1)

    def test_a_response_a_status_and_a_header_stay_the_routes_own(self):
        @self.router.get('/response')
        def response():
            return PlainTextResponse('ready', 202)

        @self.router.get('/refused')
        def refused():
            return JSONResponse({'error': 'no'}, 404)

        @self.router.get('/status', status_code=201)
        def status():
            return {'made': True}

        @self.router.get('/header')
        def header(response: Response):
            response.headers['x-kept'] = 'yes'
            return {'made': True}
        found = self.get('/response')
        self.assertEqual((found.status_code, found.text), (202, 'ready'))
        self.assertEqual(self.get('/refused').status_code, 404)
        self.assertEqual(self.get('/status').status_code, 201)
        self.assertEqual(self.get('/header').headers['x-kept'], 'yes')

    def test_parameters_and_a_route_on_the_loop_work_as_before(self):
        @self.router.get('/sync/{name}')
        def sync(name: str, count: int = 1):
            return {'name': name, 'count': count}

        @self.router.get('/loop')
        async def loop():
            return {'thread': threading.current_thread().name}
        self.assertEqual(self.get('/sync/a?count=3').json(), {'name': 'a', 'count': 3})
        self.assertEqual(self.get('/sync/a?count=x').status_code, 422)
        self.assertEqual(self.encoded, [])
        self.get('/loop')
        self.assertEqual(len(self.encoded), 1)

    def test_every_route_of_the_dashboard_that_answers_in_a_thread_does_so(self):
        import inspect
        from fastapi.routing import APIRoute
        from imprint.api import app
        from imprint.worker_json import _takes_response

        def routes(items):
            for route in items:
                if isinstance(route, APIRoute):
                    yield route
                elif router := getattr(route, 'original_router', None):  # how FastAPI holds an included router
                    yield from routes(router.routes)
        every = list(routes(app.routes))
        self.assertTrue({'/api/ping', '/api/tasks/board', '/api/notes'} <= {route.path for route in every})
        left = [route.path for route in every
                if route.path.startswith('/api/') and not inspect.iscoroutinefunction(route.endpoint)
                and route.status_code is None and not hasattr(route.endpoint, 'writes_json')
                and not _takes_response(route.endpoint)]
        self.assertEqual(left, [])


if __name__ == '__main__':
    unittest.main()
