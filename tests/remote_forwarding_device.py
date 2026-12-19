"""One device of tests/test_remote_forwarding.py, in a process of its own
(ADR 0519): its live links as the dashboard server runs them and, on the
first device, the remote host its controller joins.

Arguments: the repository, ``first`` or ``second``, the relay, the other
device's fingerprint. ``IMPRINT_DATA_DIR`` names its data folder, where the
test saved its pairs. Commands arrive as JSON lines on stdin; each answer is
one JSON line on stdout.

The second device runs a Claude Code session with remote control on: a
Dispatched run with its Task and a running process, whose permission prompts
go through the real hook (``permission_prompts.wait``), its messages through
``agent_messages`` and Stop through the Dispatcher. Beside it, a hosted
Cursor session whose agent stands in for Cursor's ACP connection, as
tests/test_remote_host.py has it, for prompts and cancels (ADR 0514), a
session with the switch off and one in the private workspace. Live's report is the one
thing stood in for, as tests/test_remote_host.py does.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

BOARD = 'conversation:aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
RUN = 'fixture-run'


def main() -> None:
    repo, role, relay, peer = sys.argv[1:5]
    sys.path.insert(0, repo)
    sys.path.insert(0, str(Path(repo) / 'tests'))
    out = sys.stdout
    sys.stdout = sys.stderr  # answers alone go to the test
    home = tempfile.mkdtemp(prefix='remote-forwarding-home-')
    os.environ['HOME'] = home  # nothing here reads the person's client profiles
    for key in ('IMPRINT_DISPATCH_RUN', 'IMPRINT_HOSTED_SESSION'):
        os.environ.pop(key, None)
    # A session a controller starts here runs the stand-in for Cursor's ACP agent (ADR 0515).
    launcher = Path(home) / 'cursor-agent'
    launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{Path(repo) / "tests" / "fake_acp_agent.py"}" "$@"\n',
                        encoding='utf-8')
    launcher.chmod(0o755)
    ideas, project = Path(home) / 'ideas', Path(home) / 'fixture'
    project.mkdir()
    os.environ.update({'IMPRINT_DISPATCH_CURSOR_COMMAND': str(launcher), 'IMPRINT_REMOTE_IDEAS_DIR': str(ideas),
                       'FAKE_ACP_LOG': str(Path(home) / 'acp.log'), 'FAKE_ACP_PIDS': str(Path(home) / 'pids.json')})

    from imprint import (agent_activity, agent_messages, config, live_link, permission_prompts, processes,
                         remote_controllers, remote_host, sync_pairs, tasks, workspace_policy)
    from imprint.dispatch import store
    from imprint.hosted import sessions as hosted_sessions
    from remote_client import ORIGIN

    workspace_policy.map_project('fixture', str(project), 'default')
    hosted_sessions.Session._learn = lambda self: None   # learning needs a vector store

    data = config.get_data_dir()
    on = {'on': True}

    def card(id_, workspace='default', switch=on, **extra):
        return {'id': id_, 'name': id_, 'client': 'claude-code', 'project': 'fixture', 'workspace': workspace,
                'state': 'working', 'activity': {'kind': 'thinking', 'label': 'Thinking', 'since': time.time()},
                'prompts': [], 'remote_control': switch, 'dispatched': None, 'task': None, 'messages': [],
                'hosted': False, **extra}

    child = sid = task = hosted = None
    hooks: dict[str, dict] = {}
    acp_calls: list[str] = []
    acp_notified: list[str] = []
    if role == 'first':
        remote_controllers.viewer_origin = lambda: ORIGIN
        # The Python controller uses the loopback test relay without TLS.
        remote_controllers._pairing_relay = lambda address: relay
        shown = [card('a1')]

        def report():
            return {'now': time.time(), 'device': 'first', 'agents': shown}
    else:
        sid = agent_activity.start_session(None, 'default')
        agent_activity.name_client('claude-code', '2.1')
        agent_activity.set_board(BOARD)
        task = tasks.create('Fixture task', project='fixture', acceptance=['x'], status='ready', workspace='default')
        tasks.claim(task['id'], actor=tasks.agent(BOARD, client='claude-code'), workspace='default')
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'], start_new_session=True)
        store.add({'id': RUN, 'workspace': 'default', 'task': task['id'], 'project': 'fixture', 'title': 'Fixture task',
                   'role': 'work', 'client': 'claude-code', 'session': BOARD, 'pid': child.pid,
                   'pid_started': processes.started(child.pid)})
        from imprint.hosted import clients, sessions

        class ACP:
            """The agent of an opened, idle hosted session: a turn runs until it is cancelled."""
            turns: list = []

            def call(self, method, params):
                turn = concurrent.futures.Future()
                self.turns.append(turn)
                acp_calls.append(''.join(block['text'] for block in params['prompt']))
                return turn

            def notify(self, method, params):
                acp_notified.append(method)
                for turn in self.turns:  # it stops on its own reader thread, after the cancel
                    if not turn.done():
                        threading.Timer(.1, turn.set_result, ({'stopReason': 'cancelled'},)).start()

            def respond(self, request, result):
                pass

        hosted = sessions.Session(clients.CURSOR, 'fixture', 'default', None, None)
        hosted.conn, hosted.acp_session, hosted.state = ACP(), 'acp-1', 'ready'
        sessions._sessions[hosted.id] = hosted
        others = [card(hosted.id, client='cursor-hosted', hosted=True, state='idle'),
                  card('off-1', switch={'on': False}), card('private-1', workspace='private')]

        def report():
            prompts = [p for p in permission_prompts.pending(data) if not p.get('answered')]
            own = card(sid, board_session=BOARD, prompts=prompts, dispatched={'run': RUN, 'role': 'work'},
                       state='needs_answer' if prompts else 'working', task={'id': task['id'], 'title': 'Fixture task'})
            return {'now': time.time(), 'device': 'second', 'agents': [own, *others]}

    live_link._report = report
    live_link.PUSH_EVERY = 0.5

    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    stopping = asyncio.Event()

    async def serve():
        running = [asyncio.create_task(live_link.manage(tick=0.2, report=report))]
        if role == 'first':
            running.append(asyncio.create_task(remote_host.manage(tick=0.2)))
        await stopping.wait()
        for one in running:
            one.cancel()
        await asyncio.gather(*running, return_exceptions=True)

    served = asyncio.run_coroutine_threadsafe(serve(), loop)

    def until(check, what, timeout=60.0):
        deadline = time.monotonic() + timeout
        while not (found := check()):
            if time.monotonic() > deadline:
                raise TimeoutError(f'{what} did not happen in time: {live_link.peers()}')
            time.sleep(0.05)
        return found

    def link_state():
        return next((p for p in live_link.peers() if p['fingerprint'] == peer), {})

    def announced(key_hash):
        entry = remote_host._hosts.get(relay)
        return bool(entry) and key_hash in entry[0]._announced

    def ask_hook():
        payload = {'session_id': BOARD.split(':')[1], 'tool_name': 'Bash', 'tool_input': {'command': 'printf hi'}}
        known = {p['id'] for p in permission_prompts.pending(data)}
        result: dict = {}
        thread = threading.Thread(target=lambda: result.update(output=permission_prompts.wait(payload, data, 120)),
                                  daemon=True)
        thread.start()
        prompt = until(lambda: next((p['id'] for p in permission_prompts.pending(data) if p['id'] not in known), None),
                       'the prompt')
        hooks[prompt] = {'thread': thread, 'result': result}
        return {'prompt': prompt}

    def handle(command):
        op = command['op']
        if op == 'online':
            return until(lambda: link_state().get('online') and link_state(), 'the live link')
        if op == 'pair':
            from imprint import remote_crypto
            from urllib.parse import parse_qs
            pairing = remote_controllers.start_pairing('dashboard', relay=relay)
            token = remote_crypto.unb64(parse_qs(pairing['url'].split('#', 1)[1])['t'][0])
            until(lambda: announced(remote_crypto.pairing_hash(token)), 'announcing the pairing')
            return {'url': pairing['url'], 'pairing': pairing['id']}
        if op == 'confirm':
            return remote_controllers.confirm(command['id'], command['code'], command['name'],
                                              workspaces=command.get('workspaces'),
                                              permissions=command.get('permissions',
                                                                      remote_controllers.DEFAULT_PERMISSIONS))
        if op == 'revoke':
            return remote_controllers.revoke(command['controller'])
        if op == 'grant':
            if command.get('kind') == 'start':
                sync_pairs.set_lets_peer_start(command['pair'], command['on'])
            else:
                sync_pairs.set_lets_peer_answer(command['pair'], command['on'])
            return {}
        if op == 'started':
            log = Path(os.environ['FAKE_ACP_LOG'])
            return {'sessions': [{'id': s.id, 'project': s.project, 'workspace': s.workspace, 'remote': s.start_remote,
                                  'path': s.place.get('path'),
                                  'notices': [e['text'] for e in hosted_sessions.conversation(s.id)['entries']
                                              if e['kind'] == 'notice']}
                                 for s in hosted_sessions.running() if hosted is None or s is not hosted],
                    'ideas': sorted(p.name for p in ideas.iterdir()) if ideas.exists() else [],
                    'git': sorted(p.parent.name for p in ideas.glob('*/.git')) if ideas.exists() else [],
                    'project': str(project),
                    'acp': log.read_text(encoding='utf-8') if log.exists() else ''}
        if op == 'prompt':
            return ask_hook()
        if op == 'hook':
            hook = hooks[command['prompt']]
            hook['thread'].join(command.get('timeout', 30))
            return {'done': not hook['thread'].is_alive(), 'output': hook['result'].get('output')}
        if op == 'state':
            run = store.get(RUN) or {}
            return {'messages': [m['text'] for m in agent_messages.messages(BOARD)],
                    'remote_answers': [e['text'] for e in permission_prompts.remote_answers(data, sid)],
                    'pending': [p['id'] for p in permission_prompts.pending(data) if not p.get('answered')],
                    'stop_reason': run.get('stop_reason'), 'run_running': child.poll() is None,
                    'comments': [c['text'] for c in tasks.get(task['id'], workspace='default')['comments']],
                    'agent': sid, 'acp_calls': acp_calls, 'acp_notified': acp_notified,
                    'turn': bool(hosted.turn)}
        raise ValueError(f'unknown op {op}')

    out.write(json.dumps({'ready': True, 'agent': sid, 'hosted': hosted.id if hosted else None}) + '\n')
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
        for started in hosted_sessions.running():
            if started is not hosted:
                with contextlib.suppress(Exception):
                    started.stop('The test ended.')
        loop.call_soon_threadsafe(stopping.set)
        with contextlib.suppress(Exception):
            served.result(timeout=10)
        if child is not None:
            if child.poll() is None:
                child.kill()
            child.wait()
        loop.call_soon_threadsafe(loop.stop)
        with contextlib.suppress(Exception):
            agent_activity.end_session()
        agent_activity.close()
        shutil.rmtree(home, ignore_errors=True)


if __name__ == '__main__':
    main()
