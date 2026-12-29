"""Starting a hosted session from a controller or a paired device (ADR 0531).

A controller with the ``start`` permission asks the device it paired with,
or through it a linked device that lets that device start sessions there,
to start a new hosted session with its remote-control switch on. The person
chooses the workspace, where the agent works (a project the device knows a
folder for, or a new idea), the client, its mode and model, and the first
prompt; a passkey confirms each start.

A new idea is a new folder under ``remote.ideas_dir``, named by the date and
a slug of the idea's text, made a fresh git repository. The slug keeps ASCII
letters, digits and hyphens only, so no name reaches outside that folder;
the folder is checked to sit right inside it all the same.
On Windows hosted sessions run inside WSL, so the folder is made there: ``~``
is the home of the default WSL distribution, a ``\\\\wsl.localhost`` path
names its own, and a folder of Windows itself is refused.

The device that runs the session checks everything here itself: the
workspace is one the request may reach, the project is known, the client is
hosted, and ``agents.hosted_max`` leaves room, before any folder is made. A
start that fails after the idea folder was made removes that folder again.

The other side is here too: ``access`` says whether the person may start a
session on a linked device from this one's dashboard, and ``ask`` asks that
device what it offers or for the start (ADR 0698).
"""
from __future__ import annotations

import asyncio
import os
import posixpath
import re
import secrets
import shutil
import sys
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

START_LABEL = b'imprint-remote-start-v1\0'
TEXT_CHARS = 20_000      # the first prompt
IDEA_CHARS = 2_000       # an idea's text, which names its folder
SLUG_CHARS = 40
NAME_CHARS = 200         # a workspace, project, client, model or mode
NONCE_SECONDS = 300      # how long a start confirmation may take
NONCES_KEPT = 64         # per process: the oldest goes first
FIELDS = ('workspace', 'project', 'idea', 'client', 'model', 'mode', 'text')

_nonces: dict[str, tuple[str, float]] = {}
_nonce_lock = threading.Lock()


class Refused(Exception):
    """A start this device does not carry out, and why."""


# ── Idea folders ────────────────────────────────────────────────

WINDOWS_IDEAS = ('On Windows hosted sessions run inside WSL, so new ideas are made there: set remote.ideas_dir '
                 'to ~/istaryo-ideas or to a \\\\wsl.localhost folder')


def ideas_place() -> tuple[str, str]:
    """Where new idea folders go: ('', the folder, ``~`` expanded) on this
    runtime, or on Windows (the WSL distribution, the folder as written
    there, ``~`` kept). Refused for a folder of Windows itself, where no
    hosted client runs. Reading it starts no distribution."""
    from .config_schema import resolve
    raw = str(resolve('remote.ideas_dir')[0]).strip()
    if sys.platform != 'win32':
        return '', os.path.expanduser(raw)
    from .wsl_paths import windows_to_linux
    if located := windows_to_linux(raw):
        return located
    if raw != '~' and not raw.startswith(('~/', '~\\')):
        raise Refused(WINDOWS_IDEAS)
    distro = _default_distribution()
    if not distro:
        raise Refused(f'No WSL distribution was found. {WINDOWS_IDEAS}')
    return distro, '~' + raw[1:].replace('\\', '/')


def _default_distribution() -> str | None:
    """The WSL distribution ``wsl.exe`` opens by default, read from the
    registry, which starts nothing; else the only one registered."""
    from .wsl_paths import UTILITY_DISTRIBUTIONS, distributions, valid_distribution
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Lxss') as lxss:
            default, _ = winreg.QueryValueEx(lxss, 'DefaultDistribution')
            with winreg.OpenKey(lxss, default) as entry:
                name, _ = winreg.QueryValueEx(entry, 'DistributionName')
        if valid_distribution(name) and not name.lower().startswith(UTILITY_DISTRIBUTIONS):
            return name
    except (ImportError, OSError, TypeError):
        pass
    found = distributions()
    return found[0] if len(found) == 1 else None


def ideas_root() -> Path:
    """``remote.ideas_dir`` as this runtime opens it, ``~`` expanded: on
    Windows the folder in its WSL distribution's share, whose home is asked
    of the distribution, starting it."""
    distro, folder = ideas_place()
    if not distro:
        return Path(folder)
    from .wsl_paths import linux_to_windows
    if folder.startswith('~'):
        from .dispatch import wsl
        try:
            home = wsl.home(distro)
        except RuntimeError as error:
            raise Refused(f'{distro} did not say where its home folder is: {error}') from error
        folder = posixpath.join(home, folder[1:].lstrip('/'))
    try:
        return Path(linux_to_windows(folder, distro))
    except ValueError as error:
        raise Refused(f'remote.ideas_dir cannot be reached in {distro}: {error}') from error


def slug(text: str) -> str:
    """A few words of ``text`` as a folder name: lower-case ASCII letters,
    digits and single hyphens, at most SLUG_CHARS, cut at a word; "idea"
    when nothing is left."""
    plain = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii').lower()
    words = re.sub(r'[^a-z0-9]+', '-', plain).strip('-')
    if len(words) > SLUG_CHARS:
        cut = words[:SLUG_CHARS + 1]
        words = cut[:cut.rfind('-')] if '-' in cut[1:] else words[:SLUG_CHARS]
        words = words.strip('-')
    return words or 'idea'


def new_idea(text: str, *, now: float | None = None, root: Path | None = None) -> Path:
    """Make a new idea folder under ``root`` (``remote.ideas_dir``): named
    ``YYYY-MM-DD-<slug>``, with ``-2``, ``-3``… when that exists already,
    and made a git repository. Refused when it would not sit right inside
    ``root``."""
    root = root if root is not None else ideas_root()
    root.mkdir(parents=True, exist_ok=True)
    real = root.resolve()
    base = f"{datetime.fromtimestamp(now if now is not None else time.time()).strftime('%Y-%m-%d')}-{slug(text)}"
    for n in range(1, 1000):
        folder = real / (base if n == 1 else f'{base}-{n}')
        if folder.parent != real or folder.name in ('', '.', '..'):
            raise Refused('That idea cannot be named safely')
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        break
    else:
        raise Refused('Too many idea folders share that name today: write the idea differently')
    if folder.resolve().parent != real:   # a link raced in: leave it, make nothing there
        raise Refused('That idea folder is not inside remote.ideas_dir')
    from .dispatch import git
    try:   # inside the WSL distribution for a folder there
        git.run(str(folder), 'init', '-q', timeout=60)
    except (OSError, git.GitError) as error:
        _remove(folder, real)
        raise Refused(f'The idea folder could not be made a git repository: {error}') from error
    return folder


def _remove(folder: Path, root: Path) -> None:
    """Remove an idea folder this module made, and only one inside ``root``."""
    if folder.parent == root and folder.is_dir() and not folder.is_symlink():
        shutil.rmtree(folder, ignore_errors=True)


# ── What a start may choose ─────────────────────────────────────

def options(workspaces) -> dict:
    """What this device offers a start in ``workspaces`` (its own names):
    each workspace's projects with a known folder, the hosted clients each
    place has, the modes, the cap and how many run, and where ideas go."""
    from .hosted import clients, sessions
    projects, places = [], {}
    for workspace in sorted(set(workspaces)):
        try:
            found = clients.projects(workspace)
        except Exception:  # noqa: BLE001 - one workspace's listing failing hides only its projects
            found = []
        for project in found:
            distro = project.get('distro') or ''
            projects.append({'workspace': workspace, 'project': project['project'], 'place': distro,
                             'available': bool(project.get('available')), 'reason': project.get('reason')})
            places.setdefault(distro, None)
    places.setdefault('', None)
    try:
        place, folder = ideas_place()
        ideas = {'dir': folder, 'place': place}
        places.setdefault(place, None)
    except Refused as error:
        ideas = {'dir': '', 'place': '', 'reason': str(error)}
    offered = {place: _clients_at(place) for place in places}
    return {'workspaces': sorted(set(workspaces)), 'projects': projects, 'clients': offered, 'ideas': ideas,
            'max': sessions.limit(), 'running': len(sessions.running())}


def _clients_at(place: str) -> list[dict]:
    """The clients at ``place`` ('' for this runtime, else a WSL
    distribution). Looking for a binary runs a command inside the
    distribution, which would start one that is not running: there the
    clients Istaryo hosts are offered unchecked, and the start, which starts
    it anyway, says when one is missing."""
    from .dispatch import folders
    from .hosted import clients
    if place and place not in set(folders._running_distributions(30.0)):
        return [{'client': c.client, 'label': c.label, 'modes': list(c.modes), 'available': True,
                 'reason': f'Not checked: {place} is not running, and starts with the session'}
                for c in clients.every().values() if not c.unsupported(place)]
    return [{key: found.get(key) for key in ('client', 'label', 'modes', 'available', 'reason')}
            for found in clients.found_at(place or None)]


def check(request) -> dict:
    """A start request in its one shape, or Refused: a workspace, a project
    or an idea (not both), a client, optional model and mode, and the
    first prompt. No field holds a NUL, so the passkey's challenge reads
    each one unambiguously."""
    if not isinstance(request, dict):
        raise Refused('Malformed start request')
    out = {}
    for field in FIELDS:
        value = request.get(field)
        if value is None:
            value = ''
        if not isinstance(value, str) or '\0' in value:
            raise Refused(f'Malformed start request: {field}')
        out[field] = value.strip() if field != 'text' else value
    limits = {'text': TEXT_CHARS, 'idea': IDEA_CHARS}
    for field, value in out.items():
        if len(value) > limits.get(field, NAME_CHARS):
            raise Refused(f'The {field} is too long')
    if not out['workspace']:
        raise Refused('Choose a workspace')
    if bool(out['project']) == bool(out['idea']):
        raise Refused('Choose a project or write a new idea, not both')
    if not out['client']:
        raise Refused('Choose a client')
    if not out['text'].strip():
        raise Refused('Write the first prompt')
    return out


def challenge(device_hash: str, nonce: str, target: str, request: dict) -> bytes:
    """What a controller's passkey signs to start one session: the device it
    paired with, the single-use nonce that device gave, the device that runs
    it ('' for that same device) and every field of the request."""
    import hashlib
    parts = [device_hash, nonce, target, *(request[field] for field in FIELDS)]
    return hashlib.sha256(START_LABEL + b'\0'.join(part.encode('utf-8') for part in parts)).digest()


def issue_nonce(controller: str, *, now: float | None = None) -> str:
    """A nonce for one start by ``controller``, good for NONCE_SECONDS."""
    now = time.time() if now is None else now
    nonce = secrets.token_urlsafe(18)
    with _nonce_lock:
        for key, (_, at) in list(_nonces.items()):
            if now - at > NONCE_SECONDS:
                del _nonces[key]
        while len(_nonces) >= NONCES_KEPT:
            del _nonces[next(iter(_nonces))]
        _nonces[nonce] = (controller, now)
    return nonce


def take_nonce(controller: str, nonce, *, now: float | None = None) -> str:
    """Use ``nonce`` up, or Refused: a nonce starts one session at most."""
    now = time.time() if now is None else now
    with _nonce_lock:
        held = _nonces.pop(nonce, None) if isinstance(nonce, str) else None
    if held is None or held[0] != controller or now - held[1] > NONCE_SECONDS:
        raise Refused('That start was not confirmed in time: start it again')
    return nonce


# ── Starting ────────────────────────────────────────────────────

def start(request: dict, *, workspaces, source: str, still_allowed=None) -> dict:
    """Start the hosted session ``request`` (checked) asks for, with its
    remote-control switch on, in the name of ``source``. ``workspaces`` are
    this device's workspaces the request may reach. ``still_allowed``, given
    the request's workspace, reads the grant again right before anything is
    made: it returns the workspaces open to the start now, or raises when
    that one was withdrawn meanwhile. Refused, LookupError or ValueError
    with why it did not start, and then no folder is left behind."""
    from .hosted import clients, sessions
    request = check(request)
    if request['workspace'] not in set(workspaces):
        raise Refused('That workspace is not open to this start')
    client = clients.get(request['client'])   # LookupError for a client Istaryo does not host
    clients.check_model(request['model'] or None)
    clients.check_mode(request['mode'] or None, client)
    if request['project']:
        clients.place(request['project'], request['workspace'])   # LookupError when no folder is known here
    else:
        ideas_place()   # Refused for a folder no hosted client runs in
    if len(sessions.running()) >= sessions.limit():
        cap = sessions.limit()
        raise Refused(f'{cap} hosted session{"s run" if cap != 1 else " runs"} already, the most '
                      'agents.hosted_max allows on that device: stop one first')
    if still_allowed is not None and request['workspace'] not in set(still_allowed(request['workspace'])):
        raise Refused('That workspace is not open to this start')
    folder = None
    if request['idea']:
        folder = new_idea(request['idea'])
    try:
        return sessions.start(folder.name if folder else request['project'], request['text'],
                              model=request['model'] or None, mode=request['mode'] or None, client=client.client,
                              workspace=request['workspace'], remote_control=True,
                              directory=str(folder) if folder else None, started_by=source)
    except BaseException as error:
        if folder is not None:
            _remove(folder, folder.parent)
        if isinstance(error, sessions.Full):
            raise Refused(str(error)) from error
        if isinstance(error, OSError):
            raise Refused(f'It could not start: {error}') from error
        raise


# ── On a linked device, from this one's dashboard ───────────────

ASK_SECONDS = 90.0   # as remote_host.START_WAIT: a WSL distribution may have to start there first
READY = 'ready'
# Why no session starts on a linked device from here, and what the person can do about it.
_WHY = {
    'offline': '{name} is offline. Open Istaryo there to start a session on it.',
    'refused': "{name} doesn't let this device start sessions there. On {name}, open Devices, then What {here} may do "
               'here, and turn on Let {here} start sessions here. If it has no such switch, update Istaryo there.',
    'old': '{name} runs an earlier Istaryo, which starts no sessions from here. Update Istaryo there.',
}


class NotNow(Exception):
    """That device cannot be asked for a start now: ``state``, a key of ``_WHY``, and the reason in words."""

    def __init__(self, state: str, name: str):
        super().__init__(_why(state, name))
        self.state = state


class Unanswered(Exception):
    """No answer came. A start may have gone through there all the same."""


def _why(state: str, name: str) -> str:
    from .device import device_name
    return _WHY[state].format(name=name, here=device_name())


def access(peer: dict) -> dict | None:
    """Whether the person may start a session on a linked device
    (``live_link.peers``) from here now: ``state``, READY or why not, in
    words in ``why``, and ``keys`` when a start sent to it again under its key
    starts nothing twice. None for a phone, which runs no sessions."""
    if peer.get('satellite'):
        return None
    state = 'offline' if not peer.get('online') else READY if peer.get('start_workspaces') else 'refused'
    return {'state': state, 'why': None if state == READY else _why(state, peer.get('name') or 'That device'),
            'keys': peer.get('start_keys') is True}


async def ask(fingerprint: str, op: str, body: dict | None = None) -> dict:
    """The person's ``start_options`` or ``start`` (``{request, key}``) to a
    linked device over its live link, waiting ASK_SECONDS as a controller's
    does; that device checks its grant itself (``remote_forward.own_start``).
    LookupError for a device that runs none, NotNow when it cannot be asked,
    ``live_link.Refused`` with its reason, Unanswered when no answer came."""
    from . import live_link
    from .dispatch import stopgaps
    from .remote_forward import UNGRANTED_START
    stopgaps.refuse_dispatched('starting a session on a paired device')
    peer = next((p for p in live_link.peers() if p['fingerprint'] == fingerprint), None)
    offered = access(peer) if peer else None
    if offered is None:
        raise LookupError('No such device is linked with this one')
    name = peer['name']
    if offered['state'] != READY:
        raise NotNow(offered['state'], name)
    try:
        answer = await live_link.request(fingerprint, op, body or {}, ASK_SECONDS)
    except live_link.Unsent as error:   # the link closed since: nothing went
        raise NotNow('offline', name) from error
    except live_link.Refused as error:
        if str(error).startswith(f'unknown op {op!r}'):
            raise NotNow('old', name) from error
        if str(error).endswith(UNGRANTED_START):   # withdrawn since it last said so
            raise NotNow('refused', name) from error
        raise
    except (live_link.LinkError, asyncio.TimeoutError) as error:
        raise Unanswered(f'{name} did not answer, so the session may have started there.' if op == 'start'
                         else f'{name} did not answer.') from error
    if not isinstance(answer, dict):
        raise Unanswered(f'{name} sent an answer this device cannot read.')
    return answer
