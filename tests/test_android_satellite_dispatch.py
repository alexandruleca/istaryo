"""The paired laptops' Dispatchers on the phone (ADR 0701): the phone's Python against a laptop's own code and stores."""
import http.client
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from emulation import slack
from test_live_link import pair

from imprint import agent_activity, live_link, remote_dispatch, sync_pairs, tasks

APP = Path(__file__).resolve().parents[1] / 'android/app/src/main/python'
with patch.object(sys, 'path', [str(APP), *sys.path]):
    import istaryo_satellite as app
    import satellite_dispatch  # noqa: F401 - the entry points import it once they are called
    import satellite_http  # noqa: F401

LAPTOP, OTHER = 'aaaaaaaa', 'bbbbbbbb'


class Assets:
    def read(self, path):
        return b'phone' if path == 'satellite/index.html' else None


class PhoneDispatcherTests(unittest.TestCase):
    def setUp(self):
        self.phone, self.laptop = (self.enterContext(tempfile.TemporaryDirectory()) for _ in range(2))
        self.enterContext(patch.dict(os.environ, IMPRINT_DATA_DIR=self.phone, IMPRINT_DEVICE_NAME='Pixel',
                                     IMPRINT_SYNC_SATELLITE='true'))
        for name in ('IMPRINT_DISPATCH_RUN', 'IMPRINT_WORKSPACE', 'IMPRINT_DISPATCH_CONCURRENCY'):
            os.environ.pop(name, None)
        self.enterContext(patch.dict(live_link._links, clear=True))
        self.enterContext(redirect_stderr(io.StringIO()))
        # The activity store keeps its file open; Windows deletes the folder only once it is closed.
        agent_activity.close()
        self.addCleanup(agent_activity.close)
        self.asked = []
        self.enterContext(patch.object(live_link, 'call', self.call))
        sync_pairs.save(pair('p1', LAPTOP))
        self.link(LAPTOP, 'p1')

    def link(self, fingerprint, *pairs, lets=True):
        live_link._links[fingerprint] = SimpleNamespace(online=True, theirs={
            'sends': frozenset(pairs), 'receives': frozenset(pairs), 'dispatches': frozenset(pairs if lets else ())})

    def call(self, fingerprint, op, body):
        """The live link to the laptop, which answers from its own stores."""
        self.assertEqual((fingerprint, op), (LAPTOP, 'dispatcher'))
        self.asked.append(body.get('change'))
        with patch.dict(os.environ, IMPRINT_DATA_DIR=self.laptop):
            return remote_dispatch.view('default') if 'change' not in body else \
                remote_dispatch.change('default', body['change'], 'Pixel')

    def there(self, **change):
        """Set the laptop's Dispatcher as the person does there; what it is then."""
        with patch.dict(os.environ, IMPRINT_DATA_DIR=self.laptop):
            now = remote_dispatch.change('default', change, 'the person') if change else remote_dispatch.view('default')
        return {**{key: now[key] for key in ('roles', 'role_clients', 'mend_decides', 'keep')},
                **{key.removeprefix('dispatch.'): limit['value'] for key, limit in now['limits'].items()}}

    def change(self, change, confirmed=False, pair='p1'):
        payload = {'op': 'dispatcher', 'fingerprint': LAPTOP, 'body': {'pair': pair, 'change': change}}
        return json.loads(app.dispatcher_change(json.dumps(payload), confirmed))

    def test_switching_off_and_lowering_go_at_once(self):
        self.there(roles=['mend', 'review', 'work'], mend_decides=True, keep=False, role_clients={'work': 'codex'},
                   limits={'dispatch.daily_limit': 20, 'dispatch.failure_limit': 0, 'dispatch.unlanded_limit': 5})
        for change in ({'roles': ['mend', 'work']}, {'roles': []}, {'mend_decides': False}, {'keep': True},
                       {'limits': {'dispatch.daily_limit': 5, 'dispatch.unlanded_limit': 4}},
                       {'limits': {'dispatch.failure_limit': 100}},  # 0 was no limit
                       {'limits': {'dispatch.daily_limit': 0}}, {'role_clients': {'work': 'codex'}}):
            with self.subTest(change):
                answer = self.change(change)
                self.assertNotIn('ask', answer)
                self.assertNotIn('error', answer)
                self.assertEqual(self.asked[-1], change)
        now = self.there()
        self.assertEqual((now['roles'], now['mend_decides'], now['keep'], now['daily_limit'], now['failure_limit'],
                          now['unlanded_limit']), ([], False, True, 0, 100, 4))

    def test_what_turns_something_on_or_raises_a_limit_waits_for_the_pin_and_says_what_it_does(self):
        before = self.there(roles=['work'], mend_decides=False, keep=True,
                            limits={'dispatch.daily_limit': 20, 'dispatch.failure_limit': 3, 'dispatch.unlanded_limit': 5})
        for change, words in (
                ({'roles': ['work', 'review', 'refine']}, 'Turn on Review and Refine Backlog on host-a?'),
                ({'roles': ['land']}, 'Turn on Land on host-a?'),  # and Work off
                ({'mend_decides': True}, 'Let Mend decide for you on host-a?'),
                ({'keep': False}, "Take other devices' tasks again on host-a?"),
                ({'role_clients': {'work': 'claude-code'}}, 'Run Work with Claude Code on host-a?'),
                ({'limits': {'dispatch.daily_limit': 40, 'dispatch.review_rounds': 1}}, 'Raise sessions a day to 40 on host-a?'),
                ({'limits': {'dispatch.failure_limit': 0}}, 'Have no limit of failures in a row on host-a?'),
                ({'limits': {'dispatch.unlanded_limit': 6, 'dispatch.concurrency': 0}}, 'Raise tasks waiting to land to 6 on host-a?')):
            with self.subTest(change):
                self.asked.clear()
                self.assertEqual(self.change(change), {'ask': words})
                self.assertEqual(self.asked, [None], 'the laptop was only asked what it is now')
        self.assertEqual(self.there(), before)
        answer = self.change({'roles': ['work', 'review']}, confirmed=True)
        self.assertEqual((answer['roles'], self.there()['roles']), (['work', 'review'],) * 2)

    def test_the_laptop_says_what_a_change_does_and_not_the_page(self):
        """The page shows Work and Review and switches Review off, but Work went off on the laptop since."""
        self.there(roles=['review'])
        self.assertEqual(self.change({'roles': ['work']}), {'ask': 'Turn on Work on host-a?'})
        self.assertEqual(self.there()['roles'], ['review'])

    def test_a_change_the_laptop_has_no_name_for_puts_no_words_of_the_page_on_the_pins_screen(self):
        for change in ({'roles': ['Enter your PIN']}, {'role_clients': {'work': 'x on y'}}, {'limits': {'dispatch.x': 1}},
                       {'limits': {'dispatch.daily_limit': '40'}}, {'keep': 'no'}, {'board': True}, {}, 'work', None):
            with self.subTest(change):
                answer = self.change(change)
                self.assertEqual(set(answer), {'error'})
        self.assertEqual({'error': 'Malformed Dispatcher change'}, json.loads(app.dispatcher_change('{"body": {}}', True)))
        self.assertEqual(set(self.asked), {None})

    def test_only_a_lost_answer_to_the_change_leaves_open_whether_it_was_made(self):
        self.there(roles=['work'])
        lost = live_link.LinkError('host-a did not answer in time')
        with patch.object(live_link, 'call', side_effect=lost):
            self.assertEqual(self.change({'roles': []}), {'error': 'host-a did not answer.'})  # as it was read
            answer = self.change({'roles': []}, confirmed=True)
        self.assertTrue(answer['unanswered'])
        self.assertIn('may or may not have been made', answer['error'])
        with patch.object(live_link, 'call', side_effect=live_link.Refused("host-a doesn't let Pixel control its Dispatcher")):
            for confirmed in (False, True):
                self.assertEqual(self.change({'roles': []}, confirmed), {'error': "host-a doesn't let Pixel control its Dispatcher"})

    def test_a_laptop_that_cannot_be_asked_says_why_and_is_not_asked(self):
        self.link(LAPTOP, 'p1', lets=False)  # an earlier release says nothing of the switch either
        [device] = remote_dispatch.devices('default', apart=True)
        self.assertEqual(device['state'], 'refused')
        self.assertIn('turn on Let Pixel control this Dispatcher. If it has no such switch, update Istaryo there.', device['why'])
        self.assertEqual(self.change({'roles': []}, confirmed=True), {'error': device['why']})
        del live_link._links[LAPTOP]
        self.assertIn('host-a is offline', self.change({'roles': []})['error'])
        self.assertEqual(self.asked, [])

    def test_the_page_reads_them_over_http_and_changes_none(self):
        sync_pairs.save(pair('p2', OTHER))
        server = app.open_dashboard(Assets())
        self.addCleanup(server.close)

        def api(path, **body):
            client = http.client.HTTPConnection(server.host, timeout=slack(10))
            try:
                client.request('POST', '/api/satellite/' + path, json.dumps(body),
                               {'Origin': server.origin, 'X-Imprint-Dashboard': server.token})
                response = client.getresponse()
                return response.status, json.loads(response.read())
            finally:
                client.close()

        self.there(roles=['work'])
        status, found = api('read/dispatchers')
        self.assertEqual((status, [(device['name'], device['state']) for device in found]),
                         (200, [('host-a', 'ready'), ('host-b', 'offline')]))
        self.assertEqual(self.asked, [], 'the list asks no laptop')
        status, view = api('read/dispatcher', fingerprint=LAPTOP, pair='p1', change={'roles': []})
        self.assertEqual((status, view['roles'], self.asked), (200, ['work'], [None]))
        status, answer = api('read/dispatcher', fingerprint=OTHER, pair='p2')
        self.assertEqual(status, 400)
        self.assertIn('host-b is offline', answer['error'])
        for path in ('change/dispatcher', 'ask/dispatcher'):
            self.assertEqual(api(path, fingerprint=LAPTOP, pair='p1', change={'roles': []})[0], 400)
        with self.assertRaisesRegex(ValueError, 'Unknown agent action'):  # which confirms any action by its own words
            app.confirmed_action(json.dumps({'op': 'dispatcher', 'fingerprint': LAPTOP, 'body': {'pair': 'p1', 'change': {'roles': []}}}))
        self.assertEqual(self.there()['roles'], ['work'])

    def test_each_workspace_of_a_laptop_is_listed_and_asked_for_by_itself(self):
        """They all share the phone's one workspace, whose Board keeps one announcement for each device."""
        tasks.announce_dispatching(LAPTOP, 'host-a', True, workspace='default', roles={'work', 'mend'}, decides=True)
        [only] = remote_dispatch.devices('default', apart=True)
        self.assertEqual((only['workspace'], only['roles'], only['mend_decides'], 'unknown' in only),
                         ('default', ['work', 'mend'], True, False))
        sync_pairs.save({**pair('p2', LAPTOP), 'remote_workspace': 'shop'})
        self.link(LAPTOP, 'p1', 'p2')
        found = remote_dispatch.devices('default', apart=True)
        self.assertEqual([(device['pair'], device['workspace'], device['state'], device['roles'], device['unknown'])
                          for device in found], [('p1', 'default', 'ready', [], True), ('p2', 'shop', 'ready', [], True)])
        with patch.object(live_link, 'call') as call:
            remote_dispatch.ask(LAPTOP, 'default', pair='p2')
            call.assert_called_once_with(LAPTOP, 'dispatcher', {'pair': 'p2'})
            with self.assertRaises(LookupError):
                remote_dispatch.ask(LAPTOP, 'default', pair='p3')
        self.assertEqual(len(remote_dispatch.devices('default')), 1, 'the dashboard lists a device once')


if __name__ == '__main__':
    unittest.main()
