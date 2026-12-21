"""Every command writes UTF-8 wherever its output goes (T-svbq0, T-4tp10).

Windows gives output redirected to a file or pipe its ANSI code page, which
has no arrows, dashes or box drawing and cannot spell many people's names
or paths. Each ``imprint/cli_*.py`` main therefore starts with
``text_files.utf8_output()``.
"""
import ast
import io
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from imprint import cli_migrate, cli_restore

IMPRINT = Path(__file__).resolve().parent.parent / 'imprint'


def redirected() -> list[io.TextIOWrapper]:
    """stdout and stderr as Windows gives them to output sent to a file or pipe."""
    return [io.TextIOWrapper(io.BytesIO(), encoding='cp1252') for _ in range(2)]


def written(stream: io.TextIOWrapper) -> str:
    stream.flush()
    return stream.buffer.getvalue().decode('utf-8')


class EveryCommandTests(unittest.TestCase):
    def test_each_command_main_starts_with_the_shared_helper(self):
        commands = sorted(IMPRINT.glob('cli_*.py'))
        self.assertGreater(len(commands), 10)
        for path in commands:
            with self.subTest(path.name):
                tree = ast.parse(path.read_text(encoding='utf-8'))
                main = next((node for node in tree.body
                             if isinstance(node, ast.FunctionDef) and node.name == 'main'), None)
                self.assertIsNotNone(main, f'{path.name} has no main')
                body = main.body[1:] if ast.get_docstring(main) is not None else main.body
                self.assertEqual(ast.unparse(body[0]), 'text_files.utf8_output()')

    def test_no_command_keeps_its_own_stream_reconfigure(self):
        for path in sorted(IMPRINT.glob('cli_*.py')):
            with self.subTest(path.name):
                self.assertNotIn('reconfigure(', path.read_text(encoding='utf-8'))


class RedirectedOutputTests(unittest.TestCase):
    def test_migrate_writes_its_arrow_and_names_when_redirected(self):
        out, err = redirected()
        argv = ['istaryo migrate', '--from', 'Ştefan', '--to', 'archive', '--project', 'Grădină']
        with patch('sys.argv', argv), patch('sys.stdout', out), patch('sys.stderr', err), \
                patch.object(cli_migrate, 'migrate') as migrate:
            cli_migrate.main()
        migrate.assert_called_once()
        self.assertIn('Moving project=Grădină: Ştefan → archive', written(err))

    def test_restore_writes_unicode_paths_when_redirected(self):
        out, err = redirected()
        result = {'workspace': 'personal', 'applied': False, 'destination': '/home/şerban/restored',
                  'entries': [{'status': 'write', 'path': 'notes/Ştefan — plan.md', 'detail': '',
                               'quality': 'exact'}],
                  'counts': Counter({'write': 1, 'quality:exact': 1}), 'errors': 0}
        with patch('sys.stdout', out), patch('sys.stderr', err), \
                patch.object(cli_restore, '_workspace', return_value=('personal', '--workspace')), \
                patch.object(cli_restore, 'restore', return_value=result):
            code = cli_restore.main(['--project', 'Grădină', '--to', '/home/şerban/restored'])
        self.assertEqual(code, 0)
        printed = written(out)
        self.assertIn('Restoring project Grădină from its snapshots (preview)', printed)
        self.assertIn('would write  notes/Ştefan — plan.md', printed)
        self.assertIn('to /home/şerban/restored.', printed)


if __name__ == '__main__':
    unittest.main()
