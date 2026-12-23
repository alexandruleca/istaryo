"""Files sent with a message to a session started in a terminal (ADR 0598).

Neither Claude Code's inbox nor a notice carries a file, so the agent gets
paths. Each message's files go into a folder of its own,
``~/.imprint/message-files/<message id>``, in the home of the WSL
distribution the session runs in, else in this device's: outside every
project, and open to the person alone. A picture is written as it was sent; a
text file, and what was read of a document, redacted.

``data/message-files/<message id>`` keeps the same copies, named by their
ids, for the dashboard to show, and ``place.json``, which names the folder
the session's copies went to until those are gone (:func:`tidy`).
"""

from __future__ import annotations

import asyncio
import json
import os
import posixpath
import re
import shutil
import sys
import time
from pathlib import Path

from . import agent_activity, chat_attachments, config
from .chat_attachments import Upload
from .message_paths import FOLDER
from .redaction import shorten

KEPT_DAYS = agent_activity.RETENTION_DAYS
PLACE = 'place.json'
SENDING = 3600   # seconds in which a folder no message names may belong to one being sent
TIDY_CHECK = 3600.0
_ID = re.compile(r'[0-9a-f]{32}')
_EXTENSIONS = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/gif': '.gif', 'image/webp': '.webp'}
_TOLD = {'image': 'image', 'text': 'text', 'document': 'text read from the document'}

HOSTED = 'Istaryo hosts that session: send the files in its own conversation'
EARLIER = ("That session's Istaryo server was started by an earlier release, which cannot tell it about files: "
           'restart the session, then send them again')
CONTAINER = "That session's Istaryo server runs in a container, whose files the agent may not see: send the message without them"
SANDBOXED = "That session runs in Istaryo's sandbox, which hides the files from it: send the message without them"


def refusal(session: dict) -> str | None:
    """Why the running ``session`` can be given no files, or None."""
    if session.get('hosted_run') or session.get('hosted_id'):
        return HOSTED
    place = _place(session)
    if place is None:
        return EARLIER
    if place.get('container'):
        return CONTAINER
    if place.get('run'):
        from .dispatch.runners import RUNNERS
        from .tasks import client_id
        client = client_id(session.get('client'))
        if client not in RUNNERS or RUNNERS[client].confined:
            return SANDBOXED
    return None


def _place(session: dict) -> dict | None:
    """Where the session runs, as its own server recorded it."""
    try:
        place = json.loads(session.get('place') or '')
    except ValueError:
        return None
    return place if isinstance(place, dict) else None


def _kept(message_id: str) -> Path:
    if not _ID.fullmatch(message_id):
        raise ValueError('not a message id')
    return Path(config.get_data_dir()) / FOLDER / message_id


def _folder(place: dict, message_id: str) -> str:
    """The folder a session at ``place`` reads a message's files in, as it sees it."""
    distro, home = place.get('distro'), place.get('home')
    if not distro:
        return str(Path.home() / '.imprint' / FOLDER / message_id)
    from .dispatch import wsl
    own = wsl.home(distro)
    if posixpath.normpath(home or '/') != posixpath.normpath(own):
        raise RuntimeError(f"it runs as another user of {distro} than the distribution's own, or with another home folder")
    return posixpath.join(own, '.imprint', FOLDER, message_id)


def _name(number: int, info: dict) -> str:
    """A file's name for the agent: its number in the message and an ending
    its tools know the kind by, nothing else of the name it was sent under."""
    if info['kind'] == 'image':
        return f"{number}{_EXTENSIONS[info['mime']]}"
    ending = re.search(r'\.[A-Za-z0-9]{1,10}$', info['name']) if info['kind'] == 'text' else None
    return f"{number}{ending[0].lower() if ending else '.txt'}"


def save(message_id: str, files: list[Upload], session: dict) -> list[dict]:
    """Write a message's files where ``session`` reads them, all or none:
    what is known of each, with its ``path`` there. LookupError with the
    reason when they cannot be written."""
    place = _place(session) or {}
    distro = place.get('distro')
    contents = [(file, file.data if file.info['kind'] == 'image' else file.text.encode('utf-8')) for file in files]
    kept = _kept(message_id)
    try:
        folder = _folder(place, message_id)   # before anything is written: it may have none
        kept.mkdir(mode=0o700, parents=True)
        # First: it finds what a crash leaves, also once the distribution's home is another.
        _write(kept / PLACE, json.dumps({'distro': distro, 'folder': folder}).encode('utf-8'))
        for file, data in contents:
            _write(kept / file.info['id'], data)
        named = [(_name(number, file.info), data) for number, (file, data) in enumerate(contents, 1)]
        paths = _write_inside(distro, folder, named) if distro else _write_here(Path(folder), named)
    except (OSError, RuntimeError) as error:
        discard(message_id)
        raise LookupError(f'The files could not be written where that session runs, so nothing was sent: {_reason(error)}') from error
    except BaseException:
        discard(message_id)
        raise
    return [{**file.info, 'path': path} for file, path in zip(files, paths)]


def _reason(error: Exception) -> str:
    return ' '.join(str(getattr(error, 'strerror', None) or error).split())[:300]


def _write(path: Path, data: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
    with os.fdopen(descriptor, 'wb') as target:
        target.write(data)


def _write_here(folder: Path, named: list[tuple[str, bytes]]) -> list[str]:
    folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.mkdir(mode=0o700)
    for name, data in named:
        _write(folder / name, data)
    return [str(folder / name) for name, _ in named]


def _write_inside(distro: str, folder: str, named: list[tuple[str, bytes]]) -> list[str]:
    """Written by a shell in the distribution: a file made through its
    share would be open to every user there."""
    from .dispatch import wsl

    def ask(script: str, path: str, given: bytes = b'') -> None:
        code, _, said = wsl.call(distro, ['sh', '-c', f'umask 077; {script}', 'sh', path], given=given)
        if code:
            raise RuntimeError(said.strip() or f'a command in {distro} ended with exit code {code}')
    ask('mkdir -p -- "${1%/*}" && mkdir -- "$1"', folder)
    paths = [posixpath.join(folder, name) for name, _ in named]
    for path, (_, data) in zip(paths, named):
        ask('set -C; cat >"$1"', path, data)
    return paths


def told(files: list[dict], name_chars: int | None = None) -> str:
    """The files of a message, as the agent reads of them, each name within ``name_chars``."""
    them = 'a file: open it at its path' if len(files) == 1 else f'{len(files)} files: open them at their paths'
    return '\n'.join([f'The user sent {them}.', *(f"- {shorten(f['name'], name_chars) if name_chars else f['name']} ({_TOLD[f['kind']]}): {f['path']}" for f in files)])


def read(message_id: str, info: dict) -> tuple[bytes, dict]:
    """A file as the agent got it, and the headers it is served with, as
    Chat serves its own. A document's text is named as text."""
    if not _ID.fullmatch(info['id']):
        raise FileNotFoundError('Invalid attachment')
    shown = {**info, 'name': f"{info['name']}.txt"} if info['kind'] == 'document' else info
    return (_kept(message_id) / info['id']).read_bytes(), chat_attachments.headers(shown)


# ── Removing them ─────────────────────────────────────────────────────

def discard(message_id: str) -> None:
    """Remove the files of a message that was not sent; what cannot go now goes with :func:`tidy`."""
    try:
        _remove(message_id)
    except (OSError, RuntimeError) as error:
        print(f'[imprint] the files of a message that was not sent are still there: {error}', file=sys.stderr, flush=True)


def _remove(message_id: str) -> None:
    """Remove a message's files: this device's copies at once, whatever
    becomes of the session's, and ``place.json``, which finds those, last. In
    a distribution that is not running they wait for a later call, as looking
    there would start it (ADR 0201)."""
    kept = _kept(message_id)
    if not kept.exists():
        return
    try:
        place = json.loads((kept / PLACE).read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):   # a crash came before it, or cut it short: nothing was written after it
        place = None
    for path in kept.iterdir():
        if path.name != PLACE:
            path.unlink(missing_ok=True)
    if place is None or _remove_copies(place, message_id):
        shutil.rmtree(kept)


def _remove_copies(place: dict, message_id: str) -> bool:
    """Whether the session's copies, in the folder ``place`` names, are gone."""
    distro, folder = place['distro'], place['folder']
    if folder.replace('\\', '/').split('/')[-3:] != ['.imprint', FOLDER, message_id]:
        raise RuntimeError(f'{PLACE} names a folder that is not of this message')
    if distro:
        return _remove_inside(distro, folder)
    if Path(folder).exists():
        shutil.rmtree(folder)
    return True


def _remove_inside(distro: str, folder: str) -> bool:
    """Whether the copies in ``distro`` are gone."""
    from . import wsl_paths
    from .dispatch import wsl
    if distro.lower() not in {name.lower() for name in wsl_paths.running_distributions() or []}:
        registered = wsl_paths.distributions()   # empty also when WSL does not answer
        return bool(registered) and distro.lower() not in {name.lower() for name in registered}
    code, _, said = wsl.call(distro, ['rm', '-rf', '--', folder])
    if code:
        raise RuntimeError(said.strip() or f'rm ended with exit code {code} in {distro}')
    return True


def tidy(now: float | None = None) -> None:
    """Remove each message's files, and the message, :data:`KEPT_DAYS` after
    it was sent or, when later, told; never while it still waits for a
    session that runs. Files no message names go too."""
    now = time.time() if now is None else now
    root = Path(config.get_data_dir()) / FOLDER
    for kept in list(root.iterdir()) if root.is_dir() else []:
        if not _ID.fullmatch(kept.name):
            continue
        try:
            if _over(kept, now):
                _remove(kept.name)
        except Exception as error:  # noqa: BLE001 - the next pass tries again
            print(f'[imprint] the files of message {kept.name} were not removed: {error}', file=sys.stderr, flush=True)


async def run() -> None:
    """In the dashboard's server: :func:`tidy` now and every hour."""
    while True:
        await asyncio.to_thread(tidy)
        await asyncio.sleep(TIDY_CHECK)


def _over(kept: Path, now: float) -> bool:
    """Whether a message's files may go; forgets the message when they may."""
    from . import agent_messages, agents_live
    with agent_activity.connection() as conn:
        row = conn.execute('SELECT * FROM agent_messages WHERE id = ?', (kept.name,)).fetchone()
    if row is None:
        return now - kept.stat().st_mtime >= SENDING
    if now - max(row['sent_at'], row['delivered_at'] or 0) < KEPT_DAYS * 86400:
        return False
    if row['state'] != 'delivered':
        agents_live.live()   # after a start, only this finds the conversations one server serves (ADR 0551)
        if agent_messages.running(row['board_session']) is not None:
            return False
    with agent_activity.connection() as conn:
        conn.execute('DELETE FROM agent_messages WHERE id = ?', (kept.name,))
        conn.commit()
    return True
