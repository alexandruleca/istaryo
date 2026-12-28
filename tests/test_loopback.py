"""What Istaryo asks a service on this computer never goes through a proxy."""

import json
import os
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from imprint import cli_rc, connections, loopback, qdrant_runner as runner, tagger
from model_server import ModelServer


class Recorder(ThreadingHTTPServer):
    """Answers every request like a database or a dashboard would, and keeps its path."""

    def __init__(self):
        outer = self
        self.paths = []

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                outer.paths.append(self.path)
                self.rfile.read(int(self.headers.get('Content-Length') or 0))
                data = json.dumps({'result': {'collections': []}, 'status': 'ok', 'time': 0, 'version': '1.17.1'}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            do_GET = do_POST = do_PUT = do_CONNECT = answer

            def log_message(self, *_):
                pass
        super().__init__(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def port(self):
        return self.server_address[1]


class LoopbackTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))
        self.service, self.proxy = Recorder(), Recorder()
        for server in (self.service, self.proxy):
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
        proxy = f'http://127.0.0.1:{self.proxy.port}'
        kept = {name: value for name, value in os.environ.items() if not name.lower().endswith('_proxy')}
        self.enterContext(patch.dict(os.environ, {**kept, 'HTTP_PROXY': proxy, 'HTTPS_PROXY': proxy, 'ALL_PROXY': proxy,
                                                  'IMPRINT_DATA_DIR': directory}, clear=True))
        self.enterContext(patch.object(urllib.request, '_opener', None))
        self.directory = Path(directory)

    def test_an_address_of_this_computer_is_told_from_another(self):
        for url in ('http://127.0.0.1:1/x', 'http://localhost/', 'http://[::1]:5', 'http://127.8.9.1'):
            self.assertTrue(loopback.on_this_computer(url), url)
        for url in ('http://192.0.2.1', 'http://localhost.example.com', 'http://127.0.0.1.example.com', 'https://example.com', ''):
            self.assertFalse(loopback.on_this_computer(url), url)

    def test_the_proxy_still_carries_what_goes_elsewhere(self):
        with loopback.urlopen('http://192.0.2.1/elsewhere', timeout=10) as answer:
            self.assertEqual(answer.status, 200)
        self.assertEqual(self.proxy.paths, ['http://192.0.2.1/elsewhere'])

    def test_the_local_database_is_asked_directly(self):
        from imprint import cli_sync
        with patch.object(runner, 'QDRANT_HOST', '127.0.0.1'), patch.object(runner, 'QDRANT_PORT', self.service.port), \
                patch.object(runner, 'ensure_running', return_value=('127.0.0.1', self.service.port)), \
                patch.dict(os.environ, {'IMPRINT_QDRANT_HOST': '127.0.0.1', 'IMPRINT_QDRANT_PORT': str(self.service.port)}):
            self.assertTrue(runner.is_running())
            self.assertEqual(runner.access(), 'open')
            client = runner.client()
            try:
                self.assertEqual(client.get_collections().collections, [])
            finally:
                client.close()
            cli_sync._download_snapshot_http('memories', 'one.snapshot', self.directory / 'one.snapshot')
        time.sleep(.2)  # the library checks the server's version in a thread of its own
        self.assertIn('/collections/memories/snapshots/one.snapshot', self.service.paths)
        self.assertEqual(self.proxy.paths, [])

    def test_a_database_elsewhere_keeps_the_proxy(self):
        with patch.object(runner, 'QDRANT_HOST', '192.0.2.1'), patch.object(runner, 'QDRANT_PORT', 6333), \
                patch.object(runner, 'ensure_running', return_value=('192.0.2.1', 6333)):
            client = runner.client()
            try:
                client.get_collections()
            finally:
                client.close()
        self.assertIn('http://192.0.2.1:6333/collections', self.proxy.paths)

    def test_a_model_on_this_computer_is_asked_directly(self):
        from imprint import chat, cli_summarize, recall
        with ModelServer() as server:
            with patch.dict(os.environ, {'IMPRINT_LLM_TAGGER_PROVIDER': 'ollama', 'IMPRINT_LLM_TAGGER_BASE_URL': server.url,
                                         'IMPRINT_SUMMARIZER_PROVIDER': 'ollama', 'IMPRINT_SUMMARIZER_BASE_URL': server.url,
                                         'IMPRINT_CHAT_PROVIDER': 'ollama', 'IMPRINT_CHAT_BASE_URL': server.url}):
                ask = dict(model='big', max_tokens=5, messages=[{'role': 'user', 'content': 'hi'}])
                asked = {
                    'recall': lambda: recall._generate('ollama', 'hi', 5, None, time.monotonic() + 20),
                    'tagger': lambda: tagger._call_llm_raw_text('hi'),
                    'summarizer': lambda: cli_summarize._call_summarizer_llm('hi'),
                    'chat': lambda: chat._get_openai_client().chat.completions.create(**ask),
                    'connection': lambda: connections.client(connections.Connection(
                        id='one', name='One', kind='server', url=server.url, model='big')).chat.completions.create(**ask),
                    'models': lambda: connections.models('server', server.url, '', 20),
                }
                for name, ask_it in asked.items():
                    with self.subTest(name):
                        before = len(server.requests)
                        ask_it()
                        self.assertGreater(len(server.requests), before)
        self.assertEqual(self.proxy.paths, [])

    def test_the_dashboard_is_asked_directly(self):
        with patch.object(cli_rc, '_ui_state', return_value={'port': self.service.port}):
            cli_rc._request('POST', '/api/remote', {'project': 'one'}, person=True)
        self.assertEqual((self.service.paths, self.proxy.paths), (['/api/remote'], []))


if __name__ == '__main__':
    unittest.main()
