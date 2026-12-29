"""``imprint rc``: each session's remote-control switch from a terminal
(ADR 0527), and the browsers that control this device (ADR 0528).

Usage:
    python -m imprint.cli_rc
    python -m imprint.cli_rc on|off [session]
    python -m imprint.cli_rc start <client> [folder]
    python -m imprint.cli_rc take [session]
    python -m imprint.cli_rc pair [--relay <url>]
    python -m imprint.cli_rc controllers
    python -m imprint.cli_rc revoke <controller>

A bare ``rc`` lists the sessions running in the current folder.
``on`` and ``off`` change one: the only session there, or the one named by
id or unique prefix. ``start`` asks the person's dashboard to show New session
with ``cursor``, ``grok``, ``opencode``, ``claude`` (Claude Code) or
``codex``, the folder's project and remote control filled in; the person
writes the first message and presses Start (ADR 0530). Where the terminal
holds the dashboard's secret, as a container pins it, it starts the session
itself, with the first message from stdin.
``take`` asks the dashboard to show Continue on an ended terminal
conversation of Claude Code or Codex: the one that ended last in the current
folder, or the one named by its agent session's id or the client's own id of
it. The person writes the next message there, also where the terminal holds
the secret (ADR 0688).
``pair`` shows a QR code for a phone or another computer's browser to scan,
then asks for the code that browser shows: it becomes a controller of this
device. ``controllers`` lists them; ``revoke`` ends one at once.
The person runs these; a Dispatched session does not.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

from . import dashboard_auth, loopback, processes, remote_control, text_files
from .config import get_data_dir

HOSTED = ('cursor', 'grok', 'opencode', 'claude-code', 'codex')
ALIASES = {'claude': 'claude-code'}
LABELS = {'claude-code': 'Claude Code', 'codex': 'Codex'}
START_TIMEOUT = 120
PAIR_POLL = 0.5
CODE_TRIES = 3
# The dashboard starts a hosted session only for the person's own dashboard
# (ADR 0320): a secret this terminal was given and the dashboard refused.
NOT_THE_DASHBOARD = ('Only your dashboard starts a hosted session: start it with New session on Live, '
                     'then turn on remote control in its panel')


class DashboardRefused(RuntimeError):
    """The dashboard answered 403: the request needs the person's dashboard."""


def _refuse_dispatched(action: str) -> None:
    if os.environ.get('IMPRINT_DISPATCH_RUN'):
        raise PermissionError(f'`istaryo rc {action}` is refused inside a Dispatched session: only the person '
                              'sets remote control from the terminal')


def _folder(given: str | None) -> str:
    path = os.path.abspath(given or os.getcwd())
    if not os.path.isdir(path):
        raise ValueError(f'{path} is not a folder')
    return path


def _when(at) -> str:
    if not at:
        return ''
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(at))


def _line(session: dict) -> str:
    switch = 'on' if session['on'] else 'off'
    who = ''
    if session['on']:
        who = f"  {session['by'] or ''}  {_when(session['at'])}".rstrip()
    name = session.get('name') or ''
    client = session.get('client') or ''
    return f"{session['id']}  {client}  {name}  {switch}{who}".rstrip()


def _print_sessions(sessions: list[dict], folder: str) -> None:
    if not sessions:
        print(f'No sessions run in {folder}.', flush=True)
        return
    for session in sessions:
        print(_line(session), flush=True)


def _ui_state() -> dict:
    path = get_data_dir() / 'imprint_ui.json'
    try:
        registered = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise LookupError('The dashboard is not running: start it with `istaryo ui start`') from error
    if not processes.is_alive(registered.get('pid')) or not registered.get('port'):
        raise LookupError('The dashboard is not running: start it with `istaryo ui start`')
    return registered


def _dashboard_secret() -> str:
    """The person-acting secret, when this process was given it the way a
    container pins one (ADR 0320). Local launchers do not leave it here."""
    return os.environ.get(dashboard_auth.ENV, '').strip()


def _request(method: str, path: str, body: dict | None = None, *, person: bool = False,
             headers: dict[str, str] | None = None, timeout: float = START_TIMEOUT) -> dict:
    state = _ui_state()
    url = f"http://127.0.0.1:{state['port']}{path}"
    data = None if body is None else json.dumps(body).encode('utf-8')
    headers = {'Accept': 'application/json', **(headers or {})}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    if person:
        secret = _dashboard_secret()
        if secret:
            headers[dashboard_auth.HEADER] = secret
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with loopback.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode('utf-8')
    except urllib.error.HTTPError as error:
        raw = error.read().decode('utf-8', errors='replace')
        try:
            payload = json.loads(raw) if raw else {}
        except ValueError:
            payload = {}
        message = payload.get('error') or payload.get('detail') or raw or error.reason
        if error.code == 403:
            raise DashboardRefused(message) from error
        raise RuntimeError(message) from error
    except urllib.error.URLError as error:
        raise LookupError('The dashboard is not running: start it with `istaryo ui start`') from error
    return json.loads(raw) if raw else {}


def _project_for(folder: str) -> str:
    from . import config
    from .hosted import clients
    from .tasks.validation import folder_project

    workspace = config.get_active_workspace()
    want = os.path.normcase(os.path.normpath(folder))
    try:
        known = clients.projects(workspace)
    except Exception:  # noqa: BLE001 - naming still works from the folder
        known = []
    for item in known:
        path = item.get('path')
        if path and os.path.normcase(os.path.normpath(path)) == want:
            return item['project']
    name = folder_project(folder)
    if not name:
        raise ValueError(f'{folder} is not a project folder Istaryo can name')
    return name


def _first_message() -> str:
    stdin = sys.stdin
    isatty = bool(stdin is not None and getattr(stdin, 'isatty', lambda: False)())
    if stdin is not None and not isatty:
        text = stdin.read()
        if isinstance(text, bytes):
            text = text.decode('utf-8', errors='replace')
        if text.strip():
            return text
    if isatty:
        print('First message: ', end='', flush=True)
        text = stdin.readline()
        if text.strip():
            return text
    raise ValueError('Write a message first')


def _list(folder: str) -> int:
    sessions = remote_control.sessions(folder)
    _print_sessions(sessions, folder)
    return 0


def _set(folder: str, action: str, session_id: str | None) -> int:
    _refuse_dispatched(action)
    try:
        session = remote_control.set_for_person(folder, action, session_id)
    except remote_control.SelectionError as error:
        print(str(error), file=sys.stderr, flush=True)
        _print_sessions(error.sessions, folder)
        return 1
    print(_line(session), flush=True)
    return 0


def _start(client: str, folder: str) -> int:
    _refuse_dispatched('start')
    name = client.strip().lower()
    name = ALIASES.get(name, name)
    if name not in HOSTED:
        raise ValueError(f'Istaryo hosts {", ".join(HOSTED)}: {client} is not one of them')
    project = _project_for(folder)
    if not _dashboard_secret():
        # A usual install: the terminal has no secret, so the person starts it (ADR 0530).
        _request('POST', '/api/agents/hosted/request', {'client': name, 'project': project, 'remote_control': True})
        print(f'New session is waiting on your dashboard: {name} in {folder}, with remote control on. '
              'Write the first message there and press Start.', flush=True)
        print(WAITS, flush=True)
        return 0
    text = _first_message()
    try:
        started = _request('POST', '/api/agents/hosted',
                           {'project': project, 'text': text, 'client': name, 'remote_control': True},
                           person=True)
    except DashboardRefused as error:
        raise PermissionError(NOT_THE_DASHBOARD) from error
    session = started.get('session') or started
    sid = session.get('id') or ''
    label = session.get('label') or name
    print(f'Started {label} in {folder}' + (f' ({sid})' if sid else '') + ' with remote control on.', flush=True)
    return 0


WAITS = 'If no dashboard window is open, run `istaryo ui open`. The request waits ten minutes.'


def _take(session: str | None) -> int:
    """Leave Continue on an ended conversation for the person. Never with the
    dashboard's secret, which a container's terminal holds: nothing goes on in
    a conversation before its person wrote the message in the dialog (ADR 0688)."""
    _refuse_dispatched('take')
    asked = {'folder': _folder(None)} if session is None else {'continue': session}
    request = _request('POST', '/api/agents/hosted/request', {**asked, 'remote_control': True})['request']
    taken = request['continue']
    label = LABELS.get(request['client'], request['client'])
    name = f", {taken['agent_name']}," if taken.get('agent_name') else ''
    print(f"Continue is waiting on your dashboard: the {label} conversation{name} in {request['cwd']} that ended "
          f"{_when(taken['ended_at'])}, with remote control on. Write the next message there and press Continue.", flush=True)
    print(WAITS, flush=True)
    return 0


def _interactive() -> bool:
    stdin = sys.stdin
    return bool(stdin is not None and getattr(stdin, 'isatty', lambda: False)())


def _ask(prompt: str) -> str:
    print(prompt, end='', flush=True)
    line = sys.stdin.readline()
    if not line:
        raise ValueError('No answer came')
    return line.strip()


def _arrival(pairing: str) -> dict:
    """The pairing once a browser scanned it, or once it ended."""
    from . import remote_controllers
    while True:
        state = remote_controllers.pairing_state(pairing)
        if state['state'] != 'waiting':
            return state
        time.sleep(PAIR_POLL)


def _pair(relay: str | None) -> int:
    from . import qr, remote_controllers
    _refuse_dispatched('pair')
    if not _interactive():
        raise PermissionError('`istaryo rc pair` asks you to compare a code on both screens: run it in a terminal')
    _ui_state()  # the dashboard server's remote host is what answers the browser
    pairing = remote_controllers.start_pairing('cli', relay=relay)
    try:
        print(qr.terminal(pairing['url']), end='', flush=True)
        minutes = round((pairing['expires_at'] - time.time()) / 60)
        print(f"Scan it with the phone's camera, or open this link in the browser to pair:\n  {pairing['url']}\n"
              f"It goes through {pairing['relay']}, works once and ends in {minutes} minutes. Ctrl+C stops.",
              flush=True)
        state = _arrival(pairing['id'])
        if state['state'] != 'arrived':
            raise LookupError(f"The pairing ended ({state['state']}): run `istaryo rc pair` again")
        print('A browser scanned it.', flush=True)
        code = _ask('Type the code the browser shows: ')
        suggested = state['suggested_name'] or 'Phone'
        name = _ask(f'Name it [{suggested}]: ') or suggested
        for tries in range(CODE_TRIES, 0, -1):
            try:
                controller = remote_controllers.confirm(pairing['id'], code, name)
                break
            except ValueError as error:
                # A code that differs may be a typo, or another browser between them: compare again.
                if remote_controllers.pairing_state(pairing['id'])['state'] != 'arrived' or tries == 1 \
                        or 'not the code' not in str(error):
                    raise
                print(f'{error}.', file=sys.stderr, flush=True)
                code = _ask('Type the code the browser shows: ')
    except BaseException:
        with contextlib.suppress(LookupError):
            remote_controllers.cancel(pairing['id'])
        raise
    print(f"Paired {controller['id']}, {controller['name']}: it may {', '.join(controller['permissions'])} in "
          f"{', '.join(controller['workspaces'])}. Finish on the browser: it asks for a passkey, which Allow needs.\n"
          f"Change it on Devices; end it with `istaryo rc revoke {controller['id']}`.", flush=True)
    return 0


def _controller_line(controller: dict) -> str:
    state = 'revoked' if controller['revoked_at'] else 'expired' if controller['expired'] else 'active'
    rights = ','.join(controller['permissions']) or 'nothing'
    passkey = 'passkey' if controller['passkey'] else 'no passkey'
    seen = _when(controller['last_seen'])
    return (f"{controller['id']}  {controller['name']}  {state}  {rights}  {','.join(controller['workspaces'])}"
            f"  {passkey}" + (f'  seen {seen}' if seen else ''))


def _controllers() -> int:
    from . import remote_controllers
    found = remote_controllers.controllers() if remote_controllers.path().exists() else []
    if not found:
        print('No controllers: pair one with `istaryo rc pair`.', flush=True)
    for controller in found:
        print(_controller_line(controller), flush=True)
    return 0


def _revoke(controller: str) -> int:
    from . import remote_controllers
    _refuse_dispatched('revoke')
    if not remote_controllers.path().exists():
        raise LookupError('No such controller')
    print(_controller_line(remote_controllers.revoke(controller)), flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    text_files.utf8_output()
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv and argv[0] in ('-h', '--help'):
            print(__doc__.strip(), flush=True)
            return 0
        if not argv:
            return _list(_folder(None))
        command = argv[0]
        if command in ('on', 'off'):
            if len(argv) > 2:
                raise ValueError('Usage: istaryo rc on|off [session]')
            return _set(_folder(None), command, argv[1] if len(argv) == 2 else None)
        if command == 'start':
            if len(argv) < 2 or len(argv) > 3:
                raise ValueError('Usage: istaryo rc start <client> [folder]')
            return _start(argv[1], _folder(argv[2] if len(argv) == 3 else None))
        if command == 'take':
            if len(argv) > 2 or not all(argv):
                raise ValueError('Usage: istaryo rc take [session]')
            return _take(argv[1] if len(argv) == 2 else None)
        if command == 'pair':
            if len(argv) not in (1, 3) or (len(argv) == 3 and argv[1] != '--relay'):
                raise ValueError('Usage: istaryo rc pair [--relay <url>]')
            return _pair(argv[2] if len(argv) == 3 else None)
        if command == 'controllers' and len(argv) == 1:
            return _controllers()
        if command == 'revoke' and len(argv) == 2:
            return _revoke(argv[1])
        raise ValueError('Usage: istaryo rc | on|off [session] | start <client> [folder] | take [session]'
                         ' | pair [--relay <url>] | controllers | revoke <controller>')
    except (ValueError, LookupError, PermissionError, RuntimeError, OSError) as error:
        print(f'istaryo rc: {error}', file=sys.stderr, flush=True)
        return 1
    except KeyboardInterrupt:
        print('\nistaryo rc: stopped', file=sys.stderr, flush=True)
        return 130


if __name__ == '__main__':
    sys.exit(main())
