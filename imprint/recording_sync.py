"""Meeting recordings on paired devices that both turned it on (ADR 0177).

With ``sync.recordings`` on at both ends, a finished recording's audio,
details and transcript reach the other device; the transcript's memories
travel as any memories do. The audio goes in pieces of ``PIECE`` bytes, each
its own stored and acknowledged stream (ADR 0116), into a partial file that
becomes the recording's audio only once its size and SHA-256 match; an
interrupted download resumes from the bytes already held. A recording deleted
on one device is deleted on the other (ADR 0176); audio deleted on one is
deleted on the other, since that change is a newer version of the recording.

The manifest lists each finished recording by id with the time it last
changed, and also, as ``<id>#audio``, the size of the audio held, and as
``<id>#part``, the bytes of a download in progress: the sender sends the
audio only to a device that lacks it, from where that device stopped.
The optional ``<id>#retry`` orders a phone's requests and their answers
even when another device edited the recording at the same time.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import re
import shutil

from . import recordings

PIECE = 1024 * 1024
PART = 'audio.webm.part'
MAX_TRANSCRIPT = 4 * 1024 * 1024
# Statuses a recording can arrive in; one still recording or transcribing is not sent.
ARRIVING = ('stopped', 'ready', 'failed')
log = logging.getLogger(__name__)


def enabled() -> bool:
    from .config_schema import resolve
    return bool(resolve('sync.recordings')[0])


def _retry_version(meta: dict) -> int:
    """Request 1, answer 1, request 2, answer 2, ... in that order.
    A speaker rename changes the recording's timestamp but not this value."""
    return 2 * meta.get('transcribe_attempt', 0) - bool(meta.get('transcribe_request'))


def manifest() -> dict[str, float]:
    """The finished recordings, their audio and downloads in progress, when
    this device syncs recordings."""
    if not enabled():
        return {}
    listed: dict[str, float] = {}
    for meta in recordings.list_all():
        if meta['status'] not in ARRIVING:
            continue
        listed[meta['id']] = recordings.version(meta)
        if retry := _retry_version(meta):
            listed[meta['id'] + '#retry'] = retry
        if meta['audio_bytes']:
            listed[meta['id'] + '#audio'] = float(meta['audio_bytes'])
    if recordings.root().exists():
        for part in recordings.root().glob('*/' + PART):
            listed[part.parent.name + '#part'] = float(part.stat().st_size)
    return listed


def plan(keys: list[str], remote: dict[str, float]) -> list[str]:
    """The recordings to send, as ``<id>@<offset>``: where the audio starts,
    its size when the other device holds it already."""
    planned = []
    for rid in sorted({key.split('#', 1)[0] for key in keys if not key.endswith('#part')}):
        try:
            size = recordings.get(rid)['audio_bytes']
        except KeyError:
            continue
        held = remote.get(rid + '#part', 0)
        offset = size if size and remote.get(rid + '#audio') == size else int(held) if 0 < held < size else 0
        planned.append(f'{rid}@{offset}')
    return planned


def pending_bytes(planned: list[str]) -> int:
    """How much audio the planned recordings send."""
    total = 0
    for entry in planned:
        rid, _, offset = entry.partition('@')
        try:
            total += max(0, recordings.get(rid)['audio_bytes'] - int(offset))
        except (KeyError, ValueError):
            continue
    return total


def _sha256(path) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as audio:
        for block in iter(lambda: audio.read(PIECE), b''):
            digest.update(block)
    return digest.hexdigest()


def export(planned: list[str]):
    """Each planned recording as records, one per piece of its audio; the
    last carries the transcript and is ``final``."""
    for entry in planned:
        rid, _, offset = entry.partition('@')
        try:
            meta = recordings.get(rid)
            offset = int(offset)
        except (KeyError, ValueError):
            continue
        folder = recordings.root() / rid
        size = meta['audio_bytes']
        details = {key: meta.get(key) for key in recordings.SYNCED}
        transcript = folder / 'transcript.md'
        text = transcript.read_text(encoding='utf-8') if transcript.exists() else None
        # The parts by speaker, so the other device can rename speakers too (ADR 0180).
        parts = folder / 'segments.json'
        segments = parts.read_text(encoding='utf-8') if parts.exists() else None
        sha = _sha256(folder / 'audio.webm') if size else ''
        common = {'id': rid, 'meta': details, 'size': size, 'sha256': sha}
        if offset >= size:
            yield {**common, 'offset': size, 'data': '', 'final': True, 'transcript': text, 'segments': segments}
            continue
        with open(folder / 'audio.webm', 'rb') as audio:
            audio.seek(offset)
            at = offset
            while at < size:
                piece = audio.read(min(PIECE, size - at))
                if not piece:
                    break
                last = at + len(piece) >= size
                yield {**common, 'offset': at, 'data': base64.b64encode(piece).decode('ascii'), 'final': last,
                       **({'transcript': text, 'segments': segments} if last else {})}
                at += len(piece)


def _details(meta) -> dict:
    """A recording's details from another device, checked: ValueError when
    they cannot be kept."""
    if not isinstance(meta, dict):
        raise ValueError('details missing')
    number = lambda key, empty=False: (None if empty and meta.get(key) is None  # noqa: E731
                                       else float(meta[key]) if type(meta.get(key)) in (int, float) else 0.0)
    from .projects import project_name
    status = meta.get('status') if meta.get('status') in ARRIVING else 'stopped'
    return {'title': ' '.join(str(meta.get('title') or '').split())[:200] or 'Meeting',
            'project': project_name(str(meta.get('project') or recordings.DEFAULT_PROJECT)[:128]),
            'others': meta.get('others') is True, 'consent': True, 'status': status,
            'started_at': number('started_at'), 'stopped_at': number('stopped_at', True),
            'duration': number('duration'), 'error': str(meta.get('error') or '')[:500],
            'memories': int(meta['memories']) if type(meta.get('memories')) is int else 0,
            'transcribed_at': number('transcribed_at', True), 'updated_at': number('updated_at'),
            'audio_removed_at': number('audio_removed_at', True), **_speakers(meta.get('speakers')),
            **_peer_fields(meta)}


def _peer_fields(meta) -> dict:
    """The device a recording names to transcribe it, and the name of the
    workspace there, when they can be kept (ADR 0514). The recording's own
    workspace stays on its device: names differ between paired devices."""
    kept = {}
    named = meta.get('transcribe_on')
    if isinstance(named, str) and recordings._FINGERPRINT.fullmatch(named):
        kept['transcribe_on'] = named
        if meta.get('status') in ('ready', 'failed'):
            request = meta.get('transcribe_request')
            attempt = meta.get('transcribe_attempt', 1 if request else 0)
            if type(attempt) is int and 0 < attempt < 2**53:
                if isinstance(request, str) and recordings._ID.fullmatch(request):
                    kept.update(transcribe_request=request, transcribe_attempt=attempt)
                elif request is None:
                    kept['transcribe_attempt'] = attempt
    there = meta.get('transcribe_workspace')
    if isinstance(there, str) and there:
        from .workspace_policy import workspace_name
        try:
            kept['transcribe_workspace'] = workspace_name(there)
        except ValueError:
            pass
    return kept


def _speakers(names) -> dict:
    """Speaker names from another device, checked (ADR 0180)."""
    if not isinstance(names, dict):
        return {}
    kept = {}
    for key, name in list(names.items())[:64]:
        try:
            if isinstance(key, str) and isinstance(name, str) and re.fullmatch(r'(mic|call)-\d{1,3}', key):
                kept[key] = recordings.clean_name(name)
        except ValueError:
            continue
    return {'speakers': kept} if kept else {}


def _merge_retry(local: dict, incoming: dict) -> dict | None:
    """Return the copy whose transcript to keep, or None to skip a stale delivery.

    An edit to the previous transcript is still useful while a request waits.
    Once answered, that transcript and its speaker keys belong to the old pass.
    Advance the merged version past both copies so it travels back too (ADR 0574).
    """
    here, there = _retry_version(local), _retry_version(incoming)
    if not (here or there):
        return incoming
    if local.get('status') == 'transcribing':
        return None
    if here == there:
        return incoming if recordings.version(incoming) >= recordings.version(local) else None
    ahead, behind = (local, incoming) if here > there else (incoming, local)
    if recordings.version(ahead) > recordings.version(behind):
        return incoming if ahead is incoming else None

    # Only the immediately preceding version refers to the same transcript
    # as a pending request. Never apply old speaker keys to a new result.
    winner = ahead
    if (ahead.get('transcribe_request') and abs(here - there) == 1
            and behind.get('status') in ('ready', 'failed')):
        winner = behind
        for key in ('transcribe_on', 'transcribe_workspace', 'transcribe_request', 'transcribe_attempt'):
            winner[key] = ahead.get(key)
    winner['updated_at'] = recordings.version(behind) + 0.001
    return winner


def import_records(records: list[dict]) -> dict[str, int]:
    """Store pieces of recordings another device sent. A piece out of order
    is skipped, and a finished audio file that does not match its size and
    checksum is dropped: the next sync resumes from what is held, as the
    manifest says, without holding up the rest of the sync."""
    if not enabled():
        return {'completed': 0, 'skipped': len(records)}
    # A simultaneous import or start-up scan must not write an older copy
    # of the local queue receipt over the one just saved.
    with recordings._request_lock:
        stats = _import_records(records)
    recordings.queue_named_here()
    return stats


def _import_records(records: list[dict]) -> dict[str, int]:
    from . import sync_deletions
    from .config_schema import resolve
    stats = {'completed': 0, 'skipped': 0}
    deleted = sync_deletions.held(None, 'recordings', refusals=True)
    deleted_copies = sync_deletions.deleted_copies(None, 'recordings', refusals=True)
    limit = int(resolve('audio.max_file_size_mb')[0]) * 1024 * 1024
    for record in records:
        rid = str(record.get('id') or '')
        try:
            if not recordings._ID.fullmatch(rid):
                raise ValueError('not a recording id')
            details = _details(record.get('meta'))
            size, offset = int(record.get('size')), int(record.get('offset'))
            data = base64.b64decode(record.get('data') or '', validate=True)
        except (TypeError, ValueError):
            stats['skipped'] += 1
            continue
        if (rid in deleted and sync_deletions.covers(deleted[rid], deleted_copies.get(rid), details['started_at'])) \
                or not 0 <= size <= limit:
            stats['skipped'] += 1
            continue
        folder = recordings.root() / rid
        folder.mkdir(parents=True, exist_ok=True)
        audio, part = folder / 'audio.webm', folder / PART
        if size and data:
            held = part.stat().st_size if part.exists() else 0
            if offset != held and offset != 0:
                log.warning('A piece of recording %s arrived out of order; the next sync resumes it', rid)
                stats['skipped'] += 1
                continue
            if offset == 0:
                part.unlink(missing_ok=True)
            if offset + len(data) > size:
                part.unlink(missing_ok=True)
                stats['skipped'] += 1
                continue
            with part.open('ab') as out:
                out.write(data)
        if not record.get('final'):
            continue
        try:
            local = recordings.get(rid)
        except KeyError:
            local = {}
        if size == 0:
            # No audio there: deleted on that device, so here too.
            details.pop('transcribe_request', None)
            audio.unlink(missing_ok=True)
            part.unlink(missing_ok=True)
        elif local.get('audio_removed_at') and (local.get('transcribe_attempt') or details.get('transcribe_attempt')):
            # A result can arrive after the phone deleted the audio. Keep
            # the result and send the deletion back with it.
            part.unlink(missing_ok=True)
            if recordings.version(details) < recordings.version(local):
                stats['skipped'] += 1
                continue
            details.pop('transcribe_request', None)
            details.update(audio_removed_at=local['audio_removed_at'], updated_at=recordings.version(details) + 0.001)
        arrived = size > 0 and part.exists()
        if arrived and (part.stat().st_size != size or _sha256(part) != record.get('sha256')):
            log.warning('The audio of recording %s did not arrive whole; the next sync sends it again', rid)
            part.unlink(missing_ok=True)
            stats['skipped'] += 1
            continue
        chosen = _merge_retry(local, details) if size else details
        if chosen is None:
            part.unlink(missing_ok=True)
            stats['skipped'] += 1
            continue
        if arrived:
            try:
                part.replace(audio)
            except OSError as error:
                # Windows refuses while the audio is open, say being played.
                log.warning('The audio of recording %s could not replace the one held (%s); the next sync sends it again',
                            rid, error)
                part.unlink(missing_ok=True)
                stats['skipped'] += 1
                continue
        if chosen is local:
            # Only the request or the version changed here. Keep this
            # device's transcript and segments together with its speakers.
            kept = {k: v for k, v in local.items() if k not in ('audio_bytes', 'transcript')}
        else:
            transcript = record.get('transcript')
            if isinstance(transcript, str) and len(transcript.encode('utf-8')) <= MAX_TRANSCRIPT:
                (folder / 'transcript.md').write_text(transcript, encoding='utf-8')
            segments = record.get('segments')
            if isinstance(segments, str) and len(segments.encode('utf-8')) <= MAX_TRANSCRIPT and _parts_ok(segments):
                (folder / 'segments.json').write_text(segments, encoding='utf-8')
            kept = {'id': rid, **details}
            for key in ('transcribe_queued_at', 'transcribe_queued_request'):
                if local.get(key):
                    kept[key] = local[key]
        recordings._write_meta(kept)
        if arrived:
            # Audio from a release before ADR 0184 states no length: indexed
            # here, a newer version, it goes back to the device that sent it.
            recordings.index_audio(rid)
        stats['completed'] += 1
    return stats


def _parts_ok(text: str) -> bool:
    """Whether saved parts from another device have the shape renaming reads."""
    import json
    try:
        parts = json.loads(text)
        return (isinstance(parts, dict) and isinstance(parts.get('entries'), list)
                and all(isinstance(e, dict) and isinstance(e.get('speaker'), str) and isinstance(e.get('text'), str)
                        and type(e.get('start')) in (int, float) and type(e.get('end')) in (int, float)
                        for e in parts['entries']))
    except ValueError:
        return False


def delete_local(recording_id: str) -> None:
    """Remove a recording another device deleted. Its memories go through
    their own deletions (ADR 0176)."""
    shutil.rmtree(recordings._folder(recording_id), ignore_errors=True)
