"""Files sent with a message to a session started in a terminal (ADR 0601).

Neither Claude Code's inbox nor a notice carries a file, so the agent gets
paths. Each message's files go into a folder of its own,
``~/.imprint/message-files/<message id>``, in the home of the WSL
distribution the session runs in, else in this device's: outside every
project, and open to the person alone. A picture is written as it was sent; a
text file, and what was read of a document, redacted.

``data/message-files/<message id>`` keeps the same copies, named by their
ids, for the dashboard to show, and ``place.json``, which names the folder
the session's copies went to until those are gone (:func:`tidy`), and the
session they were written for.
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
IN_PROJECT = ("the folder for a message's files is inside that session's project, where they could be committed. "
              'Send the message without them')
KEPT_IN_PROJECT = ("Nothing was sent: Istaryo's data folder, where the dashboard keeps its copy of a message's files, is "
                   "inside that session's project, where they could be committed. Send the message without them, or move "
                   'the data folder out of it')
UNNAMED = ("That Cursor conversation has not called Istaryo yet, so which project it works in is not known and its files "
           'could land in it: send them once it has, or the message without them')
ELSEWHERE = 'That session now runs in another place than the one its files were written for: send them again'
_OVERLAPS = 73   # how the shell in a distribution says IN_PROJECT


def refusal(session: dict, board_session: str | None = None) -> str | None:
    """Why the running ``session`` can be given no files, or None; with
    ``board_session``, no files through that address of it."""
    if session.get('hosted_run') or session.get('hosted_id'):
        return HOSTED
    if board_session is not None and _unnamed_host(session, board_session):
        return UNNAMED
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


def _unnamed_host(session: dict, board_session: str) -> bool:
    """Whether ``board_session`` reaches a Cursor host's server (ADR 0549) by
    its process, not one conversation: the message goes to whichever of its
    conversations calls first, whose project only that call tells."""
    from . import agents_live
    from .tasks.sessions import conversation_id
    return (not conversation_id(board_session) and agents_live._client(session.get('client')) == 'cursor'
            and agents_live._is_host(session))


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


def save(message_id: str, files: list[Upload], session: dict, board_session: str, card: str | None = None) -> list[dict]:
    """Write the files of a message to ``board_session`` where ``session``,
    which serves it, reads them, all or none: what is known of each, with its
    ``path`` there. LookupError with the reason, which holds no path as a
    paired device may read it, when they cannot be written. ``card``, the
    Live card it was sent through, is kept with them (:func:`card`)."""
    place = _place(session) or {}
    distro = place.get('distro')
    from .tasks import client_id
    from .workspace_policy import contains
    contents = [(file, file.data if file.info['kind'] == 'image' else file.text.encode('utf-8')) for file in files]
    kept = _kept(message_id)
    try:
        folder = _folder(place, message_id)   # before anything is written: it may have none
        projects = _projects(board_session, session, distro)
        if not distro and any(contains(project, Path(folder).parent.resolve()) for project in projects):
            raise RuntimeError(IN_PROJECT)
        # This device's copy too, links followed: the data folder can be set to one inside a project.
        if any(contains(project, kept.parent.resolve()) for project in projects):
            raise LookupError(KEPT_IN_PROJECT)
        kept.mkdir(mode=0o700, parents=True)
        # First: it finds what a crash leaves, also once the distribution's home is another.
        _write(kept / PLACE, json.dumps({'distro': distro, 'folder': folder, 'session': session['id'],
                                         'client': client_id(session.get('client')), 'card': card}).encode('utf-8'))
        for file, data in contents:
            _write(kept / file.info['id'], data)
        named = [(_name(number, file.info), data) for number, (file, data) in enumerate(contents, 1)]
        paths = _write_inside(distro, folder, named, projects) if distro else _write_here(Path(folder), named)
    except (OSError, RuntimeError) as error:
        discard(message_id)
        print(f'[imprint] the files of a message could not be written: {error}', file=sys.stderr, flush=True)
        raise LookupError(f'The files could not be written where that session runs, so nothing was sent: {_reason(error)}') from error
    except BaseException:
        discard(message_id)
        raise
    return [{**file.info, 'path': path} for file, path in zip(files, paths)]


def _projects(board_session: str, session: dict, distro: str | None) -> list[Path]:
    """Every project the conversation works in, the nearest and those around
    it, as this runtime names them: of its server's folder and, where a
    server has a folder of its own (Cursor's hosts), of the conversation's."""
    from . import workspace_policy
    from .dispatch import wsl
    from .tasks.sessions import conversation_id
    conversation = conversation_id(board_session)
    folders = {session.get('directory'), *(record['cwd'] for record in agent_activity.transcripts([conversation] if conversation else []))}
    found = []
    for folder in filter(None, folders):
        try:
            directory = workspace_policy.canonical(wsl.native(folder, distro) if distro and folder.startswith('/') else folder)
            while project := workspace_policy.Place(directory, []).project:
                found.append(project)
                directory = project.parent
        except (OSError, ValueError, RuntimeError) as error:
            raise RuntimeError("that session's project could not be looked at") from error
    return found


def _reason(error: Exception) -> str:
    """Why the files could not be written, without a path: what a shell says
    of one comes after the last colon."""
    said = ' '.join(str(getattr(error, 'strerror', None) or error).split())
    if '/' in said or '\\' in said:
        said = said.rpartition(': ')[2]
    return 'the system refused it' if not said or '/' in said or '\\' in said else said[:300]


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


# Makes the folder $1, unless what is there of the way to it is, links followed, in one of the projects
# after it. A home, or a folder around one, is no project (workspace_policy._candidates).
_MAKE_FOLDER = f"""new=$1; shift
there=${{new%/*}}
while [ ! -d "${{there:-/}}" ]; do there=${{there%/*}}; done
there=$(cd -P -- "${{there:-/}}" && pwd -P) || exit
home=$(cd -P -- "$HOME" && pwd -P) || exit
for project do
  project=$(cd -P -- "$project" && pwd -P) || exit
  case "$home/" in "${{project%/}}"/*) continue;; esac
  case "$there/" in "${{project%/}}"/*) exit {_OVERLAPS};; esac
done
mkdir -p -- "${{new%/*}}" && mkdir -- "$new"
"""


def _write_inside(distro: str, folder: str, named: list[tuple[str, bytes]], projects: list[Path]) -> list[str]:
    """Written by a shell in the distribution: a file made through its
    share would be open to every user there."""
    from .dispatch import wsl

    def ask(script: str, *paths: str, given: bytes = b'') -> None:
        code, _, said = wsl.call(distro, ['sh', '-c', f'umask 077; {script}', 'sh', *paths], given=given)
        if code == _OVERLAPS:
            raise RuntimeError(IN_PROJECT)
        if code:
            raise RuntimeError(said.strip() or f'a command in {distro} ended with exit code {code}')
    ask(_MAKE_FOLDER, folder, *filter(None, (_inside(distro, project) for project in projects)))
    paths = [posixpath.join(folder, name) for name, _ in named]
    for path, (_, data) in zip(paths, named):
        ask('set -C; cat >"$1"', path, given=data)
    return paths


def _inside(distro: str, project: Path) -> str | None:
    """A project as ``distro`` sees it; None for one in another distribution."""
    from . import wsl_paths
    from .dispatch import wsl
    path = str(project)
    if located := wsl_paths.windows_to_linux(path):
        return located[1] if located[0].lower() == distro.lower() else None
    return path if path.startswith('/') else wsl.linux_path(distro, path)


def told(files: list[dict], name_chars: int | None = None, kinds: bool = True) -> str:
    """The files of a message, as the agent reads of them: each name within
    ``name_chars``, and with ``kinds`` what each is."""
    them = 'a file: open it at its path' if len(files) == 1 else f'{len(files)} files: open them at their paths'
    return '\n'.join([f'The user sent {them}.', *(
        f"- {_short(f, name_chars)}{' (' + _TOLD[f['kind']] + ')' if kinds else ''}: {f['path']}" for f in files)])


def withheld(message_id: str, files: list[dict], why: str, name_chars: int | None = None) -> str:
    """What the agent reads instead when it cannot open them. The id is how
    the message is recognized in its transcript, where no path tells it."""
    return (f"The user sent files with this message ({message_id}) that you cannot open: "
            f"{', '.join(_short(f, name_chars) for f in files)}. Istaryo told the user why: {why}.")


def _short(info: dict, name_chars: int | None) -> str:
    return shorten(info['name'], name_chars) if name_chars else info['name']


def unreachable(message_id: str, session: dict) -> str | None:
    """Why ``session``, which the message is about to be told to, cannot open
    its files, or None. A conversation may have been resumed in another
    place since they were written."""
    if refused := refusal(session):
        return refused
    now, sent = _place(session) or {}, _sent_to(message_id)
    distro, folder = sent.get('distro'), sent.get('folder')
    if not folder or (distro or '').lower() != (now.get('distro') or '').lower():
        return ELSEWHERE
    if not distro:   # the session's server, which runs as its agent does, asks here
        return None if os.access(folder, os.R_OK | os.X_OK) else ELSEWHERE
    here = posixpath.join(now.get('home') or '/', '.imprint', FOLDER, message_id)
    return None if posixpath.normpath(folder) == posixpath.normpath(here) else ELSEWHERE


def _sent_to(message_id: str) -> dict:
    """What ``place.json`` says of a message; {} when a crash came before it, or cut it short."""
    try:
        return json.loads((_kept(message_id) / PLACE).read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        return {}


def card(message_id: str) -> str | None:
    """The Live card a message's files were sent through: what the dashboard
    asks for them by, also once no card stands for that conversation, as
    after a restart before its server named it."""
    found = _sent_to(message_id).get('card')
    return found if isinstance(found, str) else None


def is_id(value: str) -> bool:
    return isinstance(value, str) and bool(_ID.fullmatch(value))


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
    place = _sent_to(message_id)   # without one nothing was written after it
    for path in kept.iterdir():
        if path.name != PLACE:
            path.unlink(missing_ok=True)
    if not place or _remove_copies(place, message_id):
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
    it was sent or, when later, told; never while it still waits and a
    server that may serve its session runs. Files no message names go too."""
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


def forget_workspace(workspace: str) -> None:
    """Remove the messages sent to the sessions of a workspace that is being
    deleted, and their files. A session's copies in a distribution that does
    not run or answer go with :func:`tidy`."""
    if not agent_activity._db_path().exists():
        return
    with agent_activity.connection() as conn:
        sent = [row['id'] for row in conn.execute('SELECT id FROM agent_messages WHERE workspace = ? AND files IS NOT NULL', (workspace,))]
    for message_id in sent:
        try:
            _remove(message_id)
        except (OSError, RuntimeError) as error:
            if any(path.name != PLACE for path in _kept(message_id).iterdir()):
                raise
            print(f"[imprint] a session's copies of the files of a message are still there: {error}", file=sys.stderr, flush=True)
    with agent_activity.connection() as conn, conn:
        conn.execute('DELETE FROM agent_messages WHERE workspace = ?', (workspace,))


async def run() -> None:
    """In the dashboard's server: :func:`tidy` now and every hour."""
    while True:
        await asyncio.to_thread(tidy)
        await asyncio.sleep(TIDY_CHECK)


def _over(kept: Path, now: float) -> bool:
    """Whether a message's files may go; forgets the message when they may."""
    with agent_activity.connection() as conn:
        row = conn.execute('SELECT * FROM agent_messages WHERE id = ?', (kept.name,)).fetchone()
    if row is None:
        return now - kept.stat().st_mtime >= SENDING
    if now - max(row['sent_at'], row['delivered_at'] or 0) < KEPT_DAYS * 86400:
        return False
    if row['state'] != 'delivered' and _awaited(row):
        return False
    with agent_activity.connection() as conn:   # as it was read: it may have been told, or handed on, meanwhile
        gone = conn.execute('DELETE FROM agent_messages WHERE id = ? AND board_session = ? AND state = ? AND sent_at = ?'
                            ' AND delivered_at IS ? AND inbox_at IS ?',
                            [row[key] for key in ('id', 'board_session', 'state', 'sent_at', 'delivered_at', 'inbox_at')]).rowcount
        conn.commit()
    return bool(gone)


def _awaited(row) -> bool:
    """Whether a server that may still tell a waiting message runs: one that
    names its conversation, the one it was sent through, or one of the same
    client that serves several conversations. Which those are, only Live can
    tell, and it may be slow to, or no longer list an old one (ADR 0551)."""
    from . import agent_messages, agents_live, live_stores
    from .tasks import client_id
    if agent_messages.running(row['board_session']) is not None:
        return True
    sent = _sent_to(row['id'])
    for session in agent_activity.connected_sessions():
        client = client_id(session.get('client'))
        if session['id'] == sent.get('session') or (
                client and client == sent.get('client') and not session.get('hosted_run')
                and (client in live_stores.CLIENTS or agents_live._is_host(session))):
            return True
    return False
