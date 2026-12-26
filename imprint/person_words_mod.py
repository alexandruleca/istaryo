"""Istaryo's mod in Claude Code (ADR 0629), which submits what the person
confirmed with Ranyar's PIN as their own words (:mod:`imprint.person_words`).

It is there only while a paired phone's "Take what I confirm on <device> as my
own words" is on: :func:`settle` writes it to ``istaryo-ranyar`` in the skills
folder of every Claude Code this Istaryo is connected to, WSL profiles too,
where Claude Code loads it as a session starts, and removes it with the last
switch, or when that Claude Code is disconnected. The dashboard server settles it
at its start, at each change of a switch and every few minutes, which reaches a
WSL distribution that was stopped; ``istaryo connect``, ``disconnect`` and
``uninstall`` settle it too. Istaryo leaves a folder of that name that it did not
write. ``data/person-words/mod.list`` lists the folders it wrote one into.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import threading
from pathlib import Path

NAME = 'istaryo-ranyar'
AUTHOR = 'Istaryo'
INTERVAL = 300.0
WRITTEN = 'mod.list'
SOURCE = Path(__file__).with_name('claude_mod') / 'register.js'
_PLACE = '/*PLACE*/ null'
_lock = threading.Lock()
log = logging.getLogger(__name__)


def wanted() -> bool:
    """Whether a phone's switch is on. The switch lives with the pairing, so it ends with it."""
    from . import satellite, sync_pairs
    return any(pair.get('state') == 'active' and pair.get('takes_peer_words') is True and pair.get('lets_peer_answer') is True
               and satellite.paired_with(pair) for pair in sync_pairs.pairs(public=True))


def _place(skills: str) -> dict:
    """What the mod in that skills folder is told: where the bells are and the helper's command."""
    from . import config, person_words
    from .wsl_paths import windows_to_linux
    data = config.get_data_dir().resolve()
    bells = str(data / person_words.FOLDER)
    if located := windows_to_linux(skills):
        # The launcher setup wrote into the profile, whose hooks run through it too.
        launcher = f"{located[1].rsplit('/', 1)[0]}/imprint-wsl"
        return {'bells': bells, 'windows': True, 'helper': [launcher, 'hook', 'person-words']}
    python = Path(sys.executable)
    if python.name.lower() == 'pythonw.exe':
        python = python.with_name('python.exe')
    return {'bells': bells, 'windows': False,
            'helper': [str(python), str(Path(__file__).with_name('hook_entry.py').resolve()), 'person-words', str(data)]}


def files(skills: str) -> dict[str, str]:
    """The mod's files, for the skills folder it is written to."""
    source = SOURCE.read_text(encoding='utf-8')
    if source.count(_PLACE) != 1:
        raise ValueError('The mod does not say where its settings go')
    return {'.claude-plugin/plugin.json': json.dumps({
                'name': NAME, 'version': '1.0.0', 'author': {'name': AUTHOR},
                'description': "Submits what you confirm with Ranyar's PIN as your own words. "
                               'Istaryo adds and removes it with the switch on its Devices page.'}, indent=2) + '\n',
            'hooks/hooks.json': json.dumps({'modules': ['./register.js']}) + '\n',
            'hooks/register.js': source.replace(_PLACE, json.dumps(_place(skills)))}


def _ours(folder: Path, fs) -> bool | None:
    """Whether Istaryo wrote the folder; None when there is none."""
    from .registry_files import _is_dir, _is_file, _read_bytes
    if not _is_dir(folder, fs):
        return None
    manifest = folder / '.claude-plugin' / 'plugin.json'
    try:
        found = json.loads(_read_bytes(manifest, fs)) if _is_file(manifest, fs) else {}
    except ValueError:
        return False
    return isinstance(found, dict) and found.get('name') == NAME and found.get('author') == {'name': AUTHOR}


def _settle_one(skills: str, fs, on: bool) -> bool:
    """Write or remove the mod in one skills folder; whether anything changed."""
    from .registry_files import _is_file, _read_bytes, _remove, _write_file
    folder = Path(skills) / NAME
    ours = _ours(folder, fs)
    if ours is False:
        if on:
            log.warning('%s is not Istaryo\'s, so it was left as it is', folder)
        return False
    if not on:
        if ours:
            _remove('skill', folder, fs)
        return bool(ours)
    changed = False
    for name, text in files(skills).items():
        path = folder / name
        if not _is_file(path, fs) or _read_bytes(path, fs) != text.encode('utf-8'):
            _write_file(path, text, fs)
            changed = True
    return changed


def _record() -> Path:
    from . import config, person_words
    return config.get_data_dir() / person_words.FOLDER / WRITTEN


def _written() -> dict[str, list[str]]:
    """The skills folders that hold a mod of Istaryo's, each with its WSL distribution and Linux user, "" for none."""
    try:
        found = json.loads(_record().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {folder: place for folder, place in found.items() if isinstance(place, list) and len(place) == 2} \
        if isinstance(found, dict) else {}


def needed() -> bool:
    return bool(_written()) or wanted()


def settle(clients: list[dict] | None = None) -> dict:
    """Write or remove the mod everywhere, as the switches say: the folders
    ``changed``, those ``waiting`` for their WSL distribution to run, and
    what went wrong (``problems``). One folder's failure stops no other."""
    from . import registry_files
    from .wsl_user_fs import UserFS
    report: dict = {'changed': [], 'waiting': [], 'problems': []}
    with _lock:
        written = _written()
        wants = {c['skills'][0]: [c.get('distribution') or '', c.get('user') or '']
                 for c in registry_files.expand(registry_files._clients() if clients is None else clients)
                 if c.get('name') == 'claude-code' and c.get('connected') and c.get('skills')} if wanted() else {}
        places = {**written, **wants}
        stopped = registry_files._stopped(distribution for distribution, _ in places.values())
        for skills, (distribution, user) in places.items():
            if distribution in stopped:
                report['waiting'].append(skills)
                continue
            try:
                on = skills in wants
                if on:   # before it is written, so that a failure half way is still removed later
                    written[skills] = places[skills]
                    _remember(written)
                if _settle_one(skills, UserFS(distribution, user, skills) if user else None, on):
                    report['changed'].append(skills)
                if not on:
                    del written[skills]
                    _remember(written)
            except (OSError, ValueError) as error:
                report['problems'].append({'folder': skills, 'problem': str(error)})
                log.warning('The Claude Code mod in %s could not be settled: %s', skills, error)
    return report


def _remember(written: dict[str, list[str]]) -> None:
    from .registry_files import _write_file
    _write_file(_record(), json.dumps(written, indent=2) + '\n')


def settle_quietly() -> None:
    """``settle`` when there is a mod to write, keep or remove, for a caller it must not stop."""
    try:
        if needed():
            settle()
    except Exception as error:  # noqa: BLE001 - the clients could not be listed, or the pairs read
        log.warning('The Claude Code mod was not settled: %s', error)


async def run() -> None:
    """The dashboard's pass: at its start, then every ``INTERVAL`` seconds."""
    from . import person_words
    try:
        await asyncio.to_thread(person_words.clear)
    except OSError as error:
        log.warning('Old bells for the Claude Code mod could not be removed: %s', error)
    while True:
        await asyncio.to_thread(settle_quietly)
        await asyncio.sleep(INTERVAL)
