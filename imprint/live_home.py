"""Work a linked device does for a satellite (ADR 0512).

Only the serving device imports the stores and the model. A request always
arrives here with a workspace chosen through the live pair.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import mimetypes
import re
import secrets
import sqlite3
import sys
import threading
import time
from typing import Callable, Iterator

from .live_link import LinkError
from .redaction import redact

_recording = threading.Lock()


def record(op: str, workspace: str, remote_device: str) -> None:
    """Keep the same attribution as an agent action, without the person's text."""
    from . import config
    if workspace not in config.get_known_workspaces():
        raise LinkError('That workspace no longer exists')
    path = config.get_data_dir() / 'live-requests.jsonl'
    entry = {'at': time.time(), 'op': op, 'workspace': workspace, 'remote_device': remote_device}
    with _recording:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as log:
            log.write(json.dumps(entry) + '\n')


def _text(body: dict, key: str, limit: int | None = None) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value.strip() or (limit is not None and len(value) > limit):
        raise LinkError(f'Invalid {key}')
    return value


def search(body: dict) -> str | dict:
    """The ranked results as text, or with ``nodes: true`` as memory nodes (ADR 0558)."""
    from . import read_api
    query = _text(body, 'query', 4000)
    if body.get('nodes') is True:
        return search_nodes(query, body)
    # Keep search_response's internal reader and session hooks off the wire.
    options = {key: body[key] for key in ('workspace', 'project', 'type', 'lang', 'layer', 'kind', 'domain',
                                          'limit', 'offset', 'mode', 'source', 'detail', 'max_chars') if key in body}
    return redact(read_api.search(query, **options))


SEARCH_NODES = 30  # memory nodes one search sends at most, as many as the desktop's Search page lists
NODE_ID = 128  # characters of a memory's id
NODE_TITLE = 120  # characters of a node's title
NODE_NAME = 128  # characters of a node's project or type
NODE_SOURCE = 256  # characters of a node's source
NODE_TAG, NODE_TAGS = 64, 10  # characters of one tag, and domains or topics kept of each
SNIPPET = 300  # characters of the content around the query a result shows
CONTENT = 2000  # characters of it at most for a satellite whose own server writes the answer (ADR 0670)
SEARCH_BOUND = 256 << 10  # the most one answer of nodes takes of its frame
MEMORY_CHARS = 32_000  # characters of an opened memory's content
MATCHES = ('semantic', 'lexical', 'hybrid')


def _when(row: dict) -> float | None:
    """When a memory was first recorded, else stored here."""
    for key in ('recorded_at', 'timestamp'):
        value = row.get(key)
        if type(value) in (int, float) and 0 < value < float('inf'):
            return value
    return None


def _tags(tags) -> dict:
    tags = tags if isinstance(tags, dict) else {}
    out = {key: _line(str(tags.get(key) or ''), NODE_TAG) for key in ('lang', 'layer', 'kind')}
    for key in ('domain', 'topics'):
        values = tags.get(key) if isinstance(tags.get(key), list) else []
        out[key] = [tag for tag in (_line(str(value), NODE_TAG) for value in values[:NODE_TAGS]) if tag]
    return out


def _node(row: dict, content: str) -> dict:
    """A memory as a satellite sees it in a list or opened: its id, where it
    came from and when, its tags; ``content`` is already redacted."""
    from .cli_viz import _extract_label
    source = str(row.get('source') or '')
    return {'id': str(row.get('id') or '')[:NODE_ID],
            'title': _line(_extract_label(content, source), NODE_TITLE),
            'project': _line(str(row.get('project') or ''), NODE_NAME),
            'type': _line(str(row.get('type') or ''), NODE_NAME),
            'source': _line(source, NODE_SOURCE),
            'tags': _tags(row.get('tags')),
            'time': _when(row)}


def _snippet(content: str, query: str) -> str:
    """The stretch of ``content`` around the query's words, on one line."""
    from .mcp_output import excerpt
    text, start, _ = excerpt(content, query, SNIPPET)
    shown = ' '.join(text.split())
    return ('…' if start else '') + shown + ('…' if start + len(text) < len(content) else '')


def search_nodes(query: str, body: dict) -> dict:
    """The relevant results as memory nodes, as the desktop's Search page lists
    them: each with a snippet, never its whole content (ADR 0558). The content is
    redacted whole before the snippet is cut from it. ``content`` asks for that
    many characters around the query too, as they were written (ADR 0670)."""
    from . import read_api, retrieval
    from .cli_viz import search_nodes as ranked
    from .embeddings import ModelNotDownloaded
    from .mcp_output import excerpt
    filters = {}
    for key in ('project', 'type', 'domain', 'mode'):
        value = body.get(key, '')
        if not isinstance(value, str) or len(value) > NODE_NAME:
            raise LinkError(f'Invalid {key}')
        filters[key] = value
    limit = body.get('limit', 10)
    if type(limit) is not int or not 1 <= limit <= SEARCH_NODES:
        raise LinkError('Invalid limit')
    room = body.get('content', 0)
    if type(room) is not int or not 0 <= room <= CONTENT:
        raise LinkError('Invalid content')
    try:
        found = ranked(query, project=filters['project'], type_=filters['type'], domain=filters['domain'], limit=limit,
                       mode=filters['mode'] or 'hybrid', workspace=body['workspace'])
    except (ValueError, ModelNotDownloaded) as error:
        raise LinkError(_line(str(error), 200)) from None
    nodes = []
    for row in found['nodes']:
        if not retrieval.relevant(row, read_api.RELEVANCE_THRESHOLD, read_api.RELEVANCE_LEXICAL_MIN):
            continue  # as compact search hides it (ADR 0364)
        content = redact(str(row.get('content') or ''))
        match = row.get('match_type')
        nodes.append({**_node(row, content), 'snippet': _snippet(content, query),
                      **({'content': excerpt(content, query, room)[0]} if room else {}),
                      'score': round(float(row.get('similarity') or 0), 3),
                      'match': match if match in MATCHES else 'semantic'})
    answer = {'nodes': nodes, 'notes': [_line(note, 200) for note in found.get('notes', [])]}
    while answer['nodes'] and len(json.dumps(answer)) > SEARCH_BOUND:
        answer['nodes'].pop()
    return answer


def memory(body: dict) -> dict:
    """One memory of the shared workspace, opened from a search result: its
    content redacted whole, then cut to ``MEMORY_CHARS`` (ADR 0558)."""
    from .cli_viz import get_memory
    memory_id = _text(body, 'id', NODE_ID)
    found = get_memory(memory_id, workspace=body['workspace'])
    if found.get('error'):
        raise LinkError('That memory is not in the shared workspace')
    content = redact(str(found.get('content') or ''))
    return {**_node({**found, 'id': memory_id}, content), 'content': content[:MEMORY_CHARS], 'length': len(content),
            'truncated': len(content) > MEMORY_CHARS}


def recall(body: dict) -> str:
    from .recall import run
    budget = body.get('max_chars', 4000)
    if type(budget) is not int or not 1200 <= budget <= 12000:
        raise LinkError('Invalid max_chars')
    return redact(run(_text(body, 'question', 4000), body.get('plan'), budget, body.get('condense', True),
                      body['workspace'], linked=True))


SUMMARY_RECENT = 10  # recently added sources a satellite sees (ADR 0557)
SUMMARY_TITLE = 120  # characters of a recent source's title
SUMMARY_NAME = 128  # characters of a project's or this device's name
SUMMARY_BOUND = 32 << 10  # the most one summary answer takes of its frame
SUMMARY_COUNTS = ('total', 'added_7d', 'project_count', 'source_count', 'topic_count', 'lang_count')


def _count(value) -> int:
    return value if type(value) is int and value >= 0 else 0


def _basename(source: str) -> str:
    return source.replace('\\', '/').rstrip('/').rsplit('/', 1)[-1] or source


def _recent_source(item: dict) -> dict:
    """A recently added source as a satellite sees it: what Home's list shows
    of it, without the source's path or address on this device."""
    source = str(item.get('source') or '')
    title = str(item.get('title') or '')
    conversation = bool(title) or item.get('type') == 'conversation' or source.lower().endswith('.jsonl')
    at = item.get('timestamp')
    return {'title': _line(title or _basename(source), SUMMARY_TITLE),
            'project': _line(str(item.get('project') or ''), SUMMARY_NAME),
            'kind': 'conversation' if conversation else 'document',
            'time': at if type(at) in (int, float) else None,
            'memories': _count(item.get('memories'))}


def summary(body: dict) -> dict:
    """The shared workspace's counts and newest sources, as Home shows them
    (ADR 0557). The Breakdown's lists, Needs attention and Ingestion
    progress stay on this device."""
    from . import dashboard_summary
    from .device import device_name
    data = dashboard_summary.get(body['workspace'], recent=SUMMARY_RECENT)
    answer = {
        'device': _line(device_name(), SUMMARY_NAME),
        'built_at': data['built_at'],
        'stale': data.get('stale') is True,
        **{key: _count(data.get(key)) for key in SUMMARY_COUNTS},
        'timeline': [{'month': str(month.get('month'))[:7], 'count': _count(month.get('count'))}
                     for month in data.get('timeline', [])[:dashboard_summary.MONTHS] if isinstance(month, dict)],
        'recent': [_recent_source(item) for item in data.get('recent', [])[:SUMMARY_RECENT] if isinstance(item, dict)],
    }
    while answer['recent'] and len(json.dumps(answer)) > SUMMARY_BOUND:
        answer['recent'].pop()
    return answer


def notes_assist(body: dict) -> dict:
    from . import person_notes as notes
    action = body.get('action')
    note = body.get('note')
    text = _text(note, 'body') if isinstance(note, dict) else _text(body, 'note')
    suggest = {'title': notes.suggest_title, 'summarize': notes.suggest_summary, 'tidy': notes.suggest_tidy}
    if not isinstance(action, str) or action not in suggest:
        raise LinkError('Unknown Note action')
    try:
        return {'suggestion': suggest[action](text)}
    except notes.NoteError as error:
        raise LinkError(str(error)) from error


def _file(file: dict) -> tuple[str, str]:
    """Extract bytes supplied by the satellite. A name is never a local path."""
    from . import extractors, source_state
    name = _text(file, 'name', 255)
    if any(c in name for c in '/\\:') or not name.isprintable() or source_state.secret_name(name):
        raise LinkError('Invalid shared file name')
    try:
        data = base64.b64decode(_text(file, 'base64'), validate=True)
        mime = _text(file, 'mime', 255).partition(';')[0].strip().lower() if file.get('mime') else ''
        if not mime or mime == 'application/octet-stream':
            mime = mimetypes.guess_type(name)[0] or 'text/plain'
        if mime in ('text/plain', 'text/markdown', 'application/json') or mime.startswith('text/x-'):
            text = data.decode('utf-8-sig')
        else:
            text = '\n\n'.join(doc.text for doc in extractors.dispatch_by_mime(mime, data))
    except (ValueError, extractors.ExtractionError, extractors.ExtractorUnavailable) as error:
        raise LinkError('Cannot read this shared file') from error
    return redact(name), text


def ingest(body: dict, check: Callable[[], None]) -> dict:
    from . import ingest_core, vectorstore
    check()
    workspace = body['workspace']
    if sum(key in body for key in ('url', 'text', 'file')) != 1:
        raise LinkError('Send one URL, text or file')
    project = redact(_text(body, 'project', 128)) if 'project' in body else ('urls' if 'url' in body else 'ingested')
    if 'url' in body:
        from .browser_capture import capture_url
        from .cli_ingest_url import ingest_one
        from .extractors import url as url_ext
        try:
            source = capture_url(body['url'])
        except ValueError as error:
            raise LinkError('Share an HTTP(S) URL without embedded credentials') from error
        if redact(source) != source:
            raise LinkError('Remove credentials from the URL before sharing it')
        with url_ext.public_only():  # the phone must not reach this device's networks
            count, status = ingest_one(source, project, vectorstore.get_url_sources(workspace=workspace),
                                       workspace=workspace, before_store=check)
    else:
        if 'file' in body:
            if not isinstance(body['file'], dict):
                raise LinkError('Invalid shared file')
            name, text = _file(body['file'])
        else:
            text = _text(body, 'text')
            name = (redact(_text(body, 'name', 255)) if 'name' in body
                    else hashlib.sha256(redact(text).encode('utf-8')).hexdigest())
        source = 'capture/' + name
        count, status = ingest_core.store_inline_content(text, source, project, workspace=workspace, before_store=check)
    if status not in ('stored', 'skipped-unchanged'):
        raise LinkError('Nothing stored: ' + redact(status)[:180])
    return {'status': status, 'chunks': count, 'source': source, 'project': project, 'workspace': workspace}


def artifact_share(body: dict, check: Callable[[], str], asker: str) -> dict:
    """Make a Public link to one Version for the person at the satellite
    ``asker``, whose app took their PIN for it (ADR 0711): its address and
    expiry. Without ``hours`` nothing is made, and the answer says what a link
    would show and through which host, or with no host why this device cannot
    make one; ``held`` tells the reason of a Version it does not have apart."""
    from . import artifacts, sync_pairs
    from .artifacts import links
    from .artifacts.store import has_file
    check()
    workspace, hours = body['workspace'], body.get('hours')
    if hours is not None and type(hours) not in (int, float):
        raise LinkError('Invalid hours')
    try:
        state = artifacts.get(_text(body, 'artifact', NODE_ID), workspace)
    except LookupError:
        state = {'versions': []}
    # By its id alone: the latest, or a number, may be another one once the PIN is entered.
    wanted = _text(body, 'version', NODE_ID)
    version = next((v for v in state['versions'] if v['id'] == wanted), None)
    # A visitor is answered only by a device that holds every file (``links.answerable``).
    held = (version is not None and not version['pruned']
            and all(has_file(workspace, item['sha256']) for item in version['files']))
    if not held:
        why = 'This Version has not reached it. Let the two devices sync, then check again.'
        if hours is not None:
            raise LinkError(why)
        return {'host': None, 'reason': why, 'held': False}
    if hours is None:
        offer = links.offer(workspace, fresh=body.get('fresh') is True)
        return {**{key: offer[key] for key in ('host', 'reason', 'default_hours', 'max_hours', 'viewer_mode', 'viewer_host')},
                'held': True, 'title': state['title'], 'number': version['number']}
    pair = check()
    try:
        made = links.create(state['id'], version['id'], hours, workspace=workspace, named=False)
    except (LookupError, ValueError, PermissionError, links.Unavailable) as error:
        raise LinkError(str(error)) from error
    # The phone asks for an exchange too; without this one it would wait for this device's next minute.
    with contextlib.suppress(sqlite3.Error):
        sync_pairs.request_exchange([pair])
    print(f"[imprint] {asker} shared v{made['number']} of {made['artifact']} in {workspace} for {hours:g} h",
          file=sys.stderr, flush=True)
    return made


HISTORY = 200  # earlier messages a phone may send with one turn
CHATS = 100  # sessions listed to the phone
CHAT_ID = re.compile(r'[0-9a-f]{1,64}')
OPEN_CHAT = 3 << 20  # newest messages in one chat_open; a frame carries at most 4 MiB
STOPPING = 5.0  # seconds a turn waits for the reply its chat is still ending


def _chat_id(value, empty: bool = False) -> str:
    """A session id the store issues, or ``''`` to start one."""
    if empty and value == '':
        return ''
    if not isinstance(value, str) or not CHAT_ID.fullmatch(value):
        raise LinkError('Invalid chat')
    return value


def chats(body: dict) -> dict:
    """The shared workspace's Chat sessions that hold messages, newest first (ADR 0541)."""
    from . import chat_store
    listed = []
    for session in chat_store.list_sessions(body['workspace'], limit=CHATS):
        if not session.get('message_count'):
            continue
        listed.append({'id': session['id'], 'title': redact(session['title']),
                       'updated_at': session['updated_at'], 'kind': session['kind']})
    return {'chats': listed}


TOOL_NAME = 64  # characters of a tool's name the phone sees
TOOL_SUMMARY = 120  # characters of what a tool call looked at (ADR 0548)
# The argument that says what a call looked at, first found first: a search's
# query, a file, an address, a command, a memory or fact.
_SUMMARY_KEYS = ('query', 'question', 'source', 'path', 'file_path', 'url', 'command', 'pattern', 'scope', 'subject',
                 'predicate', 'memory_id', 'id', 'message', 'title', 'name')
_PATCH = '*** Begin Patch'
_WRITES = re.compile(r'write|write_file|create_file', re.I)


def _line(value: str, limit: int) -> str:
    """``value`` redacted whole, then on one line and cut to ``limit``
    characters: a secret is never cut before redaction can see all of it."""
    text = ' '.join(redact(value).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def _summary(args) -> str:
    if not isinstance(args, dict):
        return ''
    for key in _SUMMARY_KEYS:
        value = args.get(key)
        if (isinstance(value, str) and value.strip()) or type(value) is int:
            return _line(str(value), TOOL_SUMMARY)
    return ''


def _lines(value) -> int:
    return len(value.split('\n')) if isinstance(value, str) and value else 0


def _changed(name: str, args) -> dict:
    """The lines an edit adds and removes, read from its arguments as the
    dashboard reads an agent's (``diffCounts``); nothing for any other call."""
    if not isinstance(args, dict):
        return {}
    patch = next((v for v in (args.get('input'), args.get('patch')) if isinstance(v, str) and v.startswith(_PATCH)), None)
    if patch:
        lines = patch.split('\n')
        added = sum(line.startswith('+') and not line.startswith('+++') for line in lines)
        removed = sum(line.startswith('-') and not line.startswith('---') for line in lines)
    elif any(key in args for key in ('old_string', 'new_string', 'old_str', 'new_str')):
        added = _lines(args.get('new_string', args.get('new_str')))
        removed = _lines(args.get('old_string', args.get('old_str')))
    elif isinstance(args.get('edits'), list):
        edits = [edit for edit in args['edits'] if isinstance(edit, dict)]
        added = sum(_lines(edit.get('new_string')) for edit in edits)
        removed = sum(_lines(edit.get('old_string')) for edit in edits)
    elif _WRITES.fullmatch(name):
        added, removed = _lines(args.get('content', args.get('contents', args.get('file_text')))), 0
    else:
        return {}
    return {key: count for key, count in (('added', added), ('removed', removed)) if count}


def _tool_name(name) -> str:
    return _line(str(name or 'tool'), TOOL_NAME) or 'tool'


def _tool_call(name, args) -> dict:
    """A tool call as the phone sees it (ADR 0548): its name, what it looked
    at and the lines an edit changed. Its result stays here: it quotes memory."""
    name = _tool_name(name)
    return {'name': name, 'summary': _summary(args), **_changed(name, args)}


def _failed(name, result) -> bool:
    from .chat import call_failed
    return call_failed(str(name or ''), str(result or ''))


def chat_open(body: dict) -> dict:
    """One session's words, and its tool calls as the phone sees them, in order."""
    from . import chat_store
    sid = _chat_id(body.get('chat'))
    session = chat_store.get_session(sid, body['workspace'])
    if not session:
        raise LinkError('That chat is not on this device')
    messages = []
    for message in chat_store.get_messages(sid, body['workspace']):
        if message['role'] == 'tool':
            messages.append({'role': 'tool', **_tool_call(message.get('tool_name'), message.get('tool_args')),
                             'failed': _failed(message.get('tool_name'), message.get('content'))})
            continue
        if message['role'] not in ('user', 'assistant') or not (message['content'].strip() or message['attachments']):
            continue
        row = {'role': message['role'], 'content': redact(message['content'])}
        if message['attachments']:
            row['attachments'] = [{**item, 'name': redact(item['name'])} for item in message['attachments']]
        if message.get('note'):
            row['note'] = redact(message['note'])
        messages.append(row)
    # The newest messages that fit one frame; `earlier` counts the older ones left out.
    kept, size = [], 0
    for message in reversed(messages):
        size += len(json.dumps(message)) + 1
        if size > OPEN_CHAT:
            break
        kept.append(message)
    kept.reverse()
    return {'id': session['id'], 'title': redact(session['title']), 'updated_at': session['updated_at'],
            'kind': session['kind'], 'messages': kept, 'earlier': len(messages) - len(kept)}


def _history(body: dict) -> list[dict]:
    """The phone keeps the conversation and sends its earlier turns.
    Tool results are left out: they would come from the phone, not memory."""
    history = body.get('history', [])
    if not isinstance(history, list) or len(history) > HISTORY:
        raise LinkError('Invalid history')
    messages = []
    for message in history:
        if not isinstance(message, dict) or message.get('role') not in ('user', 'assistant') \
                or not isinstance(message.get('content'), str):
            raise LinkError('Invalid history')
        messages.append({'role': message['role'], 'content': redact(message['content'])})
    return messages


def _wire(event: dict) -> dict | None:
    """One reply event as the phone reads it, or None to keep it on the laptop."""
    kind = event.get('type')
    if kind in ('token', 'notice', 'analysis', 'fallback'):
        return {'type': kind, 'text': event['text']}
    if kind == 'tool_call':
        return {'type': kind, **_tool_call(event.get('name'), event.get('args'))}
    if kind == 'tool_result':
        # Only how it ended: the result quotes memory.
        return {'type': 'tool_done', 'name': _tool_name(event.get('name')), 'failed': _failed(event.get('name'), event.get('result'))}
    if kind in ('download_start', 'download_progress', 'load_start'):
        return {'type': kind}
    if kind == 'error':
        return {'error': redact(str(event.get('error') or ''))[:200]}
    return None


def _frame(event: dict) -> str:
    """A reply event as desktop Chat writes it (``api._chat_events``): the
    laptop's Chat page follows a reply the phone started like its own (ADR 0145)."""
    return f'data: {json.dumps(event)}\n\n'


def _phone(raw: str) -> dict | None:
    """A written reply event as the phone reads it, or None to keep it on the laptop."""
    return _wire(json.loads(raw[len('data: '):])) if raw.startswith('data: ') else None


def _producer(reply: Callable[[threading.Event], Iterator[dict]]):
    """Chat's ``produce`` for one turn: every event as desktop Chat writes it,
    which ``_watch`` narrows to what the phone may read."""
    def produce(cancel):
        try:
            with contextlib.closing(reply(cancel)) as events:
                for event in events:
                    if cancel.is_set():
                        return
                    yield _frame(event)
                    if event['type'] == 'error':
                        return
        except Exception:
            # A provider exception may contain a request, a key or a local path.
            yield _frame({'type': 'error', 'error': 'Chat could not finish this reply'})
    return produce


def _stream(prior: list[dict], message: str | list, workspace: str, cancel: threading.Event,
            summary: dict | None = None, sid: str = ''):
    """Chat's reply with only the read tools, for the satellite's turn."""
    from . import chat as model, chat_store
    if sid:
        prior = chat_store.model_history(sid, workspace, prior, message, images=model._is_remote_provider())
    yield from model.stream_reply(prior, message, workspace=workspace, linked=True, read_only=True, spoken=False,
                                  summary=summary, cancel_event=cancel)


async def _watch(reply):
    seen = 0
    try:
        while True:
            batch, finished = await asyncio.to_thread(reply.wait, seen, 1.0)
            for raw in batch:
                seen += 1
                event = _phone(raw)
                if event is None:
                    continue
                if 'error' in event:
                    raise LinkError(event['error'])
                yield event
            if finished:
                return
    finally:
        if not reply.finished:
            reply.stop()


_WAITING = _frame({'type': 'analysis', 'text': 'Waiting for another reply to finish…'})


def _free(sid: str) -> bool:
    """Whether the chat has no reply being written, waiting up to STOPPING
    for one to end: the phone's Stop reaches here as its stream closes,
    which can come just after the next turn, and a stopped reply still
    records what it wrote."""
    from . import chat_replies
    deadline = time.monotonic() + STOPPING
    while (reply := chat_replies.current(sid)) is not None:
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        reply.wait(len(reply.events), min(left, .25))
    return True


def _busy(sid: str) -> LinkError:
    from . import chat_replies
    reply = chat_replies.current(sid)
    if reply is not None and reply.cancel.is_set():
        return LinkError('The reply you stopped is still finishing. Send it again in a moment.')
    return LinkError('A reply is still being written in this chat. Wait for it or stop it on the laptop.')


def _begin(body: dict, message: str, files: list, images: bool):
    """Start a turn in one of this device's Chat sessions (ADR 0541): the
    session keeps the history, the person's message and the reply, and its
    id names the reply, so the desktop sees it and a chat is never written
    from two places at once."""
    from . import chat_replies, chat_store
    workspace, asked = body['workspace'], _chat_id(body.get('chat'), empty=True)
    if asked and not chat_store.get_session(asked, workspace):
        raise LinkError('That chat is not on this device')
    if asked and not _free(asked):
        raise _busy(asked)
    sid = asked or chat_store.create_session(workspace)
    prior, summary = chat_store.get_messages(sid, workspace), chat_store.get_summary(sid, workspace)
    question, prepare = chat_store.question(sid, workspace, prior, message, files,
                                            retry=body.get('retry') is True, images=images)
    try:
        reply = chat_replies.start(
            sid, _producer(lambda cancel: chat_store.recorded(sid, _stream(prior, question, workspace, cancel, summary, sid),
                                                              workspace)),
            prepare=prepare, waiting=_WAITING)
    except chat_replies.Busy:
        raise _busy(sid) from None
    return sid, reply


async def chat(body: dict):
    """Use Chat's writing slot and stop event. Without ``chat`` the phone owns
    the history; with it, one of this device's sessions does."""
    from . import chat as model, chat_attachments, chat_replies
    if 'chat' in body and 'history' in body:
        raise LinkError('Send a chat or a history, not both')
    images = model._is_remote_provider()
    try:
        files = await asyncio.to_thread(chat_attachments.validate, body, images)
        message = await asyncio.to_thread(redact, body.get('message', ''))
        if not (message.strip() or files or (body.get('chat') and body.get('retry') is True)):
            raise LinkError('Invalid message')
        if 'chat' in body:
            sid, reply = await asyncio.to_thread(_begin, body, message, files, images)
            yield {'type': 'chat', 'id': sid}
        else:
            history = _history(body)
            question = await asyncio.to_thread(chat_attachments.content, message, files)
            reply = chat_replies.start('live-' + secrets.token_hex(16),
                                       _producer(lambda cancel: _stream(history, question, body['workspace'], cancel)),
                                       waiting=_WAITING)
    except chat_attachments.Refused as error:
        raise LinkError(str(error)) from None
    async for event in _watch(reply):
        yield event
