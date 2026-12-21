"""A recording's audio for Ranyar's page, to play and to save (ADR 0562).

The audio of a meeting stays a file in the recording's folder,
``recordings/<id>/audio.webm`` (ADR 0514). The page plays it with Listen and
saves it with Download from the phone's own loopback dashboard, read only,
at

    /recording-audio/<key>/<id>

where ``key`` is an HMAC of the recording's id under the secret each unlock
draws anew (the server's ``files``, with a label of its own, so no
Artifact's key is a recording's). Only the page learns an address, from
``read/recordings``; another app on the phone, which can reach the loopback
port, cannot make one, and neither can an Artifact's frame.

The file is found from the recording's stored details alone, never from a
path in the request: the id must name a recording, the audio must be a
regular file in that recording's own folder under the recordings folder, and
it is opened without following a link. A recording that still records,
audio deleted or not yet arrived, and any other address answer 404.
``?download`` names the file after the recording's title, as an attachment
the Android host saves in Downloads. A ``Range`` asks for a part, as a
player does to seek. Nothing is cached or sniffed, a response opened as a
page runs nothing, and only the page's own origin may load it.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import stat
from dataclasses import dataclass, field
from typing import BinaryIO
from urllib.parse import parse_qs, quote

from imprint import recordings

PREFIX = '/recording-audio/'
_ADDRESS = re.compile(rf'{PREFIX}([0-9a-f]{{64}})/({recordings._ID.pattern})')
_RANGE = re.compile(r'bytes=(\d{0,18})-(\d{0,18})')
_LABEL = b'recording-audio/'
_CHUNK = 64 * 1024
_HEADERS = [('X-Content-Type-Options', 'nosniff'), ('Cache-Control', 'no-store'), ('Referrer-Policy', 'no-referrer'),
            ('Content-Security-Policy', "default-src 'none'; sandbox"), ('Cross-Origin-Resource-Policy', 'same-origin')]


def key(secret: bytes, recording_id: str) -> str:
    return hmac.new(secret, _LABEL + recording_id.encode('ascii'), hashlib.sha256).hexdigest()


def address(secret: bytes, meta: dict) -> str:
    """Where a recording's audio is served; empty while it records or has none."""
    if meta.get('status') == 'recording' or not meta.get('audio_bytes'):
        return ''
    return f'{PREFIX}{key(secret, meta["id"])}/{meta["id"]}'


@dataclass
class Answer:
    """A response to send: its status and headers, then ``length`` bytes of
    ``file`` from ``start``, or no body."""
    status: int
    headers: list[tuple[str, str]] = field(default_factory=list)
    file: BinaryIO | None = None
    start: int = 0
    length: int = 0

    def copy(self, out) -> None:
        if self.file is None:
            return
        self.file.seek(self.start)
        left = self.length
        while left > 0:
            piece = self.file.read(min(_CHUNK, left))
            if not piece:
                break
            out.write(piece)
            left -= len(piece)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.file is not None:
            self.file.close()


def refusal(status: int = 404) -> Answer:
    return Answer(status, [('Content-Type', 'text/plain; charset=utf-8'), ('Content-Length', '0'), *_HEADERS])


def _own_file(recording_id: str) -> tuple[BinaryIO, dict] | None:
    """The recording's audio, opened read only from its own folder, and its
    details; None for anything else.

    Neither the folder nor the file may be a link, and the file must be a
    regular file whose real path is that folder's ``audio.webm``."""
    try:
        meta = recordings.get(recording_id)
    except (KeyError, ValueError):
        return None
    if meta.get('status') == 'recording':
        return None
    root = recordings.root()
    folder = root / meta['id']
    audio = folder / 'audio.webm'
    if folder.is_symlink() or audio.is_symlink():
        return None
    try:
        handle = os.open(audio, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0))
    except OSError:
        return None
    file = os.fdopen(handle, 'rb')
    try:
        inside = os.path.realpath(audio) == os.path.join(os.path.realpath(root), meta['id'], 'audio.webm')
        if inside and stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            return file, meta
    except OSError:
        pass
    file.close()
    return None


def _filename(title: str) -> str:
    """The Content-Disposition of a download named after ``title``, as the
    desktop names it, with a plain ASCII name for older readers."""
    name = ' '.join(re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', '-', title).split()).strip(' .') or 'recording'
    plain = re.sub(r'[^ -~]', '_', name).replace('%', '_')
    return f"attachment; filename=\"{plain}.webm\"; filename*=UTF-8''{quote(name + '.webm', safe='')}"


def _part(asked: str | None, size: int) -> tuple[int, int] | None | bool:
    """The (start, end) a Range asks for; None for the whole file (no Range,
    or one this reader does not take, such as several parts); False when it
    starts beyond the file."""
    found = _RANGE.fullmatch((asked or '').strip())
    if not found or not any(found.groups()):
        return None
    first, last = found.groups()
    if not first:  # the last N bytes
        return (max(0, size - int(last)), size - 1) if int(last) else False
    start = int(first)
    if last and int(last) < start:
        return None
    if start >= size:
        return False
    return start, min(int(last), size - 1) if last else size - 1


def respond(secret: bytes, path: str, query: str, asked: str | None) -> Answer:
    """The answer to a GET of ``path``; ``asked`` is the request's Range."""
    found = _ADDRESS.fullmatch(path)
    if not found or not hmac.compare_digest(found[1], key(secret, found[2])):
        return refusal()
    opened = _own_file(found[2])
    if opened is None:
        return refusal()
    file, meta = opened
    size = os.fstat(file.fileno()).st_size
    if not size:
        file.close()
        return refusal()
    headers = [('Content-Type', 'audio/webm'), ('Accept-Ranges', 'bytes'), *_HEADERS]
    if 'download' in parse_qs(query, keep_blank_values=True):
        headers.append(('Content-Disposition', _filename(str(meta.get('title') or ''))))
    part = _part(asked, size)
    if part is False:
        file.close()
        return Answer(416, [('Content-Range', f'bytes */{size}'), ('Content-Length', '0'), *_HEADERS])
    if part is None:
        return Answer(200, [*headers, ('Content-Length', str(size))], file, 0, size)
    start, end = part
    return Answer(206, [*headers, ('Content-Range', f'bytes {start}-{end}/{size}'),
                        ('Content-Length', str(end - start + 1))], file, start, end - start + 1)
