"""Ranyar's APK leaves out Python that nothing on the phone can reach (ADR 0707)."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, 'path', [str(ROOT / 'scripts'), *sys.path]):
    import android_python

BLOCKED = '''
import sys
out = set(sys.argv[2].split(','))
class Blocked:
    def find_spec(self, name, path=None, target=None):
        if name in out:
            raise ModuleNotFoundError(f'{name} is not in the APK', name=name)
sys.meta_path.insert(0, Blocked())
sys.path.insert(0, sys.argv[1])
for name in sys.argv[3].split(','):
    __import__(name)
'''


class LeftOutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paths, cls.patterns = android_python.modules(), android_python.left_out()
        cls.trace = android_python.Trace()
        cls.out = android_python.matching(cls.paths, cls.patterns)

    def test_the_phone_reaches_no_module_that_is_left_out(self):
        for name in self.out:
            with self.subTest(module=name):
                if (name, '') in self.trace.reached:
                    self.fail(f'Ranyar can reach {name}: {self.trace.path(name)}. Take it out of '
                              f'{android_python.LEFT_OUT.as_posix()}, or keep the phone from that import.')

    def test_every_line_names_a_module_and_every_group_a_reason(self):
        for pattern, reason in self.patterns.items():
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, self.out.values(), 'no such module')
                self.assertTrue(reason)

    def test_the_build_reads_the_same_file(self):
        build = (ROOT / 'android/app/build.gradle.kts').read_text(encoding='utf-8')
        self.assertIn(f'rootProject.file("{android_python.LEFT_OUT.name}")', build)
        self.assertIn('exclude(leftOut)', build)

    def test_the_app_loads_without_them(self):
        app = sorted(path.stem for path in (ROOT / android_python.APP).glob('*.py'))
        with tempfile.TemporaryDirectory() as data:
            done = subprocess.run([sys.executable, '-c', BLOCKED, str(ROOT / android_python.APP), ','.join(self.out), ','.join(app)],
                                  cwd=ROOT, env={**os.environ, 'PYTHONPATH': str(ROOT), 'IMPRINT_DATA_DIR': data}, capture_output=True, text=True,
                                  encoding='utf-8', timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)


class TraceTests(unittest.TestCase):
    """The trace on a package of a few lines."""

    def trace(self, app, **modules):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        files = {android_python.APP / 'phone.py': app, Path('imprint/__init__.py'): '',
                 **{Path('imprint') / f'{name}.py': text for name, text in modules.items()}}
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, encoding='utf-8')
        trace = android_python.Trace(root)
        return trace, {name for name, attribute in trace.reached if not attribute} - {'phone', 'imprint'}

    def test_an_import_inside_a_function_counts_once_the_function_is_named(self):
        shared = 'def asked():\n    from . import wanted\n\ndef other():\n    from . import unwanted\n'
        trace, reached = self.trace('def start():\n    from imprint import shared\n    shared.asked()\n',
                                    shared=shared, wanted='', unwanted='')
        self.assertEqual(reached, {'imprint.shared', 'imprint.wanted'})
        self.assertEqual(trace.path('imprint.wanted'), 'phone.start -> imprint.shared.asked -> imprint.wanted')

    def test_ways_to_reach_a_function_without_calling_it(self):
        lazy = 'def far():\n    import imprint.wanted\n'
        for how, app, shared in (
                ('in a table', 'from imprint import shared\nshared.TABLE\n', lazy + "TABLE = {'x': far}\n"),
                ('by a decorator', 'from imprint import shared\n', 'def keep(f): return f\n@keep\n' + lazy),
                ('as a method', 'from imprint.shared import Thing\nThing()\n', 'class Thing:\n    def far(self):\n        from .wanted import x\n'),
                ('the module handed on', 'from imprint import shared\nprint(shared)\n', lazy),
                ('under another name', 'from imprint import shared as s\ndef f(): return s.far\n', lazy),
                ('at import', 'from imprint import shared\n', lazy + 'far()\n'),
                ('as a default value', 'from imprint import shared\n', lazy + 'def g(x=far()): pass\n')):
            with self.subTest(how):
                self.assertIn('imprint.wanted', self.trace(app, shared=shared, wanted='x = 1\n')[1])

    def test_a_name_passed_on_by_another_module_leads_to_where_it_is_defined(self):
        _, reached = self.trace('from imprint import front\nfront.far()\n', front='from .back import far\n',
                                back='def far():\n    from .inner import wanted\n', **{'inner/__init__': '', 'inner/wanted': ''})
        self.assertLessEqual({'imprint.back', 'imprint.inner', 'imprint.inner.wanted'}, reached)

    def test_what_only_the_type_checker_imports_does_not_count(self):
        _, reached = self.trace('from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from imprint import unwanted\n', unwanted='')
        self.assertEqual(reached, set())


if __name__ == '__main__':
    unittest.main()
