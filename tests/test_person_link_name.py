"""The person's link name (ADR 0625): what it may be, its code, and the newest one winning between devices."""
import math
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import config, person_link_name as mine, public_link

A, B = 'a' * 8, 'b' * 8


class LinkNameTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(config, 'get_data_dir', side_effect=lambda: self.dir / self.side))
        self.side = 'here'

    def there(self, name, **change):
        """What another device tells of a name chosen there now."""
        self.side = 'there'
        try:
            mine.choose(name)
            return {**mine.told(), **change}
        finally:
            self.side = 'here'

    def test_only_a_plain_name_that_is_not_ours_is_taken(self):
        for name in ('ada', 'ada-lovelace', 'a1', '42', 'x' * public_link.NAME_CHARS):
            self.assertEqual(mine.choose(name)['name'], name)
            self.assertEqual(public_link.named(mine.address_part()), mine.address_part())
        for name in ('a', 'Ada', 'ada ', '-ada', 'ada-', 'ada--l', 'ada_l', 'adă', 'ada/l', 'ada.l', 'x' * (public_link.NAME_CHARS + 1),
                     'istaryo', 'the-istaryo-team', 'ista-ryo', 'quentistaryo', None, 7, ['ada']):
            with self.subTest(name=name), self.assertRaises(ValueError):
                mine.choose(name)
        self.assertEqual(mine.current()['name'], 'x' * public_link.NAME_CHARS)

    def test_the_code_is_drawn_once_and_outlives_the_name(self):
        self.assertEqual((mine.current()['name'], mine.address_part(), mine.told()), ('', '', None))
        self.assertFalse((self.dir / 'here').exists(), 'a look writes nothing')
        first = mine.choose('ada')
        self.assertRegex(first['code'], '^[a-z2-7]{6}$')
        self.assertEqual(mine.address_part(), f"ada-{first['code']}")
        mine.choose('')
        self.assertEqual(mine.address_part(), '')
        self.assertEqual(mine.choose('grace')['code'], first['code'])
        self.side = 'there'
        self.assertNotEqual(mine.choose('grace')['code'], first['code'])

    def test_a_device_without_a_name_follows_the_one_shared_with_it(self):
        told = self.there('ada')
        self.assertTrue(mine.hear(A, told, shared_back=False))
        self.assertEqual(mine.current(), {**told, 'heard_from': A})
        self.assertEqual(mine.told(), told, 'passed on with its own time')
        self.assertFalse(mine.hear(A, told, shared_back=False), 'heard already')
        self.assertTrue(mine.hear(A, self.there('grace'), shared_back=False))
        self.assertTrue(mine.hear(A, self.there(''), shared_back=False))
        self.assertEqual(mine.address_part(), '')

    def test_a_name_set_here_stays_unless_both_devices_share_theirs(self):
        mine.choose('grace')
        later = self.there('ada')
        self.assertFalse(mine.hear(A, later, shared_back=False))
        self.assertEqual(mine.current()['name'], 'grace')
        self.assertTrue(mine.hear(A, later, shared_back=True))
        self.assertEqual(mine.current()['name'], 'ada')
        with patch('time.time', return_value=time.time() - 3600):  # a slow clock still replaces what it heard
            mine.choose('hopper')
        self.assertFalse(mine.hear(A, later, shared_back=True))
        self.assertEqual(mine.current()['name'], 'hopper')

    def test_a_name_removed_here_does_not_come_back_by_itself(self):
        told = self.there('ada')
        mine.hear(A, told, shared_back=False)
        mine.choose('')
        self.assertFalse(mine.hear(A, told, shared_back=False))
        self.assertFalse(mine.hear(B, told, shared_back=True))
        self.assertEqual(mine.address_part(), '')

    def test_only_a_whole_record_is_heard(self):
        good = self.there('ada')
        for value in (None, 'ada', [good], {}, {**good, 'name': 'Ada'}, {**good, 'name': None}, {**good, 'name': 5},
                      {**good, 'name': 'istaryo'}, {**good, 'code': 'ABCDEF'}, {**good, 'code': 'abcde'}, {**good, 'code': 'x-abcdef'},
                      {**good, 'code': None}, *({**good, 'set_at': at} for at in (
                          None, True, 0, -1, '9', math.inf, math.nan, time.time() + 7 * 86400))):
            with self.subTest(value=value):
                self.assertFalse(mine.hear(A, value, shared_back=True))
        self.assertIsNone(mine.told())


if __name__ == '__main__':
    unittest.main()
