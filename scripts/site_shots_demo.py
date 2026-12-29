"""The demo workspace behind the website's screenshots (scripts/site-shots.py).

``seed`` fills the temporary data folder through the stores the app itself
uses: the Board, a chat, a reminder and two recordings. ``stand_in`` answers for what a
capture has no model, running agent or second computer for. Both the desktop
and the phone shots read the result from the same server, so they agree.

The cast: projects harbor, atlas and lighthouse, agents Ada and Cy, Alice at
alice-laptop, Sam at sam-workstation, and Northwind, their client. Keep ids,
paths, commands and settings out of what a page shows, and keep Istaryo's
own work out of the questions.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest.mock import patch

MINUTE, HOUR, DAY = 60, 3600, 86400

# The question Ada waits with: on Home, in her conversation and on the phone.
QUESTION = 'Northwind loses its connection for up to a minute. What should a paused upload do?'
OPTIONS = [('Wait and carry on', 'Keeps what was sent and continues when the connection is back.'),
           ('Start again', 'Simpler, but a large file is sent twice.')]

SEARCH = 'Why does the upload retry twice?'
# The paired devices' fingerprints, in the form real ones have: the pictures leave them out and are refused if one shows.
SAM, PHONE = '5e19c7a2', 'b04d83f6'
# The call with Northwind ended and the upload decision was made this many days before the capture;
# the recording, the search hits and Ada's conversation date it from here, so their month moves with it.
DECISION_DAYS_AGO = 61


@contextmanager
def _ago(seconds: float):
    """Let the stores record what happens inside as done ``seconds`` ago."""
    real = time.time
    with patch('time.time', lambda: real() - seconds):
        yield


def seed() -> dict:
    """Fill the data folder; returns the ids the capture opens."""
    tasks = _board()
    chat, reminder = _chat()
    _other_reminders()
    return {'tasks': tasks, 'chat': chat, 'reminder': reminder, 'recordings': _recordings()}


def _board() -> dict:
    from imprint import tasks
    ada = tasks.agent('conversation:ada', 'Ada', 'claude-code')
    cy = tasks.agent('conversation:cy', 'Cy', 'codex')
    ids: dict[str, str] = {}
    steps = []  # (how long ago, what happened): played oldest first, as the Board was used

    def add(key, title, project, *, days, priority='P2', status='ready', tags=(), feature=False, kind='task'):
        def step():
            criteria = ['It works on a slow connection'] if status == 'ready' and kind == 'task' else ()
            ids[key] = tasks.create(title, project=project, status=status, priority=priority, tags=tags, kind=kind, acceptance=criteria,
                                    feature=ids['northwind'] if feature else None)['id']
        steps.append((days * DAY, step))

    def work(key, actor, *, hours, note, following, finished=None, done=False):
        """Claimed ``hours`` ago; in Review ``finished`` hours ago, or still in work with a checkpoint minutes ago."""
        steps.append((hours * HOUR, lambda: tasks.claim(ids[key], actor=actor)))
        noted = 4 * MINUTE if finished is None else finished * HOUR

        def checkpoint():
            tasks.renew(actor['session'], active_at=time.time())  # as an agent's own server does while it works
            tasks.checkpoint(ids[key], note, next_step=following, actor=actor)
        steps.append((noted, checkpoint))
        if finished is not None:
            steps.append((noted - 1, lambda: tasks.move(ids[key], 'review', actor=actor)))
        if done:
            steps.append((noted - HOUR, lambda: tasks.move(ids[key], 'done')))

    add('northwind', 'Reliable uploads for Northwind', 'harbor', days=6, kind='feature', status='backlog', priority='P1')
    add('tour', 'Welcome tour for new accounts', 'lighthouse', days=5.6, tags=['onboarding'])
    add('size', 'Say how large a file may be', 'harbor', days=5.5, feature=True, tags=['uploads'])
    add('resume', 'Resume an upload after the connection drops', 'harbor', days=5, priority='P1', feature=True, tags=['uploads'])
    add('banner', 'Friendlier words when an upload fails', 'harbor', days=4.5, feature=True, tags=['copy'])
    add('tiles', 'Load the map twice as fast', 'atlas', days=4, priority='P1', tags=['maps'])
    add('speed', 'Show how long an upload will take', 'harbor', days=3, feature=True, tags=['uploads'])
    add('keys', 'Keyboard shortcuts for the map', 'atlas', days=2.5, tags=['maps'])
    add('guide', 'Write the guide for new customers', 'lighthouse', days=2, priority='P3', tags=['docs'])
    add('export', 'Export a route as a PDF', 'atlas', days=1.5, status='backlog', priority='P3', tags=['maps'])
    add('dark', 'Dark mode for the help pages', 'lighthouse', days=1, status='backlog', priority='P3', tags=['docs'])
    # Sam's computer reviews finished work, so Alice is asked only what is hers to say.
    steps.append((53 * HOUR, lambda: tasks.announce_dispatching(SAM, 'sam-workstation', True, roles=['work', 'review', 'land'])))
    steps.append((52 * HOUR, lambda: [tasks.choose_name(who['session'], who['name'], client=who['client']) for who in (ada, cy)]))
    work('tour', cy, hours=50, finished=47, done=True, note='Three steps, each skippable.', following='Review')
    work('size', ada, hours=30, finished=28, done=True, note='The limit shows beside the button.', following='Review')
    work('banner', cy, hours=5, finished=3, note='One sentence that says what to do next.', following='Review')
    steps.append((2.4 * HOUR, lambda: tasks.comment(ids['banner'], 'The new words are in. Shall I use the same ones in the email Northwind gets?',
                                                    to=['user'], actor=cy)))
    work('resume', ada, hours=2, note='A dropped upload keeps the parts it sent.', following='Settle what a paused upload does')
    work('tiles', cy, hours=1.5, note='Tiles come from the nearest copy.', following='Measure on a phone')
    for ago, step in sorted(steps, key=lambda one: -one[0]):
        with _ago(ago):
            step()
    for who in (ada, cy):
        tasks.renew(who['session'])
    return ids


def _next_thursday() -> datetime:
    day = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
    return day + timedelta(days=(3 - day.weekday()) % 7 or 7)


def _chat() -> tuple[str, str]:
    """A spoken question to Echo, its answer, and the reminder set from it."""
    from imprint import chat_store, schedule
    demo = _next_thursday()
    with _ago(2 * MINUTE):
        sid = chat_store.create_session(title='The Northwind demo', kind='voice')
        chat_store.append_message(sid, 'user', 'When is the Northwind demo, and is anything still open for it?')
        chat_store.append_message(sid, 'tool', 'Call with Northwind', tool_name='search', tool_args={'query': 'Northwind demo'})
        chat_store.append_message(
            sid, 'assistant',
            f'It is on **Thursday at 10:00**, with Sam presenting. Two things are still open:\n\n'
            '- **Resuming an upload after the connection drops.** Ada is on it and has a question for you.\n'
            '- **The words shown when an upload fails.** Cy wrote them and asks whether the email to Northwind should use them too.\n\n'
            'Showing how long an upload will take comes after the demo, as you agreed with them.')
        chat_store.append_message(sid, 'user', 'Remind me an hour before.')
        due = demo - timedelta(hours=1)
        args = {'message': 'Northwind demo at 10:00', 'at': due.isoformat(timespec='minutes')}
        result = schedule.tool_set_reminder(created_by='voice', **args)
        chat_store.append_message(sid, 'tool', result, tool_name='set_reminder', tool_args=args)
        chat_store.append_message(sid, 'assistant', f'Done. I will remind you on Thursday, {demo.day} {demo:%B}, at 9:00, on this computer and on your phone.')
    return sid, schedule.find(args['message'])['id']


def _other_reminders() -> None:
    from imprint import schedule
    schedule.create('reminder', message='Send Sam the welcome tour', at=f'{datetime.now() + timedelta(days=1):%Y-%m-%d} 14:00', created_by='chat')
    schedule.create('reminder', message='Look at what needs me', at=f'{datetime.now() + timedelta(days=1):%Y-%m-%d} 08:30', recurrence='daily')


# Who said what on the call the upload decision came from, by second.
CALL = [('Sam', 4, 'Thanks for making the time. How do the uploads go on the road?'),
        ('Mia', 11, 'Mostly well. When the connection drops, the app starts a film again and again, and every megabyte costs us.'),
        ('You', 24, 'Would you rather be asked than have it sent another time?'),
        ('Mia', 29, 'Yes. Ask us, and say plainly what happened.'),
        ('Sam', 35, 'Two tries, then a clear message.'),
        ('You', 39, 'Agreed. We will change it this week.')]


def _recordings() -> list[str]:
    """Two finished recordings, as the recorder and the transcription leave them."""
    from imprint import recordings
    made = []
    for title, project, hours, minutes, memories in (('Call with Northwind', 'harbor', DECISION_DAYS_AGO * 24, 18, 6), ('Welcome tour, first ideas', 'lighthouse', 26, 9, 3)):
        started = time.time() - hours * HOUR - minutes * MINUTE
        meta = {'id': f'{len(made) + 1:032x}', 'title': title, 'project': project, 'others': True, 'status': 'ready', 'started_at': started,
                'stopped_at': started + minutes * MINUTE, 'duration': minutes * MINUTE, 'error': '', 'memories': memories,
                'transcribed_at': started + minutes * MINUTE + 90, 'speakers': {}}
        folder = recordings._folder(meta['id'])
        folder.mkdir(parents=True)
        (folder / 'transcript.md').write_text(recordings.transcript(
            meta, [(who, {'start': at, 'end': at + 4, 'text': words}) for who, at, words in CALL], 'large-v3'), encoding='utf-8')
        recordings._write_meta(meta)
        made.append(meta['id'])
    return made


# ── What a capture cannot have for real ────────────────────────

def _agents(ids: dict) -> list[dict]:
    """The three agents at work on alice-laptop, as the Agents page reports them."""
    from imprint import tasks
    now = time.time()

    def agent(key, name, client, project, *, doing, ago, task=None, **over):
        state = tasks.get(ids[task]) if task else None
        return {'id': key, 'board_session': f'conversation:{key}', 'name': name, 'client': client, 'client_version': None, 'model': None,
                'directory': None, 'project': project, 'workspace': 'default', 'pid': 1, 'started_at': now - 2 * HOUR,
                'last_seen': now, 'state': 'working',
                'activity': {'kind': doing[0], 'label': doing[1], 'detail': '', 'since': now - ago, 'long': False},
                'task': state and {'id': state['id'], 'title': state['title'], 'status': state['status'], 'role': 'working',
                                   'stalling': False, 'next': (state['last_checkpoint'] or {}).get('next'), 'checkpoint_at': now - 4 * MINUTE},
                'dispatched': None, 'actions': [], 'tokens': None, 'transcript': True, 'last_call_at': now - ago, 'since': now - ago, **over}

    prompt = {'id': 'paused-upload', 'tool': 'AskUserQuestion', 'kind': 'question', 'description': None, 'preview': '', 'suggestions': [],
              'questions': [{'question': QUESTION, 'header': 'Paused uploads', 'multi': False,
                             'options': [{'label': label, 'description': why} for label, why in OPTIONS]}],
              'created_at': now - 2 * MINUTE, 'expires_at': None}
    return [
        agent('ada', 'Ada', 'claude-code', 'harbor', task='resume', doing=('asking', 'Needs your answer'), ago=2 * MINUTE,
              state='needs_answer', question=QUESTION, prompts=[prompt]),
        agent('cy', 'Cy', 'codex', 'atlas', task='tiles', doing=('testing', 'Testing'), ago=40),
        agent('guide', None, 'cursor', 'lighthouse', doing=('reading', 'Reading the welcome tour'), ago=15),
    ]


def _trail() -> dict:
    """Ada's conversation up to her question."""
    now = time.time()
    # Ada names the month the decision is dated in, the way the recording and the search date it.
    decided = datetime.fromtimestamp(now - DECISION_DAYS_AGO * DAY)

    def entry(kind, key, minutes, **fields):
        return {'kind': kind, 'id': key, 'at': now - minutes * MINUTE, **fields}

    def tool(key, minutes, label, detail, result):
        return [entry('tool', f't:{key}', minutes, call=key, tool='Edit', label=label, detail=detail, input='{}'),
                entry('result', f'r:{key}', minutes, call=key, text=result, error=False)]

    entries = [
        entry('prompt', 'p1', 118, text='Take the Task about resuming uploads. Northwind sends large files over a poor connection.'),
        entry('reply', 'a1', 117, text=f'I looked in memory first. In {decided:%B} you and Sam decided that an upload **tries twice and then asks the '
                                       'person**, because Northwind pays for its data. I will keep that and add the resume on top.'),
        *tool('c1', 90, 'Editing the upload', 'keeps the parts already sent', 'Saved'),
        *tool('c2', 61, 'Testing', 'a connection that drops in the middle', '14 passed'),
        entry('reply', 'a2', 60, text='An upload that drops now keeps the parts it already sent, and the test with a broken connection passes.'),
        entry('prompt', 'p2', 22, text='Good. Try it with the 2 GB film Northwind sent us.'),
        *tool('c3', 9, 'Testing', 'the 2 GB film, dropped three times', 'Finished, 41 MB sent twice'),
        entry('reply', 'a3', 3, text='It arrives whole after three drops, and only 41 MB of the 2 GB were sent twice.\n\n'
                                     'One thing is yours to decide: how a paused upload behaves while the connection is away.'),
    ]
    return {'client': 'claude', 'entries': entries, 'start': 0, 'next': 1, 'size': 1, 'more_before': False, 'messages': [], 'transcript': True}


def _summary() -> dict:
    now = time.time()
    month = datetime.now().replace(day=1)
    months = [31, 60, 96, 150, 172, 240, 188, 210]
    timeline = []
    for back, count in zip(range(len(months) - 1, -1, -1), months):
        year, number = divmod(month.year * 12 + month.month - 1 - back, 12)
        timeline.append({'month': f'{year}-{number + 1:02}', 'count': count})
    recent = [('Planning the Northwind demo', 'harbor', 'conversation', 14, 6), ('Why the map loads slowly on a phone', 'atlas', 'conversation', 52, 4),
              ('Northwind brief.pdf', 'harbor', 'document', 130, 12), ('Welcome tour, first draft', 'lighthouse', 'document', 210, 5)]
    return {'workspace': 'default', 'total': sum(months), 'project_count': 3, 'source_count': 64, 'topic_count': 18, 'lang_count': 3,
            'domain_count': 6, 'tag_pending': 0, 'added_7d': 58,
            'projects': [['harbor', 520], ['atlas', 388], ['lighthouse', 239]], 'topics': [['uploads', 164], ['maps', 131], ['onboarding', 72]],
            'types': [['conversation', 610], ['document', 402], ['decision', 135]], 'langs': [['typescript', 210], ['python', 96], ['markdown', 88]],
            'domains': [['ui', 240], ['api', 180]], 'layers': [['ui', 260], ['api', 170]], 'timeline': timeline,
            'recent': [{'source': title, 'title': title, 'project': project, 'type': kind, 'timestamp': now - minutes * MINUTE, 'memories': count}
                       for title, project, kind, minutes, count in recent],
            'built_at': now, 'age': 0, 'stale': False, 'refreshing': False}


def _hits() -> dict:
    now = time.time()

    def hit(key, title, source, text, kind, days):
        return {'id': key, 'label': title, 'content': text, 'project': 'harbor', 'source': source, 'type': kind, 'chunk_index': 0,
                'match_type': 'hybrid', 'similarity': 0.9, 'source_hash': '', 'source_mtime': now - days * DAY,
                'tags': {'lang': '', 'layer': '', 'kind': '', 'domain': [], 'topics': ['uploads']}}

    nodes = [
        hit('decision', 'An upload tries twice, then asks', 'Decision by Alice and Sam',
            'An upload that fails tries again twice, then stops and asks the person.\n\n'
            'Why twice: Northwind pays for the data it sends, and in the trial a third try almost never helped. '
            'Two tries got 97 of 100 failed uploads through; five tries got 98.\n\n'
            'Decided by Alice and Sam on the call with Northwind. Ada changed the upload the same day.', 'decision', DECISION_DAYS_AGO),
        hit('call', 'Northwind pays for every megabyte', 'Recording: call with Northwind',
            'Their drivers send photos and films from the road. Every megabyte costs them, so they would rather be asked than have a large '
            'file sent again and again.\n\nSam: two tries, then a clear message. Alice agreed.', 'conversation', DECISION_DAYS_AGO),
    ]
    return {'nodes': nodes, 'total': len(nodes)}


def _peers() -> list[dict]:
    now = time.time()

    def pair(name, fingerprint, system, user, ago, **over):
        return {'id': f'pair-{user}', 'peer': {'hostname': name, 'fingerprint': fingerprint, 'user': user, 'os': system}, 'workspace': 'default',
                'remote_workspace': 'default', 'relay': 'wss://sync.quentistaryo.com', 'direction': 'both', 'enabled': True, 'state': 'active',
                'created_at': now - 40 * DAY, 'last_sync': now - ago, 'last_checked': now - ago, 'last_seen': now - 5, 'last_error': '',
                'last_result': None, 'activity': None, 'lets_peer_answer': True, 'lets_peer_start': False, 'lets_peer_automode': False,
                'lets_peer_dispatch': False, 'lets_peer_connectors': False, **over}

    return [pair('sam-workstation', SAM, 'windows', 'sam', 20, workspace='northwind', remote_workspace='northwind', lets_peer_answer=False),
            pair('alice-phone', PHONE, 'android', 'alice', 40)]


CONNECTED = ('claude-code', 'codex', 'cursor')
CLIENTS = [('claude-code', 'Claude Code'), ('codex', 'Codex'), ('cursor', 'Cursor'), ('claude-desktop', 'Claude Desktop'),
           ('chatgpt-desktop', 'ChatGPT Desktop'), ('copilot', 'GitHub Copilot'), ('cline', 'Cline'), ('opencode', 'OpenCode'),
           ('grok', 'Grok'), ('openclaw', 'OpenClaw')]


def _no_store(*_args, **_options):
    raise RuntimeError('The demo has no memory store: stand in for what reads it')


def _no_dispatcher(*_args, **_options):
    raise LookupError('The demo runs no Dispatcher')  # the Board then leaves its switches out


def stand_in(ids: dict) -> None:
    """Replace, in this process only, what needs a model, an agent or a second computer."""
    from imprint import agents_live, api, chat, cli_viz, commands, dashboard_summary, organize, qdrant_runner, sync_pairs, token_days, updates
    from imprint.dispatch import status as dispatch_status

    def report(*_args, **_options) -> dict:
        agents = _agents(ids)
        count = {state: sum(agent['state'] == state for agent in agents) for state in ('needs_answer', 'working', 'waiting', 'idle')}
        return {'now': time.time(), 'device': 'alice', 'agents': agents, 'others': [], 'counts': {**count, 'others': 0}, 'today': [], 'devices': []}

    def tokens(now, _peers_):
        days = token_days.dates(now)
        use = {'new_input': 310_000, 'cached_input': 5_400_000, 'output': 64_000}
        here = {'days': {day: {'claude-code': {k: int(v * (0.5 + (i * 7 % 10) / 10)) for k, v in use.items()}} for i, day in enumerate(days)},
                'models': {}, 'rate': {'output_per_s': 86.0, 'agents': 3, 'series': []}}
        today = here['days'][days[-1]]['claude-code']
        week = {k: sum(here['days'][day]['claude-code'][k] for day in days[-7:]) for k in use}
        return {'now': now, 'days': days, 'devices': [{'fingerprint': None, 'name': 'alice-laptop', 'here': True, 'online': True, 'report_at': now, **here}],
                'totals': {'today': today, 'week': week, 'rate': {'output_per_s': 86.0, 'agents': 3}}}

    chat_status = chat.status
    agents_live.live = agents_live.answer_report = report
    agents_live.with_devices = lambda found: {**found, 'devices': []}
    agents_live.conversation = lambda *_args, **options: {**_trail(), **({'entries': []} if options.get('after') is not None else {})}
    token_days.dashboard = tokens
    dashboard_summary.get = lambda *_args, **_options: _summary()
    cli_viz.search_nodes = lambda *_args, **_options: _hits()
    organize.review = lambda *_args, **_options: {'workspace': 'default', 'proposals': [], 'profiles': [], 'last_run': None}
    qdrant_runner.client = _no_store
    cli_viz.build_project_list = lambda *_args, **_options: {
        'projects': [{'name': name, 'count': count, 'color': color} for (name, count), color in zip(_summary()['projects'], ('#60a5fa', '#34d399', '#fbbf24'))],
        'total': _summary()['total']}
    dispatch_status.status = _no_dispatcher
    updates.check = lambda *_args, **_options: {'current': 'demo', 'latest': 'demo', 'update_available': False}
    sync_pairs.pairs = lambda **_options: _peers()
    commands.clients = lambda: [{'name': name, 'label': label, 'connected': name in CONNECTED} for name, label in CLIENTS]
    chat.status = lambda: {**chat_status(), 'model_ready': True, 'model_file': 'Qwen3.5 4B.gguf', 'error': None}
    api._CACHED_VERSION = 'demo'
