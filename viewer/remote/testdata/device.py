"""The device side of the controller page's browser test
(viewer/remote/browser.test.mjs): Istaryo's remote host as the dashboard
server runs it, joined to the relay built from this checkout, with real
fixtures behind it, as tests/test_remote_host.py sets them up.

A Claude Code session that is a Dispatched run, with a transcript, its
Task and a running process; its permission prompts and questions go
through the real hook (``permission_prompts.wait``), its messages through
``agent_messages`` and Stop through the Dispatcher. A hosted Cursor session
(``hosted-1``) takes prompts and cancels as Istaryo's hosted layer does,
its agent a stand-in that runs a turn until it is cancelled (ADR 0530).
Sessions of the other clients are cards of the Live report only, for the
page's limits. Live's report is the one thing stood in for, as
test_remote_host does.

Arguments: the relay's loopback port, the relay as the browser reaches it
(``wss://…``, through the test's TLS proxy) and the viewer suffix with its
port. Commands arrive as JSON lines on stdin; each answer is one JSON line
on stdout. Everything else Istaryo prints goes to stderr.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BOARD = 'conversation:aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
RUN = 'fixture-run'
NAME = 'grimforge'
QUESTION = 'Which relay should the test use?'


def iso(at: float) -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(at)) + f'.{int(at % 1 * 1000):03d}Z'


def claude(kind: str, at: float, **message) -> dict:
    return {'type': kind, 'timestamp': iso(at), 'message': message}


def reply(text: str, at: float, n: int) -> dict:
    return claude('assistant', at, id=f'm{n}', model='claude-opus-5-5', stop_reason='end_turn',
                  usage={'input_tokens': 1, 'output_tokens': 1}, content=[{'type': 'text', 'text': text}])


def main() -> None:
    relay_port, public_relay, viewer_host = int(sys.argv[1]), sys.argv[2], sys.argv[3]
    out = sys.stdout
    sys.stdout = sys.stderr  # answers alone go to the test
    folder = tempfile.mkdtemp(prefix='remote-page-device-')
    home = Path(folder) / 'home'
    home.mkdir()
    for key in ('IMPRINT_DISPATCH_RUN', 'IMPRINT_WORKSPACE', 'IMPRINT_HOSTED_SESSION'):
        os.environ.pop(key, None)
    # A home of its own: nothing here reads or writes the person's client profiles.
    os.environ.update({'IMPRINT_DATA_DIR': str(Path(folder) / 'data'), 'IMPRINT_WORKSPACE': 'default', 'HOME': str(home),
                       'IMPRINT_SHARE_VIEWER_HOST': viewer_host})
    sys.path.insert(0, str(ROOT))

    from imprint import (agent_activity, agent_messages, agents_live, config, live_link, permission_prompts, processes,
                         remote_controllers, remote_host, tasks, web_push)
    from imprint.dispatch import store
    from imprint.hosted import clients as hosted_clients, sessions as hosted_sessions

    data = config.get_data_dir()
    config.register_workspace('private')
    sid = agent_activity.start_session(None, 'default')
    agent_activity.name_client('claude-code', '2.1')
    agent_activity.set_board(BOARD, NAME)
    task = tasks.create('Fixture task', project='imprint-memory-layer', acceptance=['x'], status='ready',
                        workspace='default')
    tasks.claim(task['id'], actor=tasks.agent(BOARD, client='claude-code'), workspace='default')
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True)
    store.add({'id': RUN, 'workspace': 'default', 'task': task['id'], 'project': 'imprint-memory-layer',
               'title': 'Fixture task', 'role': 'work', 'client': 'claude-code', 'session': BOARD,
               'pid': child.pid, 'pid_started': processes.started(child.pid)})

    transcript = Path(folder) / 'transcript.jsonl'
    start = time.time() - 60
    lines = [claude('user', start, role='user', content='Make the relay test pass'),
             claude('assistant', start + 1, id='m1', model='claude-opus-5-5', stop_reason='tool_use',
                    usage={'input_tokens': 1, 'output_tokens': 1},
                    content=[{'type': 'tool_use', 'id': 'c1', 'name': 'Bash', 'input': {'command': 'go test ./cmd/...'}}]),
             claude('user', start + 2, role='user', content=[{'type': 'tool_result', 'tool_use_id': 'c1',
                                                              'content': [{'type': 'text', 'text': 'ok'}],
                                                              'is_error': False}]),
             reply('The relay tests pass. Running the rest next.', start + 3, 2)]
    transcript.write_text(''.join(json.dumps(line) + '\n' for line in lines), encoding='utf-8')
    said = [3]
    # Where Live would have found it; the cards below have none, so nothing searches this machine.
    agents_live._found[sid] = str(transcript)

    on, now = {'on': True}, time.time()

    def card(id_: str, client: str, project: str, state: str = 'idle', **extra) -> dict:
        label = {'needs_answer': 'Asks your permission', 'working': 'Thinking', 'idle': 'Idle'}.get(state, 'Idle')
        agents_live._found.setdefault(id_, None)
        return {'id': id_, 'board_session': None, 'name': None, 'client': client, 'project': project,
                'workspace': 'default', 'state': state, 'activity': {'kind': state, 'label': label, 'detail': '',
                                                                     'since': now - 300},
                'prompts': [], 'remote_control': {**on, 'id': f'switch-{id_}'}, 'dispatched': None, 'task': None, 'messages': [],
                'hosted': client.endswith('-hosted'), **extra}

    def fake_prompt(id_: str, **fields) -> dict:
        return {'id': id_, 'tool': 'Bash', 'kind': 'permission', 'description': None, 'preview': 'npm test',
                'questions': [], 'suggestions': [], 'created_at': now, 'expires_at': None, 'answered': False,
                'answered_from': None, 'client': None, 'terminal_allow': None, 'hosted': None, 'project': None,
                'allowlist': None, 'always': None, 'options': None, **fields}

    others = [
        card('codex-1', 'codex', 'api', 'needs_answer', prompts=[fake_prompt('p-codex', client='codex')]),
        card('cursor-1', 'cursor', 'api', 'needs_answer',
             prompts=[fake_prompt('p-cursor', tool='Shell', preview='rm -rf build', client='cursor', terminal_allow=True)]),
        card('grok-1', 'grok', 'web', 'needs_answer',
             activity={'kind': 'waiting', 'label': 'May need your permission', 'detail': '', 'since': now - 60,
                       'question': 'May be waiting for your permission in its terminal'}),
        card('opencode-1', 'opencode', 'web', 'idle'),
        card('claude-2', 'claude-code', 'web', 'working'),
        # Neither is the controller's to see: one has the switch off, one is in another workspace.
        card('off-1', 'codex', 'web', 'working', remote_control={'on': False}),
        card('private-1', 'claude-code', 'web', 'working', workspace='private'),
    ]

    class HostedAgent:
        """The agent of an opened hosted session: a turn runs until it is
        cancelled, and stops on its own reader thread, after the cancel."""
        turns: list = []
        cancels = 0

        def call(self, method, params):
            turn = concurrent.futures.Future()
            self.turns.append(turn)
            return turn

        def notify(self, method, params):
            HostedAgent.cancels += 1
            for turn in self.turns:
                if not turn.done():
                    threading.Timer(0.1, turn.set_result, ({'stopReason': 'cancelled'},)).start()

        def respond(self, request, result):
            pass

    hosted = hosted_sessions.Session(hosted_clients.CURSOR, 'web', 'default', None, None, session_id='hosted-1')
    hosted.conn, hosted.acp_session, hosted.state = HostedAgent(), 'acp-1', 'ready'
    hosted_sessions._sessions[hosted.id] = hosted

    def report() -> dict:
        prompts = [agents_live._prompt_view(p) for p in permission_prompts.pending(data)]
        waiting = prompts[0] if prompts else None
        state = 'needs_answer' if waiting else 'working'
        activity = {'kind': 'thinking', 'label': 'Thinking', 'detail': '', 'since': start + 30}  # one report like the last
        if waiting:
            question = (waiting['questions'][0]['question'] if waiting['kind'] == 'question'
                        else f"{waiting['tool']}: {waiting['preview']}")
            activity = {'kind': 'waiting', 'label': 'Asks your permission', 'detail': '', 'since': waiting['created_at'],
                        'question': question, 'hint': 'Answer it here or in its terminal'}
        own = {'id': sid, 'board_session': BOARD, 'name': NAME, 'client': 'claude-code', 'project': 'imprint-memory-layer',
               'workspace': 'default', 'state': state, 'activity': activity, 'prompts': prompts,
               'remote_control': {**on, 'id': sid},
               'dispatched': {'run': RUN, 'role': 'work'}, 'task': {'id': task['id'], 'title': 'Fixture task'},
               'messages': [], 'hosted': False}
        turn = card('hosted-1', 'cursor-hosted', 'web', 'working' if hosted.turn else 'idle')
        if quiet[0]:   # no session has remote control on, but those the page started
            return {'now': time.time(), 'device': 'fixture-device', 'agents': list(started_cards)}
        return {'now': time.time(), 'device': 'fixture-device', 'agents': [own, *others, turn, *started_cards]}

    quiet = [False]
    started_cards: list[dict] = []
    starts: list[dict] = []

    def startable() -> dict:
        """Stand-ins for what this device can start and the start itself
        (ADR 0531), which tests/test_remote_host.py and
        tests/test_remote_forwarding.py run for real. The remote host's own
        checks stay: the start permission, the nonce and the passkey over
        the request this page signed."""
        from imprint import remote_start

        def options(workspaces):
            return {'workspaces': sorted(workspaces),
                    'projects': [{'workspace': 'default', 'project': 'web', 'place': '', 'available': True,
                                  'reason': None},
                                 {'workspace': 'default', 'project': 'api', 'place': 'Ubuntu', 'available': False,
                                  'reason': 'Ubuntu is not running'}],
                    'clients': {'': [{'client': 'cursor', 'label': 'Cursor', 'modes': ['agent', 'plan', 'ask'],
                                      'available': True, 'reason': None},
                                     {'client': 'claude-code', 'label': 'Claude Code', 'modes': [], 'available': True,
                                      'reason': None}],
                                'Ubuntu': []},
                    'ideas': {'dir': '/home/alex/istaryo-ideas', 'place': ''}, 'max': 4, 'running': len(started_cards)}

        def start(request, *, workspaces, source, still_allowed=None):
            request = remote_start.check(request)
            if request['workspace'] not in set(workspaces):
                raise remote_start.Refused('That workspace is not open to this start')
            starts.append({**request, 'source': source})
            project = f"2026-12-19-{remote_start.slug(request['idea'])}" if request['idea'] else request['project']
            session_id = f'started-{len(starts)}'
            started_cards.append(card(session_id, 'cursor-hosted', project, 'working'))
            return {'id': session_id, 'project': project, 'state': 'starting'}

        remote_start.options, remote_start.start = options, start
        return {}

    live_link._report = report
    agents_live.live = lambda **kwargs: report()
    # Mock the push service. No endpoint or subscription leaves the harness.
    notifications = []

    def send(endpoint, keys, payload, urgency):
        notifications.append(payload)
        return 201

    web_push.send = send
    # The device names itself by its hostname, and the fixture's linked devices include a buildbox:
    # on a runner named buildbox the page would show two, and a wait for the linked one would pass at once.
    socket.gethostname = lambda: 'fixture-device'
    live_link.PUSH_EVERY = 0.5  # the page sees a new prompt within a moment
    remote_host.remote_url = lambda relay: f'ws://127.0.0.1:{relay_port}/_remote'

    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    stopping: list[asyncio.Event] = []

    async def serve() -> None:
        """The remote host as the dashboard server runs it, until the test quits."""
        stopping.append(asyncio.Event())
        task = asyncio.create_task(remote_host.manage(tick=0.2))
        await stopping[0].wait()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        # What the hosts left running ends before the loop stops, quietly.
        rest = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        for left in rest:
            left.cancel()
        await asyncio.gather(*rest, return_exceptions=True)

    host = asyncio.run_coroutine_threadsafe(serve(), loop)
    hooks: dict[str, dict] = {}

    def announced(key_hash: str) -> bool:
        entry = remote_host._hosts.get(public_relay)
        return bool(entry) and key_hash in entry[0]._announced

    def until(check, what: str, timeout: float = 30.0):
        deadline = time.monotonic() + timeout
        while not (found := check()):
            if time.monotonic() > deadline:
                raise TimeoutError(f'{what} did not happen in time')
            time.sleep(0.05)
        return found

    def ask_hook(kind: str) -> dict:
        tool_input = {'command': 'go test ./cmd/... -run Relay'} if kind == 'permission' else {'questions': [{
            'question': QUESTION, 'header': 'Relay', 'multiSelect': False,
            'options': [{'label': 'Local', 'description': 'The loopback relay'},
                        {'label': 'Staging', 'description': 'The staging relay'}]}]}
        payload = {'session_id': BOARD.split(':')[1], 'tool_name': 'Bash' if kind == 'permission' else 'AskUserQuestion',
                   'tool_input': tool_input, 'cwd': str(ROOT)}
        known = {p['id'] for p in permission_prompts.pending(data)}
        result: dict = {}
        thread = threading.Thread(target=lambda: result.update(output=permission_prompts.wait(payload, data, 120)),
                                  daemon=True)
        thread.start()
        prompt = until(lambda: next((p['id'] for p in permission_prompts.pending(data) if p['id'] not in known), None),
                       'the prompt')
        hooks[prompt] = {'thread': thread, 'result': result}
        return {'prompt': prompt}

    forwarded: list[dict] = []

    def link_devices() -> dict:
        """Devices linked with this one (ADR 0535): buildbox online and letting
        this device answer, den online but not letting it, the Mac offline,
        and hearth letting this device start sessions there but not answer.
        Stand-ins for what this device lists and forwards over its live links,
        which tests/test_remote_forwarding.py runs for real."""
        from imprint import remote_forward
        linked = [
            {'fingerprint': 'f-buildbox', 'name': 'buildbox', 'online': True, 'granted': True, 'starts': True,
             'seen_at': time.time(),
             'agents': [card('buildbox-1', 'claude-code', 'infra', 'working', name='forge')]},
            {'fingerprint': 'f-den', 'name': 'den', 'online': True, 'granted': False, 'seen_at': time.time(),
             'agents': []},
            {'fingerprint': 'f-mac', 'name': 'Mac', 'online': False, 'granted': False, 'seen_at': time.time() - 7200,
             'agents': []},
            {'fingerprint': 'f-hearth', 'name': 'hearth', 'online': True, 'granted': False, 'starts': True,
             'seen_at': time.time(), 'agents': []},
        ]

        async def views(controller):
            return [{**device, 'agents': [] if quiet[0] else device['agents'],
                     'counts': live_link._counts([] if quiet[0] else device['agents'])} for device in linked]

        async def forward(controller, device, op, body, *, timeout=None):
            forwarded.append({'device': device, 'op': op, 'body': body, 'controller': controller['name']})
            if device == 'f-hearth' and op in ('start_options', 'start'):
                from imprint import remote_start
                if op == 'start_options':
                    return {'workspaces': ['default'], 'projects': [], 'ideas': {'dir': '~/istaryo-ideas', 'place': 'Ubuntu'},
                            'clients': {'': [], 'Ubuntu': [{'client': 'cursor', 'label': 'Cursor', 'modes': [],
                                                            'available': True, 'reason': None}]},
                            'max': 4, 'running': 0}
                request = remote_start.check(body.get('request'))
                starts.append({**request, 'source': f"{controller['name']} via fixture-device", 'device': device})
                return {'session': {'id': f'started-{len(starts)}', 'project': remote_start.slug(request['idea']),
                                    'state': 'starting'}}
            if device != 'f-buildbox':
                raise live_link.LinkError(f'{device} is offline')
            if op == 'trail':
                return {'client': 'claude-code', 'entries': [{'id': '0:0', 'kind': 'reply', 'text': 'A reply on buildbox.',
                                                              'at': time.time() - 30}],
                        'start': 0, 'next': 1, 'size': 1, 'more_before': False, 'messages': [], 'transcript': True}
            if op == 'message':
                return {'message': {'id': 'm-buildbox', 'text': body['text'], 'state': 'delivered', 'via': 'inbox',
                                    'sent_at': time.time()}}
            raise live_link.LinkError(f'{op} is not in this fixture')

        remote_forward.views, remote_forward.forward = views, forward
        return {}

    def state() -> dict:
        run = store.get(RUN) or {}
        found = remote_controllers.controllers()
        return {'messages': [m['text'] for m in agent_messages.messages(BOARD)], 'stop_reason': run.get('stop_reason'),
                'run_running': child.poll() is None, 'controllers': found,
                'remote_answers': [e['text'] for e in permission_prompts.remote_answers(data, sid)],
                'hosted': {'prompts': [e['text'] for e in hosted.record.since(0)[0] if e['kind'] == 'prompt'],
                           'cancels': HostedAgent.cancels, 'turn': hosted.turn}}

    def handle(command: dict) -> dict:
        op = command['op']
        if op == 'pair':
            pairing = remote_controllers.start_pairing('dashboard', relay=public_relay)
            from imprint import remote_crypto
            from urllib.parse import parse_qs
            token = remote_crypto.unb64(parse_qs(pairing['url'].split('#', 1)[1])['t'][0])
            until(lambda: announced(remote_crypto.pairing_hash(token)), 'announcing the pairing')
            return {'url': pairing['url'], 'pairing': pairing['id'], 'device': remote_controllers.device_hash()}
        if op == 'pairing':
            return remote_controllers.pairing_state(command['id'])
        if op == 'confirm':
            return remote_controllers.confirm(command['id'], command['code'], command['name'])
        if op == 'prompt':
            return ask_hook(command['kind'])
        if op == 'hook':
            hook = hooks[command['prompt']]
            hook['thread'].join(command.get('timeout', 30))
            return {'done': not hook['thread'].is_alive(), 'output': hook['result'].get('output')}
        if op == 'say':
            said[0] += 1
            with transcript.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps(reply(command['text'], time.time(), said[0])) + '\n')
            return {}
        if op == 'tools':
            # Tool calls the session makes while the page watches: each call,
            # then its result unless it still runs.
            with transcript.open('a', encoding='utf-8') as handle:
                for call in command['calls']:
                    said[0] += 1
                    at = time.time()
                    handle.write(json.dumps(claude(
                        'assistant', at, id=f'm{said[0]}', model='claude-opus-5-5', stop_reason='tool_use',
                        usage={'input_tokens': 1, 'output_tokens': 1},
                        content=[{'type': 'tool_use', 'id': call['id'], 'name': call['name'], 'input': call['input']}])) + '\n')
                    if 'result' in call:
                        handle.write(json.dumps(claude(
                            'user', at, role='user',
                            content=[{'type': 'tool_result', 'tool_use_id': call['id'],
                                      'content': [{'type': 'text', 'text': call['result']}],
                                      'is_error': call.get('error', False)}])) + '\n')
            return {}
        if op == 'state':
            return state()
        if op == 'notifications':
            return {'vapid': web_push.vapid_public_key(), 'sent': list(notifications)}
        if op == 'turn':
            state_name = command['state']
            prompts = [fake_prompt('p-notified', client='codex')] if state_name == 'needs_answer' else []
            others[:] = [item for item in others if item['id'] != command['agent']]
            others.append(card(command['agent'], 'codex', 'api', state_name,
                               activity={'since': time.time()}, prompts=prompts))
            return {}
        if op == 'revoke':
            return remote_controllers.revoke(command['controller'])
        if op == 'link':
            return link_devices()
        if op == 'forwarded':
            return {'forwarded': forwarded}
        if op == 'permit':
            [controller] = remote_controllers.controllers()
            return remote_controllers.change(controller['id'], permissions=command['permissions'])
        if op == 'quiet':
            quiet[0] = command['on']
            return {}
        if op == 'startable':
            return startable()
        if op == 'started':
            return {'starts': starts}
        raise ValueError(f'unknown op {op}')

    out.write(json.dumps({'ready': True, 'device': remote_controllers.device_hash()}) + '\n')
    out.flush()
    try:
        for line in sys.stdin:
            command = json.loads(line)
            if command['op'] == 'quit':
                break
            try:
                answer = {'ok': True, 'body': handle(command)}
            except Exception as error:  # the test reads why
                answer = {'ok': False, 'error': f'{type(error).__name__}: {error}'}
            out.write(json.dumps(answer, default=str) + '\n')
            out.flush()
    finally:
        if stopping:
            loop.call_soon_threadsafe(stopping[0].set)
        with contextlib.suppress(Exception):
            host.result(timeout=10)
        if child.poll() is None:
            child.kill()
        child.wait()
        loop.call_soon_threadsafe(loop.stop)
        agent_activity.end_session()
        agent_activity.close()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == '__main__':
    main()
