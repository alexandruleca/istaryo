"""Saves what the person allows always in Cursor's allowlist (ADR 0703).

A confined session cannot write Cursor's settings, so Istaryo, which is not
part of the session, adds the entries the person was shown to
``permissions.allow`` of their ``cli-config.json``. Cursor and the person
write that file too, and no lock is common to them: nothing in it is changed
but the list, a file that cannot be read for certain is left as it is, and
one that somebody saved meanwhile is read again rather than replaced.

This file runs alone, with nothing but Python's standard library: for a
session in a WSL distribution it is given to that system's own Python as
text, so that the file's owner, mode and links are what they are there.
"""

from __future__ import annotations

import contextlib
import json
import os
import stat
import sys
import tempfile
import time

NAME = 'cli-config.json'
TIMEOUT = 15   # seconds a WSL distribution may take
LOCK_SECONDS = 5
TRIES = 5      # how often a file that keeps changing is read again


class Refused(Exception):
    """Why the entries were not saved, in words for the person."""


def add(entries: list[str], distro: str | None = None) -> None:
    """Add ``entries`` to the person's allowlist where a session runs: here,
    or in the WSL distribution ``distro``. Refused when they are not in it
    afterwards."""
    from ..dispatch import runners
    try:
        folder = runners.cursor_settings_folder(distro)
        if not distro:
            save(os.path.join(folder, NAME), entries)
            return
        from ..dispatch import wsl
        with open(__file__, encoding='utf-8') as source:
            code, out, err = wsl.call(distro, ['python3', '-I', '-S', '-c', source.read()], timeout=TIMEOUT,
                                      given=json.dumps({'path': f'{folder}/{NAME}', 'entries': entries}).encode())
    except (OSError, RuntimeError) as error:
        raise Refused(str(error)) from None
    try:
        said = json.loads(out)['refused']
    except (ValueError, KeyError, TypeError):
        raise Refused(f"{distro}'s python3 did not save it: {' '.join(err.split())[-200:] or f'exit {code}'}") from None
    if said:
        raise Refused(said)


def save(path: str, entries: list[str]) -> None:
    """Add ``entries`` to the settings file at ``path``. Refused with why not."""
    target = os.path.realpath(path)   # a link stays one: the file it names is saved
    try:
        with _alone(os.path.dirname(target)):
            for _ in range(TRIES):
                text, seen = _read(target)
                wanted = _with(text, entries, path)
                if wanted is None or _replace(target, wanted, seen):
                    return
    except FileNotFoundError:
        raise Refused(f'{path} is not there: Cursor makes it the first time it runs') from None
    except UnicodeError:
        raise Refused(f'{path} is not the JSON Cursor writes') from None
    except OSError as error:
        raise Refused(f'{path}: {error.strerror or error}') from None
    raise Refused(f'{path} was changed by another program each time Istaryo was about to save it')


def _with(text: str, entries: list[str], path: str) -> str | None:
    """The settings ``text`` with ``entries`` in its allowlist, as Cursor
    writes them; None when they all are."""
    try:
        settings = json.loads(text)
        allow = settings['permissions']['allow']
    except (ValueError, KeyError, TypeError):
        allow = None
    if not isinstance(allow, list) or not all(isinstance(entry, str) for entry in allow):
        raise Refused(f'{path} is not the JSON Cursor writes')
    missing = [entry for entry in dict.fromkeys(entries) if entry not in allow]
    if not missing:
        return None
    allow += missing
    return json.dumps(settings, ensure_ascii=False, indent=2) + '\n'


def _read(target: str) -> tuple[str, tuple]:
    """The file's text, and what tells whether it is still that file."""
    if not stat.S_ISREG(os.stat(target).st_mode):   # opening a pipe would wait
        raise Refused(f'{target} is not a file')
    if not os.access(target, os.W_OK):   # replacing it needs only its folder, which would undo what the person set
        raise Refused(f'{target} is read-only')
    with open(target, encoding='utf-8', newline='') as handle:
        return handle.read(), _seen(os.fstat(handle.fileno()))


def _seen(at: os.stat_result) -> tuple:
    return at.st_dev, at.st_ino, at.st_size, at.st_mtime_ns


def _replace(target: str, text: str, seen: tuple) -> bool:
    """Put ``text`` in the file's place in one step, with its mode; False
    when somebody saved the file since it was read."""
    handle, made = tempfile.mkstemp(prefix=f'.{NAME}.istaryo-', dir=os.path.dirname(target))
    try:
        with open(handle, 'w', encoding='utf-8', newline='') as staged:
            staged.write(text)
            staged.flush()
            os.fsync(staged.fileno())
        os.chmod(made, stat.S_IMODE(os.stat(target).st_mode))
        if _seen(os.stat(target)) != seen:
            return False
        os.replace(made, target)
        made = None
    finally:
        if made:
            with contextlib.suppress(OSError):
                os.unlink(made)
    return True


@contextlib.contextmanager
def _alone(folder: str):
    """One Istaryo writer at a time: a lock on the folder itself, which
    leaves no file behind. Whoever may read the folder can hold it, a session
    too, so it is not waited for long. Windows has none, and hosts no Cursor
    session."""
    try:
        import fcntl
    except ImportError:
        yield
        return
    handle, until = os.open(folder, os.O_RDONLY), time.monotonic() + LOCK_SECONDS
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise Refused(f'another program holds {folder}') from None
                time.sleep(0.05)
        yield
    finally:
        os.close(handle)


def main() -> None:
    given = json.load(sys.stdin)
    try:
        save(given['path'], given['entries'])
        refused = None
    except Refused as why:
        refused = str(why)
    print(json.dumps({'refused': refused}))


if __name__ == '__main__':
    main()
