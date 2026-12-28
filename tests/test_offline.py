"""With ``network.offline`` a process of Istaryo reaches this computer only (ADR 0637).

The hook cannot be taken out of a process, so each check runs in one of its
own. The addresses outside are ones set aside for documentation: nothing answers there."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

from emulation import slack
from imprint import config, embeddings, offline, qdrant_runner

ROOT = Path(__file__).resolve().parents[1]
PRELUDE = '''
import asyncio, json, os, socket, sys, threading, urllib.request
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer
from imprint import offline
import httpx
OUT = '192.0.2.1'

class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'here')
    def log_message(self, *args): pass

# Not HTTPServer, which looks its own name up: that takes macOS half a minute.
server = TCPServer(('127.0.0.1', 0), Page)
threading.Thread(target=server.serve_forever, daemon=True).start()
PORT = server.server_address[1]

def said(call):
    try:
        value = call()
    except BaseException as error:
        seen = []
        while error is not None and error not in seen:
            seen.append(error); error = getattr(error, 'reason', None) if isinstance(getattr(error, 'reason', None), BaseException) else error.__cause__ or error.__context__
        return 'refused' if any(isinstance(e, offline.Offline) for e in seen) else repr(seen)
    return value if isinstance(value, str) else 'connected'
'''


class OfflineFixture(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)

    def configure(self, text):
        (self.data / 'config.json').write_text(text, encoding='utf-8')

    def run_child(self, body, **env):
        base = {name: value for name, value in os.environ.items() if name != 'IMPRINT_NETWORK_OFFLINE'}
        result = subprocess.run([sys.executable, '-c', PRELUDE + textwrap.dedent(body)], capture_output=True, text=True, encoding='utf-8',
                                env={**base, 'IMPRINT_DATA_DIR': str(self.data), 'PYTHONPATH': str(ROOT), **env}, timeout=slack(60))
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])
        return json.loads(result.stdout.strip().splitlines()[-1])


class GuardTests(OfflineFixture):
    OUTSIDE = '''
        async def stream(host):
            _, writer = await asyncio.wait_for(asyncio.open_connection(host, 9), 5); writer.close()
        async def datagram(host):
            loop = asyncio.get_running_loop()
            transport, _ = await loop.create_datagram_endpoint(asyncio.DatagramProtocol, remote_addr=(host, 9)); transport.close()
        async def loose_datagram():
            loop = asyncio.get_running_loop(); sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); sock.setblocking(False)
            await loop.sock_sendto(sock, b'x', (OUT, 9))
        async def web(url):
            async with httpx.AsyncClient(trust_env=False) as client: await client.get(url, timeout=5)
        async def ws():
            from websockets.asyncio.client import connect
            async with connect(f'ws://{OUT}:9', proxy=None): pass
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            socket.socket(socket.AF_INET6).close()
            v6 = {
                'socket v6': said(lambda: socket.socket(socket.AF_INET6).connect(('2001:db8::1', 9))),
                'mapped': said(lambda: socket.socket(socket.AF_INET6).connect(('::ffff:192.0.2.1', 9))),
            }
        except OSError:  # A computer without IPv6 has no such way out.
            v6 = {}
        print(json.dumps({
            **v6,
            'socket': said(lambda: socket.create_connection((OUT, 9), 5)),
            'connect_ex': said(lambda: socket.socket().connect_ex((OUT, 9))),
            'udp': said(lambda: udp.sendto(b'x', (OUT, 9))),
            'name': said(lambda: socket.getaddrinfo('example.com', 443)),
            'name in bytes': said(lambda: socket.getaddrinfo(b'example.com', 443)),
            'old name lookup': said(lambda: socket.gethostbyname('example.com')),
            'reverse lookup': said(lambda: socket.getnameinfo((OUT, 9), 0)),
            'old reverse lookup': said(lambda: socket.gethostbyaddr(OUT)),
            'urllib': said(lambda: urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://{OUT}:9/', timeout=5)),
            'httpx': said(lambda: httpx.get(f'http://{OUT}:9/', timeout=5, trust_env=False)),
            'asyncio': said(lambda: asyncio.run(stream(OUT))),
            'asyncio name': said(lambda: asyncio.run(stream('example.com'))),
            'asyncio udp': said(lambda: asyncio.run(datagram(OUT))),
            'asyncio loose udp': said(lambda: asyncio.run(loose_datagram())),
            'async httpx': said(lambda: asyncio.run(web(f'http://{OUT}:9/'))),
            'websocket': said(lambda: asyncio.run(ws())),
        }))
    '''

    def test_no_way_out_is_left_open(self):
        self.configure('{"network": {"offline": true}}')
        ways = self.run_child(self.OUTSIDE)
        self.assertEqual(ways, dict.fromkeys(ways, 'refused'))
        self.assertGreater(len(ways), 15)

    def test_this_computer_is_still_reached(self):
        ways = self.run_child('''
            async def stream(host):
                _, writer = await asyncio.wait_for(asyncio.open_connection(host, PORT), 5); writer.close()
            async def web():
                async with httpx.AsyncClient(trust_env=False) as client: return (await client.get(f'http://127.0.0.1:{PORT}/')).text
            async def serves():
                async def answer(reader, writer): writer.write(b'hi'); await writer.drain(); writer.close()
                listening = await asyncio.start_server(answer, '127.0.0.1', 0)
                reader, writer = await asyncio.open_connection('127.0.0.1', listening.sockets[0].getsockname()[1])
                text = (await reader.read()).decode(); writer.close(); listening.close(); return text
            result = {
                'socket': said(lambda: socket.create_connection(('127.0.0.1', PORT), 5)),
                'localhost': said(lambda: socket.create_connection(('localhost', PORT), 5)),
                'urllib': said(lambda: urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://127.0.0.1:{PORT}/').read().decode()),
                'httpx': said(lambda: httpx.get(f'http://localhost:{PORT}/', trust_env=False).text),
                'asyncio': said(lambda: asyncio.run(stream('127.0.0.1'))),
                'async httpx': said(lambda: asyncio.run(web())),
                'server': said(lambda: asyncio.run(serves())),
                'pair': said(lambda: socket.socketpair()),
                'wildcard': said(lambda: socket.getaddrinfo('0.0.0.0', 0)),
                'active': str(offline.active()),
            }
            if hasattr(socket, 'AF_UNIX'):
                import tempfile
                path = os.path.join(tempfile.mkdtemp(), 's'); listening = socket.socket(socket.AF_UNIX); listening.bind(path); listening.listen()
                result['unix'] = said(lambda: socket.socket(socket.AF_UNIX).connect(path))
            print(json.dumps(result))
        ''', IMPRINT_NETWORK_OFFLINE='true')
        self.assertEqual((ways.pop('active'), ways.pop('server')), ('True', 'hi'))
        self.assertEqual({ways.pop(name) for name in ('urllib', 'httpx', 'async httpx')}, {'here'})
        self.assertEqual(ways, dict.fromkeys(ways, 'connected'))

    def test_a_proxy_on_this_computer_is_a_way_out(self):
        ways = self.run_child('''
            os.environ.update(http_proxy=f'http://127.0.0.1:{PORT}', https_proxy=f'localhost:{PORT}', no_proxy='')
            async def web():
                async with httpx.AsyncClient() as client: return (await client.get('http://192.0.2.1/')).text
            other = TCPServer(('127.0.0.1', 0), Page); threading.Thread(target=other.serve_forever, daemon=True).start()
            print(json.dumps({
                'urllib': said(lambda: urllib.request.urlopen('http://192.0.2.1/', timeout=5).read().decode()),
                'httpx': said(lambda: httpx.get('http://192.0.2.1/', timeout=5).text),
                'async httpx': said(lambda: asyncio.run(web())),
                'beside it': said(lambda: socket.create_connection(('127.0.0.1', other.server_address[1]), 5)),
            }))
        ''', IMPRINT_NETWORK_OFFLINE='true')
        self.assertEqual(ways, {'urllib': 'refused', 'httpx': 'refused', 'async httpx': 'refused', 'beside it': 'connected'})

    @unittest.skipUnless(sys.platform == 'win32', 'Only Windows connects for a path')
    def test_a_path_on_another_computer_is_a_way_out(self):
        # A documentation address: were one asked, Windows would wait for it far longer than this allows.
        ways = self.run_child(r'''
            import pathlib, shutil, tempfile, time
            from imprint import checkout_edits, workspace_policy
            share = r'\\192.0.2.1\share'
            began = time.monotonic()
            outside = {
                'open': said(lambda: open(share + r'\a.txt')),
                'open bytes': said(lambda: open((share + r'\a.txt').encode())),
                'slashes': said(lambda: open('//192.0.2.1/share/a.txt')),
                'full path': said(lambda: open(r'\\?\UNC\192.0.2.1\share\a.txt')),
                'os.open': said(lambda: os.open(share + r'\a.txt', os.O_RDONLY)),
                'Path': said(lambda: pathlib.Path(share, 'a.txt').read_text()),
                'listdir': said(lambda: os.listdir(share)),
                'scandir': said(lambda: os.scandir(pathlib.Path(share))),
                'mkdir': said(lambda: os.mkdir(share + r'\new')),
                'rename': said(lambda: os.rename('here.txt', share + r'\there.txt')),
                'a folder an agent names': said(lambda: str(workspace_policy.canonical(share + r'\project'))),
            }
            assert checkout_edits.located(share + r'\project\a.py', None) is None
            took = time.monotonic() - began
            with tempfile.TemporaryDirectory() as folder:
                file = pathlib.Path(folder, 'a.txt'); file.write_text('here')
                here = {'open': file.read_text(), 'full path': open('\\\\?\\' + str(file)).read(), 'listdir': os.listdir(folder)[0]}
            print(json.dumps([outside, here, took]))
        ''', IMPRINT_NETWORK_OFFLINE='true')
        outside, here, took = ways
        self.assertEqual(outside, dict.fromkeys(outside, 'refused'))
        self.assertEqual(here, {'open': 'here', 'full path': 'here', 'listdir': 'a.txt'})
        self.assertLess(took, slack(5))

    def test_a_share_is_told_from_the_text_of_a_path(self):
        for path, share in ((r'\\Files\Team\a.txt', r'\\files\team'), ('//files/team/a', r'\\files\team'), (r'\\?\UNC\files\team\a', r'\\files\team'),
                            (r'\\.\unc\files\team', r'\\files\team'), (r'\??\UNC\files\team', r'\\files\team'), (r'\\files@SSL\dav\x', r'\\files@ssl\dav'),
                            (r'\\192.0.2.1\c$', r'\\192.0.2.1\c$'), (r'\\?\GLOBALROOT\Device\Mup\files\team', r'\\files\team'),
                            (r'\\files\pipe\x', r'\\files\pipe'), (rb'\\files\team', r'\\files\team'), (Path(r'\\files\team\a'), r'\\files\team'),
                            (r'C:\Users\a', None), (r'\\?\C:\Users', None), (r'\\.\pipe\docker', None), (r'\\wsl.localhost\Debian\home', None),
                            (r'\\wsl$\Debian', None), (r'\\?\UNC\wsl.localhost\Debian', None), (r'\\localhost\c$', None), (r'\\127.0.0.1\c$', None),
                            ('relative/a', None), (r'\Users', None), ('', None), (3, None)):
            with self.subTest(path=path):
                self.assertEqual(offline.network_share(path), share)

    def test_only_the_setting_turns_it_on_and_settings_that_cannot_be_read_do_too(self):
        look = 'print(json.dumps(offline.active()))'
        for text, env, active in (('{}', {}, False), ('{"network": {"offline": false}}', {}, False), ('{"network": {"offline": true}}', {}, True),
                                  ('{"network": {"offline": true}}', {'IMPRINT_NETWORK_OFFLINE': 'false'}, False),
                                  ('{"network": {', {}, True), ('{"network": {"offline": "perhaps"}}', {}, True), ('[]', {}, True),
                                  ('{"network": "x"}', {}, True), ('{"network": null}', {}, True), ('{"network": {"offline": null}}', {}, True),
                                  ('{"network": {"offline": "no"}}', {}, False), ('{"network.offline": true}', {}, True),
                                  ('\ufeff{"network": {"offline": true}}', {}, True)):
            with self.subTest(text, env=env):
                self.configure(text)
                self.assertIs(self.run_child(look, **env), active)

    def test_reading_the_setting_writes_nothing_and_loads_no_settings_module(self):
        for text in ('', '{"network": {"offline": true}}'):
            with self.subTest(text):
                if text:
                    self.configure(text)
                before = sorted(self.data.iterdir())
                self.assertFalse(self.run_child("print(json.dumps('imprint.config_schema' in sys.modules))"))
                self.assertEqual(sorted(self.data.iterdir()), before)


class DownloadTests(OfflineFixture):
    def test_the_model_is_not_asked_for_and_one_already_here_is_used(self):
        with patch.object(config, 'get_data_dir', return_value=self.data), patch.object(offline, 'active', return_value=True), \
                patch.object(config, 'MODEL_FILE', 'model.gguf'), patch.object(embeddings, 'hf_hub_download') as hub:
            with self.assertRaisesRegex(embeddings.ModelNotDownloaded, 'istaryo download'):
                embeddings._model_file(download=True)
            with patch.object(offline, 'active', return_value=False):
                hub.return_value = str(self.data / 'asked')
                self.assertEqual(embeddings._model_file(download=True), self.data / 'asked')
            target = Path(hub.call_args.kwargs['local_dir']) / config.MODEL_FILE
            target.parent.mkdir(parents=True)
            target.write_bytes(b'model')
            self.assertEqual(embeddings._model_file(download=True), target)
        hub.assert_called_once()

    def test_the_database_is_not_asked_for_and_no_later_try_is_promised(self):
        with patch.object(config, 'get_data_dir', return_value=self.data), patch.object(offline, 'active', return_value=True), \
                patch.dict(os.environ), patch.object(qdrant_runner.shutil, 'which', return_value=None), \
                patch.object(qdrant_runner, '_download_binary') as fetched:
            os.environ.pop('IMPRINT_QDRANT_BIN', None)
            for now in (False, True):
                with self.subTest(now=now), self.assertRaisesRegex(RuntimeError, 'istaryo download'):
                    qdrant_runner._find_or_download_binary(download_now=now)
            fetched.assert_not_called()

    def test_the_command_fetches_both_and_leaves_a_server_of_your_own_alone(self):
        from imprint import cli_download
        model = self.data / 'model.gguf'
        model.write_bytes(b'x' * 10)
        for own, asked in ((False, 1), (True, 0)):
            with self.subTest(own=own), patch.object(qdrant_runner, 'DISABLE_SPAWN', own), patch('builtins.print'), \
                    patch.object(embeddings.mlx_runtime, 'enabled', return_value=False), \
                    patch.object(embeddings, '_model_file', return_value=model) as fetched, \
                    patch.object(qdrant_runner, '_find_or_download_binary', return_value=self.data / 'qdrant') as database:
                self.assertEqual(cli_download.main(), 0)
                fetched.assert_called_once_with(download=True)
                self.assertEqual(database.call_count, asked)


class StartedProgramsTests(OfflineFixture):
    """What Istaryo starts, or a browser shows, connects out of the hook's sight."""

    def held(self, active=True):
        self.enterContext(patch.object(offline, 'active', return_value=active))

    def test_no_installer_runs_for_an_optional_tool(self):
        from imprint import optional_tools as tools
        self.held()
        self.addCleanup(tools._state.clear)
        with patch.object(tools, 'installed', return_value=False), patch.object(tools, 'unsupported', return_value=''), \
                patch.object(tools.subprocess, 'run') as run, patch.object(tools.urllib.request, 'urlopen') as opened:
            for tool in tools.SETTINGS:
                with self.subTest(tool), self.assertRaisesRegex(tools.InstallFailed, 'network.offline'):
                    tools.ensure(tool)
                self.assertIn('network.offline', tools.status(tool))
        run.assert_not_called()
        opened.assert_not_called()

    def test_an_installed_obscura_opens_no_page(self):
        from imprint import optional_tools
        from imprint.extractors import ExtractorUnavailable, obscura
        self.held()
        with patch.object(optional_tools, 'obscura_path', return_value='/bin/obscura'), patch.object(obscura.subprocess, 'run') as run:
            with self.assertRaisesRegex(ExtractorUnavailable, 'network.offline'):
                obscura.fetch('https://example.com/')
            self.assertEqual(obscura.extract_links('https://example.com/'), [])
        run.assert_not_called()

    def test_an_artifact_and_its_thumbnail_load_from_this_computer_only(self):
        from imprint.artifacts import files, origin, thumbnails
        own = 'http://127.0.0.1:8421/token/'
        for active in (True, False):
            with self.subTest(offline=active):
                self.held(active)
                policy = origin.policy(own, ())
                flags = ' '.join(thumbnails.confined(own, 9))
                self.assertIn(f"script-src {own} 'unsafe-inline' 'unsafe-eval'", policy)
                self.assertIn('--webrtc-ip-handling-policy=disable_non_proxied_udp', flags)
                for cdn in files.CDNS:
                    self.assertEqual((cdn in policy, cdn in flags), (not active, not active))
                self.assertNotIn(' ;', policy)

    def test_the_dashboard_lets_the_browser_load_from_this_computer_only(self):
        from imprint import http_security
        for active in (True, False):
            with self.subTest(offline=active):
                self.held(active)
                policy = dict(http_security.framing_headers([]))[b'content-security-policy'].decode()
                self.assertIn(http_security.FRAME_ANCESTORS, policy)
                self.assertEqual('default-src' in policy, active)
                self.assertNotIn('https:', policy)
                kept = dict(http_security.framing_headers([(b'content-security-policy', b"default-src 'none'")]))
                self.assertEqual(kept[b'content-security-policy'], b"default-src 'none'; frame-ancestors 'self'")

    def test_a_voice_process_hears_of_the_variable(self):
        from imprint import voice_runtime
        with patch.dict(os.environ, {'IMPRINT_NETWORK_OFFLINE': 'true'}):
            self.assertEqual({name.upper(): value for name, value in voice_runtime.child_environment().items()}['IMPRINT_NETWORK_OFFLINE'], 'true')


if __name__ == '__main__':
    unittest.main()
