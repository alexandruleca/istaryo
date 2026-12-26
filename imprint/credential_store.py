"""Where Istaryo keeps the credentials of what the person connected.

A credential goes in the system's keychain on Windows and macOS, and in an
owner-only file elsewhere or when the keychain refuses it. Whoever uses a
store remembers, beside its own list, which of the two took each credential
(``KEYCHAIN`` or ``FILE``), and never the credential itself.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from .text_files import read_text

log = logging.getLogger("imprint.credentials")

KEYCHAIN, FILE = "keychain", "file"
KEYCHAIN_CHARS = 1000  # Windows keeps at most 2,560 bytes, as UTF-16


class KeychainRefused(ValueError):
    """The system keychain did not take, give or delete a credential."""


def read_json(path: Path) -> dict:
    try:
        found = json.loads(read_text(path))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read {path}: {error}") from error
    if not isinstance(found, dict):
        raise ValueError(f"{path} must hold a JSON object")
    return found


def write_json(path: Path, value: dict) -> None:
    """Replace the file whole; ``mkstemp`` makes it readable by its owner only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as file:
            file.write((json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode())
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _expected() -> bool:
    """Whether this system has a keychain Istaryo uses. Linux always uses the
    file: its keyrings need an unlocked desktop session, and the server often
    runs without one."""
    return sys.platform in ("win32", "darwin")


def system_keychain():
    """The system's keychain, or None to use the owner-only file."""
    if not _expected():
        return None
    try:
        import keyring
        found = keyring.get_keyring()
        return found if found.priority > 0 else None
    except Exception:  # noqa: BLE001 — a keychain that cannot start is one we do without
        return None


class CredentialStore:
    """The credentials of one ``service``, each under a name of the caller's.
    ``noun`` is what the messages call one: a key, a sign-in."""

    def __init__(self, service: str, file: Callable[[], Path], noun: str, keychain: Callable = system_keychain):
        self.service, self.file, self.noun, self.keychain = service, file, noun, keychain

    def save(self, name: str, value: str, kept_in: str = "") -> str:
        """Keep the credential and say where it went. One that was in the
        keychain (``kept_in``) is only ever replaced there, so that none is
        left behind in it."""
        chain = self.keychain()
        if chain is not None and (len(value) <= KEYCHAIN_CHARS or kept_in == KEYCHAIN):
            try:
                chain.set_password(self.service, name, value)
                self._drop_from_file(name)
                return KEYCHAIN
            except Exception as error:  # noqa: BLE001 — said in the log and in the dashboard, which shows where it is
                if kept_in == KEYCHAIN:
                    raise KeychainRefused(f"The system keychain did not take the new {self.noun}. Unlock it and try again") from error
                log.warning("the system keychain did not take a %s (%s); it goes in %s", self.noun, type(error).__name__, self.file())
        write_json(self.file(), {**read_json(self.file()), name: value})
        return FILE

    def read(self, name: str, kept_in: str) -> str:
        """The credential, or "" when it is not there."""
        if kept_in == KEYCHAIN:
            chain = self._opened()
            try:
                return (chain.get_password(self.service, name) if chain is not None else None) or ""
            except Exception as error:  # noqa: BLE001
                log.warning("the system keychain did not give a %s (%s)", self.noun, type(error).__name__)
                raise KeychainRefused(f"The {self.noun} could not be read from the system keychain. Unlock it and try again") from error
        return str(read_json(self.file()).get(name) or "") if kept_in == FILE else ""

    def delete(self, name: str, kept_in: str) -> None:
        """Forget the credential. A data directory copied from another
        computer can name one that is not there."""
        chain = self._opened() if kept_in == KEYCHAIN else None
        if chain is not None:
            try:
                if chain.get_password(self.service, name) is not None:
                    chain.delete_password(self.service, name)
            except Exception as error:  # noqa: BLE001 — locked, or refused
                raise KeychainRefused(f"The system keychain did not let the {self.noun} be deleted. Unlock it and try again") from error
        self._drop_from_file(name)

    def _opened(self):
        """The keychain, or None on a system without one. One that does not
        start in this process still holds what it held, so its credentials
        are neither taken for gone nor left behind in silence."""
        chain = self.keychain()
        if chain is None and _expected():
            raise KeychainRefused(f"The {self.noun} is in the system keychain, which did not start. Restart Istaryo and try again")
        return chain

    def _drop_from_file(self, name: str) -> None:
        kept = read_json(self.file())
        if kept.pop(name, None) is not None:
            write_json(self.file(), kept)
