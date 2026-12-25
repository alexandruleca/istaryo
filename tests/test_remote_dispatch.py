"""A paired device reads and changes this device's Dispatcher (ADR 0610)."""
import asyncio
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

from emulation import until
from test_live_link import SECRET, A, B, LinkHarness, identity, pair

from imprint import agent_activity, config, config_schema, remote_dispatch, sync_pairs, tasks
from imprint.dispatch import status, store
from imprint.live_link import Link, LinkError, plans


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

    def test_a_dispatched_session_changes_nothing(self):
        with patch.dict(os.environ, IMPRINT_DISPATCH_RUN='run1'), self.assertRaises(PermissionError):
            remote_dispatch.change('default', {'roles': ['work']}, 'Pixel')
        self.assertEqual(store.roles('default'), set())


class LinkOpTests(LinkHarness):
    async def test_the_switch_is_read_at_each_request_and_reaches_the_pairs_workspace_only(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=data))
        # The paired device acts for the person, even when a Dispatched session runs this test.
        for name in ('IMPRINT_DISPATCH_RUN', 'IMPRINT_WORKSPACE'):
            os.environ.pop(name, None)
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        self.enterContext(redirect_stderr(io.StringIO()))
        config.register_workspace('private')
        store.set_roles('private', {'review'})
        sync_pairs.save({**pair('p1', B), 'relay': self.endpoint, 'room': 'paired_r', 'secret': SECRET,
                         'lets_peer_answer': True, 'lets_peer_start': True, 'lets_peer_automode': True})
        host = Link(*plans(sync_pairs.pairs(), A)[B], identity(A), report=lambda: {'agents': []})
        self.tasks.append(asyncio.create_task(host.run()))
        other = self.link(B, A)
        self.assertTrue(await until(lambda: host.online and other.online), (host.error, other.error))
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
