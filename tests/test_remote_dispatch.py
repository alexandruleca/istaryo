"""The person reads and changes a device's Dispatcher from a paired one (ADRs 0610, 0681)."""
import asyncio
import importlib
import io
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing, redirect_stderr
from types import SimpleNamespace
from unittest.mock import patch

from emulation import until
from test_live_link import SECRET, A, B, LinkHarness, identity, pair

from imprint import agent_activity, config, config_schema, live_link, remote_dispatch, sync_pairs, tasks
from imprint.dispatch import clients, status, stopgaps, store
from imprint.live_link import Link, LinkError, Refused, plans


real_call = live_link.call


class DataCase(unittest.TestCase):
    def setUp(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        # The activity store keeps its file open; Windows deletes the folder only once it is closed.
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        for name in ('IMPRINT_DISPATCH_RUN', 'IMPRINT_DISPATCH_CONCURRENCY'):
            os.environ.pop(name, None)
        self.enterContext(redirect_stderr(io.StringIO()))


class ChangeTests(DataCase):
    def test_everything_the_strip_changes_is_changed_and_shown(self):
        shown = remote_dispatch.change('default', {
            'roles': ['mend', 'work'], 'role_clients': {'work': 'codex'}, 'mend_decides': True, 'keep': True,
            'limits': {'dispatch.concurrency': 3, 'dispatch.mend.daily_limit': 40}}, 'Pixel')
        self.assertEqual((shown['roles'], shown['role_clients']['work'], shown['mend_decides'], shown['keep']),
                         (['work', 'mend'], 'codex', True, True))
        self.assertEqual(shown['limits']['dispatch.concurrency'], {'value': 3, 'low': 0, 'high': 8, 'fixed': False})
        self.assertEqual(config_schema.resolve('dispatch.mend.daily_limit')[0], 40)
        self.assertEqual(store.roles('default'), {'work', 'mend'})
        self.assertEqual(remote_dispatch.change('default', {'roles': []}, 'Pixel')['roles'], [])
        self.assertEqual(store.role_clients('default')['work'], 'codex')  # what is not named stays

    def test_a_bad_value_changes_nothing(self):
        status.set_roles('default', {'review'})
        before = remote_dispatch.view('default')
        good = {'roles': ['work'], 'limits': {'dispatch.concurrency': 2}}
        for bad in ({}, {'on': True}, {'roles': ['launch']}, {'roles': 'work'}, {'role_clients': {'work': 'vim'}},
                    {'role_clients': {'launch': 'codex'}}, {'keep': 'yes'}, {'mend_decides': 1},
                    {'limits': {'dispatch.concurrency': 9}}, {'limits': {'dispatch.concurrency': True}},
                    {'limits': {'dispatch.concurrency': '2'}}, {'limits': {'sync.relay': 1}}):
            with self.subTest(bad), self.assertRaises(ValueError):
                remote_dispatch.change('default', {**good, **bad} if bad else bad, 'Pixel')
            self.assertEqual(remote_dispatch.view('default'), before)

    def test_a_limit_the_environment_sets_is_shown_fixed_and_refused(self):
        with patch.dict(os.environ, IMPRINT_DISPATCH_CONCURRENCY='2'):
            self.assertTrue(remote_dispatch.view('default')['limits']['dispatch.concurrency']['fixed'])
            with self.assertRaisesRegex(ValueError, 'environment variable'):
                remote_dispatch.change('default', {'roles': ['work'], 'limits': {'dispatch.concurrency': 4}}, 'Pixel')
        self.assertEqual(store.roles('default'), set())

    def test_a_role_is_offered_the_clients_the_last_check_found(self):
        def found(client, available):
            return {'client': client, 'available': available}

        with patch.dict(clients._cache, clear=True):
            self.assertIn('codex', remote_dispatch.view('default')['clients'])  # before a check: every one it knows
            clients._cache.update({None: {'at': 0, 'found': [found('codex', True), found('grok', False)]},
                                   'Ubuntu': {'at': 0, 'found': [found('claude-code', True), found('cursor', True)]}})
            config_schema.set_value('dispatch.excluded_clients', 'cursor')
            self.assertEqual(sorted(remote_dispatch.view('default')['clients']), ['claude-code', 'codex'])

    def test_a_dispatched_session_changes_nothing(self):
        with patch.dict(os.environ, IMPRINT_DISPATCH_RUN='run1'), self.assertRaises(PermissionError):
            remote_dispatch.change('default', {'roles': ['work']}, 'Pixel')
        self.assertEqual(store.roles('default'), set())


class WholeChangeTests(DataCase):
    """A change that fails part of the way leaves everything as it was."""

    CHANGE = {'roles': ['work', 'land'], 'role_clients': {'work': 'codex'}, 'mend_decides': True, 'keep': True,
              'limits': {'dispatch.concurrency': 2, 'dispatch.daily_limit': 7}}

    def setUp(self):
        super().setUp()
        config_schema.set_value('dispatch.concurrency', '3', until_date='2099-01-01')
        status.set_roles('default', {'review'})
        self.before = self.everything()

    def everything(self) -> dict:
        return {'view': remote_dispatch.view('default'), 'stopgaps': stopgaps.active(),
                'announced': tasks.dispatching('default'), 'keeping': tasks.keeping('default'),
                'saved': config_schema.read_config()}

    def assert_refused(self, reason: str) -> None:
        with self.assertRaisesRegex(ValueError, f'nothing was changed: .*{reason}'):
            remote_dispatch.change('default', self.CHANGE, 'Pixel')
        self.assertEqual(self.everything(), self.before)

    def test_a_busy_store_refuses_the_change_before_anything_changed(self):
        for path in (store._db_path(), config.tasks_db_path('default')):
            with self.subTest(path.name), closing(sqlite3.connect(path)) as busy, \
                    patch.object(store, '_TIMEOUT', 0.05), patch('imprint.tasks.store._TIMEOUT', 0.05):
                busy.execute('BEGIN IMMEDIATE')
                self.assert_refused('locked')

    def test_an_error_at_any_step_takes_back_what_came_before_it(self):
        failing = sqlite3.OperationalError('disk I/O error')
        for step in ('dispatch.store.set_roles', 'dispatch.stopgaps.resolve_key', 'tasks.announce_dispatching',
                     'dispatch.stopgaps.note_setting_change', 'config_schema.replace_shared'):
            with self.subTest(step), patch(f'imprint.{step}', side_effect=[failing, None, None]):
                self.assert_refused('disk I/O error')

    def test_an_error_after_the_limits_are_written_takes_them_back(self):
        failed = []

        def second_fails(key, value):
            if key != 'dispatch.concurrency':
                failed.append(config_schema.resolve('dispatch.daily_limit')[0])
                raise sqlite3.OperationalError('database is locked')

        with patch.object(stopgaps, 'note_setting_change', second_fails):
            self.assert_refused('database is locked')
        self.assertEqual(failed, [7])  # written, when it failed
        after = remote_dispatch.change('default', self.CHANGE, 'Pixel')  # and nothing holds the next one up
        self.assertEqual((after['roles'], after['limits']['dispatch.daily_limit']['value']), (['work', 'land'], 7))

    def test_a_change_nobody_waits_for_any_more_is_not_made(self):
        with self.assertRaisesRegex(ValueError, 'busy for too long'):
            remote_dispatch.change('default', self.CHANGE, 'Pixel', until=time.monotonic() - 1)
        self.assertEqual(self.everything(), self.before)

    # What the strip of this device sends to its own route, in the order it is applied.
    OWN = {'roles': ['work', 'land'], 'role_clients': {'work': 'codex'}, 'keep': True, 'mend_decides': True}

    def switch_here(self, **change):
        from dashboard_client import dashboard_client
        from imprint.api import app
        api = dashboard_client(app)
        self.addCleanup(api.close)
        return api.put('/api/tasks/dispatch', json=change)

    def assert_not_switched(self, answer, reason: str) -> None:
        self.assertEqual(answer.status_code, 503, answer.text)
        self.assertRegex(answer.json()['error'], f'nothing was changed: .*{reason}')
        self.assertEqual(self.everything(), self.before)

    def test_this_devices_own_change_is_made_whole_or_not_at_all_too(self):
        failing = sqlite3.OperationalError('disk I/O error')
        for step in ('dispatch.store.set_roles', 'dispatch.stopgaps.resolve_key', 'dispatch.store.set_role_clients',
                     'tasks.set_keep_to_device', 'dispatch.store.set_mend_decides'):
            with self.subTest(step), patch(f'imprint.{step}', side_effect=failing):
                self.assert_not_switched(self.switch_here(**self.OWN), 'disk I/O error')
        with patch.object(tasks, 'announce_dispatching', side_effect=[None, failing]):  # the last step of all
            self.assert_not_switched(self.switch_here(**self.OWN), 'disk I/O error')
        for path in (store._db_path(), config.tasks_db_path('default')):
            with self.subTest(path.name), closing(sqlite3.connect(path)) as busy, \
                    patch.object(store, '_TIMEOUT', 0.05), patch('imprint.tasks.store._TIMEOUT', 0.05):
                busy.execute('BEGIN IMMEDIATE')
                self.assert_not_switched(self.switch_here(**self.OWN), 'locked')
        refused = self.switch_here(**{**self.OWN, 'role_clients': {'work': 'vim'}})  # found out after the roles were set
        self.assertEqual((refused.status_code, self.everything()), (400, self.before), refused.text)

        shown = self.switch_here(**self.OWN)
        self.assertEqual(shown.status_code, 200, shown.text)
        self.assertEqual([shown.json()[key] for key in ('roles', 'keep', 'mend_decides')], [['work', 'land'], True, True])

    def test_a_temporary_switch_goes_with_the_rest_of_its_change(self):
        change = {'roles': ['work', 'review'], 'until_date': '2099-01-01', 'mend_decides': True}
        with patch.object(store, 'set_mend_decides', side_effect=sqlite3.OperationalError('disk I/O error')):
            self.assert_not_switched(self.switch_here(**change), 'disk I/O error')
        [temporary] = self.switch_here(**change).json()['stopgaps']
        self.assertEqual((temporary['role'], temporary['until_value']), ('work', '2099-01-01'))


C, D, E = 'cccccccc', 'dddddddd', 'eeeeeeee'


class DevicesTests(DataCase):
    """Which paired devices' Dispatchers the person may control from this one."""

    def link(self, fingerprint, *, sends=('p',), dispatches=(), online=True):
        theirs = {'sends': frozenset(sends), 'receives': frozenset(), 'dispatches': frozenset(dispatches)}
        live_link._links[fingerprint] = SimpleNamespace(online=online, theirs=theirs if online else None)

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(live_link._links, clear=True))
        self.enterContext(patch.dict(os.environ, IMPRINT_DEVICE_NAME='Homebox'))

    def found(self, workspace='default'):
        return {device['fingerprint']: device for device in remote_dispatch.devices(workspace)}

    def test_each_device_says_whether_it_can_be_controlled_and_what_to_do(self):
        config.register_workspace('private')
        for fingerprint, more in ((A, {}), (B, {}), (C, {}), (D, {'direction': 'send'}), (E, {'enabled': False})):
            sync_pairs.save({**pair(f'p-{fingerprint}', fingerprint, **more), 'created_at': 1})
        sync_pairs.save({**pair('p-phone', 'ffffffff'), 'peer_satellite': True})
        sync_pairs.save(pair('p-private', '99999999', workspace='private'))
        self.link(A, sends=[f'p-{A}'], dispatches=[f'p-{A}'])
        self.link(B, sends=[f'p-{B}'])
        self.link(C, online=False)
        tasks.announce_dispatching(C, 'its own name', True, workspace='default', roles={'work', 'mend'}, decides=True)
        found = self.found()
        self.assertEqual({key: device['state'] for key, device in found.items()},
                         {A: 'ready', B: 'refused', C: 'offline', D: 'one_way', E: 'paused'})
        self.assertIsNone(found[A]['why'])
        self.assertIn('turn on Let Homebox control this Dispatcher', found[B]['why'])
        self.assertIn('Start Istaryo on host-c', found[C]['why'])
        self.assertIn('in both directions', found[D]['why'])
        self.assertIn('Resume it on the Devices page', found[E]['why'])
        # What an offline device last said, from the Board.
        self.assertEqual((found[C]['name'], found[C]['roles'], found[C]['mend_decides'], found[C]['keep']),
                         ('host-c', ['work', 'mend'], True, False))
        self.assertEqual(found[A]['roles'], [])
        self.assertEqual(set(self.found('private')), {'99999999'})

    def test_a_pairing_paused_there_or_a_grant_of_another_workspace_gives_nothing(self):
        config.register_workspace('private')
        sync_pairs.save(pair('p1', A))
        sync_pairs.save(pair('p2', A, workspace='private'))
        self.link(A, sends=['p1', 'p2'], dispatches=['p2'])
        self.assertEqual((self.found()[A]['state'], self.found('private')[A]['state']), ('refused', 'ready'))
        self.link(A, sends=['p2'], dispatches=['p1', 'p2'])
        self.assertEqual(self.found()[A]['state'], 'paused')

    def test_one_that_cannot_be_asked_is_not_asked(self):
        sync_pairs.save(pair('p1', B))
        with patch.object(live_link, 'call') as call:
            with self.assertRaises(remote_dispatch.NotNow) as refused:
                remote_dispatch.ask(B, 'default', {'roles': ['work']})
            self.assertEqual((refused.exception.state, str(refused.exception)), ('offline', self.found()[B]['why']))
            with self.assertRaises(LookupError):
                remote_dispatch.ask(A, 'default')
            self.link(B, sends=['p1'], dispatches=['p1'])
            with patch.dict(os.environ, IMPRINT_DISPATCH_RUN='run1'), self.assertRaises(PermissionError):
                remote_dispatch.ask(B, 'default')
            call.assert_not_called()

    def test_no_answer_to_a_change_leaves_open_whether_it_was_made(self):
        sync_pairs.save(pair('p1', B))
        self.link(B, sends=['p1'], dispatches=['p1'])
        for silence in (LinkError('host-b did not answer in time'), TimeoutError()):
            with self.subTest(silence), patch.object(live_link, 'call', side_effect=silence):
                with self.assertRaisesRegex(LinkError, 'may or may not have been made'):
                    remote_dispatch.ask(B, 'default', {'keep': True})
                with self.assertRaisesRegex(LinkError, r'^host-b did not answer\.$'):
                    remote_dispatch.ask(B, 'default')
        with patch.object(live_link, 'call', side_effect=live_link.Unsent('offline')), \
                self.assertRaisesRegex(remote_dispatch.NotNow, 'is offline'):
            remote_dispatch.ask(B, 'default', {'keep': True})


class LinkOpTests(LinkHarness):
    async def linked(self, **grants):
        """This device with ``grants`` on its pair with device-b, and that device's end of their live link."""
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        # The paired device acts for the person, even when a Dispatched session runs this test.
        for name in ('IMPRINT_DISPATCH_RUN', 'IMPRINT_WORKSPACE'):
            os.environ.pop(name, None)
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        self.enterContext(redirect_stderr(io.StringIO()))
        sync_pairs.save({**pair('p1', B), 'relay': self.endpoint, 'room': 'paired_r', 'secret': SECRET, **grants})
        host = Link(*plans(sync_pairs.pairs(), A)[B], identity(A), report=lambda: {'agents': []})
        self.tasks.append(asyncio.create_task(host.run()))
        other = self.link(B, A)
        self.assertTrue(await until(lambda: host.online and other.online), (host.error, other.error))
        return host, other

    async def test_changes_sent_without_waiting_apply_in_the_order_sent_and_keep_each_others_settings(self):
        _host, other = await self.linked(lets_peer_dispatch=True)
        read, held = config_schema.read_config_for_change, []

        def slow_first():  # the first change reads config.json, and the later ones have time to overtake it
            cfg = read()
            if not held:
                held.append(1)
                time.sleep(0.5)
            return cfg

        with patch.object(config_schema, 'read_config_for_change', slow_first):
            answers = await asyncio.gather(*(other.request('dispatcher', {'pair': 'p1', 'change': change}) for change in (
                {'roles': ['work'], 'limits': {'dispatch.concurrency': 2, 'dispatch.review_rounds': 4}},
                {'roles': ['work', 'mend'], 'limits': {'dispatch.concurrency': 5, 'dispatch.daily_limit': 7}},
                {'roles': ['review'], 'limits': {'dispatch.concurrency': 6}})), other.request('dispatcher', {'pair': 'p1'}))
        self.assertEqual([answer['roles'] for answer in answers],
                         [['work'], ['work', 'mend'], ['review'], ['review']])
        self.assertEqual([answer['limits']['dispatch.concurrency']['value'] for answer in answers], [2, 5, 6, 6])
        last = remote_dispatch.view('default')
        self.assertEqual((last['roles'], *(last['limits'][f'dispatch.{key}']['value']
                                           for key in ('concurrency', 'review_rounds', 'daily_limit'))),
                         (['review'], 6, 4, 7))

    async def test_a_database_error_is_answered_as_a_refusal_with_its_reason(self):
        _host, other = await self.linked(lets_peer_dispatch=True)
        with patch.object(stopgaps, 'note_setting_change', side_effect=sqlite3.OperationalError('database is locked')), \
                self.assertRaisesRegex(Refused, 'nothing was changed: database is locked'):
            await other.request('dispatcher', {'pair': 'p1', 'change': {
                'roles': ['work'], 'limits': {'dispatch.concurrency': 2}}})
        self.assertEqual((store.roles('default'), config_schema.resolve('dispatch.concurrency')[1]), (set(), 'default'))
        with patch.object(remote_dispatch, 'view', side_effect=sqlite3.OperationalError('disk I/O error')), \
                self.assertRaisesRegex(Refused, 'Dispatcher could not be read: disk I/O error'):
            await other.request('dispatcher', {'pair': 'p1'})

    async def test_the_dashboard_asks_a_paired_device_only_with_the_launch_secret(self):
        """GET and PUT /api/tasks/dispatch/devices/<device> on device-b, for this device's Dispatcher."""
        api_module, client_module = await asyncio.to_thread(
            lambda: tuple(map(importlib.import_module, ('imprint.api', 'fastapi.testclient'))))
        host, other = await self.linked(lets_peer_dispatch=True)
        real, asking = sync_pairs.pairs, {**pair('p1', A), 'peer': {'fingerprint': A, 'hostname': 'Homebox'}}
        for item in (patch.dict(live_link._links, {A: other}, clear=True),
                     patch.object(live_link, '_loop', asyncio.get_running_loop()),
                     patch.object(sync_pairs, 'pairs', lambda *, public=False: [asking] if public else real())):
            self.enterContext(item)
        app = api_module.app
        api = client_module.TestClient(app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))
        self.addCleanup(api.close)
        path, secret = f'/api/tasks/dispatch/devices/{A}', {'X-Imprint-Dashboard': app.state.dashboard_secret}

        def ask(change=None, headers=secret):
            return asyncio.to_thread(lambda: api.get(path, headers=headers) if change is None else
                                     api.put(path, headers=headers, json=change))

        for change in (None, {'roles': ['work']}):
            self.assertEqual((await ask(change, headers={})).status_code, 403)
        self.assertEqual(store.roles('default'), set())
        shown = await ask()
        self.assertEqual((shown.status_code, shown.json()['roles']), (200, []), shown.text)
        changed = await ask({'roles': ['work'], 'limits': {'dispatch.concurrency': 2}})
        self.assertEqual((changed.json()['roles'], changed.json()['limits']['dispatch.concurrency']['value']), (['work'], 2))
        self.assertEqual(store.roles('default'), {'work'})
        with patch('imprint.dispatch.clients.detected', return_value=[]):
            listed = await asyncio.to_thread(lambda: api.get('/api/tasks/dispatch').json()['paired'])
        self.assertEqual([(d['name'], d['state'], d['why']) for d in listed], [('Homebox', 'ready', None)])

        bad = await ask({'limits': {'dispatch.concurrency': 99}})
        self.assertEqual((bad.status_code, bad.json()), (409, {'error': 'dispatch.concurrency is a whole number from 0 to 8'}))
        with patch.object(remote_dispatch, 'change', side_effect=lambda *_, **__: time.sleep(1)), \
                patch.object(live_link, 'call', lambda *args: real_call(*args, 0.2)):
            silent = await ask({'roles': []})
        self.assertEqual((silent.status_code, silent.json()['unanswered']), (504, True))
        sync_pairs.set_lets_peer_dispatch('p1', False)  # not yet told to the other device
        refused = await ask({'roles': []})
        self.assertEqual(refused.status_code, 409)
        self.assertIn("control its Dispatcher: switch it on", refused.json()['error'])
        host.set_scope(plans(real(), A)[B][1])
        self.assertTrue(await until(lambda: other.state()['dispatch_workspaces'] == []))
        off = await ask({'roles': []})
        self.assertEqual((off.status_code, off.json()['state']), (503, 'refused'))
        self.assertEqual(store.roles('default'), {'work'})

    async def test_the_switch_is_read_at_each_request_and_reaches_the_pairs_workspace_only(self):
        host, other = await self.linked(lets_peer_answer=True, lets_peer_start=True, lets_peer_automode=True)
        config.register_workspace('private')
        store.set_roles('private', {'review'})
        self.assertEqual(other.state()['dispatch_workspaces'], [])
        for body in ({'pair': 'p1'}, {'pair': 'p1', 'change': {'roles': ['work']}}):
            with self.assertRaisesRegex(LinkError, "doesn't let device-b control its Dispatcher: switch it on"):
                await other.request('dispatcher', body)

        sync_pairs.set_lets_peer_dispatch('p1', True)
        host.set_scope(plans(sync_pairs.pairs(), A)[B][1])
        self.assertTrue(await until(lambda: other.state()['dispatch_workspaces'] == ['default']))
        self.assertEqual((await other.request('dispatcher', {'pair': 'p1'}))['roles'], [])
        changed = await other.request('dispatcher', {'pair': 'p1', 'change': {'roles': ['work', 'mend']}})
        self.assertEqual(changed['roles'], ['work', 'mend'])
        self.assertEqual((store.roles('default'), store.roles('private')), ({'work', 'mend'}, {'review'}))
        with self.assertRaisesRegex(LinkError, 'roles is a list of'):
            await other.request('dispatcher', {'pair': 'p1', 'change': {'roles': ['launch']}})
        for body in ({'pair': 'p2'}, {'pair': 'private'}, {}, {'pair': 'p1', 'change': []}):
            with self.subTest(body), self.assertRaises(LinkError):
                await other.request('dispatcher', body)

        # The link still advertises the switch when this device takes it back.
        sync_pairs.set_lets_peer_dispatch('p1', False)
        with self.assertRaisesRegex(LinkError, "doesn't let"):
            await other.request('dispatcher', {'pair': 'p1', 'change': {'roles': []}})
        self.assertEqual(store.roles('default'), {'work', 'mend'})


if __name__ == '__main__':
    unittest.main()
