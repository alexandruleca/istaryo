"""Images and files sent with a message to a hosted session (ADR 0596).

The checks and limits are Chat's (:mod:`imprint.chat_attachments`). What the
agent gets differs: the text of files and documents goes into the prompt as
redacted, named blocks, and a picture as an ACP ``image`` block when the
running client says it takes them. The originals stay beside the session's
record in ``data/hosted/<session>.files``, named by a random id, for the
dashboard to show; ``sessions.tidy`` removes them :data:`KEPT_DAYS` after the
session ended. The record, the queue and a Task's copy hold only what
:func:`shown` gives of each file.
"""

from __future__ import annotations

import base64
import re
import shutil
from pathlib import Path

from .. import chat_attachments
from ..chat_attachments import Refused, Upload
from ..redaction import clean_name, shorten

KEPT_DAYS = 30
SUFFIX = '.files'
NAME_CHARS = 128
# Read past a long document's cut, so a secret that crosses it is recognized whole.
MARGIN = 16 << 10
_ID = re.compile(r'[0-9a-f]{32}')
# Base64 as an error may quote it, with JSON's escaped slashes (escaped again when JSON holds JSON).
_BASE64 = re.compile(r'(?:[A-Za-z0-9+/]|\\+/){16,}+={0,2}')
_LONG = 200              # a longer run is data, whoever sent it
_WINDOW = 16             # characters in common with a picture that tell a shorter run is part of it
_IMAGE_DATA = '[image data]'


def check(items, images: bool, note: str) -> list[Upload]:
    """The files of a message, their names and text redacted; Refused, saving
    nothing, when one of them is not taken. ``note`` says why no images are."""
    files = chat_attachments.validate({'attachments': items}, images, note, whole=True)
    if not files:
        return files
    from ..redaction import redact_all
    window = chat_attachments.MAX_TEXT + MARGIN
    long = [file.info['kind'] == 'document' and len(file.text) > window for file in files]
    try:
        # As given and whole: a name made safe, or a text cut, may no longer show that it holds a secret.
        cleaned = redact_all([part for file, cut in zip(files, long)
                              for part in (file.given, file.text[:window] if cut else file.text)])
        names = [clean_name(name.replace('\\', '/').rsplit('/', 1)[-1], chat_attachments.UNSAFE) for name in cleaned[::2]]
        names = redact_all(names)   # again: a character taken out may have hidden one
    except RuntimeError:
        raise Refused('The files could not be redacted. Check the Privacy Filter settings.') from None
    for file, name, text, cut in zip(files, names, cleaned[1::2], long):
        file.info['name'] = shorten(name.strip(' .'), NAME_CHARS).rstrip(' .') or 'attachment'
        file.text = _fit(text, cut) if file.info['kind'] == 'document' else text
    return files


def _fit(text: str, more: bool) -> str:
    """A document's redacted text within Chat's limit. With ``more`` the
    document went on after it, so its last MARGIN characters, which may
    begin a secret that could not be recognized, are left out."""
    if more:
        text = text[:-MARGIN]
    elif len(text.encode('utf-8')) <= chat_attachments.MAX_TEXT:
        return text
    return shorten(text, chat_attachments.shown_chars(text)) + chat_attachments.CUT


def blocks(files: list[Upload]) -> str:
    """What the prompt's text says of the files, in order: a text file's or a
    document's own text, and a picture's name, its bytes coming after."""
    return '\n\n'.join(f"[image: {f.info['name']}]" if f.info['kind'] == 'image'
                       else chat_attachments.block(f.info['name'], f.text) for f in files)


def names(infos: list[dict]) -> str:
    """The files of a message in one line, for a reader that gets only text."""
    return f"[Files: {', '.join(info['name'] for info in infos)}]"


def task_copy(text: str, infos: list[dict], limit: int) -> str:
    """A message for the Task its session holds, within a comment's ``limit``:
    the files are named in Markdown code, where an ``@name`` addresses
    nobody, and a text too long to go with them is shortened."""
    files = f"\n\n[Files: {', '.join(_code(info['name']) for info in infos)}]" if infos else ''
    room = limit - len(files)
    if len(text) <= room:
        return text + files
    from ..tasks.comments import _mentions
    addressed = set(_mentions(text))
    whole = shorten(text, room - 1)
    # A cut inside a name or before a code span's end could address someone the message does not.
    cuts = (whole, whole[:max(whole.rfind(' '), whole.rfind('\n'), 0)], whole[:max(whole.rfind('\n\n'), 0)], '')
    return next(cut for cut in cuts if addressed.issuperset(_mentions(cut))) + '…' + files


def _code(name: str) -> str:
    """``name`` as a Markdown code span, whatever backticks it holds."""
    fence = '`' * (max(map(len, re.findall('`+', name)), default=0) + 1)
    space = ' ' if name.startswith('`') or name.endswith('`') else ''
    return f'{fence}{space}{name}{space}{fence}'


def without_pictures(text: str, hosted: Path, session_id: str, infos: list[dict]) -> str:
    """``text``, an agent's error, without the picture data it may quote of
    the session's files ``infos``."""
    text = _BASE64.sub(lambda run: _IMAGE_DATA if len(run[0]) >= _LONG else run[0], text)
    for info in infos:
        if info['kind'] != 'image' or not _BASE64.search(text):
            continue
        try:
            data = base64.b64encode(read(hosted, session_id, info['id'])).decode('ascii')
        except OSError:
            continue

        def shown(run: re.Match) -> str:
            plain = re.sub(r'\\+/', '/', run[0]).rstrip('=')
            starts = {*range(0, len(plain) - _WINDOW, _WINDOW // 4), len(plain) - _WINDOW}
            return _IMAGE_DATA if any(plain[at:at + _WINDOW] in data for at in starts if at >= 0) else run[0]
        text = _BASE64.sub(shown, text)
    return text


def folder(hosted: Path, session_id: str) -> Path:
    return hosted / f'{session_id}{SUFFIX}'


def save(hosted: Path, session_id: str, files: list[Upload]) -> None:
    """Keep the originals: all of them, or none."""
    where = folder(hosted, session_id)
    where.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        for file in files:
            with open(where / file.info['id'], 'xb') as target:
                target.write(file.data)
    except BaseException:
        discard(hosted, session_id, [file.info for file in files])
        raise


def discard(hosted: Path, session_id: str, infos: list[dict]) -> None:
    """Remove the files of a message that was never sent."""
    for info in infos:
        try:
            (folder(hosted, session_id) / info['id']).unlink(missing_ok=True)
        except OSError:
            pass  # they go with the session's folder


def keep_only(hosted: Path, session_id: str, infos: list[dict]) -> None:
    """Remove every file but ``infos``, those of messages that were sent."""
    sent = {info['id'] for info in infos}
    where = folder(hosted, session_id)
    for path in list(where.iterdir()) if where.is_dir() else []:
        if path.name not in sent:
            path.unlink(missing_ok=True)


def read(hosted: Path, session_id: str, attachment_id: str) -> bytes:
    if not _ID.fullmatch(attachment_id):
        raise FileNotFoundError('Invalid attachment')
    return (folder(hosted, session_id) / attachment_id).read_bytes()


def pictures(hosted: Path, session_id: str, infos: list[dict]) -> list[dict]:
    """The ACP content blocks of a message's pictures, in order."""
    return [{'type': 'image', 'mimeType': info['mime'],
             'data': base64.b64encode(read(hosted, session_id, info['id'])).decode('ascii')}
            for info in infos if info['kind'] == 'image']


def remove(hosted: Path, session_id: str) -> None:
    shutil.rmtree(folder(hosted, session_id), ignore_errors=True)
