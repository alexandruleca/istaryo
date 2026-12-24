"""tests/staging.py: where tests of the sandbox put their folders."""
import os
import tempfile
import unittest
from unittest.mock import patch

from staging import outside_tmp


@unittest.skipIf(os.name == 'nt', 'the sandbox with its own /tmp runs on Linux and macOS')
class OutsideTmpTests(unittest.TestCase):
    def chosen(self, temp, *writable):
        with patch.object(tempfile, 'tempdir', temp), patch('os.access', side_effect=lambda path, mode: path in writable):
            return outside_tmp()

    def test_var_tmp_comes_first(self):
        self.assertEqual(self.chosen('/work/run', '/var/tmp', '/work/run'), '/var/tmp')

    def test_a_read_only_var_tmp_leaves_the_sessions_own_temp_folder(self):
        self.assertEqual(self.chosen('/work/run', '/work/run'), '/work/run')

    def test_a_temp_folder_the_sandbox_hides_is_refused_with_the_reason(self):
        with self.assertRaisesRegex(unittest.SkipTest, 'TMPDIR'):
            self.chosen('/tmp/run', '/tmp/run')


if __name__ == '__main__':
    unittest.main()
