"""Publishing the Public link viewer after a release (ADR 0708)."""
import hashlib
import http.server
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


publish = load('viewer_publish_steps', 'viewer/publish.py')
COMMIT, OLDER = 'b' * 40, 'a' * 40


def manifest(release, commit=OLDER, roles=('entry',)):
    return {'release': release, 'commit': commit, 'files': {
        'entry.js': {'roles': list(roles), 'mime': 'text/javascript; charset=utf-8', 'immutable': True, 'size': 1, 'sha256': '0'}}}


def worker(*manifests):
    return ('--part\r\nContent-Type: application/javascript+module\r\n\r\nfunction x() {}\n'
            f'const current = {json.dumps(manifests[0]["release"])};\n'
            f'const releases = {json.dumps({m["release"]: m for m in manifests})};\nrest\r\n--part--')


class InTheRepository(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(ROOT)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ))
        os.environ.pop('GITHUB_OUTPUT', None)
        self.enterContext(patch('builtins.print'))


class PlanTests(InTheRepository):
    def plan(self, *held, changed=True, force=False):
        outputs = {}
        with patch.object(publish.Cloudflare, 'call', return_value=worker(*held).encode()), \
                patch.object(publish, 'changed', return_value=changed), \
                patch.object(publish, 'output', side_effect=outputs.update):
            publish.plan(publish.Cloudflare('0' * 32, 'token'), COMMIT, self.folder, force)
        return outputs, [json.loads(path.read_bytes())['release'] for path in sorted(self.folder.glob('*.json'))]

    def test_a_changed_viewer_is_published_and_the_live_release_comes_first_among_those_kept(self):
        outputs, kept = self.plan(manifest('v3-live'), manifest('v3-older'), manifest('v2-oldest'))
        self.assertEqual(outputs, {'publish': 'true', 'release': 'v3-' + COMMIT})
        self.assertEqual(kept, ['v3-live', 'v3-older', 'v2-oldest'])

    def test_an_unchanged_viewer_is_left_alone_unless_forced(self):
        self.assertEqual(self.plan(manifest('v3-live'), changed=False)[0]['publish'], 'false')
        self.assertEqual(self.plan(manifest('v3-live'), changed=False, force=True)[0]['publish'], 'true')

    def test_a_release_that_is_live_already_is_not_published_twice(self):
        outputs, kept = self.plan(manifest('v3-' + COMMIT), manifest('v3-older'), force=True)
        self.assertEqual((outputs['publish'], kept), ('false', ['v3-older']))

    def test_only_the_newest_releases_are_kept(self):
        _, kept = self.plan(*[manifest(f'v3-{number}') for number in range(20)])
        self.assertEqual(kept, [f'v3-{number}' for number in range(publish.KEEP)])

    def test_a_worker_deployed_with_wrangler_is_read_too(self):
        live = manifest('v3-live')
        live['files']['entry.js']['size'] = 12000
        text = worker(live, manifest('v3-older'))
        bundled = text.replace('const ', 'var ').replace('12000', '12e3')
        self.assertEqual(json.dumps(publish.parse_worker(bundled)), json.dumps(publish.parse_worker(text)))

    def test_a_worker_that_is_no_viewer_stops_the_plan(self):
        for text in ('nothing', worker(manifest('v3-a')).replace('current = "v3-a"', 'current = "v3-b"')):
            with self.subTest(text[:20]), self.assertRaises(SystemExit):
                publish.parse_worker(text)

    def test_the_worker_the_build_writes_can_be_read_back(self):
        os.chdir(ROOT)
        built = publish.dist()
        with patch.object(built, 'OUT', self.folder / 'out'), patch.object(built, 'Path', wraps=Path):
            kept = self.folder / 'kept.json'
            kept.write_text(json.dumps(manifest('v3-older')), encoding='utf-8')
            before = Path('dist/istaryo-viewer-test-read-back.tar.gz')
            self.addCleanup(before.unlink, missing_ok=True)
            built.build('test-read-back', COMMIT, [kept])
        live, held = publish.parse_worker((self.folder / 'out/worker.mjs').read_text(encoding='utf-8'))
        self.assertEqual((live, [kept['release'] for kept in held], held[0]['commit']),
                         ('test-read-back', ['test-read-back', 'v3-older'], COMMIT))


class ChangedTests(InTheRepository):
    """Against a small repository of its own, with the real list of sources."""

    def setUp(self):
        super().setUp()
        sources = publish.dist().sources()
        self.enterContext(patch.object(publish, 'dist', return_value=type('Dist', (), {'sources': staticmethod(lambda: sources)})))
        os.chdir(self.folder)
        self.addCleanup(os.chdir, ROOT)
        self.git('init', '-q', '-b', 'main')
        self.live = self.commit('viewer/gateway.mjs', 'one')

    def git(self, *args):
        return subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.com', '-c', 'commit.gpgsign=false', *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, path, text):
        file = self.folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding='utf-8')
        self.git('add', path)
        self.git('commit', '-q', '-m', path)
        return self.git('rev-parse', 'HEAD')

    def test_only_the_files_of_a_release_change_the_viewer(self):
        other = self.commit('cmd/share/testdata/viewer.test.mjs', 'a test')
        self.assertFalse(publish.changed(self.live, other))
        for path in ('cmd/share/viewer.js', 'cmd/share/address.mjs', 'viewer/remote/remote.mjs', 'cmd/relay.html', 'viewer/wrangler.toml'):
            with self.subTest(path):
                before = self.git('rev-parse', 'HEAD')
                self.assertTrue(publish.changed(before, self.commit(path, 'changed')))

    def test_an_older_or_unrelated_commit_never_replaces_the_live_viewer(self):
        newer = self.commit('cmd/share/viewer.js', 'two')
        for live, commit in ((newer, self.live), ('c' * 40, newer)):
            with self.subTest(live[:4]), self.assertRaises(SystemExit):
                publish.changed(live, commit)


class DeployTests(InTheRepository):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(publish, 'DIST', self.folder))
        (self.folder / 'worker.mjs').write_bytes(b'the worker')
        self.digest = hashlib.sha256(b'the worker').hexdigest()
        self.calls, self.versions = [], ['old', 'new']
        self.enterContext(patch.object(publish.Cloudflare, 'call', self.answer))
        self.cloudflare = publish.Cloudflare('0' * 32, 'token')

    def answer(self, path, data=None, method='GET', kind=''):
        self.calls.append((method, path, data))
        result = {}
        if path.endswith('/deployments') and method == 'GET':
            result = {'deployments': [{'versions': [{'version_id': self.versions.pop(0), 'percentage': 100}]}]}
        elif path.endswith('/settings'):
            result = {'bindings': [{'name': 'BUCKET_ORIGIN', 'type': 'plain_text', 'text': 'https://files.example.your-objectstorage.com'}]}
        return json.dumps({'success': True, 'result': result}).encode()

    def test_the_tested_worker_replaces_the_one_that_is_live_with_the_settings_of_its_target(self):
        outputs = {}
        with patch.object(publish, 'output', side_effect=outputs.update):
            publish.deploy(self.cloudflare, 'staging', self.digest)
        self.assertEqual(outputs, {'previous': 'old', 'version': 'new'})
        sent = [data for method, path, data in self.calls if (method, path) == ('PUT', 'istaryo-viewer-staging')]
        self.assertEqual(len(sent), 1)
        self.assertIn(b'the worker', sent[0])
        metadata = json.loads(sent[0].split(b'\r\n\r\n')[1].split(b'\r\n')[0])
        self.assertEqual({b['name']: b['text'] for b in metadata['bindings']}, {
            'VIEWER_HOST': 'quentistaryo.com', 'PATH_VIEWER': 'on', 'LEGACY': 'off',
            'BUCKET_ORIGIN': 'https://files.example.your-objectstorage.com'})
        self.assertEqual({call[0] for call in self.calls if 'staging' not in call[1]}, {'GET'})

    def test_another_worker_than_the_tested_one_is_refused_before_any_change(self):
        with self.assertRaises(SystemExit):
            publish.deploy(self.cloudflare, 'production', 'f' * 64)
        self.assertEqual(self.calls, [])

    def test_the_version_to_go_back_to_is_named_even_when_the_upload_fails(self):
        outputs = {}
        with patch.object(publish, 'output', side_effect=outputs.update), \
                patch.object(publish.Cloudflare, 'upload', side_effect=SystemExit('refused')), self.assertRaises(SystemExit):
            publish.deploy(self.cloudflare, 'production', self.digest)
        self.assertEqual(outputs, {'previous': 'old'})

    def test_restore_serves_one_earlier_version(self):
        self.cloudflare.restore('istaryo-viewer', 'old')
        method, path, data = self.calls[0]
        self.assertEqual((method, path, json.loads(data)['versions']),
                         ('POST', 'istaryo-viewer/deployments', [{'version_id': 'old', 'percentage': 100}]))


class LiveCheckTests(InTheRepository):
    want = publish.expected('links.example.com', 'v3-new', [manifest('v3-new'), manifest('v3-old'), manifest('v2-old', roles=['viewer'])])

    def test_it_asks_for_named_and_plain_links_the_kept_files_and_the_refused_names(self):
        self.assertEqual(self.want[f'https://links.example.com/{publish.NAME}/{publish.LINK}'], (200, 'v3-new'))
        self.assertEqual(self.want['https://links.example.com/.imprint/viewer/v3-old/entry.js'], (200, 'v3-old'))
        self.assertEqual(sum(status == 404 for status, _ in self.want.values()), 2)
        self.assertFalse([url for url in self.want if 'v2-old' in url])

    def test_it_asks_under_a_name_cloudflare_lets_through_and_reads_the_release(self):
        seen = []
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.headers['User-Agent'])
                self.send_response({'/': 200, '/moved': 302}.get(self.path, 404))
                self.send_header('X-Viewer-Release', 'v3-new')
                self.send_header('Location', '/')
                self.end_headers()
            def log_message(self, *args):
                pass
        with http.server.HTTPServer(('127.0.0.1', 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            site = f'http://127.0.0.1:{server.server_port}'
            answers = [publish.ask(site + path) for path in ('/', '/moved', '/gone')]
            server.shutdown()
        self.assertEqual(answers, [(200, 'v3-new'), (302, None), (404, None)])
        self.assertEqual(set(seen), {'istaryo-viewer-publish'})

    def settle(self, ask, seconds=.2):
        with patch.object(publish, 'ask', side_effect=ask) as asked:
            publish.settle(self.want, times=3, seconds=seconds, pause=0)
        return asked.call_count

    def test_answers_must_be_right_several_times_in_a_row(self):
        answers = [0]
        def ask(url):
            answers[0] += 1
            return (200, 'v3-old') if answers[0] == len(self.want) + 1 else self.want[url]
        self.assertEqual(self.settle(ask, 30), 5 * len(self.want))

    def test_one_address_that_stays_wrong_or_silent_fails_the_check(self):
        for wrong in ((200, 'v3-old'), (0, 'TimeoutError'), (502, None)):
            with self.subTest(wrong), self.assertRaises(SystemExit):
                self.settle(lambda url: wrong if url.endswith('/remote') else self.want[url])


@unittest.skipIf(sys.platform == 'win32', 'The script runs on the Linux node')
class NodeScriptTests(unittest.TestCase):
    release = 'v3-' + COMMIT

    def setUp(self):
        self.node = load('viewer_publish_node', 'docker/relay-host/viewer-publish.py')
        self.files = {'viewer.html': b'<p>', 'viewer.js': b'1;'}
        self.manifest = {'release': self.release, 'files': {
            'viewer.html': self.about(b'<p>', 'text/html; charset=utf-8', False),
            'viewer.js': self.about(b'1;', 'text/javascript; charset=utf-8', True)}}
        self.enterContext(patch('sys.stderr', io.StringIO()))
        self.enterContext(patch('builtins.print'))

    @staticmethod
    def about(data, mime, immutable):
        return {'mime': mime, 'immutable': immutable, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}

    def tar(self, extra=()):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode='w') as tar:
            for name, data in {**self.files, 'manifest.json': json.dumps(self.manifest).encode()}.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            for info in extra:
                tar.addfile(info)
        return out.getvalue()

    def refused(self, data=None):
        with self.assertRaises(SystemExit) as stopped:
            self.node.unpack(self.tar() if data is None else data, self.release)
        self.assertEqual(stopped.exception.code, 2)

    def test_the_key_answers_one_request(self):
        self.assertEqual(self.node.requested('publish ' + self.release), self.release)
        for command in ('', 'publish', 'publish v3-abc', f'publish {self.release} x', f'publish {self.release}\n', f'publish {self.release};id',
                        'publish ../' + self.release, 'deploy v1.0.0', 'sh', f'PUBLISH {self.release}'):
            with self.subTest(command), self.assertRaises(SystemExit) as stopped:
                self.node.requested(command)
            self.assertEqual(stopped.exception.code, 2)

    def test_a_whole_release_is_listed_with_its_manifest_last(self):
        files, named = self.node.unpack(self.tar(), self.release)
        lines = self.node.listing(files, named).splitlines()
        self.assertEqual([line.split('|')[0] for line in lines], ['viewer.html', 'viewer.js', 'manifest.json'])
        self.assertEqual([line.split('|')[3].split(',')[0] for line in lines], ['no-store', 'public', 'no-store'])

    def test_anything_but_the_files_of_the_manifest_is_refused(self):
        self.refused(b'no tar')
        self.refused(b'x' * (self.node.MOST_BYTES + 1))
        for change in (lambda: self.files.update({'viewer.js': b'2;'}), lambda: self.files.update({'more.js': b''}),
                       lambda: self.files.pop('viewer.html'), lambda: self.manifest.update(release='v3-' + OLDER),
                       lambda: self.manifest['files']['viewer.js'].update(mime='text/html|x'), lambda: self.manifest.pop('files')):
            self.setUp()
            change()
            self.refused()

    def test_links_folders_paths_and_the_jobs_own_names_are_refused_even_when_the_manifest_names_them(self):
        for name, kind, target in (('../viewer.js', tarfile.REGTYPE, ''), ('/etc/passwd', tarfile.REGTYPE, ''), ('a/b.js', tarfile.REGTYPE, ''),
                                   ('link.js', tarfile.SYMTYPE, 'viewer.js'), ('hard.js', tarfile.LNKTYPE, 'viewer.js'),
                                   ('folder', tarfile.DIRTYPE, ''), ('viewer.js', tarfile.REGTYPE, ''),
                                   ('store.sh', tarfile.REGTYPE, ''), ('objects.txt', tarfile.REGTYPE, '')):
            info = tarfile.TarInfo(name)
            info.type, info.linkname = kind, target
            self.setUp()
            self.manifest['files'][name] = self.about(b'1;' if target else b'', 'text/javascript; charset=utf-8', True)
            with self.subTest(name):
                self.refused(self.tar([info]))

    def store(self, state, log='complete\n'):
        calls = []
        def docker(*args):
            calls.append(args)
            text = {'ps': state + ' 2 seconds ago', 'logs': log}.get(args[1], '')
            return subprocess.CompletedProcess(args, 0, text, '')
        settings = {'bucket': 'files', 'region': 'here', 'access_key_secret': 'one', 'secret_key_secret': 'two'}
        with patch.object(self.node, 'docker', side_effect=docker):
            try:
                self.node.store(Path('/somewhere'), self.release, settings, wait=0, tries=3)
            finally:
                self.assertEqual(calls[-1][:2], ('service', 'rm'))
        return calls

    def test_the_upload_job_is_removed_whatever_becomes_of_it(self):
        made = self.store('Complete')[0]
        self.assertIn('type=bind,src=/somewhere,dst=/objects,readonly', made)
        self.assertIn('RELEASE=' + self.release, made)
        for state, log in (('Failed', 'refused: viewer.js is stored with other content'), ('Running', ''), ('Complete', 'stored: viewer.js')):
            with self.subTest(state), self.assertRaises(SystemExit):
                self.store(state, log)

    def test_the_upload_keeps_what_is_there_and_never_replaces_it(self):
        """The job's shell script, with an `aws` that keeps objects in a folder."""
        with tempfile.TemporaryDirectory() as folder:
            box = Path(folder)
            for name in ('objects', 'secrets', 'bin', 'bucket', 'tmp'):
                (box / name).mkdir()
            (box / 'secrets/access').write_text('a')
            (box / 'secrets/secret').write_text('b')
            files, named = self.node.unpack(self.tar(), self.release)
            for name, data in files.items():
                (box / 'objects' / name).write_bytes(data)
            (box / 'objects/objects.txt').write_text(self.node.listing(files, named))
            script = self.node.STORE.replace('/run/secrets', str(box / 'secrets')).replace('/objects/', f'{box}/objects/').replace('/tmp/error', f'{box}/tmp/error')
            (box / 'bin/aws').write_text(f'''#!/bin/sh
for a; do case "$last" in --key) key=$(echo "$a" | tr / _);; --metadata) sum=${{a#sha256=}};; esac; last=$a; done
case "$*" in
  *head-object*) [ -f "{box}/bucket/$key" ] && cat "{box}/bucket/$key" || {{ echo "An error occurred (404) when calling HeadObject" >&2; exit 254; }};;
  *put-object*--if-none-match*) [ ! -f "{box}/bucket/$key" ] || exit 1; printf %s "$sum" > "{box}/bucket/$key";;
  *) exit 9;;
esac''')
            (box / 'bin/aws').chmod(0o755)
            def run():
                return subprocess.run(['sh', '-c', script], capture_output=True, text=True, env={
                    'PATH': f'{box}/bin:' + os.environ['PATH'], 'BUCKET': 'files', 'REGION': 'here', 'RELEASE': self.release})
            first = run()
            self.assertEqual((first.returncode, first.stdout.count('stored: '), first.stdout.splitlines()[-1]), (0, 3, 'complete'), first.stderr)
            self.assertEqual(run().stdout.count('already there: '), 3)
            (box / 'bucket' / f'releases_{self.release}_viewer.js').write_text('other')
            third = run()
            self.assertEqual(third.returncode, 1)
            self.assertIn('refused: viewer.js', third.stdout)
            self.assertNotIn('complete', third.stdout)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.jobs = yaml.safe_load((ROOT / '.github/workflows/viewer.yml').read_text(encoding='utf-8'))['jobs']

    def test_jobs_that_hold_a_credential_run_from_main_and_install_no_packages(self):
        for name, job in self.jobs.items():
            text = json.dumps(job)
            with self.subTest(name):
                if 'secrets.' in text:
                    self.assertEqual(job['environment'], 'viewer')
                    self.assertNotRegex(text, r'npm |npx |pip install')
                else:
                    self.assertNotIn('environment', job)
        self.assertIn("github.ref == 'refs/heads/main'", self.jobs['staging']['if'])

    def test_production_waits_for_the_browser_and_goes_back_when_its_check_fails(self):
        self.assertEqual(self.jobs['production']['needs'], ['staging', 'browser'])
        steps = self.jobs['production']['steps']
        self.assertIn('failure()', steps[-1]['if'])
        self.assertIn('restore', steps[-1]['run'])


if __name__ == '__main__':
    unittest.main()
