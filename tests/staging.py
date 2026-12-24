"""Where a test puts what a run in Istaryo's sandbox uses."""
import os
import tempfile
import unittest
from pathlib import Path


def outside_tmp() -> str:
    """A folder tests can write that is not in /tmp, which the sandbox gives each
    run empty: /var/tmp, or the temp folder of a session that may not write there
    (a Dispatched one). With neither, the test is skipped and says why."""
    chosen = os.path.realpath(tempfile.gettempdir())
    for folder in ('/var/tmp', chosen):
        if not Path(os.path.realpath(folder)).is_relative_to(os.path.realpath('/tmp')) and os.access(folder, os.W_OK | os.X_OK):
            return folder
    raise unittest.SkipTest(f'the sandbox hides /tmp, /var/tmp cannot be written and TMPDIR is {chosen}: '
                            'set TMPDIR to a writable folder outside /tmp')
