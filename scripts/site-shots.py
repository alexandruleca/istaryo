"""Take the website's screenshots (site/src/assets/shots) from a demo workspace.

    .venv/bin/python scripts/site-shots.py                 # all of them
    .venv/bin/python scripts/site-shots.py --only home,echo
    .venv/bin/python scripts/site-shots.py --serve         # look at the demo yourself

It makes a temporary home and data folder, fills the demo workspace
(scripts/site_shots_demo.py), serves the built dashboard from it on a free
port, takes the pictures with Playwright (imprint/ui/site-shots) and removes
the folder. The server runs without the app's background work and sees only
the temporary home, so it reads and changes nothing of yours. See
docs/website-screenshots.md.
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / 'imprint' / 'ui'
SHOTS = ROOT / 'site' / 'src' / 'assets' / 'shots'
# What the server's process keeps of this one's environment. Everything else,
# above all IMPRINT_* and the clients' folders, could lead it to real data.
KEPT = ('PATH', 'LANG', 'LC_ALL', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'TMPDIR')


def _demo_environment(home: Path, secret: str, nowhere: int) -> dict[str, str]:
    kept = {name: os.environ[name] for name in KEPT if name in os.environ}
    return {**kept, 'HOME': str(home), 'USERPROFILE': str(home), 'TZ': 'UTC', 'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1',
            'IMPRINT_DATA_DIR': str(home / 'data'), 'IMPRINT_DEVICE_NAME': 'alice-laptop', 'IMPRINT_DASHBOARD_SECRET': secret,
            # Never the person's own memory store: no store is started, and none listens on this port.
            'IMPRINT_QDRANT_NO_SPAWN': '1', 'IMPRINT_QDRANT_HOST': '127.0.0.1', 'IMPRINT_QDRANT_PORT': str(nowhere)}


def serve(port: int) -> None:
    """The demo's server; runs in a process with the environment above."""
    data = Path(os.environ['IMPRINT_DATA_DIR'])
    if data.exists() or not data.parent.name.startswith('istaryo-shots-'):
        sys.exit(f'{data} is not a new demo folder')  # never fill a real one
    data.mkdir(parents=True)
    sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
    import json

    import uvicorn
    from imprint import api, config, config_schema
    import site_shots_demo as demo
    config.register_workspace('default')
    config_schema.set_value('ui.mode', 'simple')
    config_schema.set_value('ui.tutorials', 'false')
    ids = demo.seed()
    demo.stand_in(ids['tasks'])
    (data / 'demo.json').write_text(json.dumps({**ids, 'question': demo.QUESTION, 'options': [label for label, _ in demo.OPTIONS],
                                                'search': demo.SEARCH}), encoding='utf-8')
    api.mount_static()
    # Without its lifespan the app starts none of its background work: no agent, sync, update or client file is touched.
    uvicorn.run(api.NoFraming(api.app), host='127.0.0.1', port=port, lifespan='off', log_level='warning')


def _free_port() -> int:
    with socket.socket() as found:
        found.bind(('127.0.0.1', 0))
        return found.getsockname()[1]


def _wait_for(port: int, server: subprocess.Popen) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if server.poll() is not None:
            sys.exit(f'The demo server ended with exit code {server.returncode}')
        with socket.socket() as probe:
            probe.settimeout(1)
            if probe.connect_ex(('127.0.0.1', port)) == 0:
                return
        time.sleep(0.2)
    sys.exit('The demo server did not start within a minute')


def _capture(only: str, out: Path, port: int, secret: str, demo: Path) -> int:
    runner = UI / 'node_modules' / '@playwright' / 'test' / 'cli.js'
    node = shutil.which('node')
    if not node or not runner.exists():
        sys.exit('Taking the pictures needs Node and the dashboard\'s packages: run npm ci in imprint/ui')
    grep = ['--grep', '|'.join(rf'\[{name.strip()}\]' for name in only.split(','))] if only else []
    return subprocess.run([node, str(runner), 'test', '--config', 'site-shots/playwright.config.ts', *grep], cwd=UI, env={
        **os.environ, 'SITE_SHOTS_URL': f'http://127.0.0.1:{port}', 'SITE_SHOTS_SECRET': secret,
        'SITE_SHOTS_DEMO': str(demo), 'SITE_SHOTS_OUT': str(out)}).returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--only', default='', help='the pictures to take, such as home,board (default: all)')
    parser.add_argument('--out', type=Path, default=SHOTS, help='the folder to write them to')
    parser.add_argument('--serve', action='store_true', help='serve the demo and print its address instead of taking pictures')
    parser.add_argument('--demo-server', type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.demo_server:
        serve(args.demo_server)
        return 0
    if not (UI / 'out' / 'index.html').exists():
        sys.exit('Build the dashboard first: make dashboard-build')
    # Stopped from outside, it still ends the server and removes the folder.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    port, secret = _free_port(), secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory(prefix='istaryo-shots-', ignore_cleanup_errors=os.name == 'nt') as folder:
        home = Path(folder)
        server = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--demo-server', str(port)],
                                  cwd=home, env=_demo_environment(home, secret, _free_port()))
        try:
            _wait_for(port, server)
            if args.serve:
                print(f'The demo is at http://127.0.0.1:{port}/#dashboard={secret} until you press Ctrl+C')
                try:
                    server.wait()
                except KeyboardInterrupt:
                    pass
                return 0
            return _capture(args.only, args.out.resolve(), port, secret, home / 'data' / 'demo.json')
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == '__main__':
    sys.exit(main())
