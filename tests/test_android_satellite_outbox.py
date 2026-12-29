"""What the person writes to an agent while its laptop is out of reach (ADR 0669)."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import config, live_link, sync_pairs

APP = Path(__file__).resolve().parents[1] / 'android/app/src/main/python'
with patch.object(sys, 'path', [str(APP), *sys.path]):
    import istaryo_satellite as app
    import satellite_agents, satellite_staged  # noqa: E401, F401 - confirmed_action imports them
    import satellite_outbox as outbox

LAPTOP = 'laptop-fingerprint'
AWAY = live_link.Unsent('Workstation is offline')


class OutboxTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = 1000.0
        self.peer = {'fingerprint': LAPTOP, 'online': False, 'waiting': True, 'since': 0}
        for setting in (patch.object(config, 'get_data_dir', return_value=self.root),
                        patch.dict(os.environ, IMPRINT_SYNC_SATELLITE='true'),
                        patch.object(outbox, '_clock', side_effect=lambda: self.clock),
                        patch.object(outbox, '_loaded', {}), patch.object(outbox, '_confirmed', {}),
                        patch.object(outbox, '_written', {}), patch.object(outbox, '_going', set()),
                        patch.object(live_link, 'peers', side_effect=lambda: [self.peer]),
                        patch.object(sync_pairs, 'pairs', side_effect=lambda **_: self.pairs)):
            setting.start()
            self.addCleanup(setting.stop)
        self.pairs = [{'state': 'active', 'enabled': True, 'peer': {'fingerprint': LAPTOP, 'hostname': 'Workstation'}}]
        calling = patch.object(live_link, 'call', side_effect=AWAY)
        self.call = calling.start()
        self.addCleanup(calling.stop)

    def write(self, text, agent='a1', op='message', pin=60_000, counts=30, **body):
        """``pin``: how long ago the PIN was entered, in ms; ``counts``: for how many minutes one counts."""
        payload = {'op': op, 'fingerprint': LAPTOP, 'body': {'agent': agent, 'text': text, 'waits': {'title': 'Uploads'}, **body}}
        return json.loads(app.confirmed_action(json.dumps(payload), pin, counts * 60_000))

    def back(self, **answer):
        self.peer['online'] = True
        self.call.reset_mock(side_effect=True, return_value=True)
        self.call.configure_mock(**(answer or {'return_value': {'message': {}}}))

    def bodies(self):
        return [call.args[2] for call in self.call.call_args_list]

    def texts(self):
        return [body['text'] for body in self.bodies()]

    def test_with_the_laptop_there_a_message_goes_at_once_and_waits_for_nothing(self):
        self.back(return_value={'message': {'id': 'm'}})
        self.assertEqual(self.write('go on'), {'message': {'id': 'm'}})
        [body] = self.bodies()
        self.assertEqual({**body, 'key': ''}, {'agent': 'a1', 'text': 'go on', 'key': '', 'confirmed': {'pin_age': 60.0}})
        self.assertEqual(outbox.waiting(), [])
        self.back(side_effect=live_link.Refused("Workstation doesn't let Tab One answer its agents"))
        self.assertEqual(self.write('go on'), {'error': "Workstation doesn't let Tab One answer its agents"})
        self.assertEqual(outbox.waiting(), [])

    def test_messages_wait_and_go_once_and_in_order_when_the_laptop_is_back(self):
        first = self.write('one')['waiting']
        self.write('two')
        self.write('else', agent='a2', op='prompt')
        self.assertEqual([(item['id'] == first, item['text'], item['title'], item['state'], item['confirmed'])
                          for item in outbox.waiting()],
                         [(True, 'one', 'Uploads', 'waiting', True), (False, 'two', 'Uploads', 'waiting', True),
                          (False, 'else', 'Uploads', 'waiting', True)])
        self.assertEqual(self.call.call_count, 2)   # the second one waits behind the first
        self.call.reset_mock()
        outbox.deliver()
        self.call.assert_not_called()
        self.clock += 300
        self.back()
        outbox.deliver()
        self.assertEqual(self.texts(), ['one', 'two', 'else'])
        self.assertEqual([call.args[1] for call in self.call.call_args_list], ['message', 'message', 'prompt'])
        # The laptop learns how long it waited and that the PIN is as much older.
        self.assertEqual((self.bodies()[0]['waited'], self.bodies()[0]['confirmed']), (300, {'pin_age': 360}))
        self.assertEqual(outbox.waiting(), [])
        outbox.deliver()
        self.assertEqual(self.call.call_count, 3)

    def test_the_link_drops_as_a_message_goes_and_it_is_sent_again_under_the_same_key(self):
        self.peer['online'] = True
        self.call.side_effect = live_link.LinkError('The link with Workstation closed')
        self.write('one')
        outbox.deliver()
        self.back()
        outbox.deliver()
        keys = {body['key'] for body in self.bodies()} | {outbox.waiting()[0]['id'] if outbox.waiting() else self.bodies()[0]['key']}
        self.assertEqual((len(keys), self.texts(), outbox.waiting()), (1, ['one'], []))

    def test_an_earlier_laptop_is_not_sent_the_same_message_twice_nor_an_old_confirmation(self):
        self.peer['waiting'] = False
        self.write('never left')
        self.peer['online'] = True
        self.call.side_effect = TimeoutError()
        self.write('may have arrived', agent='a2')
        self.back()
        outbox.deliver()
        self.assertEqual(self.texts(), ['never left'])
        self.assertFalse(self.bodies()[0].keys() & {'confirmed', 'waited'})
        [left] = outbox.waiting()
        self.assertEqual((left['text'], left['state']), ('may have arrived', 'unsure'))

    def test_an_earlier_laptop_reads_in_the_text_that_it_waited(self):
        self.peer['waiting'] = False
        self.write('yes, do it')
        self.write('soon', agent='a2')
        self.clock += 20 * 3600
        self.back()
        outbox.deliver()
        first, _ = self.texts()
        self.assertRegex(first, r'^\[Istaryo: the person wrote this in Ranyar on ".+" at .+ it answers nothing you asked .+\]\nyes, do it$')
        self.assertFalse(self.bodies()[0].keys() & {'confirmed', 'waited'})

    def test_a_message_that_waits_is_covered_for_as_long_as_the_person_lets_a_pin_count(self):
        """ADR 0693: a shorter time ends it sooner, a longer one never later than the laptop takes."""
        for counts, age, covered in ((5, 299, True), (5, 301, False), (30, 1799, True), (30, 1801, False),
                                     (240, 1799, True), (240, 1801, False)):
            with self.subTest(counts=counts, age=age):
                self.peer['online'], self.call.side_effect = False, AWAY
                waiting = self.write('yes', pin=1000, counts=counts)['waiting']
                self.clock += age - 1
                self.assertEqual([item['confirmed'] for item in outbox.waiting()], [covered])
                self.back()
                outbox.deliver()
                [body] = self.bodies()
                self.assertEqual((body['key'], 'confirmed' in body), (waiting, covered))

    def test_a_pin_asked_every_time_covers_what_goes_at_once_and_nothing_that_waits(self):
        self.back()
        self.write('yes', pin=0, counts=0)
        self.clock += 0.5
        self.assertEqual(self.bodies()[0]['confirmed'], {'pin_age': 0})
        self.peer['online'], self.call.side_effect = False, AWAY
        self.write('yes', pin=0, counts=0)
        self.clock += 0.5
        self.assertEqual([item['confirmed'] for item in outbox.waiting()], [False])

    def test_a_shorter_time_reaches_the_messages_that_wait_and_a_longer_one_revives_none(self):
        self.write('yes', counts=60)
        self.clock += 300
        self.assertTrue(outbox.waiting()[0]['confirmed'])
        app.pin_counts(5 * 60_000)
        self.assertFalse(outbox.waiting()[0]['confirmed'])
        app.pin_counts(240 * 60_000)
        self.assertFalse(outbox.waiting()[0]['confirmed'])

    def test_a_pin_too_old_for_the_laptop_sends_an_ordinary_message(self):
        """The laptop takes a PIN of half an hour at most for the person's own words (ADR 0629), and Ranyar claims no more."""
        self.back(return_value={'message': {'id': 'm'}})
        for op in ('message', 'prompt'):
            for body in ({}, {'waits': None}):   # by the outbox, and past it, as with files
                with self.subTest(op=op, body=body):
                    self.call.reset_mock()
                    self.assertEqual(self.write('go on', op=op, pin=30 * 60_000 + 1, counts=240, **body), {'message': {'id': 'm'}})
                    [sent] = self.bodies()
                    self.assertEqual((sent['text'], 'confirmed' in sent), ('go on', False))
                    self.assertEqual(outbox.waiting(), [])
                    self.write('go on', op=op, pin=30 * 60_000, counts=240, **body)
                    self.assertEqual(self.bodies()[1]['confirmed'], {'pin_age': 1800})

    def test_a_refusal_holds_back_what_follows_until_the_person_takes_it_back(self):
        first = self.write('one')['waiting']
        self.write('two')
        self.back(side_effect=live_link.Refused("That agent's session has ended on this device"))
        outbox.deliver()
        outbox.deliver()
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual([(item['state'], item['error']) for item in outbox.waiting()],
                         [('refused', "That agent's session has ended on this device"), ('waiting', None)])
        self.assertEqual(outbox.take_back(first), {'taken': True})
        self.assertEqual(outbox.take_back(first), {'taken': False})
        self.back()
        outbox.deliver()
        self.assertEqual(self.texts(), ['two'])

    def test_a_laptop_that_is_just_back_has_a_minute_to_find_its_sessions(self):
        self.write('one')
        self.back(side_effect=live_link.Refused(live_link.NOT_SHARED))
        with patch.object(outbox.time, 'time', return_value=outbox.time.time()) as now:
            self.peer['since'] = now.return_value - 5
            outbox.deliver()
            self.assertEqual(outbox.waiting()[0]['state'], 'waiting')
            self.peer['since'] -= 60
            outbox.deliver()
        self.assertEqual(outbox.waiting()[0]['state'], 'refused')

    def test_the_pin_counts_for_half_an_hour_and_never_after_a_restart(self):
        self.write('one', pin=29 * 60_000)
        self.write('two', pin=0)
        self.clock += 120
        self.assertEqual([item['confirmed'] for item in outbox.waiting()], [False, True])
        self.back()
        outbox._loaded.clear(), outbox._confirmed.clear(), outbox._written.clear()
        self.assertNotIn('pin', (self.root / outbox.OUTBOX).read_text(encoding='utf-8'))
        self.assertEqual([item['text'] for item in outbox.waiting()], ['one', 'two'])
        outbox.deliver()
        self.assertEqual(self.texts(), ['one', 'two'])
        self.assertFalse(any('confirmed' in body for body in self.bodies()))
        self.assertTrue(all(0 <= body['waited'] < 60 for body in self.bodies()))   # by the clock on the wall

    def test_a_message_on_its_way_when_the_process_ended_may_have_arrived(self):
        self.write('one')
        kept = json.loads((self.root / outbox.OUTBOX).read_text(encoding='utf-8'))
        (self.root / outbox.OUTBOX).write_text(json.dumps([{**kept[0], 'state': 'sending'}]), encoding='utf-8')
        outbox._loaded.clear()
        self.assertEqual(outbox.waiting()[0]['state'], 'waiting')
        self.peer['waiting'] = False
        self.back()
        outbox.deliver()
        self.assertEqual(outbox.waiting()[0]['state'], 'unsure')

    def test_a_day_old_message_or_one_to_a_device_no_longer_paired_does_not_go(self):
        self.write('old')
        self.clock += outbox.KEEP + 1
        self.back()
        outbox.deliver()
        self.assertEqual(outbox.waiting()[0]['state'], 'old')
        self.write('unpaired', agent='a2')
        self.peer['online'] = False
        self.call.side_effect = AWAY
        self.write('unpaired too', agent='a3')
        self.pairs = []
        self.back()
        outbox.deliver()
        self.assertEqual([item['state'] for item in outbox.waiting()], ['old', 'refused'])
        self.call.assert_not_called()

    def test_what_is_too_long_or_has_files_does_not_wait(self):
        self.assertIn('at most 3600 characters', self.write('x' * 3601)['error'])
        self.assertEqual(self.write('look', staged={'id': 'gone', 'count': 1}).keys(), {'error'})
        self.assertEqual(outbox.waiting(), [])
        self.assertEqual((outbox._confirmed, outbox._written), ({}, {}))
        with patch.object(outbox, 'AT_ONCE', 1):
            self.write('one')
            self.assertIn('wait already', self.write('two')['error'])

    def test_only_a_message_confirmed_by_android_waits(self):
        for op in ('answer', 'stop', 'cancel'):
            self.assertEqual(self.write('yes', op=op), {'error': 'Workstation is offline'})
        self.assertEqual(outbox.waiting(), [])


if __name__ == '__main__':
    unittest.main()
