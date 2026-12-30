#!/usr/bin/python3 -I
"""Store the files of one viewer release (ADR 0708): the forced command of viewer.yml's SSH key.

The key's authorized_keys entry on this node is `restrict,command="/root/stacks/viewer-publish.py"`,
so this is all it can do. The request is `publish v3-<commit>` with a tar of the release's files on
standard input. The files must be exactly those its manifest names, with the sizes and SHA-256 sums
written there. They go to releases/<release>/ in the viewer's public bucket, and a file that is
already there is never replaced. The storage key stays in this node's Docker secrets.

A file here cannot change what the viewer runs: the Worker checks every file against the manifest it
carries, and this node cannot change the Worker.

viewer-publish.json beside this script names what belongs to this node:
  {"bucket": "…", "region": "…", "access_key_secret": "<Docker secret>", "secret_key_secret": "<Docker secret>"}

The copy in the repository (docker/relay-host/) mirrors /root/stacks/viewer-publish.py.
"""
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

LOCK = '/run/viewer-publish.lock'
MOST_BYTES, MOST_FILES = 8 << 20, 100
AWS = 'public.ecr.aws/aws-cli/aws-cli@sha256:907b541299a1205cec6fb80ac7c4aec3c7bff7159b1cf5e2241a03fe253e60a1'
NAME = re.compile('[a-z][a-z0-9.-]{0,80}')
OURS = ('objects.txt', 'store.sh')
MIME = re.compile(r'[a-z]+/[a-z0-9+.-]+(; charset=utf-8)?')
STORE = r'''set -eu
AWS_ACCESS_KEY_ID="$(cat /run/secrets/access)"; AWS_SECRET_ACCESS_KEY="$(cat /run/secrets/secret)"
export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_EC2_METADATA_DISABLED=true AWS_PAGER='' AWS_DEFAULT_REGION="$REGION"
export AWS_REQUEST_CHECKSUM_CALCULATION=when_required AWS_RESPONSE_CHECKSUM_VALIDATION=when_required
store() { command="$1"; shift; aws --endpoint-url "https://$REGION.your-objectstorage.com" s3api "$command" --bucket "$BUCKET" "$@"; }
while IFS='|' read -r name mime digest cache; do
  key="releases/$RELEASE/$name"
  if held=$(store head-object --key "$key" --query Metadata.sha256 --output text 2>/tmp/error); then
    [ "$held" = "$digest" ] || { echo "refused: $name is stored with other content"; exit 1; }
    echo "already there: $name"; continue
  fi
  grep -q '(404)' /tmp/error || { cat /tmp/error; exit 1; }
  store put-object --key "$key" --body "/objects/$name" --content-type "$mime" --metadata "sha256=$digest" \
    --cache-control "$cache" --if-none-match '*' >/dev/null
  echo "stored: $name"
done < /objects/objects.txt
echo "complete"
'''


def refuse(reason):
    print('refused: ' + reason, file=sys.stderr)
    raise SystemExit(2)


def requested(command):
    match = re.fullmatch(r'publish (v3-[0-9a-f]{40})', command)
    return match[1] if match else refuse("only 'publish v3-<commit>' is allowed")


def unpack(data, release):
    """The release's files by name, after every check, or a refusal."""
    if len(data) > MOST_BYTES:
        refuse('the files are too large')
    files = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:') as tar:
            for member in tar:
                if not member.isreg() or not NAME.fullmatch(member.name) or member.name in (*files, *OURS):
                    refuse(f'{member.name!r} is no file of a release')
                files[member.name] = tar.extractfile(member).read()
                if len(files) > MOST_FILES:
                    refuse('too many files')
        manifest = json.loads(files['manifest.json'])
        named = manifest['files']
        if manifest['release'] != release or set(named) != set(files) - {'manifest.json'}:
            refuse('the files are not those of the manifest')
        for name, about in named.items():
            if about['size'] != len(files[name]) or about['sha256'] != hashlib.sha256(files[name]).hexdigest():
                refuse(f'{name} is not the file the manifest names')
            if not MIME.fullmatch(about['mime']) or not isinstance(about['immutable'], bool):
                refuse(f'{name} has no known type')
    except (tarfile.TarError, KeyError, TypeError, ValueError, AttributeError) as error:
        refuse(f'no release: {type(error).__name__}')
    return files, named


def listing(files, named):
    """One line per object. The manifest comes last, so a release that has one is whole."""
    lines = []
    for name, about in [*named.items(), ('manifest.json', {'mime': 'application/json', 'immutable': False})]:
        cache = 'public, max-age=31536000, immutable, no-transform' if about['immutable'] else 'no-store, no-transform'
        lines.append('|'.join([name, about['mime'], hashlib.sha256(files[name]).hexdigest(), cache]))
    return '\n'.join(lines) + '\n'


def docker(*args):
    return subprocess.run(['docker', *args], capture_output=True, text=True)


def store(folder, release, settings, wait=2.0, tries=90):
    service = 'viewer-publish-' + release[3:15]
    made = docker('service', 'create', '--name', service, '--quiet', '--detach=true', '--mode', 'replicated-job',
                  '--restart-condition', 'none', '--no-resolve-image', '--read-only',
                  '--mount', f'type=bind,src={folder},dst=/objects,readonly', '--mount', 'type=tmpfs,destination=/tmp',
                  '--secret', f'source={settings["access_key_secret"]},target=access',
                  '--secret', f'source={settings["secret_key_secret"]},target=secret',
                  '--env', 'BUCKET=' + settings['bucket'], '--env', 'REGION=' + settings['region'],
                  '--env', 'RELEASE=' + release, '--entrypoint', '/bin/sh', AWS, '/objects/store.sh')
    if made.returncode:
        raise SystemExit('the upload did not start: ' + made.stderr.strip()[-300:])
    try:
        for _ in range(tries):
            state = docker('service', 'ps', '--format', '{{.CurrentState}}', service).stdout.split(' ')[0].strip()
            if state in ('Complete', 'Failed', 'Rejected'):
                log = docker('service', 'logs', '--raw', service)
                lines = (log.stdout + log.stderr).splitlines()
                print('\n'.join(lines[-MOST_FILES:]))
                if state == 'Complete' and 'complete' in lines:
                    return
                raise SystemExit('the upload ' + state.lower())
            time.sleep(wait)
        raise SystemExit('the upload did not finish')
    finally:
        docker('service', 'rm', service)


def main():
    release = requested(os.environ.get('SSH_ORIGINAL_COMMAND', ''))
    files, named = unpack(sys.stdin.buffer.read(MOST_BYTES + 1), release)
    settings = json.loads(Path(__file__).resolve().with_suffix('.json').read_text(encoding='utf-8'))
    with open(LOCK, 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        folder = Path(tempfile.mkdtemp(prefix='viewer-publish-'))
        try:
            folder.chmod(0o755)
            for name, data in {**files, 'objects.txt': listing(files, named).encode(), 'store.sh': STORE.encode()}.items():
                (folder / name).write_bytes(data)
                (folder / name).chmod(0o644)
            store(folder, release, settings)
        finally:
            shutil.rmtree(folder)
    print(f'{release} is stored')


if __name__ == '__main__':
    main()
