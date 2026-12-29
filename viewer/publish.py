"""Publish the Public link viewer: the steps of viewer.yml (ADR 0708), run from the repository root.

  plan     read the live Worker, say whether this commit changes the viewer, and write the manifests to keep
  build    make the release with those manifests and print the Worker's SHA-256
  stored   check that every file of the release can be read from public storage as built
  deploy   replace the staging or production Worker with the one that was built
  wait     wait until addresses answer from the release
  check    wait until the whole public site answers as it should
  restore  put an earlier version of the production Worker back

Only the standard library: the jobs that hold the Cloudflare token install no packages.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import time
import tomllib
import urllib.error
import urllib.request
import uuid

PREFIX = 'v3-'
KEEP = 8  # releases a tab or service worker may still load files from, besides the new one
DIST = Path('dist/viewer')
API = 'https://api.cloudflare.com/client/v4'
# Cloudflare answers 403 to Python's own name.
AGENT = {'User-Agent': 'istaryo-viewer-publish'}
# Made up: no link has them, and the viewer answers for any well-formed address.
LINK, NAME = 'abcdefghijklmnopqrstuvwx', 'ada-4k7m2x'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def dist():
    spec = importlib.util.spec_from_file_location('viewer_dist', 'scripts/viewer-dist.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def config(target):
    """The Worker's name and settings, as viewer/wrangler.toml has them."""
    toml = tomllib.loads(Path('viewer/wrangler.toml').read_text(encoding='utf-8'))
    return {'date': toml['compatibility_date'], **toml['env'][target]}


class Cloudflare:
    def __init__(self, account, token):
        if not re.fullmatch('[0-9a-f]{32}', account or '') or not token:
            raise SystemExit('VIEWER_ACCOUNT and VIEWER_CF_TOKEN are needed')
        self.scripts = f'{API}/accounts/{account}/workers/scripts/'
        self.token = token

    def call(self, path, data=None, method='GET', kind='application/json'):
        request = urllib.request.Request(self.scripts + path, data=data, method=method, headers={
            **AGENT, 'Authorization': 'Bearer ' + self.token, **({'Content-Type': kind} if data else {})})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            raise SystemExit(f'Cloudflare answered {error.code} for {method} {path}: '
                             f'{error.read(600).decode("utf-8", "replace")}') from None

    def result(self, *args, **options):
        answer = json.loads(self.call(*args, **options))
        if not answer.get('success'):
            raise SystemExit(f'Cloudflare refused: {json.dumps(answer.get("errors"))[:600]}')
        return answer['result']

    def releases(self, name):
        """The live release's name and every manifest the Worker holds, newest first."""
        return parse_worker(self.call(name + '/content/v2').decode('utf-8'))

    def version(self, name):
        versions = self.result(name + '/deployments')['deployments'][0]['versions']
        if len(versions) != 1:
            raise SystemExit(f'{name} serves {len(versions)} versions at once; finish that rollout first')
        return versions[0]['version_id']

    def bucket(self, name):
        found = [b['text'] for b in self.result(name + '/settings')['bindings'] if b['name'] == 'BUCKET_ORIGIN']
        if len(found) != 1 or not re.fullmatch(r'https://[a-z0-9.-]+\.your-objectstorage\.com', found[0]):
            raise SystemExit(f'{name} names no storage address')
        return found[0]

    def upload(self, name, worker, settings, bucket):
        metadata = {'main_module': 'worker.mjs', 'compatibility_date': settings['date'],
                    'observability': {'enabled': False},
                    'bindings': [{'type': 'plain_text', 'name': key, 'text': value}
                                 for key, value in {**settings['vars'], 'BUCKET_ORIGIN': bucket}.items()]}
        border = uuid.uuid4().hex
        parts = [('metadata', '', 'application/json', json.dumps(metadata).encode()),
                 ('worker.mjs', '; filename="worker.mjs"', 'application/javascript+module', worker)]
        body = b''.join(f'--{border}\r\nContent-Disposition: form-data; name="{part}"{extra}\r\n'
                        f'Content-Type: {kind}\r\n\r\n'.encode() + data + b'\r\n' for part, extra, kind, data in parts)
        self.result(name, data=body + f'--{border}--\r\n'.encode(), method='PUT',
                    kind='multipart/form-data; boundary=' + border)

    def restore(self, name, version):
        self.result(name + '/deployments', method='POST', data=json.dumps(
            {'strategy': 'percentage', 'versions': [{'version_id': version, 'percentage': 100}]}).encode())


def parse_worker(text):
    # Wrangler, which an operator may deploy with, writes the same lines with var.
    current = re.search(r'^(?:const|var) current = (".*");\r?$', text, re.MULTILINE)
    releases = re.search(r'^(?:const|var) releases = (\{.*\});\r?$', text, re.MULTILINE)
    if not current or not releases:
        raise SystemExit('The live Worker is not a viewer release')
    # It also writes a size of 12000 as 12e3, and the next build must give the same bytes.
    current, releases = json.loads(current[1]), json.loads(releases[1], parse_float=lambda number: int(float(number)))
    if current not in releases or any(name != kept['release'] for name, kept in releases.items()):
        raise SystemExit('The live Worker names a release it does not hold')
    return current, [releases[current]] + [kept for name, kept in releases.items() if name != current]


def git(*args):
    return subprocess.run(['git', *args], capture_output=True, text=True)


def changed(live, commit):
    """Whether `commit` serves another viewer than the live one, or SystemExit when it is not newer."""
    if git('merge-base', '--is-ancestor', live, commit).returncode:
        raise SystemExit(f'The live viewer was made from {live[:12]}, which is not in the history of {commit[:12]}. '
                         'Publish from a commit that has it.')
    answer = git('diff', '--quiet', live, commit, '--', *dist().sources())
    if answer.returncode not in (0, 1):
        raise SystemExit(answer.stderr.strip())
    return answer.returncode == 1


def output(**values):
    lines = ''.join(f'{name}={value}\n' for name, value in values.items())
    print(lines, end='')
    if path := os.environ.get('GITHUB_OUTPUT'):
        with open(path, 'a', encoding='utf-8') as file:
            file.write(lines)


def plan(cloudflare, commit, folder, force):
    if not re.fullmatch('[0-9a-f]{40}', commit):
        raise SystemExit('Name the full commit')
    live, held = cloudflare.releases(config('production')['name'])
    release = PREFIX + commit
    publish = release != live and (changed(held[0]['commit'], commit) or force)
    print(f'Live: {live}. ' + ('Publishing a new release.' if publish else 'It already serves this viewer.'))
    folder.mkdir(parents=True, exist_ok=True)
    for number, manifest in enumerate([kept for kept in held if kept['release'] != release][:KEEP]):
        (folder / f'{number:02}.json').write_text(json.dumps(manifest), encoding='utf-8')
    output(publish=str(publish).lower(), release=release)


def build(release, folder):
    dist().build(release, release.removeprefix(PREFIX), sorted(folder.glob('*.json')))
    output(worker=hashlib.sha256((DIST / 'worker.mjs').read_bytes()).hexdigest())


def manifest_of(release):
    return json.loads((DIST / 'releases' / release / 'manifest.json').read_bytes())


def stored(bucket, release):
    opener = urllib.request.build_opener(NoRedirect)
    for name in [*manifest_of(release)['files'], 'manifest.json']:
        body = (DIST / 'releases' / release / name).read_bytes()
        with opener.open(f'{bucket}/releases/{release}/{name}', timeout=30) as response:
            if response.read(len(body) + 1) != body:
                raise SystemExit(f'Storage holds another {name}')
    print(f'Storage serves all of {release}')


def deploy(cloudflare, target, digest):
    worker = (DIST / 'worker.mjs').read_bytes()
    if hashlib.sha256(worker).hexdigest() != digest:
        raise SystemExit('This is not the Worker that was built and tested; the live one may have changed meanwhile')
    settings = config(target)
    before = cloudflare.version(settings['name'])
    # Named before the change, so a step that fails halfway can still go back to it.
    output(previous=before)
    cloudflare.upload(settings['name'], worker, settings, cloudflare.bucket(config('production')['name']))
    after = cloudflare.version(settings['name'])
    if after == before:
        raise SystemExit(f'{settings["name"]} still serves {before}')
    output(version=after)


def ask(url):
    """The status and release of one answer; (0, reason) when none came."""
    try:
        with urllib.request.build_opener(NoRedirect).open(urllib.request.Request(url, headers=AGENT), timeout=10) as response:
            return response.status, response.headers.get('X-Viewer-Release')
    except urllib.error.HTTPError as error:
        return error.code, None
    except OSError as error:
        return 0, type(error).__name__


def expected(host, release, held):
    """What the public site must answer: address → (status, release)."""
    site = 'https://' + host
    pages = {f'{site}/': release, f'{site}/{LINK}': release, f'{site}/{NAME}/{LINK}': release,
             f'https://remote.{host}/remote': release}
    for manifest in held:
        files = [name for name, file in manifest['files'].items() if 'entry' in file['roles'] and file['immutable']]
        if files:
            pages[f'{site}/.imprint/viewer/{manifest["release"]}/{files[0]}'] = manifest['release']
    return {**{url: (200, name) for url, name in pages.items()},
            # A name without its code, and one that would pass for ours.
            f'{site}/ada/{LINK}': (404, None), f'{site}/istaryo-4k7m2x/{LINK}': (404, None)}


def settle(want, times=5, seconds=480, pause=3.0):
    """Cloudflare moves to a new Worker over some minutes: every address must be right `times` in a row."""
    end, row, wrong = time.monotonic() + seconds, 0, {}
    while time.monotonic() < end:
        wrong = {url: got for url, right in want.items() if (got := ask(url)) != right}
        row = 0 if wrong else row + 1
        if row >= times:
            print(f'{len(want)} addresses answered as they should, {times} times in a row')
            return
        time.sleep(pause)
    for url, got in wrong.items():
        print(f'{url}: wanted {want[url]}, got {got}')
    raise SystemExit(f'Not settled after {seconds} s')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    def command(name, *names):
        added = commands.add_parser(name)
        for argument in names:
            added.add_argument(argument, required=True)
        return added
    command('plan', '--commit', '--retain').add_argument('--force', action='store_true')
    command('build', '--release', '--retain')
    command('stored', '--release')
    command('deploy', '--worker').add_argument('target', choices=['staging', 'production'])
    command('wait', '--release').add_argument('url', nargs='+')
    command('check', '--release')
    command('restore', '--version')
    options = parser.parse_args()
    if options.command == 'build':
        return build(options.release, Path(options.retain))
    if options.command == 'wait':
        return settle({url: (200, options.release) for url in options.url})
    cloudflare = Cloudflare(os.environ.get('VIEWER_ACCOUNT'), os.environ.get('VIEWER_CF_TOKEN'))
    production = config('production')
    if options.command == 'plan':
        plan(cloudflare, options.commit, Path(options.retain), options.force)
    elif options.command == 'stored':
        stored(cloudflare.bucket(production['name']), options.release)
    elif options.command == 'deploy':
        deploy(cloudflare, options.target, options.worker)
    elif options.command == 'check':
        _, held = cloudflare.releases(production['name'])
        settle(expected(production['vars']['VIEWER_HOST'], options.release, held))
    else:
        cloudflare.restore(production['name'], options.version)
        print(f'{production["name"]} serves {options.version} again')


if __name__ == '__main__':
    main()
