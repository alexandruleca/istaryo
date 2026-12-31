"""Small loopback adapter for the dashboard's satellite route.

No desktop FastAPI, model or client setup dependencies. The exported assets
are public. All local data, including reads, needs this unlock's credential.
"""
from __future__ import annotations

import base64
import contextlib
import json
import logging
import mimetypes
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from imprint import (artifacts, chat_attachments, core_memories, live_link, needs_you, person_notes, recordings,
                     registry, schedule, sync_pairs, tasks)
from imprint.artifacts.store import workspace_name
from imprint.page_reading import page_reading
from imprint.tasks.view import project_names

import satellite_agents
import satellite_audio
import satellite_cloud
import satellite_dispatch
import satellite_local
import satellite_files
import satellite_echo
import satellite_home
import satellite_outbox
import satellite_share
import satellite_staged

# What the phone shows of a recording (ADR 0514); the audio stays a file, served at its own address (ADR 0562).
RECORDING = ('id', 'title', 'project', 'status', 'started_at', 'duration', 'error', 'audio_bytes', 'transcript')


def devices():
    """Active paired devices by fingerprint, from the public pair fields:
    their name and whether they take recordings."""
    found = {}
    pairs = sync_pairs.pairs(public=True)
    eligible = recordings.transcribers(pairs)
    for pair in pairs:
        peer = pair.get('peer') or {}
        if not (pair['enabled'] and pair['state'] == 'active' and peer.get('fingerprint')):
            continue
        found[peer['fingerprint']] = {'fingerprint': peer['fingerprint'],
                                      'name': peer.get('hostname') or 'Paired device',
                                      'recordings': peer['fingerprint'] in eligible}
    return found


def laptops():
    """The names, by fingerprint, of the paired devices that can answer for this one (ADR 0614):
    those syncing with it now, except another phone or tablet."""
    return {p['peer']['fingerprint']: p['peer'].get('hostname') or 'Paired device'
            for p in sync_pairs.pairs(public=True)
            if p['enabled'] and p['state'] == 'active' and not p.get('peer_satellite') and p['peer'].get('fingerprint')}


def recording_row(meta, known, files=None):
    """A recording with the device that transcribes it, and whether that
    device takes recordings, so the phone can say when it never will; with
    the unlock's ``files`` secret, ``audio`` is where Listen and Download
    read its audio (satellite_audio), empty when it has none to play."""
    device = known.get(meta.get('transcribe_on') or '')
    # Show a pending retry as waiting and keep the last transcript available.
    # On the wire it stays ready/failed so an older laptop cannot mistake it for a first pass.
    return {**{key: meta.get(key) for key in RECORDING}, 'speakers': sorted((meta.get('speakers') or {}).values()),
            'status': 'stopped' if meta.get('transcribe_request') else meta['status'],
            'retry_pending': bool(meta.get('transcribe_request')),
            'transcriber': device['name'] if device else '', 'takes_recordings': bool(device and device['recordings']),
            'audio': satellite_audio.address(files, meta) if files else ''}


def delete_audio(recording_id):
    """Delete a transcribed recording's audio and keep its transcript. A
    paired device that syncs recordings deletes its copy too (ADR 0177)."""
    if not recordings.get(recording_id)['transcript']:
        raise ValueError('Only a transcribed recording\'s audio can be deleted: its transcript has to stay.')
    recordings.remove_audio(recording_id)


def recording(recording_id):
    meta = recordings.get(recording_id)
    folder = recordings.root() / meta['id']
    names = meta.get('speakers') or {}
    parts = []
    if (folder / 'segments.json').exists():
        saved = json.loads((folder / 'segments.json').read_text(encoding='utf-8'))
        parts = [{'speaker': names.get(part['speaker'], part['speaker']), 'start': part['start'], 'text': part['text']}
                 for part in saved.get('entries', [])[:5000]]
    text = (folder / 'transcript.md').read_text(encoding='utf-8') if meta['transcript'] and not parts else ''
    return {**recording_row(meta, devices()), 'parts': parts, 'text': text}


def artifact(body, files=None):
    """One file of a Version, as the page has read it from the start, with
    the Artifact's card, its Versions newest first, its Public links without
    their addresses and its Comments placed on the Version read
    (``discussion``, the desktop's ArtifactComments). Each
    Version's ``view`` is where this server shows its files to the page's
    frames, under the unlock's ``files`` secret (satellite_files); None
    without one or when the Version was pruned. A link can name a Version
    sync has not brought here: the latest is read instead, with the one
    asked for in ``absent``."""
    from imprint.artifacts import demos, shapes
    from imprint.artifacts.deck import every_file
    from imprint.artifacts.files import as_text
    from imprint.artifacts.state import version_of
    from imprint.artifacts.store import Deleted
    asked, absent = body.get('version'), None
    try:
        held = artifacts.get(body['id'])
    except Deleted:
        raise
    except LookupError:
        raise LookupError(f'{body["id"]} is not on this device. If its workspace syncs here, it opens after the next sync.') from None
    if asked and not body.get('path'):
        try:
            version_of(held, asked)
        except LookupError:
            asked, absent = None, asked
    state, version, item, data = artifacts.read_file(body['id'], asked, body.get('path', ''))
    workspace, names = workspace_name(None), shapes.device_names()
    image = item['type'].startswith('image/')
    return {**shapes.card(state, workspace, names, len(demos.demos_of(state, workspace))),
            'title': state['title'], 'version': version['id'], 'path': item['path'],
            'files': [f['path'] for f in every_file(version)], 'type': item['type'],
            'image': base64.b64encode(data).decode('ascii') if image else None,
            'text': None if image else as_text(data),
            'comments': [c['text'] for c in state['comments'] if c['version'] == version['id']],
            'versions': [{**shapes.version(state, v, workspace, names),
                          'view': satellite_files.address(files, state['id'], v) if files else None}
                         for v in reversed(state['versions'])],
            'links': shapes.public_links(state, names),
            'discussion': shapes.comments(state, workspace, version, names), 'absent': absent}


def artifact_thumbnail(artifact_id, version):
    """A Version's thumbnail PNG, the latest Version's when ``version`` is
    empty; ``missing`` says why there is none: an unknown Artifact or
    Version, none made yet, or its file not synced here yet."""
    try:
        data = artifacts.read_thumbnail(artifact_id, version)
    except LookupError as missing:
        return {'type': None, 'image': None, 'missing': str(missing)}
    return {'type': 'image/png', 'image': base64.b64encode(data).decode('ascii')}


def core(body):
    """The desktop's GET /api/core shape plus the projects this device
    knows from its Board and core memories, for the scope picker."""
    if body:
        raise ValueError(f'Unknown fields: {", ".join(sorted(body))}')
    memories = core_memories.list_all()
    projects = project_names('default')
    for memory in memories:
        projects.add(memory['scope'])
        projects.update(item['project'] for item in memory['evidence'] if item.get('project'))
    return {'memories': memories, 'projects': sorted(projects - {'', core_memories.EVERYWHERE}),
            'budget': core_memories.SESSION_BUDGET,
            'used': core_memories.used_budget(), 'kinds': list(core_memories.KINDS),
            'max_text': core_memories.MAX_TEXT}


def change_core(action, body):
    """The desktop's add, change and resolve operations on the synced store.
    Edits, approvals and restores name the version shown. Undo, including
    undoing a retirement, sends just the previous state (ADR 0382)."""
    adding = action == 'save-core' and 'id' not in body
    if adding:
        allowed = {'text', 'kind', 'scope', 'covers'}
    elif action == 'resolve-core':
        allowed = {'id', 'keep'}
    else:
        allowed = {'id', 'text', 'kind', 'scope', 'state', 'version'}
    if unknown := set(body) - allowed:
        raise ValueError(f'Unknown fields: {", ".join(sorted(unknown))}')
    for key in body.keys() - {'version', 'covers'}:
        if not isinstance(body[key], str):
            raise ValueError(f'{key} must be a string')
    if adding:
        if 'text' not in body:
            raise ValueError('Enter the text of the guideline')
        covers = body.get('covers', [])
        if not isinstance(covers, list) or not all(isinstance(item, str) for item in covers):
            raise ValueError('covers is a list of recorded core memory ids')
        return core_memories.add(**body)
    if not body.get('id'):
        raise ValueError('Choose a core memory')
    try:
        if action == 'resolve-core':
            return {'changed': core_memories.resolve(body['id'], body.get('keep'))}
        changes = {key: body[key] for key in ('text', 'kind', 'scope', 'state') if key in body}
        if not changes:
            raise ValueError('Choose what to change in the core memory')
        version = body.get('version')
        if ('version' in body or set(changes) != {'state'}) and type(version) not in (int, float):
            raise ValueError('The version of the core memory must be a number')
        return core_memories.update(body['id'], **changes, version=version)
    except core_memories.Changed as changed:
        raise ValueError(str(changed)) from None
    except KeyError:
        raise LookupError('This core memory is not on this device') from None


def skills(body):
    """Every skill and persona without their files, as the desktop's GET
    /api/skills answers, for its Skills page (ADR 0556). The phone writes
    into no client's folders, so there is no report of a write."""
    if body:
        raise ValueError(f'Unknown fields: {", ".join(sorted(body))}')
    return {'items': registry.list_all(), 'report': None, 'kinds': list(registry.KINDS), 'main': registry.MAIN,
            'max_name': registry.MAX_NAME, 'max_description': registry.MAX_DESCRIPTION,
            'max_file': registry.MAX_FILE, 'max_total': registry.MAX_TOTAL}


def skill(body):
    """One item with its files and this device's history of it, and a fork
    with its difference from the release's built-in, as the desktop's GET
    /api/skills/{id} answers."""
    item = registry.get(body['id'])
    if item is None:
        raise LookupError('This skill or persona is not on this device')
    return {**item, 'history': [{**{k: v for k, v in version.items() if k != 'files'}, 'paths': list(version['files'])}
                                for version in registry.history(item['id'])],
            'difference': registry.difference(item['id']) if item['fork_of'] else ''}


def save_skill(body):
    """Write a new skill or persona, or edit an item's instructions at the
    version the page showed: ``files`` are all its files, of which only its
    SKILL.md or PERSONA.md may differ. Returns the item, as the desktop's POST
    and PATCH /api/skills do. Its other files, its state, earlier versions,
    forks and resets are the laptop's."""
    if not body.get('id'):
        kind = body['kind']
        return registry.create(kind, registry.compose(kind, body['name'], body['description'], body['text']))
    item = registry.get(body['id'])
    if not item or item['origin'] == registry.BUILTIN or item['hash'] != body.get('hash'):
        raise ValueError('This item is read-only or has changed. Open it again.')
    files, main = body.get('files'), registry.MAIN[item['kind']]
    if not isinstance(files, dict) or main not in files or (
            {path: text for path, text in files.items() if path != main}
            != {path: text for path, text in item['files'].items() if path != main}):
        raise ValueError(f'This device edits only {main}; your laptop changes its other files.')
    return registry.update(item['id'], files=files)


# The desktop BoardView's filters (BoardFilters in imprint/ui/src/lib/api.ts).
BOARD_FILTERS = {'project', 'feature', 'tag', 'priority', 'assignee', 'holder', 'text', 'archived'}


def board(body):
    """The phone's synced Board in the shape the desktop's BoardView reads
    (BoardData from tasks.view.board), with the Features beside the columns.
    It holds only what the Board's sync brings: no landing state of Done
    Tasks and no Dispatcher runs, which only a laptop knows."""
    if unknown := set(body) - BOARD_FILTERS:
        raise ValueError(f'Unknown fields: {", ".join(sorted(unknown))}')
    found = {key: str(value) for key, value in body.items() if key != 'archived' and value}
    return {**tasks.board(workspace='default', archived=body.get('archived') is True, **found),
            'autonomy': tasks.autonomy('default')}


def progress(body):
    """How far each project and Feature of the phone's Board is, as the
    desktop's /api/tasks/progress answers (tasks.progress)."""
    if unknown := set(body) - {'project', 'feature'}:
        raise ValueError(f'Unknown fields: {", ".join(sorted(unknown))}')
    return tasks.progress(workspace='default', **{key: str(value) for key, value in body.items() if value})


# What the Devices page does to one of the phone's pairings (ADR 0560): the
# desktop's Paired devices actions, and Sync now. The phone runs no agents, so
# it gives a laptop no grant to answer or start them.
PEER_ACTIONS = ('sync', 'enabled', 'name', 'end', 'end_here', 'forget', 'remove')


def peer(body):
    """Change one of the phone's pairings as the desktop's
    POST /api/sync/peers/{id} does, or ask it for an exchange now."""
    action = body.get('action')
    if action not in PEER_ACTIONS:
        raise ValueError(f'action must be {", ".join(PEER_ACTIONS[:-1])} or {PEER_ACTIONS[-1]}')
    record = next((p for p in sync_pairs.pairs(public=True) if p['id'] == body.get('id')), None)
    if record is None:
        raise ValueError('Unknown pairing')
    confirmed = body.get('confirm') is True
    if action == 'sync':
        if not (record['enabled'] and record['state'] == 'active'):
            raise ValueError('Resume automatic sync with this device first')
        sync_pairs.request_exchange([record['id']])
    elif action == 'enabled':
        sync_pairs.set_enabled(record['id'], body.get('enabled'))
    elif action == 'name':
        sync_pairs.rename(record['id'], body.get('name'))
    elif action == 'forget':
        sync_pairs.forget(record['id'], confirmed=confirmed)
    elif action == 'remove':
        sync_pairs.remove(record['id'], confirmed=confirmed)
    else:
        sync_pairs.end(record['id'], confirmed=confirmed, here=action == 'end_here')


def task_details(task_id):
    """One Task of the phone's synced Board in the shape the desktop's
    TaskDrawer reads (TaskDetails, as /api/tasks/{id} answers): the Task with
    its Generation, its history, its handoff and the Tasks it links to. Beside
    them the Question the person can answer, as Needs you offers it, which the
    drawer answers on the phone. No landing state of a Done Task, no review
    evidence and no platform note: only a laptop knows them."""
    state = tasks.get(task_id, workspace='default')
    found = state['id']
    return {'task': {**state, 'generation': tasks.generation(found, workspace='default')},
            'history': tasks.history(found, workspace='default'),
            'handoff': tasks.handoff(found, workspace='default'),
            'related': tasks.related(found, workspace='default'),
            'question': needs_you.task_question(state, 'default')}


# What the Reminders page sets on the phone itself. A job needs the queue and a
# question needs a laptop's chat, and each runs only on the device that made it.
PHONE_KINDS = ('reminder', 'timer')
REMINDER_ACTIONS = ('create', 'update', 'snooze', 'done', 'cancel')
NEW_REMINDER = {'kind', 'title', 'message', 'at', 'in', 'recurrence', 'payload', 'timezone'}


def reminder(body):
    """Set, change, snooze, finish or cancel one of the phone's reminders as
    the desktop's /api/schedule does, and answer the entry. The schedule
    tells the alarm host of every change, so what is set or changed here
    rings on the phone, and the next exchange takes it to the other devices
    (ADRs 0515, 0524)."""
    action = body.get('action')
    if action not in REMINDER_ACTIONS:
        raise LookupError('Unknown reminder action')
    if action == 'create':
        entry = body.get('entry')
        if not isinstance(entry, dict):
            raise ValueError('entry must be an object')
        if unknown := set(entry) - NEW_REMINDER:
            raise ValueError(f'Unknown fields: {", ".join(sorted(unknown))}')
        if entry.get('kind') not in PHONE_KINDS:
            raise ValueError('This phone sets reminders and timers: schedule a job or a question on a laptop.')
        return schedule.create(entry['kind'], title=entry.get('title', ''), message=entry.get('message', ''),
                               at=entry.get('at'), in_=entry.get('in'), recurrence=entry.get('recurrence'),
                               payload=entry.get('payload'), timezone_name=entry.get('timezone'),
                               created_by='dashboard')
    try:
        current = schedule.get(str(body.get('id')))
        if action == 'update':
            if current['kind'] == 'job':
                raise ValueError('A scheduled job is changed on a laptop.')
            if not isinstance(body.get('changes'), dict):
                raise ValueError('changes must be an object')
            return schedule.update(current['id'], body['changes'])
        if action == 'snooze':
            return schedule.snooze(current['id'], body.get('minutes'))
        return schedule.done(current['id']) if action == 'done' else schedule.cancel(current['id'])
    except schedule.NotFound:
        raise LookupError('This reminder is no longer on this phone.') from None


def addresses(body):
    """Whom a comment is for: a list of names, or nobody named."""
    to = body.get('to', [])
    if not isinstance(to, list) or not all(isinstance(name, str) for name in to):
        raise ValueError('to must be a list of names')
    return to


def read(view, body, pairing, files=None):
    if view == 'status':
        # last: when data last moved; checked: when an exchange last found both sides equal.
        pairs = [{'name': p['peer']['hostname'], 'workspace': p['remote_workspace'],
                  'last': p['last_sync'], 'checked': p.get('last_checked'), 'error': p['last_error'],
                  'active': bool(p.get('activity'))}
                 for p in sync_pairs.pairs(public=True) if p['enabled'] and p['state'] == 'active']
        import istaryo_satellite
        from imprint.config_schema import resolve
        known, chosen = laptops(), resolve('sync.home_device')[0]
        return {'pairs': pairs, 'pairing': pairing.state, 'push': istaryo_satellite.push_host(),
                'channel': istaryo_satellite.update_channel(), 'sidebar': resolve('ui.satellite_sidebar')[0],
                'theme': resolve('ui.satellite_theme')[0], 'size': resolve('ui.satellite_size')[0],
                'laptops': [{'fingerprint': fingerprint, 'name': name} for fingerprint, name in known.items()],
                # A default that is paused or no longer paired answers nothing, so it shows as none.
                'home_device': chosen if chosen in known else ''}
    if view == 'peers':
        # Every pairing in the shape the desktop's Paired devices card reads (ADR 0560).
        return sync_pairs.pairs(public=True)
    if view == 'live':
        live_link.want()
        peers = live_link.peers()
        satellite_agents.note(peers)
        return peers
    if view == 'dispatchers':
        return satellite_dispatch.listed()
    if view == 'history':
        return satellite_agents.history()
    if view == 'waiting':
        return satellite_outbox.waiting()
    if view == 'board':
        return board(body)
    if view == 'progress':
        return progress(body)
    if view == 'stats':
        from imprint import task_flow
        if unknown := set(body) - {'project'}:
            raise ValueError(f'Unknown fields: {", ".join(sorted(unknown))}')
        return task_flow.flow(project=str(body.get('project') or ''), workspace='default', synced_only=True)
    if view == 'needs':
        rows = needs_you.portable_rows('default')
        if body.get('mend') is True:
            return {'workspace': 'default', 'rows': rows, 'mend': {'devices': needs_you.mend_devices('default')}}
        return rows  # The shell counts just the rows.
    if view == 'task':
        return task_details(body['id'])
    if view == 'artifacts':
        # The desktop library's cards; each thumbnail loads on its own, through artifact-thumbnail.
        from imprint.artifacts import shapes
        listed = artifacts.listing()
        return shapes.cards(listed, listed, workspace_name(None), shapes.device_names())
    if view == 'artifact':
        return artifact(body, files)
    if view == 'artifact-link':
        return satellite_share.address(body)
    if view == 'artifact-thumbnail':
        return artifact_thumbnail(body['id'], body.get('version'))
    if view == 'core':
        return core(body)
    if view == 'skills':
        return skills(body)
    if view == 'skill':
        return skill(body)
    if view == 'recordings':
        known = devices()
        return {'recordings': [recording_row(meta, known, files) for meta in recordings.list_all()[:100]],
                'devices': [device for device in known.values() if device['recordings']]}
    if view == 'recording':
        return recording(body['id'])
    if view == 'schedule':
        # A page of upcoming or past entries, as the desktop's GET /api/schedule answers.
        if unknown := set(body) - {'view', 'before', 'limit'}:
            raise ValueError(f'Unknown fields: {", ".join(sorted(unknown))}')
        before = body.get('before')
        if before is not None and not isinstance(before, str):
            raise ValueError('before is the cursor a page gave')
        return schedule.list_entries(body.get('view', 'upcoming'), int(body.get('limit') or 25), before)
    if view == 'schedule-alerts':
        # What rang and waits for the person, as the desktop's GET /api/schedule/alerts answers.
        return {'alerts': schedule.alerts(), 'snooze_minutes': list(schedule.SNOOZE_MINUTES)}
    raise LookupError('Unknown view')


def change(action, body, pairing):
    if action == 'pair':
        pairing.start(body['code'])
        return
    if action == 'confirm':
        pairing.confirm(body['session'])
        return
    if action == 'cancel':
        pairing.cancel()
        return
    if action == 'take-back':
        # A message that waits for its laptop, removed or taken back into the box (ADR 0669).
        return satellite_outbox.take_back(body.get('id'))
    if action == 'peer':
        # A pause or an end restarts that pair's attempt on its own; Sync now asks for it.
        peer(body)
        return
    answer = None
    if action == 'create':
        tasks.create(body['title'], project=body['project'], description=body.get('description', ''))
    elif action == 'comment':
        tasks.comment(body['id'], body['text'], to=addresses(body))
        tasks.mark_user_read([c['id'] for c in tasks.user_inbox(mark=False) if c['task'] == body['id']])
    elif action == 'move':
        # A position too, for a card dragged within its column on the tablet's Board.
        position = body.get('position')
        tasks.move(body['id'], tasks.status_ref(body['status']), position=None if position is None else float(position))
    elif action == 'question':
        # One of its options by its number from 1, or the person's own words.
        done = tasks.answer(body['id'], body.get('text', ''), option=body.get('option'), question=body['question'])
        answer = {'reopened': done['reopened'], 'follow_up': done['follow_up']}
    elif action == 'dismiss':
        needs_you.dismiss(body['id'])
    elif action == 'artifact-comment':
        from imprint.artifacts import comments
        comments.add(body['id'], body['version'], body['text'])
    elif action == 'artifact-unshare':
        satellite_share.revoke(body)
    elif action in ('save-core', 'resolve-core'):
        answer = change_core(action, body)
    elif action == 'save-skill':
        answer = save_skill(body)
    elif action == 'update-channel':
        if body.get('channel') not in ('stable', 'dev'):
            raise ValueError('Choose the stable or dev channel')
        from imprint import config_schema
        config_schema.set_value('update.channel', body['channel'])
        return
    elif action == 'sidebar':
        # The sidebar folded to icons or not, kept on this device (ADR 0537).
        if body.get('sidebar') not in ('expanded', 'collapsed'):
            raise ValueError('Choose an expanded or collapsed sidebar')
        from imprint import config_schema
        config_schema.set_value('ui.satellite_sidebar', body['sidebar'])
        return
    elif action == 'theme':
        # Light, dark or Android's own, kept on this device (ADR 0573).
        if body.get('theme') not in ('system', 'light', 'dark'):
            raise ValueError('Choose a light, dark or system theme')
        from imprint import config_schema
        config_schema.set_value('ui.satellite_theme', body['theme'])
        return
    elif action == 'size':
        # How large the page is drawn, kept on this device (ADR 0617).
        if body.get('size') not in ('auto', 'compact', 'large'):
            raise ValueError('Choose an automatic, compact or large size')
        from imprint import config_schema
        config_schema.set_value('ui.satellite_size', body['size'])
        return
    elif action == 'home-device':
        # The laptop asked first, kept on this device; empty asks the one seen last (ADR 0614).
        fingerprint = body.get('fingerprint')
        if fingerprint != '' and (not isinstance(fingerprint, str) or fingerprint not in laptops()):
            raise ValueError('Choose a laptop that syncs with this device')
        from imprint import config_schema
        config_schema.set_value('sync.home_device', fingerprint)
        return
    elif action == 'transcriber':
        recordings.request_transcription(body['id'], body.get('fingerprint'))
    elif action == 'delete-audio':
        delete_audio(body['id'])
    elif action == 'reminder':
        answer = reminder(body)
    elif action != 'sync':
        raise LookupError('Unknown action')
    sync_pairs.request_exchange()
    return answer


NOTE_FIELDS = {
    'list': {'view', 'query', 'project', 'limit', 'offset'},
    'get': {'id'}, 'versions': {'id'},
    'create': {'id', 'title', 'body', 'project'},
    'save': {'id', 'revision', 'title', 'body', 'done', 'keep'},
    'pick': {'id', 'project'}, 'decide': {'id', 'accept', 'project'},
    'trash': {'id'}, 'restore': {'id'}, 'remove': {'id'},
    'summarize': {'id'}, 'tidy': {'id', 'revision'}, 'stop-tidy': {'id'},
    'restore-version': {'id', 'number', 'revision'},
}


def note(op, body):
    """The desktop Notes operations on the phone's one local workspace."""
    if op not in NOTE_FIELDS:
        raise LookupError('Unknown note operation')
    if unknown := set(body) - NOTE_FIELDS[op]:
        raise person_notes.NoteError(f'Unknown fields: {", ".join(sorted(unknown))}')
    if op in ('list', 'get', 'versions'):
        with page_reading():
            if op == 'list':
                return {**person_notes.list_notes(**body), 'model': satellite_home.home('notes_assist') is not None,
                        'trash_days': person_notes.TRASH_DAYS}
            if op == 'get':
                return person_notes.get(body['id'])
            return {'versions': person_notes.versions(body['id']), 'kept': person_notes.VERSIONS}

    if op == 'stop-tidy':
        return {'stopping': satellite_home.stop_tidying(body['id'])}
    if op == 'create':
        result = person_notes.create(body.get('body', ''), body.get('title', ''), note_id=body.get('id'),
                                     project=body.get('project') or None)
    elif op == 'save':
        done = body.get('done') is True
        result = person_notes.update(body['id'], revision=body.get('revision'), title=body.get('title'),
                                     body=body.get('body'), done=done, keep=body.get('keep') is True)
        if not done:
            return result  # Typing autosaves travel at the next periodic exchange.
    elif op == 'pick':
        result = person_notes.pick_project(body['id'], body['project'])
    elif op == 'decide':
        if type(body.get('accept')) is not bool:
            raise person_notes.NoteError('accept must be true or false')
        result = person_notes.decide_move(body['id'], body['accept'], project=body.get('project'))
    elif op == 'trash':
        result = person_notes.trash(body['id'])
    elif op == 'restore':
        result = person_notes.restore(body['id'])
    elif op == 'remove':
        person_notes.remove(body['id'])
        result = {'removed': body['id']}
    elif op == 'summarize':
        result = satellite_home.summarize_note(body['id'])
    elif op == 'tidy':
        result = satellite_home.tidy_note(body['id'], body.get('revision'))
    elif op == 'restore-version':
        result = person_notes.restore_version(body['id'], body['number'], revision=body.get('revision'))
    else:
        raise LookupError('Unknown note operation')
    sync_pairs.request_exchange()
    return result


def staged(op, body):
    """A message's files for an agent, held until Android confirms it (ADR 0602)."""
    if op == 'add':
        return satellite_staged.add(body)
    if op == 'drop':
        return {'dropped': satellite_staged.drop(body.get('id'))}
    raise LookupError('Unknown request')


def ask(op, body, server):
    """What needs the home device, the phone's cloud key or its share outbox (ADRs 0512, 0525)."""
    if op == 'home':
        return {'device': satellite_home.home('chat'), 'cloud': satellite_cloud.public(server.cloud),
                'model': satellite_local.public(server.model), 'keeps': bool(satellite_home.home('chats'))}
    if op == 'search':
        # With nodes: true, the laptop's results as memory nodes (ADR 0558).
        return satellite_home.search(body.get('query'), body.get('mode', 'search'), body.get('nodes') is True,
                                     body.get('filters'))
    if op == 'memory':
        return satellite_home.memory(body.get('id'), body.get('device'))
    if op == 'chats':
        return satellite_home.chats()
    if op == 'chat-open':
        return satellite_home.chat_open(body.get('where'), body.get('id'), body.get('device'))
    if op == 'chat-delete':
        satellite_home.remove_chat(body.get('id'))
        return satellite_home.chats()
    if op == 'echo':
        # What Echo heard and can deal with here, or null for Chat (ADR 0649).
        return {'said': satellite_echo.answer(str(body.get('text') or '')[:4000])}
    if op == 'assist':
        return satellite_home.assist(body.get('action'), body.get('text'), body.get('id'))
    if op in ('cloud-save', 'cloud-clear', 'cloud-first'):
        if server.cloud is None:
            raise ValueError('This app cannot keep a key')
        if op == 'cloud-clear':
            return satellite_cloud.clear(server.cloud)
        if op == 'cloud-first':
            return satellite_cloud.lead(server.cloud, body.get('on'))
        return satellite_cloud.save(server.cloud, body)
    if op == 'share':
        satellite_home.share(body.get('text'))
    elif op == 'share-retry':
        satellite_home.retry(body.get('id'))
    elif op == 'share-remove':
        satellite_home.remove(body.get('id'))
    elif op != 'shares':
        raise LookupError('Unknown request')
    return satellite_home.shares()


def scales(real):
    """The page's scale at each ui.satellite_size, from the host's scale for the screen's real dpi (ADR 0617)."""
    return {'auto': real, 'compact': round(real * .9, 3), 'large': 1}


def sized(page, scale):
    """The exported page with `scale` in its viewport tag, so it never shows at another size first."""
    return re.sub(rb'(<meta name="viewport" content="width=device-width, initial-scale=)1(?=")',
                  lambda tag: tag[1] + str(scale).encode(), page, count=1)


class Dashboard(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, assets, pairing, cloud=None, real_size=1, model=None):
        super().__init__(('127.0.0.1', 0), Handler)
        self.assets = assets
        self.pairing = pairing
        self.cloud = cloud  # the host's Keystore-wrapped cloud key, read only for a turn
        self.model = model  # the host's model on this device, started only for a turn (ADR 0646)
        self.scales = scales(real_size)
        self.locked = False  # a stopped Activity retaining only a pending file input
        self.token = secrets.token_hex(32)
        # What Artifact file addresses are signed with (satellite_files): new each unlock, never sent.
        self.files = secrets.token_bytes(32)
        self.host = f'127.0.0.1:{self.server_port}'
        self.origin = 'http://' + self.host
        threading.Thread(target=self.serve_forever, args=(.1,), daemon=True).start()

    def url(self):
        return f'{self.origin}/satellite/#dashboard={self.token}'

    def close(self):
        self.token = None
        satellite_staged.clear()
        self.pairing.closed = True
        self.pairing.cancel()
        self.shutdown()
        self.server_close()


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass  # No addresses, contents or credentials in logcat.

    def reply(self, status, data=b'', mime='application/json'):
        self.head(status, mime, len(data))
        self.wfile.write(data)

    def head(self, status, mime, length=None):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        if length is not None:  # without one the reply ends when the connection closes
            self.send_header('Content-Length', str(length))
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; font-src 'self'; connect-src 'self' blob:; "
                         "img-src 'self' data: blob:; media-src 'self'; frame-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                         "form-action 'none'")
        self.end_headers()

    def send(self, status, data, headers):
        """A response with its own headers: an Artifact's file keeps the
        policy satellite_files gives it, not the page's."""
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def audio(self, path, query):
        """A recording's audio, read only, at the address only the page knows
        (satellite_audio, ADR 0562). A player that seeks or stops closes the
        connection while the file is still being sent."""
        try:
            answer = satellite_audio.respond(self.server.files, path, query, self.headers.get('Range'))
        except Exception as error:
            logging.error('Satellite recording audio failed (%s)', type(error).__name__)
            answer = satellite_audio.refusal(500)
        with answer:
            self.send_response(answer.status)
            for name, value in answer.headers:
                self.send_header(name, value)
            self.end_headers()
            with contextlib.suppress(OSError):
                answer.copy(self.wfile)

    def stream(self, events):
        """One JSON event per line as Chat writes them. The page stopping
        its read closes the events, which stops the reply where it is made."""
        self.head(200, 'application/x-ndjson')
        try:
            for event in events:
                self.wfile.write(json.dumps(event).encode() + b'\n')
        except OSError:
            pass
        except Exception as error:
            logging.error('Satellite chat failed (%s)', type(error).__name__)
            with contextlib.suppress(OSError):
                self.wfile.write(b'{"type":"error","error":"Chat could not finish this reply."}\n')
        finally:
            events.close()

    def do_GET(self):
        address = urlsplit(self.path)
        path = address.path
        if self.server.locked or self.headers.get('Host') != self.server.host:
            return self.reply(403)
        if path.startswith(satellite_audio.PREFIX):
            return self.audio(path, address.query)
        if path.startswith(satellite_files.PREFIX):
            # Read only and without the page's token: the address is the key (ADR 0553).
            try:
                with page_reading():
                    answer = satellite_files.respond(self.server.files, self.server.origin, path, address.query,
                                                     self.headers.get('Sec-Fetch-Dest'))
            except Exception as error:
                logging.error('Satellite Artifact file failed (%s)', type(error).__name__)
                answer = satellite_files.refusal(500, 'Could not open this file. Try again.')
            return self.send(*answer)
        if path == '/satellite/':
            path += 'index.html'
        elif not re.fullmatch(r'/_next/static/[-a-zA-Z0-9._/]+|/models/imprint-[a-z]+\.glb', path) or '..' in path:
            return self.reply(404)
        data = self.server.assets.read(path[1:])
        if data is None:
            return self.reply(404)
        if path == '/satellite/index.html':
            from imprint.config_schema import resolve
            data = sized(bytes(data), self.server.scales[resolve('ui.satellite_size')[0]])
        self.reply(200, bytes(data), mimetypes.guess_type(path)[0] or 'application/octet-stream')

    def do_POST(self):
        server = self.server
        token = self.headers.get('X-Imprint-Dashboard', '')
        if (server.locked or self.headers.get('Host') != server.host or self.headers.get('Origin') != server.origin
                or not server.token or not secrets.compare_digest(token.encode(), server.token.encode())):
            return self.reply(403)
        route = re.fullmatch(r'/api/satellite/(read|change|ask|note|staged)/([a-z-]+)|/api/satellite/(chat)', self.path)
        if not route:
            return self.reply(404)
        # Only Chat's question and a message's staged files carry files (ADRs 0570, 0602).
        files = bool(route[3]) or (route[1], route[2]) == ('staged', 'add')
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if files and size >= chat_attachments.MAX_REQUEST:
                return self.reply(413, json.dumps({'error': chat_attachments.TOO_LARGE}).encode())
            if size <= 0 or (not files and size > (2 << 20)):
                return self.reply(413)
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or not server.token or server.locked:
                return self.reply(400)
            if route[3]:
                events = satellite_home.chat(body, server.cloud, server.model)
            elif route[1] == 'ask':
                value = ask(route[2], body, server)
            elif route[1] == 'staged':
                value = staged(route[2], body)
            elif route[1] == 'note':
                # Match person_notes_api._answer before the generic 400 below.
                try:
                    value = note(route[2], body)
                except person_notes.NotFound:
                    return self.reply(404, b'{"error":"This note does not exist","code":"missing"}')
                except person_notes.Changed as error:
                    return self.reply(409, json.dumps({'error': str(error), 'code': 'changed'}).encode())
                except person_notes.InTrash as error:
                    return self.reply(400, json.dumps({'error': str(error), 'code': 'trashed'}).encode())
                except person_notes.Stopped as error:
                    return self.reply(409, json.dumps({'error': str(error), 'code': 'stopped'}).encode())
                except person_notes.ModelUnavailable as error:
                    return self.reply(503, json.dumps({'error': str(error), 'code': 'model'}).encode())
            elif route[1] == 'read' and route[2] == 'conversation':
                # Waits on the live link, not on the local stores (ADR 0539).
                value = satellite_agents.conversation(body)
            elif route[1] == 'read' and route[2] == 'start-options':
                # Asks that device what it lets this phone start (ADR 0542); the start is native-only.
                value = satellite_agents.start_options(body)
            elif route[1] == 'read' and route[2] == 'dispatcher':
                # Asks that laptop; a change of it is native-only (ADR 0701).
                value = satellite_dispatch.view(body)
            elif route[1] == 'read' and route[2] == 'artifact-share':
                # Asks the laptops which of them can make a Public link; making one is native-only (ADR 0711).
                value = satellite_share.options(body)
            elif route[1] == 'read' and route[2] == 'summary':
                # Asks the home laptop, or serves the last answer kept here (ADR 0557).
                value = satellite_home.summary()
            elif route[1] == 'read':
                with page_reading():
                    value = read(route[2], body, server.pairing, server.files)
                if route[2] == 'status':
                    value['scales'] = server.scales
            else:
                value = change(route[2], body, server.pairing)
            response = None if route[3] else json.dumps(value).encode()
        except chat_attachments.Refused as error:
            return self.reply(error.status, json.dumps({'error': str(error)}).encode())
        except (ValueError, LookupError, TypeError, PermissionError) as error:
            return self.reply(400, json.dumps({'error': str(error)}).encode())
        except Exception as error:
            logging.error('Satellite request failed (%s)', type(error).__name__)
            return self.reply(500, b'{"error":"Could not open the local data. Try again."}')
        if route[3]:
            return self.stream(events)
        self.reply(200, response)
