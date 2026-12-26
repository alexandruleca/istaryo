"""The name the person's Public links carry (ADR 0625).

Each device keeps one: the name, a random code beside it, when it was set and
the paired device it came from, if it was not typed here. The code is drawn
once and stays when the name changes. Without accounts nothing can keep two
people from picking one name, so the code tells their links apart.

The name is public and proves nothing about who made a link.
"""

from __future__ import annotations

import secrets
import time
from contextlib import contextmanager

from . import config, private_store, public_link

FILE = 'link-name.sqlite3'
_FIELDS = ('name', 'code', 'set_at', 'heard_from')
_NONE = {'name': '', 'code': '', 'set_at': 0.0, 'heard_from': ''}
_ALPHABET = 'abcdefghijklmnopqrstuvwxyz234567'
_CODE_CHARS = 6
# How far ahead of this device's clock another's may set a name.
_CLOCKS_APART = 86400.0


@contextmanager
def _database():
    directory = config.get_data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    conn = private_store.connect(directory / FILE, timeout=15)
    try:
        conn.execute('CREATE TABLE IF NOT EXISTS link_name (one INTEGER PRIMARY KEY CHECK (one = 1), name TEXT NOT NULL, '
                     'code TEXT NOT NULL, set_at REAL NOT NULL, heard_from TEXT NOT NULL)')
        with conn:
            yield conn
    finally:
        conn.close()


def _read(conn) -> dict:
    row = conn.execute(f'SELECT {", ".join(_FIELDS)} FROM link_name').fetchone()
    return dict(zip(_FIELDS, row)) if row else dict(_NONE)


def _write(conn, record: dict) -> dict:
    conn.execute(f'INSERT OR REPLACE INTO link_name (one, {", ".join(_FIELDS)}) VALUES (1, ?, ?, ?, ?)',
                 [record[field] for field in _FIELDS])
    return record


def current() -> dict:
    """``name``, "" while there is none, ``code``, ``set_at`` and ``heard_from``, the fingerprint
    of the paired device the name came from, "" when it was set on this one."""
    if not (config.get_data_dir() / FILE).exists():
        return dict(_NONE)
    with _database() as conn:
        return _read(conn)


def address_part() -> str:
    """What a named address says before the link's id, or "" without a name."""
    record = current()
    return f"{record['name']}-{record['code']}" if record['name'] else ''


def choose(name: str) -> dict:
    """Set the person's name on this device, or take it out with ""."""
    if name != '':
        name = public_link.link_name(name)
    with _database() as conn:
        conn.execute('BEGIN IMMEDIATE')
        kept = _read(conn)
        if name == kept['name']:
            return kept
        code = kept['code'] or ''.join(secrets.choice(_ALPHABET) for _ in range(_CODE_CHARS))
        # Later than the one it replaces, whatever the clock of the device that set that one.
        return _write(conn, {'name': name, 'code': code, 'set_at': max(time.time(), kept['set_at'] + .001), 'heard_from': ''})


def told() -> dict | None:
    """What a paired device is told of this device's name, a removed one included; None when there never was one."""
    record = current()
    return {field: record[field] for field in ('name', 'code', 'set_at')} if record['set_at'] else None


def hear(fingerprint: str, value, *, shared_back: bool) -> bool:
    """Take the name a paired device shares when it is newer than this device's. A name set here
    stays, unless this device shares its own with that one too: then both follow the newest."""
    if not isinstance(value, dict):
        return False
    name, code, at = (value.get(field) for field in ('name', 'code', 'set_at'))
    if (not isinstance(code, str) or not public_link.NAME_CODE.fullmatch(code)
            or type(at) not in (int, float) or not 0 < at <= time.time() + _CLOCKS_APART):
        return False
    if name != '':  # one without a name says that it was removed
        try:
            public_link.link_name(name)
        except ValueError:
            return False

    def wanted(kept: dict) -> bool:
        set_here = kept['name'] and not kept['heard_from']
        return at > kept['set_at'] and (shared_back or not set_here)

    if not wanted(current()):  # the usual answer, each minute, without a write
        return False
    with _database() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if not wanted(_read(conn)):
            return False
        _write(conn, {'name': name, 'code': code, 'set_at': float(at), 'heard_from': fingerprint})
    return True
