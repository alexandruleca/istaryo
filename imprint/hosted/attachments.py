"""Images and files sent with a message to a hosted session (ADR 0574).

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

KEPT_DAYS = 30
SUFFIX = '.files'
_ID = re.compile(r'[0-9a-f]{32}')


def check(items, images: bool, note: str) -> list[Upload]:
    """The files of a message, their names and text redacted; Refused, saving
    nothing, when one of them is not taken. ``note`` says why no images are."""
    files = chat_attachments.validate({'attachments': items}, images, note)
    if not files:
        return files
    from ..redaction import redact_all
    try:
        cleaned = redact_all([part for file in files for part in (file.info['name'], file.text)])
    except RuntimeError:
        raise Refused('The files could not be redacted. Check the Privacy Filter settings.') from None
    for file, name, text in zip(files, cleaned[::2], cleaned[1::2]):
        file.info['name'], file.text = name, text
    return files


def blocks(files: list[Upload]) -> str:
    """What the prompt's text says of the files, in order: a text file's or a
    document's own text, and a picture's name, its bytes coming after."""
    return '\n\n'.join(f"[image: {f.info['name']}]" if f.info['kind'] == 'image'
                       else chat_attachments.block(f.info['name'], f.text) for f in files)


def names(infos: list[dict]) -> str:
    """The files of a message in one line, for a reader that gets only text."""
    return f"[Files: {', '.join(info['name'] for info in infos)}]"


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
