"""Paths beyond Windows' MAX_PATH are read through extended-length spellings (ADR 0147)."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import long_paths
from imprint.long_paths import os_path, plain

UNC = '\\\\wsl.localhost\\Ubuntu-26.04\\home\\user\\code\\exampleco\\mobile-apps\\apps\\exampleapp\\components\\' \
      'progress-list\\components\\progress-list-suggest-achievement-item\\components\\' \
      'progress-list-suggest-achievement-item-button\\components\\progress-list-suggest-achievement-item-button-with-icon'


class SpellingTests(unittest.TestCase):
    def test_a_long_wsl_path_gets_the_unc_prefix_and_loses_it_again(self):
        self.assertEqual(len(UNC), 280)
        spelled = os_path(UNC, platform='win32')
        self.assertEqual(spelled, '\\\\?\\UNC\\' + UNC[2:])
        self.assertEqual(plain(spelled), UNC)

    def test_a_long_drive_path_gets_the_verbatim_prefix_normalised(self):
        path = 'C:\\' + '\\'.join(['segment'] * 40) + '\\.\\x.py'
        spelled = os_path(path.replace('\\', '/'), platform='win32')
        self.assertTrue(spelled.startswith('\\\\?\\C:\\segment\\'))
        self.assertNotIn('/', spelled)
        self.assertNotIn('\\.\\', spelled[4:])
        self.assertEqual(plain(spelled), 'C:\\' + '\\'.join(['segment'] * 40) + '\\x.py')

    def test_short_paths_prefixed_paths_and_other_platforms_are_unchanged(self):
        short = '\\\\wsl.localhost\\Ubuntu\\home\\a.py'
        self.assertEqual(os_path(short, platform='win32'), short)
        verbatim = '\\\\?\\UNC\\' + UNC[2:]
        self.assertEqual(os_path(verbatim, platform='win32'), verbatim)
        posix = '/home/' + 'a' * 300
        self.assertEqual(os_path(posix, platform='linux'), posix)
        self.assertEqual(os_path(Path(posix), platform='darwin'), str(Path(posix)))
        self.assertEqual(plain(posix), posix)


class _Mapped:
    """Stands in for Windows: the usual spelling under ``logical`` cannot be
    opened, only its spelling under ``real`` can, as a long path is only
    reachable through its \\\\?\\ form."""

    def __init__(self, logical, real):
        self.logical, self.real = logical, real

    def os_path(self, path, **_):
        text = os.path.normpath(os.fspath(path))
        return self.real + text[len(self.logical):] if text.startswith(self.logical) else text

    def plain(self, path):
        text = os.path.normpath(os.fspath(path))
        return self.logical + text[len(self.real):] if text.startswith(self.real) else text


class ReadingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.real = os.path.realpath(directory.name)
        # Spelled as this platform's Path spells it: \\unreachable-… on Windows.
        self.logical = os.path.normpath('/unreachable-' + os.urandom(4).hex())
        self.mapped = _Mapped(self.logical, self.real)
        os.makedirs(os.path.join(self.real, 'deep', 'er'))
        Path(self.real, 'deep', 'er', 'app.py').write_text('x = 1\n')
        for target, name in ((long_paths, 'os_path'), (long_paths, 'plain')):
            patcher = patch.object(target, name, getattr(self.mapped, name))
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_scan_lists_through_the_long_spelling_and_returns_the_usual_one(self):
        from imprint import cli_index
        with patch.object(cli_index, 'os_path', self.mapped.os_path):
            files = cli_index.scan_dir(self.logical)
        self.assertEqual(files, [('deep/er/app.py', os.path.join(self.logical, 'deep', 'er', 'app.py'))])

    def test_fingerprint_reads_through_the_long_spelling_and_records_the_usual_one(self):
        from imprint import source_state
        path = os.path.join(self.logical, 'deep', 'er', 'app.py')
        with patch.object(source_state, 'os_path', self.mapped.os_path):
            state = source_state.fingerprint(path)
            self.assertEqual(state['source_path'], path)
            self.assertEqual(source_state.missing_sources({'kept': state}, [self.logical]), [])
            os.remove(os.path.join(self.real, 'deep', 'er', 'app.py'))
            self.assertEqual(source_state.missing_sources({'gone': state}, [self.logical]), ['gone'])


class ConversationTests(unittest.TestCase):
    """Real files, on every platform. The project folder alone is beyond
    MAX_PATH, so Windows neither lists it nor opens what it holds by its usual
    spelling. Claude Code names it after the session's whole directory."""

    def setUp(self):
        base = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, '\\\\?\\' + base if sys.platform == 'win32' else base)
        patcher = patch.dict(os.environ, {'IMPRINT_DATA_DIR': os.path.join(base, 'data')})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.home = Path(base, '.claude')
        self.cwd = os.path.join(base, 'work')
        os.makedirs(self.cwd)
        self.folder = self.home / 'projects' / ('C--' + 'scratch-' * 30)
        self.transcript = self.folder / 'b4adca54-e471-4da5-b173-ee883f142f0c.jsonl'
        self.assertGreater(len(str(self.folder)), 260)
        self.said = 'We decided to keep the desk mat because the root cause was the glare. ' * 5
        self.write(self.transcript, '\n'.join(json.dumps(record) for record in (
            {'type': 'user', 'cwd': self.cwd, 'message': {'role': 'user', 'content': 'Which mat?'}},
            {'type': 'assistant', 'cwd': self.cwd, 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': self.said}]}})) + '\n')

    def write(self, path, text):
        os.makedirs(os_path(path.parent), exist_ok=True)
        Path(os_path(path)).write_text(text, encoding='utf-8')

    def learn(self):
        from imprint import cli_conversations, vectorstore
        shown, read = io.StringIO(), []
        with patch.object(vectorstore, 'get_source_mtimes', return_value={}), patch('imprint.tag_backlog.report'), \
             patch.object(cli_conversations, 'index_transcript', side_effect=lambda path, **_: read.append(path) or (1, 0)), \
             contextlib.redirect_stdout(shown):
            code = cli_conversations.learn([('claude-code', str(self.home))])
        return code, read, shown.getvalue()

    def test_a_conversation_is_found_and_learned_under_its_usual_path(self):
        from imprint import cli_conversations
        self.assertEqual(cli_conversations.store_transcripts('claude-code', self.home), [self.transcript])
        code, read, shown = self.learn()
        self.assertEqual((code, read), (0, [str(self.transcript)]), shown)
        self.assertNotIn('Not learned', shown)

    def test_its_text_decisions_and_recap_are_read(self):
        from imprint import cli_extract, cli_summarize, conversation_source, vectorstore
        self.assertIn('desk mat', str(conversation_source.prepare(str(self.transcript))))
        self.assertIn('desk mat', cli_summarize._extract_transcript_text(self.transcript, 5000))
        with patch.object(vectorstore, 'store') as store:
            cli_extract.extract(str(self.transcript), 'desk')
        self.assertTrue(store.called)

    def test_the_memory_files_beside_it_are_learned(self):
        from imprint import cli_conversations, vectorstore
        note = self.folder / 'memory' / 'mat.md'
        self.write(note, 'The mat is green.')
        with patch.object(vectorstore, 'store') as store:
            self.assertEqual(cli_conversations.learn_auto_memory(self.home), 1)
        self.assertEqual(store.call_args.kwargs['source_path'], str(note))

    def test_a_conversation_that_cannot_be_opened_is_named(self):
        from imprint import cli_conversations
        gone = self.home / 'projects' / 'C--x' / 'gone.jsonl'
        with patch.object(cli_conversations, 'store_transcripts', return_value=[gone, self.transcript]):
            code, read, shown = self.learn()
        self.assertEqual((code, read), (0, [str(self.transcript)]))
        self.assertIn(f'Not learned: {gone} (FileNotFoundError', shown)


if __name__ == '__main__':
    unittest.main()
