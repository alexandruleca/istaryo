"""What the phone asks its home device for, and what it does without one (ADRs 0512, 0525).

The home device is the paired laptop ``live_link`` chooses for each op: the
one the person prefers when it is online, otherwise the one seen last. Search
and recall fall back to an exact search of the phone's own Notes, Board and
Artifacts. Chat falls back to the phone's own cloud connection, when the
person added one. A server of the person's own answers before a laptop does,
which then only searches their memory for it (ADR 0670). A shared URL or text waits in an outbox on the phone until
a home device takes it, and is sent to one device only once.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

from imprint import artifacts, chat_attachments, config, live_link, person_notes, satellite_summary, sync_pairs, tasks
from imprint.config_schema import resolve
from imprint.redaction import redact

import satellite_cloud
import satellite_echo
import satellite_local
import satellite_recall

SEARCH_TIMEOUT = 20
RECALL_TIMEOUT = 60      # facts may be condensed by the laptop's model
ASSIST_TIMEOUT = 300     # Tidy works through a long Note piece by piece
INGEST_TIMEOUT = 120     # a URL is fetched, embedded and stored before the answer
HISTORY = 200            # earlier messages one Chat turn may carry (live_home.HISTORY)
QUERY_CHARS = 4000
SHARE_CHARS = 1_000_000  # a capture still fits one live-link frame
LOCAL_LIMIT = 30         # results of each kind in a local search
KEEP_SENT = 20           # sent shares the page still lists
KEEP_CHATS = 50          # phone-kept chats; older ones go
OUTBOX = 'share-outbox.json'  # in the data folder, beside the stores; no sync dataset reads it
CHATS = 'phone-chats.json'    # beside the share outbox; no sync dataset reads it
URL = re.compile(r'https?://\S+', re.IGNORECASE)
OFFLINE = 'No paired laptop is reachable. Open Istaryo on your laptop and keep it online.'
NOTE_ACTIONS = ('title', 'summarize', 'tidy')
JOIN_WAIT = 8.0       # seconds a question waits for a laptop, from when the links began to open
PREFERRED_WAIT = 4.0  # of these, for the laptop the person chose while another one is up
MEMORY_JOIN = 3.0     # and seconds it waits for one only to search the memory, when the person's own server answers
MEMORY_WAIT = 6       # seconds that search may take before the server answers without it
MEMORIES, MEMORY_PART = 8, 1200  # memories the server gets with a question, and characters of each
REPORT_WAIT = 4.0     # and from the question on, for what the laptops say about their agents
_opened = float('-inf')


def _home_of(op: str) -> tuple[str, str] | None:
    """The fingerprint and name of the paired device that would answer ``op`` now."""
    try:
        fingerprint = live_link.home_device(op)
    except live_link.LinkError:
        return None
    name = next((p['name'] for p in live_link.peers() if p['fingerprint'] == fingerprint), None) or 'your laptop'
    return fingerprint, name


def home(op: str) -> str | None:
    """The name of the paired device that would answer ``op`` now, or None."""
    found = _home_of(op)
    return found[1] if found else None


def opening() -> None:
    """The links begin to open now, so a question may come before a laptop is up."""
    global _opened
    _opened = time.monotonic()


def meet(reports: bool = False, keeper: str = '', patience: float = JOIN_WAIT) -> None:
    """Wait for a laptop as long as the links are still opening, and with
    ``reports`` for what the laptops that are up say about their agents.
    ``keeper``, the laptop that has the chat, is awaited rather than the one the person chose.
    Echo's window opens the links only as it shows, moments before its first question."""
    asked = time.monotonic()
    if reports:
        live_link.want()
    if asked < _opened + patience and not any(p['enabled'] and p['state'] == 'active' for p in sync_pairs.pairs()):
        return
    while _joining(asked, reports, keeper, patience):
        time.sleep(.1)


def _joining(asked: float, reports: bool, keeper: str, patience: float) -> bool:
    now, found, peers = time.monotonic(), _home_of('chat'), live_link.peers()
    if not found:
        return now < _opened + patience
    chosen = keeper or resolve('sync.home_device')[0]
    if (found[0] != chosen and now < _opened + min(PREFERRED_WAIT, patience)
            and any(p['fingerprint'] == chosen and not p.get('online') for p in peers)):
        return True
    return reports and now < asked + REPORT_WAIT and any(p.get('online') and p.get('report') is None for p in peers)


def _peer_name(fingerprint: str) -> str:
    return next((p['name'] for p in live_link.peers() if p['fingerprint'] == fingerprint), None) or 'Your laptop'


def _text(value, what: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'Enter {what}')
    if len(value) > limit:
        raise ValueError(f'Keep {what} under {limit:,} characters')
    return value.strip()


# ── Search and recall ────────────────────────────────────────

SEARCH_NODES = 20  # memory nodes the phone asks a laptop for (live_home.SEARCH_NODES at most)
# live_home's bounds, applied again: a laptop of another release may send more.
NODE_ID, NODE_TITLE, NODE_NAME, NODE_SOURCE, NODE_TAG, NODE_TAGS = 128, 120, 128, 256, 64, 10
NODE_SNIPPET = 302  # live_home.SNIPPET and its two ellipses
MEMORY_CHARS = 32_000
MATCHES = ('semantic', 'lexical', 'hybrid')
FILTERS = {'project': NODE_NAME, 'type': NODE_NAME}  # what the page may narrow a search by
METHODS = ('hybrid', 'semantic')


def _bounded(value, limit: int) -> str:
    return ' '.join(redact(str(value or '')).split())[:limit]


def _found_time(value) -> float | None:
    return float(value) if type(value) in (int, float) and 0 < value < float('inf') else None


def _found_node(item: dict) -> dict:
    """A memory node as the page shows it: only these fields, each bounded."""
    tags = item.get('tags') if isinstance(item.get('tags'), dict) else {}
    lists = {key: [tag for tag in (_bounded(value, NODE_TAG) for value in tags[key][:NODE_TAGS]) if tag]
             if isinstance(tags.get(key), list) else [] for key in ('domain', 'topics')}
    return {'id': str(item.get('id') or '')[:NODE_ID], 'title': _bounded(item.get('title'), NODE_TITLE),
            'project': _bounded(item.get('project'), NODE_NAME), 'type': _bounded(item.get('type'), NODE_NAME),
            'source': _bounded(item.get('source'), NODE_SOURCE),
            'tags': {**{key: _bounded(tags.get(key), NODE_TAG) for key in ('lang', 'layer', 'kind')}, **lists},
            'time': _found_time(item.get('time'))}


def _found_nodes(answer: dict) -> dict:
    nodes = []
    for item in answer.get('nodes') if isinstance(answer.get('nodes'), list) else []:
        if not isinstance(item, dict) or not item.get('id'):
            continue
        score = item.get('score')
        nodes.append({**_found_node(item), 'snippet': _bounded(item.get('snippet'), NODE_SNIPPET),
                      'score': round(min(max(float(score), 0.), 1.), 3) if type(score) in (int, float) else 0.,
                      'match': item['match'] if item.get('match') in MATCHES else 'semantic'})
        if len(nodes) >= SEARCH_NODES:
            break
    notes = answer.get('notes') if isinstance(answer.get('notes'), list) else []
    return {'nodes': nodes, 'notes': [_bounded(note, 200) for note in notes[:5] if isinstance(note, str)]}


def _filters(filters) -> dict:
    """The page's project, memory type and method, as the search op takes them."""
    filters = filters if isinstance(filters, dict) else {}
    asked = {}
    for key, limit in FILTERS.items():
        value = filters.get(key) or ''
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError(f'Invalid {key} filter')
        if value.strip():
            asked[key] = value.strip()
    method = filters.get('method') or 'hybrid'
    if method not in METHODS:
        raise ValueError('Choose the hybrid or semantic method')
    if method != 'hybrid':
        asked['mode'] = method
    return asked


def search(query, mode='search', nodes=False, filters=None) -> dict:
    """The home device's results, or this phone's exact-term matches with the
    reason. With ``nodes`` a search asks for memory nodes (ADR 0558); a laptop
    of an earlier release answers text, which the page shows as text."""
    query = _text(query, 'a search', QUERY_CHARS)
    if mode not in ('search', 'recall'):
        raise ValueError('Unknown kind of search')
    asked = _filters(filters)
    if mode == 'search' and nodes:
        return _search_nodes(query, asked)
    device = home(mode)
    if device:
        try:
            if mode == 'recall':
                text = live_link.home_call('recall', {'question': query}, RECALL_TIMEOUT)
            else:
                text = live_link.home_call('search', {'query': query, 'limit': 10, **asked}, SEARCH_TIMEOUT)
            return {'source': 'home', 'device': device, 'text': str(text)}
        except live_link.LinkError as error:
            reason = f'{device} could not answer: {error}'
    else:
        reason = OFFLINE
    return {'source': 'local', 'reason': reason, 'results': local_search(query)}


def _search_nodes(query: str, asked: dict) -> dict:
    found = _home_of('search')
    if found:
        fingerprint, name = found
        try:
            answer = live_link.home_call('search', {'query': query, 'limit': SEARCH_NODES, 'nodes': True, **asked},
                                         SEARCH_TIMEOUT, device=fingerprint)
        except live_link.LinkError as error:
            reason = f'{name} could not answer: {error}'
        else:
            if isinstance(answer, dict):
                return {'source': 'home', 'device': name, 'fingerprint': fingerprint, **_found_nodes(answer)}
            return {'source': 'home', 'device': name, 'text': str(answer)}  # an earlier release answers text
    else:
        reason = OFFLINE
    return {'source': 'local', 'reason': reason, 'results': local_search(query)}


def memory(memory_id, device=None) -> dict:
    """One memory a laptop's search found, read on that laptop (``device``, the
    answer's ``fingerprint``) and bounded again (ADR 0558)."""
    if not isinstance(memory_id, str) or not memory_id or len(memory_id) > NODE_ID:
        raise ValueError('Name the memory to open')
    if device is None:
        found = _home_of('memory')
        if not found:
            older = home('search')
            raise ValueError(f'{older} runs an older Istaryo, which opens no single memory. Update it to open one here.'
                             if older else OFFLINE)
        device = found[0]
    if not isinstance(device, str) or not device:
        raise ValueError('Name the laptop that found this memory')
    name = _peer_name(device)
    try:
        answer = live_link.home_call('memory', {'id': memory_id}, SEARCH_TIMEOUT, device=device)
    except live_link.Refused as error:
        raise ValueError(f'{name} could not open it: {error}') from None
    except live_link.LinkError as error:
        raise ValueError(f'{name} is not reachable, and it holds this memory: {error}') from None
    if not isinstance(answer, dict) or not isinstance(answer.get('content'), str):
        raise ValueError(f'{name} sent no memory')
    content = redact(answer['content'])[:MEMORY_CHARS]
    length = answer.get('length')
    return {**_found_node({**answer, 'id': memory_id}), 'content': content,
            'length': length if type(length) is int and length >= 0 else len(content),
            'truncated': answer.get('truncated') is True or len(answer['content']) > MEMORY_CHARS, 'device': name}


def _around(text: str, term: str, size: int = 160) -> str:
    """The part of ``text`` around the first match, on one line."""
    flat = ' '.join(text.split())
    at = flat.casefold().find(term)
    if at < 0:
        return flat[:size]
    start = max(0, at - size // 3)
    return ('…' if start else '') + flat[start:start + size] + ('…' if start + size < len(flat) else '')


def local_search(query: str) -> list[dict]:
    """Notes, Tasks and Artifacts on this phone that hold the exact term."""
    term = query.casefold()
    found = [{'kind': 'Note', 'id': note['id'], 'title': note['heading'], 'excerpt': note['excerpt']}
             for note in person_notes.list_notes(query=query, limit=LOCAL_LIMIT)['notes']]
    matched = [task for task in tasks.listing(workspace='default')
               if term in ' '.join((task['id'], task.get('project') or '', task['title'],
                                    task.get('description') or '')).casefold()]
    found += [{'kind': 'Task', 'id': task['id'], 'title': task['title'],
               'excerpt': _around(task.get('description') or '', term)} for task in matched[:LOCAL_LIMIT]]
    shown = [item for item in artifacts.listing()
             if term in ' '.join((item['id'], item['title'], item.get('description') or '')).casefold()]
    found += [{'kind': 'Artifact', 'id': item['id'], 'title': item['title'],
               'excerpt': _around(item.get('description') or '', term)} for item in shown[:LOCAL_LIMIT]]
    return found


# ── The laptop's memory summary ──────────────────────────────

SUMMARY_RECENT, SUMMARY_TITLE, SUMMARY_NAME = 10, 120, 128  # live_home's bounds
SUMMARY_COUNTS = ('total', 'added_7d', 'project_count', 'source_count', 'topic_count', 'lang_count')
SUMMARY_MONTHS = 12
NO_SUMMARY = 'No laptop has sent its memory summary to this phone yet.'


def _count(value) -> int:
    return value if type(value) is int and value >= 0 else 0


def _short(value, limit: int) -> str:
    return ' '.join(redact(str(value or '')).split())[:limit]


def _when(value) -> float | None:
    return float(value) if type(value) in (int, float) and value >= 0 else None


def _laptop_summary(answer, name: str) -> dict:
    """A laptop's summary as the page shows it, bounded again: a laptop of
    another release may send more, and only this shape is kept."""
    if not isinstance(answer, dict) or type(answer.get('total')) is not int:
        raise ValueError('it sent no summary')
    timeline = answer.get('timeline') if isinstance(answer.get('timeline'), list) else []
    recent = answer.get('recent') if isinstance(answer.get('recent'), list) else []
    return {
        'device': _short(answer.get('device'), SUMMARY_NAME) or name,
        'built_at': _when(answer.get('built_at')),
        'stale': answer.get('stale') is True,
        **{key: _count(answer.get(key)) for key in SUMMARY_COUNTS},
        'timeline': [{'month': str(month.get('month'))[:7], 'count': _count(month.get('count'))}
                     for month in timeline[:SUMMARY_MONTHS] if isinstance(month, dict)],
        'recent': [{'title': _short(item.get('title'), SUMMARY_TITLE), 'project': _short(item.get('project'), SUMMARY_NAME),
                    'kind': 'conversation' if item.get('kind') == 'conversation' else 'document',
                    'time': _when(item.get('time')), 'memories': _count(item.get('memories'))}
                   for item in recent[:SUMMARY_RECENT] if isinstance(item, dict)],
    }


def summary() -> dict:
    """The home laptop's memory summary (ADR 0557): ``state`` ``live`` with
    the answer just received, ``kept`` with the last one when no laptop
    answers, marked with ``received_at`` and why, or ``none`` with only why
    when no laptop ever answered."""
    pair_id = None
    try:
        fingerprint, pair_id = live_link.home_pair('summary')
    except live_link.LinkError:
        try:
            fingerprint, pair_id = live_link.home_pair('search')
        except live_link.LinkError:
            reason = OFFLINE
        else:
            reason = f'{_peer_name(fingerprint)} runs an older Istaryo, which sends no memory summary. Update it to see one here.'
    else:
        name = _peer_name(fingerprint)

        def ask():
            answer = live_link.home_call('summary', {}, SEARCH_TIMEOUT, device=fingerprint, pair_id=pair_id)
            return _laptop_summary(answer, name)

        try:
            answer = satellite_summary.refresh(pair_id, ask)
        except (live_link.LinkError, TimeoutError, ValueError) as error:
            reason = f'{name} could not answer: {error}'
        else:
            if answer is not None:
                return {'state': 'live', **answer}
            reason = f'The pairing with {name} changed.'
    kept = satellite_summary.read(pair_id)
    if kept is None:
        return {'state': 'none', 'reason': reason + ' ' + NO_SUMMARY}
    return {'state': 'kept', 'received_at': kept['received_at'], 'reason': reason, 'summary': kept['summary']}


# ── A Note's Title, Summarize and Tidy ───────────────────────

def assist(action, text=None, note_id=None) -> dict:
    """Title and Tidy suggest text for the editor. Summarize asks about the
    saved Note and keeps the summary beside it, as the laptop's Notes do."""
    if action not in NOTE_ACTIONS:
        raise ValueError('Unknown Note action')
    note = None
    if action == 'summarize':
        if not note_id:
            raise ValueError('Save the Note before summarizing it')
        note = person_notes.get(note_id)
        text = note['body']
    text = _text(text, 'some text in the Note', SHARE_CHARS)
    try:
        suggestion, device = suggest(action, text)
    except person_notes.ModelUnavailable:
        raise ValueError(OFFLINE + ' Title, Summarize and Tidy need it.') from None
    if note:
        person_notes.keep_summary(note['id'], suggestion, note['revision'])
    return {'suggestion': suggestion, 'device': device}


def suggest(action: str, text: str) -> tuple[str, str]:
    """Only the home device runs the Notes model and redacts its input."""
    device = home('notes_assist')
    if not device:
        raise person_notes.ModelUnavailable(OFFLINE + ' Summarize and Tidy up need it.')
    try:
        answer = live_link.home_call('notes_assist', {'action': action, 'note': {'body': text}}, ASSIST_TIMEOUT)
    except live_link.LinkError as error:
        raise ValueError(f'{device} could not answer: {error}') from None
    suggestion = answer.get('suggestion') if isinstance(answer, dict) else None
    if not isinstance(suggestion, str) or not suggestion.strip():
        raise ValueError(f'{device} gave no suggestion')
    return suggestion, device


def summarize_note(note_id: str) -> dict:
    note = person_notes.get(note_id)
    summary, _ = suggest('summarize', note['body'])
    return person_notes.keep_summary(note_id, summary, note['revision'])


_tidying: dict[str, threading.Event] = {}
_tidying_lock = threading.Lock()


def stop_tidying(note_id: str) -> bool:
    with _tidying_lock:
        stopped = _tidying.get(note_id)
        if stopped:
            stopped.set()
        return stopped is not None


def tidy_note(note_id: str, revision: int) -> dict:
    """Stop waiting immediately on Stop. Only the waiting request can save."""
    stopped = threading.Event()
    with _tidying_lock:
        if note_id in _tidying:
            raise person_notes.NoteError('This note is being tidied up already')
        _tidying[note_id] = stopped
    try:
        note = person_notes.get(note_id)
        if note['trashed_at']:
            raise person_notes.InTrash('This note is in the Trash. Restore it to change it.')
        if type(revision) is not int or revision != note['revision']:
            raise person_notes.Changed('This note was changed somewhere else. Read it again first.')
        reply = Future()

        def ask():
            try:
                reply.set_result(suggest('tidy', note['body'])[0])
            except Exception as error:
                reply.set_exception(error)

        threading.Thread(target=ask, daemon=True).start()
        while not reply.done() and not stopped.wait(.05):
            pass
        # Stop and the last revision check + update must agree on which won.
        with _tidying_lock:
            if stopped.is_set():
                raise person_notes.Stopped('Tidy up was stopped. Your note is as it was.')
            return person_notes.update(note_id, revision=revision, body=reply.result(), reason='tidied')
    finally:
        with _tidying_lock:
            del _tidying[note_id]


# ── Chat ─────────────────────────────────────────────────────

_chats = threading.Lock()


def _chats_path():
    return config.get_data_dir() / CHATS


def _title(text: str) -> str:
    line = text.strip().splitlines()[0] if text.strip() else 'New chat'
    return line[:60]


def _read_chats() -> list[dict]:
    try:
        items = json.loads(_chats_path().read_text(encoding='utf-8'))
    except FileNotFoundError:
        return []
    except ValueError:
        logging.warning('The phone chats file was unreadable and is kept aside')
        os.replace(_chats_path(), _chats_path().with_suffix('.bad'))
        return []
    return [item for item in items if isinstance(item, dict) and item.get('id')] if isinstance(items, list) else []


def _image_path(info: dict):
    # Only IDs generated by chat_attachments.unpack, never a submitted file name.
    if not re.fullmatch('[0-9a-f]{32}', info['id']):
        raise ValueError('Invalid picture ID')
    path = _chats_path().with_suffix('.images') / info['id']
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError('Invalid picture path')
    return path


def _recent_images(messages, turns):
    """IDs in the newest picture turns, counting a batch as one turn (ADR 0570)."""
    for row in reversed(messages):
        if not turns:
            break
        pictures = [f['id'] for f in row.get('attachments', []) if f['kind'] == 'image']
        if pictures:
            yield from pictures
            turns -= 1


def _write_chats(items: list[dict], files=()) -> None:
    # Callers put the chat they changed first: the sort keeps that order among equal times, so on a coarse
    # clock, as on Windows, a chat changed in the same tick as another still counts as the newest.
    items = sorted(items, key=lambda item: item.get('updated_at') or 0, reverse=True)[:KEEP_CHATS]
    path = _chats_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    written = []
    try:
        for file in files:
            if file.info['kind'] == 'image':
                picture = _image_path(file.info)
                picture.parent.mkdir(exist_ok=True)
                with picture.open('xb') as output:
                    written.append(picture)
                    output.write(file.data)
        temporary.write_text(json.dumps(items), encoding='utf-8')
        os.replace(temporary, path)
    except Exception:
        for picture in written:
            picture.unlink(missing_ok=True)
        raise
    # A chat can also age out altogether. Prune after the atomic metadata write.
    folder = path.with_suffix('.images')
    if folder.is_dir() and not folder.is_symlink():
        keep = {key for item in items for key in _recent_images(item.get('messages', []), chat_attachments.IMAGE_TURNS)}
        for picture in folder.iterdir():
            if picture.name not in keep and re.fullmatch('[0-9a-f]{32}', picture.name):
                picture.unlink(missing_ok=True)
    satellite_recall.keep_only(item['id'] for item in items)


def _phone_chat(chat_id: str) -> dict | None:
    with _chats:
        return next((item for item in _read_chats() if item['id'] == chat_id), None)


def _new_phone_chat(message: str) -> dict:
    now = time.time()
    chat = {'id': secrets.token_hex(8), 'title': _title(message), 'created_at': now, 'updated_at': now, 'messages': []}
    with _chats:
        _write_chats([chat, *_read_chats()])
    return chat


def _append_phone(chat_id: str, role: str, content: str, source: str | None = None, files=()) -> None:
    with _chats:
        items = _read_chats()
        for item in items:
            if item['id'] != chat_id:
                continue
            row = {'role': role, 'content': content, 'at': time.time()}
            if source:
                row['source'] = source
            if files:
                row['attachments'] = [{**f.info, 'name': redact(f.info['name'])} for f in files]
            for f in files:
                if f.info['kind'] == 'text':
                    satellite_recall.keep_file(chat_id, f.info['id'], redact(f.text))
            item['messages'] = [*item.get('messages', []), row]
            item['updated_at'] = row['at']
            _write_chats([item, *(other for other in items if other is not item)], files)
            return


def remove_chat(chat_id) -> None:
    """Delete a chat kept on this phone, with its files and what was made from it (ADR 0648)."""
    satellite_local.rest(wait=10)  # nothing may be kept for it afterwards
    with _chats:
        items = _read_chats()
        kept = [item for item in items if item['id'] != chat_id]
        if len(kept) == len(items):
            raise ValueError('That chat is no longer on this phone')
        _write_chats(kept)


def _picture(info):
    try:
        with _image_path(info).open('rb') as picture:
            data = picture.read(chat_attachments.MAX_IMAGE + 1)
    except FileNotFoundError:
        return None
    if len(data) != info['size'] or len(data) > chat_attachments.MAX_IMAGE:
        return None
    return chat_attachments.Upload(info, data)


def _text_file(info):
    text = satellite_recall.file_text(info['id'])
    return None if text is None else chat_attachments.Upload(info, text.encode('utf-8'), text)


def _history(history, image_turns: int = 0) -> list[dict]:
    if not isinstance(history, list):
        raise ValueError('Invalid history')
    kept = [m for m in history if isinstance(m, dict) and m.get('role') in ('user', 'assistant')
            and isinstance(m.get('content'), str) and (m['content'].strip() or m.get('attachments'))][-HISTORY:]
    recent = set(_recent_images(kept, image_turns))
    result = []
    for row in kept:
        words, files = [row['content']], []
        for info in row.get('attachments', []):
            if info['id'] in recent and (picture := _picture(info)):
                files.append(picture)
            else:
                kind = 'image' if info['kind'] == 'image' else 'file'
                words.append(f"[{kind}: {info['name']}]")
        result.append({'role': row['role'], 'content': '\n'.join(filter(None, words)),
                       **({'files': files} if files else {})})
    return result


def _chat_ref(chat) -> dict | None:
    """Which kept chat the turn continues: None for a new one."""
    if chat is None:
        return None
    if not isinstance(chat, dict) or chat.get('where') not in ('home', 'phone') \
            or not isinstance(chat.get('id'), str) or not chat['id']:
        raise ValueError('Unknown chat')
    if chat['where'] == 'home' and not (isinstance(chat.get('device'), str) and chat['device']):
        raise ValueError('Unknown chat')
    return chat


def chats() -> dict:
    """The laptop's chats, when it keeps them, and those kept on this phone."""
    keeper = _home_of('chats')
    listed = {'device': keeper[1] if keeper else None, 'home': [], 'phone': [], 'note': ''}
    if keeper:
        try:
            answer = live_link.home_call('chats', {}, SEARCH_TIMEOUT, device=keeper[0])
            rows = answer.get('chats') if isinstance(answer, dict) else None
            listed['home'] = [{**row, 'device': keeper[0]} for row in rows or [] if isinstance(row, dict)]
        except live_link.LinkError as error:
            listed['note'] = f'{keeper[1]} could not list its chats: {error}'
    elif (older := home('chat')):
        listed['note'] = f'{older} runs an older Istaryo, so chats with it are kept on this phone. Update it to keep them there.'
    with _chats:
        listed['phone'] = [{'id': item['id'], 'title': item.get('title') or 'New chat',
                            'updated_at': item.get('updated_at') or 0}
                           for item in sorted(_read_chats(), key=lambda item: item.get('updated_at') or 0, reverse=True)]
    return listed


def chat_open(where, chat_id, device=None) -> dict:
    """A chat's messages, from the laptop that keeps it or from this phone."""
    if where == 'home':
        if not isinstance(device, str) or not device:
            raise ValueError('Unknown chat')
        name = _peer_name(device)
        try:
            answer = live_link.home_call('chat_open', {'chat': chat_id}, SEARCH_TIMEOUT, device=device)
        except live_link.LinkError as error:
            raise ValueError(f'{name} is not reachable, and it keeps this chat: {error}') from None
        answer = answer if isinstance(answer, dict) else {}
        messages = []
        for m in answer.get('messages') or []:
            if not isinstance(m, dict):
                continue
            if m.get('role') == 'tool':
                messages.append({'role': 'tool', **_tool(m), 'failed': m.get('failed') is True})
            elif m.get('role') in ('user', 'assistant') and isinstance(m.get('content'), str):
                messages.append({'role': m['role'], 'content': m['content'],
                                 **({'attachments': m['attachments']} if m.get('attachments') else {}),
                                 **({'source': 'From ' + name} if m['role'] == 'assistant' else {})})
        return {'where': 'home', 'id': chat_id, 'title': str(answer.get('title') or ''), 'device': device, 'device_name': name,
                'messages': messages}
    if where == 'phone':
        found = _phone_chat(chat_id) if isinstance(chat_id, str) else None
        if not found:
            raise ValueError('That chat is no longer on this phone')
        messages = [{'role': m['role'], 'content': m['content'], **({'source': m['source']} if m.get('source') else {}),
                     **({'attachments': m['attachments']} if m.get('attachments') else {})}
                    for m in found.get('messages') or [] if m.get('role') in ('user', 'assistant')]
        return {'where': 'phone', 'id': found['id'], 'title': found.get('title') or '', 'messages': messages}
    raise ValueError('Unknown chat')


def chat(body: dict, keys, model=None):
    """Check the turn, then return its events: a ``source``, ``status`` and
    ``notice`` lines, the reply's ``token`` parts and its ``tool`` calls,
    each followed by a ``tool_done``, or one ``error``.
    ``retry`` asks again the question whose reply failed, which the chat
    then keeps once. ``or_new`` begins another chat when the named one is
    out of reach."""
    files = chat_attachments.unpack(body)
    message = body.get('message', '')
    kept, retry = _chat_ref(body.get('chat')), body.get('retry') is True
    or_new = body.get('or_new') is True
    if not message.strip() and (files or (retry and kept)):
        message = ''
    else:
        message = _text(message, 'a message', QUERY_CHARS * 4)
    return _chat(message, kept, keys, model, retry, body.get('attachments'), files, or_new)


_PROGRESS = {'analysis': 'Thinking…'}
TOOL_NAME, TOOL_SUMMARY = 64, 120  # live_home's bounds


def _tool(part: dict) -> dict:
    """A laptop's tool call as the page shows it (ADR 0548): its name, what it
    looked at and the lines an edit changed. The laptop keeps its result."""
    row = {'name': str(part.get('name') or 'tool')[:TOOL_NAME], 'summary': str(part.get('summary') or '')[:TOOL_SUMMARY]}
    for key in ('added', 'removed'):
        if type(part.get(key)) is int and part[key] > 0:
            row[key] = part[key]
    return row


def _map_home(part: dict, name: str):
    kind = part.get('type')
    if kind == 'token':
        yield {'type': 'token', 'text': str(part.get('text') or '')}
    elif kind == 'tool_call':
        yield {'type': 'tool', **_tool(part)}
    elif kind == 'tool_done':
        yield {'type': 'tool_done', 'name': str(part.get('name') or 'tool')[:TOOL_NAME], 'failed': part.get('failed') is True}
    elif kind in ('notice', 'fallback'):
        yield {'type': 'notice', 'text': str(part.get('text') or '')}
    elif kind in _PROGRESS:
        yield {'type': 'status', 'text': _PROGRESS[kind]}
    elif kind in ('download_start', 'download_progress', 'load_start'):
        yield {'type': 'status', 'text': f'{name} is loading its model…'}


def _oversize(body: dict) -> bool:
    """History and JSON escaping can enlarge a request after the page sent it."""
    return bool(body.get('attachments')) and len(json.dumps(body, separators=(',', ':'))) >= chat_attachments.MAX_REQUEST


def _from_home(body: dict, fingerprint: str, name: str, kept=None):
    """Stream one turn from that laptop. ``kept`` turns its ``chat`` part,
    which names the session it started, into the page's ``chat`` event."""
    if 'chat' in body and _oversize(body):
        yield {'type': 'error', 'error': chat_attachments.TOO_LARGE}
        return
    yield {'type': 'source', 'device': name}
    try:
        # Closing this turn closes the parts, which stops the reply on the laptop.
        with contextlib.closing(live_link.home_chat_parts(body, device=fingerprint)) as reply:
            for part in reply:
                if part.get('type') == 'chat':
                    if kept:
                        yield kept(part)
                else:
                    yield from _map_home(part, name)
    except live_link.LinkError as error:
        text = chat_attachments.TOO_LARGE if body.get('attachments') and isinstance(error, live_link.FrameTooLarge) else error
        yield {'type': 'error', 'error': f'{name} could not answer: {text}'}


def _from_cloud(message: str, history: list[dict], keys, files):
    connection = satellite_cloud.public(keys)
    if not connection:
        yield {'type': 'error', 'error': OFFLINE + ' To chat without it, add a cloud key in Settings, under Who answers.'}
        return
    yield {'type': 'source', 'cloud': connection['title']}
    yield {'type': 'notice', 'text': f'No laptop is reachable: {connection["title"]} answers without your memory.'}
    try:
        with contextlib.closing(satellite_cloud.stream(keys, message, history, files)) as reply:
            for text in reply:
                yield {'type': 'token', 'text': text}
    except satellite_cloud.CloudError as error:
        yield {'type': 'error', 'error': str(error)}


def _asked(message: str, earlier: list[dict]) -> str:
    """What to search the memory for: the question, with the one before it when it is too short to stand alone."""
    if len(message.split()) < 6:
        before = next((row['content'] for row in reversed(earlier) if row.get('role') == 'user' and row['content'].strip()), '')
        message = f'{before[:500]}\n{message}' if before else message
    return message.strip()[:QUERY_CHARS]


def _memories(question: str, fingerprint: str) -> str:
    """What that laptop finds for the question, as the person's own server reads it (ADR 0670)."""
    answer = live_link.home_call('search', {'query': question, 'limit': MEMORIES, 'nodes': True, 'content': MEMORY_PART},
                                 MEMORY_WAIT, device=fingerprint)
    if not isinstance(answer, dict):
        return redact(str(answer))[:MEMORIES * MEMORY_PART]
    parts = []
    for item in answer.get('nodes') if isinstance(answer.get('nodes'), list) else []:
        if not isinstance(item, dict):
            continue
        node = _found_node(item)
        when = time.strftime('%Y-%m-%d', time.localtime(node['time'])) if node['time'] else ''
        # A laptop of an earlier release sends the snippet alone.
        text = redact(str(item.get('content') or item.get('snippet') or ''))[:MEMORY_PART].strip()
        parts.append(' · '.join(filter(None, (node['title'], node['project'], node['type'], when))) + '\n' + text)
    return '\n\n'.join(parts[:MEMORIES]) or 'Nothing in their memory fits this question.'


def _from_server(message: str, earlier: list[dict], history: list[dict], keys, files, from_laptop, laptop: str, from_model):
    """The person's own server, with what a laptop finds in their memory. When
    it is away, ``from_laptop`` answers, or without one ``from_model`` (each a
    function that begins that reply, or None); a reply that has begun stays with who began it."""
    title = satellite_cloud.public(keys)['title']
    searcher = _home_of('search') if message else None
    pool = ThreadPoolExecutor(2, 'own-server')
    try:
        looked = pool.submit(satellite_cloud.state, keys)
        found = pool.submit(_memories, _asked(message, earlier), searcher[0]) if searcher else None
        if searcher:
            yield {'type': 'status', 'text': f'Looking in your memory on {searcher[1]}…'}
        state = looked.result()
        if state == 'asleep':
            satellite_cloud.wake(keys)
        spare, who = (from_laptop, laptop) if from_laptop else (from_model, 'this device')
        if state != 'ready' and spare:
            why = 'is waking up' if state == 'asleep' else 'cannot be reached'
            yield {'type': 'notice', 'text': f'{title} {why}, so {who} answers.'}
            yield from spare()
            return
        memory, missing = None, ''
        try:
            memory = found.result(MEMORY_WAIT + 1) if found else None
        except (live_link.LinkError, TimeoutError) as error:
            missing = f'{searcher[1]} could not search your memory ({str(error) or "no answer"}): this answer does without it.'
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    yield {'type': 'source', 'cloud': title, **({'memory': searcher[1]} if memory is not None else {})}
    if missing:
        yield {'type': 'notice', 'text': missing}
    elif not searcher and message:
        yield {'type': 'notice', 'text': f'No laptop is reachable: {title} answers without your memory.'}
    yield {'type': 'status', 'text': f'Waking {title}…' if state == 'asleep' else 'Writing…'}
    begun = False
    try:
        with contextlib.closing(satellite_cloud.stream(keys, message, history, files, memory,
                                                       satellite_cloud.WAKE if state == 'asleep' else satellite_cloud.TIMEOUT)) as reply:
            for text in reply:
                begun = True
                yield {'type': 'token', 'text': text}
    except satellite_cloud.CloudError as error:
        if begun or not from_laptop:
            yield {'type': 'error', 'error': str(error)}
            return
        yield {'type': 'notice', 'text': f'{title} could not answer, so {laptop} does. {error}'}
        yield from from_laptop()


def _from_echo(said: str):
    """What the device looked up itself: a small model asked about the agents would make something up (ADR 0649)."""
    yield {'type': 'source', 'here': 'Echo'}
    yield {'type': 'token', 'text': said}


def _from_here(chat_id: str, message: str, rows: list[dict], model, files):
    title = satellite_local.public(model)['title']
    yield {'type': 'source', 'here': title}
    try:
        with contextlib.closing(satellite_local.stream(model, chat_id, message, rows, files)) as reply:
            yield from reply
    except satellite_local.ModelError as error:
        yield {'type': 'error', 'error': str(error)}


def _reachable(kept: dict) -> bool:
    if kept['where'] == 'phone':
        return _phone_chat(kept['id']) is not None
    return any(p['fingerprint'] == kept['device'] and p.get('online') for p in live_link.peers())


def _chat(message: str, kept: dict | None, keys, model, retry: bool, attachments, files, or_new: bool = False):
    """Continue where the chat is kept. Pick one answerer before saving the question."""
    at_home = kept['device'] if kept and kept['where'] == 'home' else ''
    memory_only = satellite_cloud.leads(keys) and not at_home and not _for_laptop(message, files)
    meet(keeper=at_home, patience=MEMORY_JOIN if memory_only else JOIN_WAIT)
    if or_new and kept and not _reachable(kept):
        kept = None
    body = {'message': message}
    if attachments:
        body['attachments'] = attachments
    if kept and kept['where'] == 'home':
        body['chat'] = kept['id']
        if retry:
            body['retry'] = True
        yield from _from_home(body, kept['device'], _peer_name(kept['device']))
        return
    if not kept and not _own_server(message, keys, files) and (keeper := _home_of('chats')):
        fingerprint, name = keeper
        yield from _from_home({**body, 'chat': ''}, fingerprint, name, lambda part: {
            'type': 'chat', 'where': 'home', 'id': part.get('id'), 'device': fingerprint, 'device_name': name,
            'title': _title(message)})
        return
    try:
        yield from _phone_turn(body, kept, keys, model, retry, files)
    except (OSError, sqlite3.Error):
        yield {'type': 'error', 'error': 'Could not read or save this chat. Check the free space on your phone.'}


def _for_laptop(message: str, files) -> bool:
    """What a server that only writes answers cannot do: read a document, or do something."""
    return any(f.info['kind'] == 'document' for f in files) or satellite_echo.orders(message)


def _own_server(message: str, keys, files) -> bool:
    """Whether the person's own server takes the turn before a laptop does (ADR 0670)."""
    if not satellite_cloud.leads(keys) or any(f.info['kind'] == 'document' for f in files):
        return False
    return not (_for_laptop(message, files) and home('chat'))


def _phone_turn(body: dict, kept: dict | None, keys, model, retry: bool, files: list[chat_attachments.Upload]):
    """Keep both sides here. Earlier turns cross the live link as text only."""
    message = body['message']
    talker = _home_of('chat')
    cloud = satellite_cloud.public(keys)
    own = _own_server(message, keys, files)
    here = not own and not talker and satellite_local.answers(model, cloud, files)
    if not talker and not here and not cloud:
        state = satellite_local.public(model)
        yield {'type': 'error', 'error': satellite_local.TEXT_ONLY if state and state['installed'] else OFFLINE + (
            ' To chat without it, download the model or add a cloud key' if state else ' To chat without it, add a cloud key')
            + ' in Settings, under Who answers.'}
        return
    if not talker and not here and any(f.info['kind'] == 'document' for f in files):
        yield {'type': 'error', 'error': satellite_cloud.DOCUMENT_NOTE}
        return
    if kept:
        found = _phone_chat(kept['id'])
        if not found:
            yield {'type': 'error', 'error': 'That chat is no longer on this phone'}
            return
    else:
        found = _new_phone_chat(redact(message or files[0].info['name']))
        yield {'type': 'chat', 'where': 'phone', 'id': found['id'], 'title': found['title']}

    messages = found.get('messages') or []
    last = messages[-1] if messages else {}
    again = retry and last.get('role') == 'user' and last['content'] == redact(message)
    if again and not files and last.get('attachments'):
        # A retry need not re-upload a picture or a text. Documents were kept by name only.
        for info in last['attachments']:
            file = _picture(info) if info['kind'] == 'image' else _text_file(info)
            if not file:
                yield {'type': 'error', 'error': 'Attach the files again to retry this question.'}
                return
            files.append(file)
        if talker:
            body['attachments'] = [{'name': f.info['name'], 'mime': f.info['mime'],
                                    'data': base64.b64encode(f.data).decode('ascii')} for f in files]
    if not message and not files:
        yield {'type': 'error', 'error': 'Enter a message or attach a file.'}
        return
    earlier = messages[:-1] if again else messages
    turns = 0 if talker and not own else chat_attachments.IMAGE_TURNS - int(any(f.info['kind'] == 'image' for f in files))
    history = [] if here else _history(earlier, turns)  # this device's model reads the whole chat
    if talker:
        body['history'] = _history(earlier) if own else history
        if _oversize(body) and not own:
            yield {'type': 'error', 'error': chat_attachments.TOO_LARGE}
            return
    if not again:
        _append_phone(found['id'], 'user', redact(message), files=files)
    chat_id = found['id']
    # A lookup is Echo's own; a server hears everything else, also what Echo would refuse.
    looks = here or own and satellite_echo.understand(message) is not None
    said = satellite_echo.answer(message, spoken=False) if looks and not files else None
    if said:
        events = _from_echo(said)
    elif own:
        spare = satellite_local.answers(model, None, files)
        events = _from_server(message, earlier, history, keys, files, (lambda: _from_home(body, *talker)) if talker else None,
                              talker[1] if talker else '', (lambda: _from_here(chat_id, message, earlier, model, files)) if spare else None)
    elif talker:
        events = _from_home(body, *talker)
    else:
        events = _from_here(chat_id, message, earlier, model, files) if here else _from_cloud(message, history, keys, files)
    reply, source, on_device = [], None, False
    try:
        for event in events:
            if event['type'] == 'source':
                source = ('From ' + event['device'] if event.get('device') else
                          f'From {event["here"]} on this device, without your memory'
                          + (f'. {event["older"]}.' if event.get('older') else '') if event.get('here') else
                          f'From {event["cloud"]}, ' + (f'with your memory on {event["memory"]}' if event.get('memory')
                                                        else 'without your memory'))
                on_device = bool(event.get('here')) and not said
            elif event['type'] == 'token':
                reply.append(event['text'])
            yield event
    finally:
        events.close()
        if reply:
            _append_phone(chat_id, 'assistant', ''.join(reply), source)
            if on_device:
                satellite_local.tend(model, chat_id, lambda: (_phone_chat(chat_id) or {}).get('messages') or [])


# ── Shared URLs and text ─────────────────────────────────────

_outbox = threading.Lock()


def _path():
    return config.get_data_dir() / OUTBOX


def _read() -> list[dict]:
    try:
        items = json.loads(_path().read_text(encoding='utf-8'))
    except FileNotFoundError:
        return []
    except ValueError:
        logging.warning('The share outbox was unreadable and is kept aside')
        os.replace(_path(), _path().with_suffix('.bad'))
        return []
    return [item for item in items if isinstance(item, dict) and item.get('id')] if isinstance(items, list) else []


def _write(items: list[dict]) -> None:
    sent = [item for item in items if item['state'] == 'sent']
    drop = {item['id'] for item in sent[:-KEEP_SENT]}
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps([item for item in items if item['id'] not in drop]), encoding='utf-8')
    os.replace(temporary, path)


def _update(item_id: str, **changes) -> dict | None:
    with _outbox:
        items = _read()
        for item in items:
            if item['id'] == item_id:
                item.update(changes)
                _write(items)
                return item
    return None


def public(item: dict | None) -> dict | None:
    """A share as the page and the Share target show it."""
    if item is None:
        return None
    text = item.get('url') or item.get('text') or ''
    return {'id': item['id'], 'at': item['at'], 'state': item['state'], 'error': item.get('error', ''),
            'device': item.get('device', ''), 'kind': 'URL' if 'url' in item else 'Text', 'preview': text[:200]}


def share(text) -> dict:
    """Keep a URL or text for the home device's ingest; sync sends it."""
    text = _text(text, 'a URL or text', SHARE_CHARS)
    item = {'id': secrets.token_hex(8), 'at': time.time(), 'state': 'waiting', 'error': '', 'device': '',
            'url' if URL.fullmatch(text) else 'text': text}
    with _outbox:
        _write([*_read(), item])
    return item


def shares() -> list[dict]:
    with _outbox:
        return [public(item) for item in reversed(_read())]


def retry(item_id) -> None:
    """Send again one that failed or was not confirmed: the person decides,
    since the laptop may already hold it."""
    with _outbox:
        items = _read()
        for item in items:
            if item['id'] == item_id and item['state'] in ('failed', 'unconfirmed'):
                item.update(state='waiting', error='')
                _write(items)
                return
    raise ValueError('That share is no longer waiting for an answer')


def remove(item_id) -> None:
    with _outbox:
        _write([item for item in _read() if item['id'] != item_id])


def find(item_id: str) -> dict | None:
    with _outbox:
        return next((item for item in _read() if item['id'] == item_id), None)


def wait_sent(item_id: str, seconds: float) -> dict | None:
    """The share once sync has answered for it, or as it is after ``seconds``."""
    until = time.monotonic() + seconds
    while True:
        item = find(item_id)
        if item is None or item['state'] != 'waiting' or time.monotonic() >= until:
            return item
        time.sleep(.5)


async def deliver() -> None:
    """On the live-links loop, send each waiting share to the home device once."""
    with _outbox:
        waiting = [item for item in _read() if item['state'] == 'waiting']
    for item in waiting:
        device = home('ingest')
        if not device:
            return  # they wait for a two-way paired laptop that takes captures
        body = {'url': item['url']} if 'url' in item else {'text': item['text']}
        try:
            answer = await live_link.home_request('ingest', body, INGEST_TIMEOUT)
        except live_link.Refused as error:
            _update(item['id'], state='failed', error=str(error)[:240], device=device)
        except live_link.LinkError as error:
            # It may be stored even so: never send it to another device unasked.
            _update(item['id'], state='unconfirmed', error=str(error)[:240], device=device)
        else:
            stored = answer.get('status') if isinstance(answer, dict) else ''
            _update(item['id'], state='sent', error='', device=device, status=str(stored))


async def deliver_forever(every: float = 3.0) -> None:
    """Beside sync while it runs: the app is open, the Share target waits,
    or the periodic worker runs."""
    while True:
        await asyncio.sleep(every)
        try:
            await deliver()
        except Exception as error:  # a busy store: the next round tries again
            logging.warning('Shares could not be sent (%s)', type(error).__name__)
