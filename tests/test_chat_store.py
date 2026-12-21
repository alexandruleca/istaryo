"""Chat's session list (imprint/chat_store.py)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import chat_store, config


class SessionListTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = patch.object(config, 'get_data_dir', return_value=Path(tmp.name))
        data.start()
        self.addCleanup(data.stop)
        chat_store._close_all()
        self.addCleanup(chat_store._close_all)

    def test_sessions_changed_in_one_clock_tick_list_the_newest_first(self):
        """Windows' clock in Python 3.12 moves in steps of about 15 ms, so two
        chats can share their times; the one made later is still listed first
        (dev CI on 2026-12-21, test_live_link_home)."""
        with patch.object(chat_store.time, 'time', return_value=1_800_000_000.0):
            older = chat_store.create_session('default')
            chat_store.append_message(older, 'user', 'Older question', workspace='default')
            newer = chat_store.create_session('default')
            chat_store.append_message(newer, 'user', 'Newer question', workspace='default')
        self.assertEqual([s['id'] for s in chat_store.list_sessions('default')], [newer, older])

    def test_a_later_change_moves_a_session_to_the_top(self):
        with patch.object(chat_store.time, 'time', return_value=1_800_000_000.0):
            older = chat_store.create_session('default')
            chat_store.append_message(older, 'user', 'Older question', workspace='default')
            newer = chat_store.create_session('default')
            chat_store.append_message(newer, 'user', 'Newer question', workspace='default')
        with patch.object(chat_store.time, 'time', return_value=1_800_000_060.0):
            chat_store.append_message(older, 'user', 'A follow-up', workspace='default')
        self.assertEqual([s['id'] for s in chat_store.list_sessions('default')], [older, newer])


if __name__ == '__main__':
    unittest.main()
