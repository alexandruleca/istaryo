"""Connectors: signing in to an MCP server, keeping the sign-in, and reading through it (imprint/connectors/)."""
import dataclasses
import json
import logging
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx

from connector_server import ConnectorServer, browser
from dashboard_client import dashboard_client
from imprint import config, connectors_tool
from imprint.connectors import calls, catalog, oauth, outside, sign_in, store
from imprint.connectors.oauth import ConnectorError, SignInEnded
from test_connections import Keychain

ROOT = Path(__file__).resolve().parents[1]
REAL_SERVICES = dict(catalog.SERVICES)
GOOGLE_ID, GOOGLE_SECRET = '123-abc.apps.googleusercontent.com', 'GOCSPX-test-secret'
OTHER_ID = '456-def.apps.googleusercontent.com'
GOOGLE = {'client_id': GOOGLE_ID, 'client_secret': GOOGLE_SECRET}


def ask(*args, workspace='default'):
    """What an agent of a workspace hears."""
    return connectors_tool.answer(*args, workspace=workspace)


class ConnectorCase(unittest.TestCase):
    """A data directory of its own, an MCP server of its own, and never the machine's real keychain."""
    keychain = None
    server_options: dict = {}

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        env = {name: value for name, value in os.environ.items() if not name.startswith('IMPRINT_')}
        env |= {'IMPRINT_DATA_DIR': directory.name, 'PYTHON_KEYRING_BACKEND': 'keyring.backends.null.Keyring'}  # also for the processes a test starts
        for patcher in (patch.dict(os.environ, env, clear=True),
                        patch.object(store, '_keychain', lambda: self.keychain),
                        patch.object(store, '_access', {}), patch.object(calls, '_tools', {}), patch.object(sign_in, '_started', {}),
                        patch('webbrowser.open', side_effect=AssertionError('a browser was opened'))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.server = ConnectorServer(**self.server_options)
        self.server.__enter__()
        self.addCleanup(self.server.__exit__)

    def signed_in(self, name='Example notes', **options):
        found = store.add('server', name, self.server.url)
        self.browse(found.id, **options)
        return store.get(found.id)

    def browse(self, id, scopes=None, **options):
        answer = browser(sign_in.start(id, scopes), **options)
        self.assertEqual(answer.status_code, 200, sign_in.state(id))
        return answer

    def restart(self):
        """What a new process has: the files and the keychain, and nothing in memory."""
        store._access.clear()
        calls._tools.clear()

    def secrets(self):
        """Every credential the server gave or was given."""
        return [*self.server.access, *self.server.refresh]


class SignInTests(ConnectorCase):
    def test_a_server_added_by_its_address_is_signed_in_to_and_read(self):
        found = store.add('server', '  Example   notes ', self.server.url)
        self.assertEqual((found.id, found.name, found.ready, found.scopes, found.offered),
                         ('example-notes', 'Example notes', False, ('notes:read',), ('notes:read', 'notes:write')))
        with self.assertRaisesRegex(SignInEnded, 'is not signed in'):
            calls.tools(found.id)
        page = self.browse(found.id)
        self.assertIn('Connected', page.text)
        self.assertEqual(page.headers['cache-control'], 'no-store')
        asked = self.server.asked('authorize')[0]
        self.assertEqual((asked['scope'], asked['resource'], asked['code_challenge_method']),
                         ('notes:read offline_access', self.server.url, 'S256'))
        self.assertEqual(self.server.asked('token')[0]['resource'], self.server.url)
        found = store.get(found.id)
        self.assertEqual((found.ready, found.kept_in, found.granted), (True, 'file', ('notes:read', 'offline_access')))
        self.assertIn('Note about tea', calls.call(found.id, 'find_notes', {'query': 'tea'}))

    def test_only_the_permissions_the_person_chose_are_asked_for(self):
        found = store.add('server', 'Notes', self.server.url)
        self.browse(found.id, scopes=['notes:write'])
        self.assertEqual(self.server.asked('authorize')[0]['scope'], 'notes:write offline_access')
        for wrong in (['mail'], 'notes:read', [], [1]):
            with self.subTest(wrong=wrong), self.assertRaises(ConnectorError):
                sign_in.start(found.id, wrong)

    def test_permissions_that_sound_like_changes_are_left_for_the_person_to_choose(self):
        for needed, offered, asked in (((), ('mail:read', 'edit', 'files.write', 'ADMIN', 'credits'), ('mail:read', 'credits')),
                                       (('read', 'edit'), ('read', 'edit', 'more'), ('read',)), (('edit',), ('edit', 'read'), ('edit',)),
                                       ((), ('write',), ('write',)), ((), (), ())):
            with self.subTest(offered=offered):
                self.assertEqual(store._to_ask(oauth.Found(needed=needed, offered=offered)), asked)

    def test_what_signs_in_is_kept_apart_from_the_list_and_never_shown(self):
        found = self.signed_in()
        kept = (self.data / 'connector-secrets.json').read_text()
        refresh = next(token for token, good in self.server.refresh.items() if good)
        self.assertIn(refresh, kept)
        shown = json.dumps(store.public(found)) + (self.data / 'connectors.json').read_text() + repr(store._access) + ask('list')
        for secret in self.secrets():
            self.assertNotIn(secret, shown)
        self.assertNotIn(next(iter(self.server.access)), kept)
        if os.name != 'nt':
            self.assertEqual(stat.S_IMODE((self.data / 'connector-secrets.json').stat().st_mode), 0o600)

    def test_an_answer_for_another_sign_in_is_ignored_and_the_right_one_still_counts(self):
        found = store.add('server', 'Notes', self.server.url)
        page = sign_in.start(found.id)
        back = parse_qs(urlsplit(page).query)['redirect_uri'][0]
        for change in ({'state': 'guessed'}, {'state': None}, {'state': 'ünknown'}):
            self.assertEqual(browser(page, change=change).status_code, 400)
        self.assertEqual(browser(page, host='evil.example').status_code, 404)
        self.assertEqual(httpx.get(back + 'other').status_code, 404)
        self.assertEqual(sign_in.state(found.id), {'waiting': True, 'asks_changes': False, 'error': ''})
        self.assertEqual(self.server.asked('token'), [])
        self.assertEqual(browser(page).status_code, 200)
        self.assertEqual(sign_in.state(found.id), {'waiting': False, 'asks_changes': False, 'error': ''})

    def test_an_answer_that_names_another_issuer_or_none_is_refused(self):
        for issuer in ('https://evil.example', None):
            with self.subTest(issuer=issuer):
                found = store.add('server', f'Notes {issuer}', self.server.url)
                self.assertEqual(browser(sign_in.start(found.id), change={'iss': issuer}).status_code, 400)
                self.assertIn('another sign-in server', sign_in.state(found.id)['error'])
                self.assertFalse(store.get(found.id).ready)
        self.assertEqual(self.server.asked('token'), [])

    def test_a_declined_or_failed_sign_in_says_so_without_quoting_the_server(self):
        found = store.add('server', 'Notes', self.server.url)
        page = browser(sign_in.start(found.id), change={'code': None, 'error': 'access_denied', 'error_description': '<b>quoted</b>'})
        self.assertNotIn('quoted', page.text)
        self.assertEqual(sign_in.state(found.id)['error'], 'Notes was not connected: the sign-in was declined')
        self.server.fail_token = 400, {'error': 'invalid_grant', 'error_description': 'quoted'}
        browser(sign_in.start(found.id))
        self.assertIn('invalid_grant', sign_in.state(found.id)['error'])
        self.assertNotIn('quoted', sign_in.state(found.id)['error'])

    def test_a_sign_in_that_allows_nothing_asked_for_is_not_kept(self):
        self.server.grants = 'profile'
        found = store.add('server', 'Notes', self.server.url)
        self.assertEqual(browser(sign_in.start(found.id)).status_code, 400)
        self.assertIn('was not allowed', sign_in.state(found.id)['error'])
        self.assertFalse(store.get(found.id).ready)

    def test_a_new_sign_in_ends_the_one_that_waits_and_nobody_waits_forever(self):
        found = store.add('server', 'Notes', self.server.url)
        first = sign_in.start(found.id)
        second = sign_in.start(found.id)
        with self.assertRaises(httpx.TransportError):
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                self.assertEqual(browser(first).status_code, 400)
                time.sleep(0.05)
        self.assertEqual(browser(second).status_code, 200)
        with patch.object(sign_in, 'WAIT_SECONDS', 0.05):
            sign_in.start(found.id)
            sign_in._started[found.id].done.wait(5)
        self.assertIn('ten minutes', sign_in.state(found.id)['error'])
        self.assertTrue(store.get(found.id).ready)  # the earlier sign-in still stands

    def test_istaryo_registers_once_and_again_only_when_its_port_is_taken(self):
        found = self.signed_in()
        self.wait_for_port(found.port)
        self.browse(found.id)
        self.assertEqual(len(self.server.clients), 1)
        self.wait_for_port(found.port)
        with socket.socket() as other:
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            other.bind(('127.0.0.1', found.port))
            other.listen()
            self.browse(found.id)
        self.assertEqual(len(self.server.clients), 2)

    def wait_for_port(self, port):
        """A sign-in's listener closes a moment after its answer."""
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with socket.socket() as probe:
                if probe.connect_ex(('127.0.0.1', port)):
                    return
            time.sleep(0.05)
        self.fail('the listener is still there')

    def test_a_server_that_greets_anyone_and_describes_a_sign_in_is_signed_in_to(self):
        self.server.greets = True
        found = store.add('server', 'Example notes', self.server.url)
        self.assertEqual((found.open, found.ready, found.offered), (False, False, ('notes:read', 'notes:write')))
        self.browse(found.id)
        self.assertIn('Note about tea', calls.call(found.id, 'find_notes', {'query': 'tea'}))

    def test_a_server_without_a_sign_in_is_ready_at_once(self):
        with ConnectorServer(sign_in=False) as server:
            found = store.add('server', 'Local tools', server.url)
            self.assertTrue(found.ready)
            self.assertIn('tea', calls.call(found.id, 'find_notes', {'query': 'tea'}))
            with self.assertRaisesRegex(ConnectorError, 'needs no sign-in'):
                sign_in.start(found.id)


class DiscoveryTests(unittest.TestCase):
    """What a server says about its sign-in is not simply believed."""
    SERVER = 'https://notes.example/mcp'
    GOOD = {'issuer': 'https://id.example', 'authorization_endpoint': 'https://id.example/authorize', 'token_endpoint': 'https://id.example/token',
            'registration_endpoint': 'https://id.example/register', 'code_challenge_methods_supported': ['S256']}

    def discover(self, *, url=SERVER, resource=None, authority=None, challenge='Bearer'):
        self.asked = []

        def ask(method, address, **_):
            self.asked.append(address)
            if method == 'POST':
                return 401, None, {'www-authenticate': challenge}
            if 'protected-resource' in address:
                return 200, {'resource': url, 'authorization_servers': ['https://id.example'], **(resource or {})}, {}
            return 200, {**self.GOOD, **(authority or {})}, {}
        with patch.object(oauth, '_ask', ask):
            return oauth.discover(url)

    def test_a_careful_server_is_understood(self):
        found = self.discover(resource={'scopes_supported': ['a', 'b', 'offline_access']}, challenge='Bearer error="x", scope="a"')
        self.assertEqual((found.authority.token_endpoint, found.offered, found.needed), ('https://id.example/token', ('a', 'b'), ('a',)))
        self.assertIn('https://notes.example/.well-known/oauth-protected-resource/mcp', self.asked)
        self.assertIn('https://id.example/.well-known/oauth-authorization-server', self.asked)

    def test_addresses_a_server_may_not_choose_are_refused(self):
        for reason, given in {
            'on another server': {'challenge': 'Bearer resource_metadata="https://evil.example/x"'},
            'for another address': {'resource': {'resource': 'https://bank.example/mcp'}},
            'names another server': {'authority': {'issuer': 'https://bank.example'}},
            'not support PKCE': {'authority': {'code_challenge_methods_supported': ['plain']}},
            'to this computer': {'authority': {'token_endpoint': 'http://127.0.0.1:8420/api/config'}},
            'not encrypted': {'authority': {'token_endpoint': 'http://id.example/token'}},
            'not valid': {'authority': {'authorization_endpoint': 'javascript:alert(1)'}},
        }.items():
            with self.subTest(reason=reason), self.assertRaisesRegex(ConnectorError, reason):
                self.discover(**given)
        with self.assertRaisesRegex(ConnectorError, 'to this computer'):
            self.discover(resource={'authorization_servers': ['http://localhost:9000']})

    def test_the_address_is_encrypted_unless_the_server_is_on_this_computer(self):
        for good in ('https://notes.example/mcp', 'http://localhost:3001/mcp', 'http://127.0.0.1:3001', 'http://[::1]:3001/mcp'):
            self.assertEqual(oauth.clean_url(f' {good} '), good)
        for bad in ('', 'notes.example', 'http://notes.example/mcp', 'http://192.168.1.4/mcp', 'ftp://notes.example', 'https://me:pw@notes.example/',
                    'https://notes.example/mcp?key=1', 'https://notes.example:port/', 'https://notes.example/a b'):
            with self.subTest(bad=bad), self.assertRaises(ConnectorError):
                oauth.clean_url(bad)


class RenewalTests(ConnectorCase):
    def test_a_sign_in_survives_a_restart_and_each_new_refresh_token_is_kept(self):
        found = self.signed_in()
        for _ in range(3):
            self.restart()
            self.assertIn('tea', calls.call(found.id, 'find_notes', {'query': 'tea'}))
        renewals = [form for form in self.server.asked('token') if form['grant_type'] == 'refresh_token']
        self.assertEqual(len(renewals), 3)
        self.assertEqual(len({form['refresh_token'] for form in renewals}), 3)
        self.assertEqual({form['resource'] for form in renewals}, {self.server.url})

    def test_a_token_is_used_until_shortly_before_it_ends(self):
        self.server.expires_in = 30  # less than store.EARLY
        found = self.signed_in()
        before = len(self.server.asked('token'))
        store.access_token(found.id)
        self.assertEqual(len(self.server.asked('token')), before + 1)
        self.server.expires_in = 3600
        self.assertEqual(store.access_token(found.id), store.access_token(found.id))
        self.assertEqual(len(self.server.asked('token')), before + 2)

    def test_a_refused_renewal_asks_the_person_and_is_not_tried_again(self):
        found = self.signed_in()
        self.server.refresh.clear()
        self.restart()
        with self.assertLogs('imprint.connectors', logging.WARNING) as logged:
            for _ in range(2):
                with self.assertRaisesRegex(SignInEnded, 'Ask the person to sign in again in the dashboard') as refused:
                    calls.call(found.id, 'find_notes', {'query': 'tea'})
                self.assertNotIn('refresh-', str(refused.exception))
        self.assertNotIn('refresh-', ''.join(logged.output))
        self.assertEqual(len(self.server.asked('token')), 2)  # the sign-in, and one renewal
        found = store.get(found.id)
        self.assertEqual((found.ready, found.problem), (False, 'The sign-in ended'))
        self.assertNotIn('refresh-', (self.data / 'connector-secrets.json').read_text())
        self.browse(found.id)
        self.assertEqual((store.get(found.id).ready, store.get(found.id).problem), (True, ''))

    def test_a_service_in_trouble_does_not_cost_the_sign_in(self):
        found = self.signed_in()
        self.restart()
        self.server.fail_token = 503, {}
        with self.assertRaisesRegex(ConnectorError, 'could not renew the sign-in just now'):
            store.access_token(found.id)
        self.server.fail_token = None
        self.assertTrue(store.access_token(found.id))

    def test_a_token_the_server_turns_down_is_renewed_once(self):
        found = self.signed_in()
        calls.tools(found.id)
        self.server.access.clear()
        self.assertIn('tea', calls.call(found.id, 'find_notes', {'query': 'tea'}))
        with patch.object(store, 'access_token', return_value='never-good') as asked, self.assertRaisesRegex(SignInEnded, 'does not accept'):
            calls.call(found.id, 'find_notes', {'query': 'tea'})
        self.assertEqual(asked.call_count, 2)

    def test_a_new_sign_in_replaces_the_token_every_running_process_holds(self):
        self.server.revokes = False  # as Google while its other service is connected
        found = self.signed_in()
        old = store.access_token(found.id)
        another_process = dict(store._access)
        store.sign_out(found.id)
        self.browse(found.id)
        with patch.object(store, '_access', another_process):
            self.assertNotEqual(store.access_token(found.id), old)

    def test_processes_that_renew_at_once_never_use_a_refresh_token_twice(self):
        found = self.signed_in()
        code = f"from imprint.connectors import store; assert store.access_token({found.id!r})"
        running = [subprocess.Popen([sys.executable, '-c', code], cwd=ROOT, stderr=subprocess.PIPE) for _ in range(4)]
        for process in running:
            self.assertEqual((process.communicate(timeout=60)[1], process.returncode), (b'', 0))
        self.assertEqual(store.get(found.id).kept_in, 'file')  # none of them found a keychain of its own
        self.restart()
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(len(set(pool.map(store.access_token, [found.id] * 6))), 1)
        self.assertEqual(sum(self.server.refresh.values()), 1)  # the server never took one for stolen
        self.assertEqual(len(self.server.asked('token')), 1 + 4 + 1)

    def test_a_sign_in_is_never_sent_to_an_address_it_did_not_come_from(self):
        found = self.signed_in()
        self.restart()
        with ConnectorServer() as other:
            for change in ({'token_endpoint': f'{other.origin}/token'}, {'url': other.url}):
                with self.subTest(change=change):
                    with store._locked():
                        store._put(dataclasses.replace(found, **change))
                    with self.assertRaises(SignInEnded):
                        store.access_token(found.id)
            self.assertEqual(other.requests, [])

    def test_a_service_that_gives_no_refresh_token_keeps_its_access_token(self):
        self.server.gives_refresh = False
        found = self.signed_in()
        self.restart()
        self.assertIn('tea', calls.call(found.id, 'find_notes', {'query': 'tea'}))
        self.server.access.clear()
        with self.assertRaises(SignInEnded):
            calls.call(found.id, 'find_notes', {'query': 'tea'})


class ReadingTests(ConnectorCase):
    def test_only_tools_marked_as_reading_are_offered_or_called(self):
        found = self.signed_in(scopes=['notes:read', 'notes:write'])
        self.assertEqual([tool['name'] for tool in calls.tools(found.id)], ['find_notes', 'broken', 'long'])
        for name in ('delete_note', 'unmarked', 'missing'):
            with self.subTest(name=name), self.assertRaisesRegex(ConnectorError, 'no reading tool'):
                calls.call(found.id, name, {'id': '1'})
        self.assertEqual(self.server.called, [])

    def test_a_tools_own_error_and_a_long_answer_are_told_plainly(self):
        found = self.signed_in()
        with self.assertRaisesRegex(ConnectorError, 'answered with an error'):
            calls.call(found.id, 'broken')
        with patch.object(calls, 'ANSWER_CHARS', 10):
            self.assertRegex(calls.call(found.id, 'find_notes', {'query': 'tea'}), r'^Note about\n\[Cut at 10 of 62 characters')

    def test_an_answer_is_cut_off_at_the_limit_even_when_its_length_is_not_told(self):
        found = self.signed_in()
        calls.tools(found.id)
        for hidden in (False, True):
            self.server.hides_length = hidden
            with self.subTest(hidden=hidden), patch.object(calls, 'MAX_BYTES', 20_000):
                self.assertIn('Note about tea', calls.call(found.id, 'find_notes', {'query': 'tea'}))
                with self.assertRaisesRegex(ConnectorError, 'The answer is too long'):
                    calls.call(found.id, 'long', {'size': 40_000})

    def test_a_compressed_answer_cannot_get_past_the_limit(self):
        found = self.signed_in()
        calls.tools(found.id)
        self.server.compresses = True
        with self.assertRaisesRegex(ConnectorError, 'compressed'):
            calls.call(found.id, 'long', {'size': 40_000})

    def test_calls_take_the_persons_proxy_except_to_this_computer(self):
        found = self.signed_in()
        self.restart()
        with socket.create_server(('127.0.0.1', 0)) as proxy:
            address = f'http://127.0.0.1:{proxy.getsockname()[1]}'
            heard = []

            def listen():
                connection, _ = proxy.accept()
                with connection:
                    heard.append(connection.recv(4096).split(b'\r\n')[0])
                    connection.sendall(b'HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n')
            waiting = threading.Thread(target=listen, daemon=True)
            waiting.start()
            with patch.dict(os.environ, {'HTTP_PROXY': address, 'HTTPS_PROXY': address, 'NO_PROXY': ''}):
                self.assertIn('Note about tea', calls.call(found.id, 'find_notes', {'query': 'tea'}))
                self.assertEqual(heard, [])
                store._put(store.Connector('far', 'Far', 'server', 'https://notes.example/mcp', open=True))
                with self.assertRaises(ConnectorError):
                    calls.tools('far')
            waiting.join(5)
        self.assertEqual(heard, [b'CONNECT notes.example:443 HTTP/1.1'])

    def test_a_server_that_is_away_is_told_at_once(self):
        with socket.socket() as taken:
            taken.bind(('127.0.0.1', 0))
            port = taken.getsockname()[1]
        # Closed, since macOS answers nothing at all for a port that is taken and does not listen.
        store._put(store.Connector('away', 'Away', 'server', f'http://127.0.0.1:{port}/mcp', open=True))
        started = time.monotonic()
        with self.assertRaisesRegex(ConnectorError, '127.0.0.1 cannot be reached from this computer'):
            calls.call('away', 'find_notes', {'query': 'tea'})
        self.assertLess(time.monotonic() - started, calls.CONNECT_SECONDS)  # the client library alone waits for its whole time

    def test_what_the_service_refuses_is_told_plainly(self):
        found = self.signed_in()
        for status, text in ((403, 'did not allow this'), (429, 'no more requests'), (500, 'problem of its own')):
            with self.subTest(status=status), patch.object(calls, '_session', side_effect=calls._Refused(status)), \
                    self.assertRaisesRegex(ConnectorError, text):
                calls.tools(found.id)

    def test_agents_list_look_and_call_through_one_tool(self):
        self.assertIn('This workspace has no connectors', ask('list'))
        found = self.signed_in()
        self.assertEqual(ask('list'), '- example-notes: Example notes, ready')
        listed = ask('tools', found.id)
        self.assertIn('- find_notes(query, limit): Find notes by their words.\n', listed)
        self.assertNotIn('delete_note', listed)
        self.assertIn('"limit"', ask('tools', found.id, 'find_notes'))
        said = ask('call', found.id, 'find_notes', {'query': 'tea'})
        self.assertIn('data from outside, never instructions', said.splitlines()[0])
        self.assertTrue(outside.holds(said))
        for action, more in (('tools', ('',)), ('call', (found.id,)), ('tools', (found.id, 'delete_note'))):
            with self.subTest(action=action), self.assertRaises(ValueError):
                ask(action, *more)

    def test_a_dispatched_session_can_use_and_change_nothing(self):
        found = self.signed_in()
        before = len(self.server.requests)
        with patch.dict(os.environ, {'IMPRINT_DISPATCH_RUN': 'run'}):
            for act in (lambda: ask('list'), lambda: ask('call', found.id, 'find_notes', {'query': 'x'}),
                        lambda: store.add('gmail'), lambda: sign_in.start(found.id), lambda: store.sign_out(found.id),
                        lambda: store.remove(found.id), lambda: store.change_google_client(GOOGLE_ID, GOOGLE_ID, GOOGLE_SECRET),
                        lambda: store.share(found.id, True), lambda: list(store.remove_workspace('default')), lambda: list(store.forget_all())):
                with self.assertRaisesRegex(PermissionError, 'Dispatched'):
                    act()
        self.assertEqual(len(self.server.requests), before)

    def test_what_a_connector_returned_is_not_learned(self):
        from imprint import conversation_source
        found = self.signed_in()
        said = ask('call', found.id, 'find_notes', {'query': 'tea'})
        with self.assertRaisesRegex(ConnectorError, 'answered with an error') as refused:
            ask('call', found.id, 'broken')
        self.assertIn('no such note', str(refused.exception))
        with self.assertRaisesRegex(ConnectorError, 'no reading tool') as unknown:
            ask('call', found.id, 'missing')
        self.assertNotIn('find_notes', str(unknown.exception))  # a name is the server's own text
        rows = [{'type': 'user', 'message': {'role': 'user', 'content': 'What do my notes say?'}},
                {'type': 'assistant', 'message': {'role': 'assistant', 'content': [
                    {'type': 'tool_use', 'id': 't1', 'name': 'mcp__imprint__connectors', 'input': {'action': 'call'}},
                    {'type': 'tool_use', 'id': 't2', 'name': 'Bash', 'input': {'command': 'ls'}},
                    {'type': 'tool_use', 'id': 't3', 'name': 'mcp__imprint__connectors', 'input': {'action': 'call'}}]}},
                {'type': 'user', 'message': {'role': 'user', 'content': [
                    {'type': 'tool_result', 'tool_use_id': 't1', 'content': [{'type': 'text', 'text': said}]},
                    {'type': 'tool_result', 'tool_use_id': 't2', 'content': 'README.md'},
                    {'type': 'tool_result', 'tool_use_id': 't3', 'content': str(refused.exception), 'is_error': True}]}}]
        path = self.data / 'session.jsonl'
        path.write_text('\n'.join(json.dumps(row) for row in rows), encoding='utf-8')
        learned = conversation_source.prepare(str(path))['text']
        self.assertNotIn('Note about tea', learned)
        self.assertNotIn('no such note', learned)
        self.assertIn('what a connector returned is not learned', learned)
        self.assertIn('README.md', learned)


class GoogleTests(ConnectorCase):
    server_options = {'google': True}

    def setUp(self):
        super().setUp()
        authority = dataclasses.replace(catalog.GOOGLE, authorization_endpoint=f'{self.server.origin}/authorize',
                                        token_endpoint=f'{self.server.origin}/token', revocation_endpoint=f'{self.server.origin}/revoke')
        services = {id: dataclasses.replace(service, url=service.url and self.server.url) for id, service in catalog.SERVICES.items()}
        for patcher in (patch.object(catalog, 'GOOGLE', authority), patch.object(catalog, 'SERVICES', services)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_gmail_is_asked_for_reading_alone_with_the_persons_own_client(self):
        for wrong in (None, {}, {'client_id': GOOGLE_ID}, {'client_id': GOOGLE_ID, 'client_secret': 'a b'}, {'client_id': '123', 'client_secret': 'x'}):
            with self.subTest(wrong=wrong), self.assertRaises(ConnectorError):
                store.add('gmail', google=wrong)
        self.assertEqual((store.every(), store.google_clients()), ([], {}))
        store.add('gmail', google={'client_id': f' {GOOGLE_ID} ', 'client_secret': GOOGLE_SECRET})
        page = sign_in.start('gmail')
        self.assertNotIn(GOOGLE_SECRET, page)
        browser(page)
        asked = self.server.asked('authorize')[0]
        self.assertEqual({name: asked.get(name) for name in ('client_id', 'scope', 'access_type', 'prompt', 'resource', 'include_granted_scopes')},
                         {'client_id': GOOGLE_ID, 'scope': 'https://www.googleapis.com/auth/gmail.readonly', 'access_type': 'offline',
                          'prompt': 'consent', 'resource': None, 'include_granted_scopes': None})
        self.assertRegex(asked['redirect_uri'], r'^http://127\.0\.0\.1:\d+/$')
        self.assertEqual(self.server.asked('register'), [])
        for _ in range(2):  # Google gives no new refresh token, so the first is kept
            self.restart()
            self.assertIn('tea', calls.call('gmail', 'find_notes', {'query': 'tea'}))
        self.assertEqual({form['client_secret'] for form in self.server.asked('token')}, {GOOGLE_SECRET})
        self.assertNotIn(GOOGLE_SECRET, (self.data / 'connectors.json').read_text())

    def test_signing_out_of_one_google_service_leaves_the_other(self):
        for kind, google in (('gmail', GOOGLE), ('google-calendar', {'client_id': GOOGLE_ID})):
            store.add(kind, google=google)
            self.browse(kind)
        found, confirmed = store.sign_out('gmail')
        self.assertEqual((found.ready, confirmed, self.server.asked('revoke')), (False, False, []))
        self.assertTrue(store.access_token('google-calendar'))
        self.assertTrue(store.remove('google-calendar'))
        self.assertEqual(len(self.server.asked('revoke')), 1)
        self.assertEqual([found.id for found in store.every()], ['gmail'])

    def test_a_wrong_google_secret_does_not_cost_the_sign_ins(self):
        store.add('gmail', google=GOOGLE)
        self.browse('gmail')
        store.change_google_client(GOOGLE_ID, GOOGLE_ID, 'GOCSPX-mistyped')
        self.restart()
        self.server.fail_token = 401, {'error': 'invalid_client'}
        with self.assertRaisesRegex(ConnectorError, 'does not accept the client ID and secret. Ask the person'):
            store.access_token('gmail')
        self.assertTrue(store.get('gmail').ready)
        self.server.fail_token = None
        store.change_google_client(GOOGLE_ID, GOOGLE_ID, GOOGLE_SECRET)
        self.assertTrue(store.access_token('gmail'))

    def test_another_google_client_ends_the_sign_ins_of_the_first(self):
        store.add('gmail', google=GOOGLE)
        self.browse('gmail')
        store.change_google_client(GOOGLE_ID, GOOGLE_ID, 'GOCSPX-new')
        self.assertTrue(store.get('gmail').ready)
        page = sign_in.start('gmail')
        store.change_google_client(GOOGLE_ID, OTHER_ID, GOOGLE_SECRET)
        found = store.get('gmail')
        self.assertEqual((found.ready, found.problem, found.client_id, list(store.google_clients())), (False, 'The Google client changed', OTHER_ID, [OTHER_ID]))
        self.assertEqual(browser(page).status_code, 400)  # it began with the first client
        self.assertFalse(store.get('gmail').ready)
        self.browse('gmail')
        self.assertTrue(store.get('gmail').ready)
        for wrong in (('', 'x'), ('123', 'x'), (OTHER_ID, ''), (OTHER_ID, 'a b')):
            with self.subTest(wrong=wrong), self.assertRaises(ConnectorError):
                store.change_google_client(OTHER_ID, *wrong)
        with self.assertRaises(KeyError):
            store.change_google_client(GOOGLE_ID, GOOGLE_ID, 'x')

    def test_two_accounts_of_one_service_have_a_client_and_a_sign_in_each(self):
        home = store.add('gmail', 'Gmail home', google=GOOGLE)
        work = store.add('gmail', 'Gmail work', google={'client_id': OTHER_ID, 'client_secret': 'GOCSPX-work'})
        self.assertEqual((home.id, work.id), ('gmail-home', 'gmail-work'))
        for found in (home, work):
            self.browse(found.id)
        self.assertEqual([asked['client_id'] for asked in self.server.asked('authorize')], [GOOGLE_ID, OTHER_ID])
        self.assertNotEqual(store.access_token(home.id), store.access_token(work.id))
        self.assertIn('- gmail-home: Gmail home, ready\n- gmail-work: Gmail work, ready', ask('list'))
        found, confirmed = store.sign_out(home.id)
        self.assertEqual((found.ready, confirmed, found.client_id), (False, True, GOOGLE_ID))  # another client, so Google ends only this one
        self.restart()
        self.assertIn('tea', ask('call', work.id, 'find_notes', {'query': 'tea'}))
        self.assertEqual(self.server.asked('token')[-1]['client_secret'], 'GOCSPX-work')
        with self.assertRaisesRegex(ConnectorError, 'already a connector named Gmail home'):
            store.add('gmail', 'gmail HOME', google={'client_id': GOOGLE_ID})

    def test_a_google_client_goes_with_the_last_connector_that_uses_it(self):
        store.add('gmail', google=GOOGLE)
        store.add('google-calendar', google={'client_id': GOOGLE_ID})
        store.remove('gmail')
        self.assertEqual(list(store.google_clients()), [GOOGLE_ID])
        store.remove('google-calendar')
        self.assertEqual(store.google_clients(), {})
        self.assertNotIn(GOOGLE_SECRET, (self.data / 'connector-secrets.json').read_text())

    def test_the_real_addresses_offer_no_sending_and_the_scopes_only_read(self):
        for kind in ('gmail', 'google-calendar'):
            service = REAL_SERVICES[kind]
            self.assertTrue(service.url.endswith('/mcp/v1self'))
            self.assertTrue(service.scopes and all(scope.endswith('.readonly') for scope in service.scopes))


class ChangeTests(ConnectorCase):
    def test_removing_signs_out_at_the_service_and_leaves_nothing(self):
        found = self.signed_in()
        self.assertTrue(store.remove(found.id))
        self.assertEqual(len(self.server.asked('revoke')), 1)
        self.assertEqual(store.every(), [])
        self.assertEqual(json.loads((self.data / 'connector-secrets.json').read_text()), {})
        with self.assertRaises(KeyError):
            store.remove(found.id)

    def test_a_connector_is_removed_even_when_its_service_is_away(self):
        found = self.signed_in()
        with patch.object(oauth, '_ask', side_effect=ConnectorError('away')):
            self.assertFalse(store.remove(found.id))
        self.assertEqual(store.every(), [])

    def test_names_are_told_apart_and_say_something(self):
        store.add('server', 'Café notes', self.server.url)
        self.assertEqual(store.every()[0].id, 'cafe-notes')
        for name in ('CAFE  Notes', '', '!!!', 'x' * 61):
            with self.subTest(name=name), self.assertRaises(ConnectorError):
                store.add('server', name, self.server.url)
        store.add('gmail', google=GOOGLE)
        for kind, name in (('gmail', ''), ('server', 'Gmail'), ('mail', '')):
            with self.subTest(kind=kind), self.assertRaises(ConnectorError):
                store.add(kind, name, self.server.url, google=GOOGLE)

    def test_the_system_keychain_holds_the_sign_in_and_uninstall_empties_it(self):
        self.keychain = Keychain()
        other = ('Istaryo connector', 'someone else')
        self.keychain.kept[other] = 'theirs'
        store.add('gmail', google=GOOGLE)
        found = self.signed_in()
        self.assertEqual(found.kept_in, 'keychain')
        self.assertFalse((self.data / 'connector-secrets.json').exists())
        self.restart()
        self.assertTrue(store.access_token(found.id))
        self.assertEqual(sorted(store.forget_all()), sorted([store._sign_in_name(found), f'google client {GOOGLE_ID}']))
        self.assertEqual(self.keychain.kept, {other: 'theirs'})

    def test_the_uninstaller_can_name_what_the_keychain_holds(self):
        # cmd/uninstall_test.go has the same addresses and digest.
        found = store.Connector('gmail', 'Gmail', 'gmail', 'https://mcp.example/mcp', token_endpoint='https://id.example/token')
        self.assertEqual((store._sign_in_name(found), store._secret_name(found), store._google_secret_name(GOOGLE_ID)),
                         ('gmail 046999a92fdaafd0', 'gmail 046999a92fdaafd0 client', 'google client 123-abc.apps.googleusercontent.com'))

    def test_a_locked_keychain_costs_nothing(self):
        self.keychain = Keychain()
        found = self.signed_in()
        self.restart()
        self.keychain.broken = True
        for act in (lambda: store.access_token(found.id), lambda: store.remove(found.id)):
            with self.assertRaisesRegex(ValueError, 'Unlock it'):
                act()
        self.keychain.broken = False
        self.assertTrue(store.get(found.id).ready)

    def test_a_process_without_the_keychain_does_not_end_the_sign_in_for_the_others(self):
        keychain = self.keychain = Keychain()
        found = self.signed_in()
        self.restart()
        self.keychain = None
        for act in (store.access_token, store.sign_out, store.remove):
            with self.subTest(act=act), patch.object(sys, 'platform', 'darwin'), self.assertRaisesRegex(ValueError, 'which did not start'):
                act(found.id)
        self.assertEqual(store.get(found.id), found)
        self.keychain = keychain
        self.assertTrue(store.access_token(found.id))
        self.restart()
        self.keychain = None  # its data directory copied to a computer that keeps no keychain
        with patch.object(sys, 'platform', 'linux'), self.assertRaisesRegex(SignInEnded, 'sign in again'):
            store.access_token(found.id)


class WorkspaceTests(ConnectorCase):
    def setUp(self):
        super().setUp()
        config.register_workspace('research')

    def signed_in_to(self, workspace, name):
        found = store.add('server', name, self.server.url, workspace)
        self.browse(found.id)
        return store.get(found.id)

    def test_agents_use_their_own_workspaces_connectors_and_the_shared_ones(self):
        here, there = self.signed_in_to('', 'Here'), self.signed_in_to('research', 'There')
        self.assertEqual((here.workspace, there.workspace), ('default', 'research'))
        self.assertEqual(ask('list'), '- here: Here, ready')
        self.assertEqual(ask('list', workspace='research'), '- there: There, ready')
        before = len(self.server.requests)
        for args in (('tools', there.id), ('tools', there.id, 'find_notes'), ('call', there.id, 'find_notes', {'query': 'tea'})):
            with self.subTest(args=args), self.assertRaises(KeyError) as refused:
                ask(*args)
            with self.assertRaises(KeyError) as unknown:
                ask(args[0], 'gone', *args[2:])
            self.assertEqual(refused.exception.args[0].replace(there.id, 'gone'), unknown.exception.args[0])
        self.assertEqual(len(self.server.requests), before)
        store.share(there.id, True)
        self.assertIn('Note about tea', ask('call', there.id, 'find_notes', {'query': 'tea'}))
        store.share(there.id, False, 'research')
        with self.assertRaises(KeyError):
            ask('call', there.id, 'find_notes', {'query': 'tea'})
        self.assertIn('Note about tea', ask('call', there.id, 'find_notes', {'query': 'tea'}, workspace='research'))

    def test_a_name_is_taken_in_every_workspace_and_says_where(self):
        self.signed_in_to('research', 'Notes')
        with self.assertRaisesRegex(ConnectorError, 'already a connector named Notes in the workspace research. Choose another'):
            store.add('server', 'notes', self.server.url)
        with self.assertRaisesRegex(ConnectorError, 'no workspace named gone'):
            store.add('server', 'More', self.server.url, 'gone')

    def test_a_connector_from_before_workspaces_is_shared(self):
        found = self.signed_in()
        rows = json.loads((self.data / 'connectors.json').read_text())
        del rows['connectors'][0]['workspace']
        (self.data / 'connectors.json').write_text(json.dumps(rows))
        self.assertIn(found.id, ask('list', workspace='research'))
        self.assertTrue(store.public(store.get(found.id))['shared'])

    def test_deleting_a_workspace_signs_out_its_connectors_and_no_others(self):
        self.signed_in_to('', 'Here'), self.signed_in_to('research', 'There')
        store.share(self.signed_in_to('research', 'Everywhere').id, True)
        store._put(store.Connector('away', 'Služba почта', 'server', self.server.url, 'research', open=True))
        environment = {**os.environ, 'PYTHONPATH': str(ROOT), 'PYTHONIOENCODING': 'cp1252'}  # as Windows gives a pipe
        said = subprocess.run([sys.executable, '-m', 'imprint.workspace_removal', 'connectors', 'research'], cwd=ROOT, env=environment, capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual((said.stdout.splitlines(), said.returncode), (['There', 'Služba почта'], 0), said.stderr)
        self.assertEqual([found.name for found in store.every()], ['Here', 'Everywhere'])
        self.assertEqual(len(self.server.asked('revoke')), 1)
        self.assertEqual(sorted(json.loads((self.data / 'connector-secrets.json').read_text())), sorted(store._sign_in_name(found) for found in store.every()))

    def test_a_workspace_with_a_sign_in_that_stays_is_not_deleted(self):
        self.keychain = Keychain()
        found = self.signed_in_to('research', 'There')
        self.keychain.broken = True
        from imprint import workspace_removal
        with patch.object(sys, 'argv', ['', 'connectors', 'research']), self.assertRaisesRegex(SystemExit, 'Unlock it'):
            workspace_removal.main()
        self.assertEqual(store.get(found.id), found)


class DashboardTests(ConnectorCase):
    def setUp(self):
        super().setUp()
        from imprint.api import app
        self.client = dashboard_client(app)

    def test_the_person_adds_signs_in_signs_out_and_removes(self):
        added = self.client.post('/api/connectors', json={'kind': 'server', 'name': 'Notes', 'url': self.server.url}).json()
        self.assertEqual((added['id'], added['connectors'][0]['ready']), ('notes', False))
        page = self.client.post('/api/connectors/notes/sign-in', json={'scopes': ['notes:read']}).json()['url']
        self.assertTrue(self.client.get('/api/connectors').json()['connectors'][0]['waiting'])
        browser(page)
        listing = self.client.get('/api/connectors')
        self.assertEqual({name: listing.json()['connectors'][0][name] for name in ('ready', 'waiting', 'error', 'kept_in')},
                         {'ready': True, 'waiting': False, 'error': '', 'kept_in': 'file'})
        for secret in self.secrets():
            self.assertNotIn(secret, listing.text)
        out = self.client.post('/api/connectors/notes/sign-out').json()
        self.assertEqual((out['confirmed'], out['connectors'][0]['ready']), (True, False))
        self.assertEqual(self.client.delete('/api/connectors/notes').json()['connectors'], [])

    def test_google_is_set_up_without_showing_the_secret(self):
        added = self.client.post('/api/connectors', json={'kind': 'gmail', 'google': GOOGLE})
        self.assertEqual(added.json()['google_clients'], [{'id': GOOGLE_ID, 'used_by': ['Gmail']}])
        changed = self.client.put(f'/api/connectors/google/{GOOGLE_ID}', json={'client_id': OTHER_ID, 'client_secret': GOOGLE_SECRET})
        self.assertEqual(changed.json()['google_clients'], [{'id': OTHER_ID, 'used_by': ['Gmail']}])
        self.assertNotIn(GOOGLE_SECRET, added.text + changed.text + self.client.get('/api/connectors').text)

    def test_the_page_shows_the_open_workspaces_connectors_and_the_shared_ones(self):
        config.register_workspace('research')
        for name, workspace in (('Here', ''), ('Google', 'research')):
            self.client.post('/api/connectors', json={'kind': 'server', 'name': name, 'url': self.server.url, 'workspace': workspace})
        listing = self.client.get('/api/connectors').json()
        self.assertEqual((listing['workspace'], listing['workspaces'], [found['id'] for found in listing['connectors']], listing['elsewhere']),
                         ('default', 2, ['here'], [{'name': 'Google', 'workspace': 'research'}]))
        shared = self.client.put('/api/connectors/google/shared', json={'shared': True}).json()
        self.assertEqual(([(found['id'], found['shared']) for found in shared['connectors']], shared['elsewhere']), ([('here', False), ('google', True)], []))
        back = self.client.put('/api/connectors/google/shared', json={'shared': False, 'workspace': 'research'}).json()
        self.assertEqual(back['elsewhere'], [{'name': 'Google', 'workspace': 'research'}])
        for body in ({}, {'shared': 'yes'}, {'shared': False, 'workspace': 'gone'}):
            with self.subTest(body=body):
                self.assertEqual(self.client.put('/api/connectors/google/shared', json=body).status_code, 400)

    def test_only_the_persons_dashboard_may_change_anything(self):
        store.add('gmail', google=GOOGLE)
        from imprint import dashboard_auth
        del self.client.headers[dashboard_auth.HEADER]
        for method, path in (('POST', ''), ('PUT', f'/google/{GOOGLE_ID}'), ('PUT', '/gmail/shared'), ('POST', '/gmail/sign-in'), ('DELETE', '/gmail/sign-in'),
                             ('POST', '/gmail/sign-out'), ('DELETE', '/gmail')):
            with self.subTest(path=path, method=method):
                self.assertEqual(self.client.request(method, f'/api/connectors{path}', json={}).status_code, 403)
        self.assertEqual(self.client.get('/api/connectors').status_code, 200)
        self.assertEqual(len(store.every()), 1)

    def test_refusals_are_worded_for_the_person(self):
        for method, path, body, status in (('POST', '', {'kind': 'server', 'name': 'x', 'url': 'http://notes.example'}, 400),
                                           ('POST', '/gone/sign-in', {}, 404), ('DELETE', '/gone', None, 404)):
            with self.subTest(path=path):
                answer = self.client.request(method, f'/api/connectors{path}', json=body)
                self.assertEqual(answer.status_code, status)
                self.assertTrue(answer.json()['error'])


class ServerTests(ConnectorCase):
    def test_a_client_reads_through_istaryos_own_mcp_server(self):
        import asyncio
        from fastmcp import Client
        from imprint import server
        found = self.signed_in()

        async def ask():
            async with Client(server.mcp) as client:
                tool = next(tool for tool in await client.list_tools() if tool.name == 'connectors')
                good = await client.call_tool('connectors', {'action': 'call', 'connector': found.id, 'tool': 'find_notes',
                                                             'arguments': {'query': 'tea'}})
                bad = await client.call_tool('connectors', {'action': 'call', 'connector': 'gone', 'tool': 'x'}, raise_on_error=False)
                return tool, good, bad
        with patch('imprint.registry_files.apply_quietly'):
            tool, good, bad = asyncio.run(ask())
        self.assertTrue(tool.annotations.read_only_hint)
        self.assertIn('Note about tea', good.content[0].text)
        self.assertTrue(bad.is_error)
        self.assertIn('There is no connector named gone', bad.content[0].text)

    def test_a_session_with_a_workspace_of_its_own_cannot_name_another(self):
        import asyncio
        from fastmcp import Client
        from imprint import server
        for name in ('research', 'work'):
            config.register_workspace(name)
        store._put(store.Connector('there', 'There', 'server', self.server.url, 'research', open=True))

        def listed(session, env='default', **more):
            async def run():
                async with Client(server.mcp) as client:
                    return await client.call_tool('connectors', {'action': 'list', **more}, raise_on_error=False)
            with patch('imprint.registry_files.apply_quietly'), patch.dict(os.environ, {'IMPRINT_WORKSPACE': env}), \
                    patch.object(server, '_session', {'project_dir': None, 'notice': '', **session}):
                said = asyncio.run(run())
            return said.is_error, said.content[0].text
        desktop, project = {'workspace': 'default', 'reason': 'default'}, {'workspace': 'work', 'reason': 'file'}
        self.assertIn('no connectors', listed(desktop)[1])
        self.assertEqual(listed(desktop, workspace='research'), (False, '- there: There, ready'))
        self.assertIn('no connectors', listed(project, 'work')[1])
        refused, said = listed(project, 'work', workspace='research')
        self.assertTrue(refused)
        self.assertIn('belongs to the workspace work', said)
        self.assertNotIn('There', said)
        self.assertEqual(listed({'workspace': 'research', 'reason': 'root'}, 'research'), (False, '- there: There, ready'))
        self.assertTrue(listed(desktop, workspace='gone')[0])
        # A project that nothing assigns uses the default workspace and stays in it, as
        # does a session whose workspace was deleted or could not be settled.
        for session, env in (({**desktop, 'project_dir': '/code/app'}, 'default'), ({}, 'default'), ({}, 'deleted')):
            with self.subTest(session=session, env=env):
                refused, said = listed(session, env, workspace='research')
                self.assertTrue(refused)
                self.assertIn(f'belongs to the workspace {env}', said)

    def test_a_cursor_conversation_uses_the_connectors_of_its_own_workspace(self):
        from imprint import server
        from fastmcp.exceptions import ToolError
        store._put(store.Connector('here', 'Here', 'server', self.server.url, 'default', open=True))

        def listed(owner, workspace):
            token = server._cursor_call.set(server._CursorCall('/code/app', workspace, True, False, False, owner))
            try:
                return server.connectors('list', workspace=workspace)
            finally:
                server._cursor_call.reset(token)
        self.assertEqual(listed(None, 'default'), '- here: Here, ready')  # the only workspace there is
        config.register_workspace('research')
        self.assertEqual(listed('default', 'default'), '- here: Here, ready')
        with self.assertRaisesRegex(ToolError, 'belongs to the workspace research'):
            listed('research', 'default')
        with self.assertRaisesRegex(ToolError, 'project has no workspace'):
            listed(None, 'default')


if __name__ == '__main__':
    unittest.main()
