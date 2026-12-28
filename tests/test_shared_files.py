"""workspace.json and config.json are read by every process of Istaryo while one
of them writes. Windows refuses for a moment to replace a file that is being
read, and to read one that is being replaced: neither may fail a change, nor be
taken for a file without workspaces or settings."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import config, config_schema, text_files


class SharedFileTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        environment = patch.dict(os.environ, {'IMPRINT_DATA_DIR': str(self.data), 'IMPRINT_WORKSPACE': ''})
        environment.start()
        self.addCleanup(environment.stop)
        stopgaps = patch('imprint.dispatch.stopgaps.refuse_dispatched')
        stopgaps.start()
        self.addCleanup(stopgaps.stop)
        config_schema._reported.clear()
        config.register_workspace('forge')
        self.workspaces = self.data / 'workspace.json'

    def known(self):
        return json.loads(self.workspaces.read_text(encoding='utf-8'))['known']

    def refusing(self, times, error, name):
        """``name`` of text_files.os or text_files itself fails ``times`` times, as Windows does."""
        owner = text_files.os if name == 'replace' else text_files
        real, left = getattr(owner, name), [times]

        def answer(*args, **kwargs):
            if left[0]:
                left[0] -= 1
                raise error
            return real(*args, **kwargs)
        return patch.object(owner, name, side_effect=answer)

    def test_a_change_waits_for_the_reader_that_holds_the_file(self):
        with self.refusing(3, PermissionError(13, 'Access is denied'), 'replace') as replaced:
            config.switch_workspace('forge')
        self.assertEqual(replaced.call_count, 4)
        self.assertEqual(config.get_active_workspace(), 'forge')
        with self.refusing(3, PermissionError(13, 'Access is denied'), 'replace'):
            config_schema.set_value('chunker.overlap', '300')
        self.assertEqual(config_schema.resolve('chunker.overlap'), (300, 'config'))
        self.assertEqual([p.name for p in self.data.glob('*.tmp')], [])

    def test_a_reader_that_never_lets_go_fails_the_change_and_leaves_the_file(self):
        with patch.object(text_files, 'REPLACE_SECONDS', 0.05), \
                self.refusing(10_000, PermissionError(13, 'Access is denied'), 'replace'):
            with self.assertRaises(PermissionError):
                config.switch_workspace('anvil')
        self.assertEqual(self.known(), ['default', 'forge'])
        self.assertEqual([p.name for p in self.data.glob('*.tmp')], [])

    def test_a_read_while_the_file_is_replaced_still_finds_what_it_holds(self):
        config_schema.set_value('chunker.overlap', '300')
        for error in (PermissionError(13, 'Permission denied'), FileNotFoundError(2, 'No such file')):
            with self.subTest(type(error).__name__), patch.object(text_files, 'WINDOWS', True):
                with self.refusing(2, error, 'read_text'):
                    self.assertIn('forge', config.get_known_workspaces())
                with self.refusing(2, error, 'read_text'):
                    config.register_workspace(f'added-{error.errno}')
                self.assertIn('forge', self.known())
                with self.refusing(2, error, 'read_text'):
                    self.assertEqual(config_schema.resolve('chunker.overlap'), (300, 'config'))
        self.assertEqual(self.known(), ['default', 'forge', 'added-13', 'added-2'])

    def test_a_workspace_list_that_cannot_be_read_is_never_overwritten(self):
        for text in ('{"active": "forge", "known": ["default", "for', '["default", "forge"]', ''):
            self.workspaces.write_text(text, encoding='utf-8')
            for change in (lambda: config.switch_workspace('anvil'), lambda: config.register_workspace('anvil'),
                           lambda: config.remove_workspace('forge')):
                with self.subTest(text), self.assertRaisesRegex(ValueError, 'workspace.json'):
                    change()
            self.assertEqual(self.workspaces.read_text(encoding='utf-8'), text)
            self.assertEqual(config.get_known_workspaces(), ['default'])  # reading goes on
        self.workspaces.unlink()  # the way out the message names
        config.switch_workspace('forge')
        self.assertEqual((config.get_active_workspace(), self.known()), ('forge', ['default', 'forge']))

    def test_the_dashboard_says_why_a_workspace_was_not_changed(self):
        from fastapi.testclient import TestClient
        from imprint import api
        self.workspaces.write_text('{"active"', encoding='utf-8')
        client = TestClient(api.app, base_url='http://127.0.0.1:8420', client=('127.0.0.1', 1234))
        for path in ('switch', 'create'):
            answer = client.post(f'/api/workspace/{path}', json={'workspace': 'anvil'})
            self.assertEqual(answer.status_code, 409, answer.text)
            self.assertIn('workspace.json', answer.json()['error'])
        self.assertEqual(self.workspaces.read_text(encoding='utf-8'), '{"active"')

    def test_no_workspace_is_lost_while_others_read_the_list(self):
        """The race itself, which Windows loses without the waits."""
        stop, wrong = threading.Event(), []

        def read():
            while not stop.is_set():
                if 'forge' not in config.get_known_workspaces():
                    wrong.append('forge was missing')
        readers = [threading.Thread(target=read) for _ in range(2)]
        for reader in readers:
            reader.start()
        try:
            for number in range(40):
                config.register_workspace(f'w{number}')
        finally:
            stop.set()
            for reader in readers:
                reader.join()
        self.assertEqual(wrong, [])
        self.assertEqual(self.known(), ['default', 'forge', *(f'w{n}' for n in range(40))])


if __name__ == '__main__':
    unittest.main()
