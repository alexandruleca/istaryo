"""Keep Istaryo's own processes on this computer (ADR 0637).

With ``network.offline`` on, a process that imports ``imprint`` looks up no
name and opens no connection outside this computer. The check is an audit hook,
which Python runs before every socket call and which nothing in the process can
remove, so it covers the libraries Istaryo uses too. Programs Istaryo starts,
such as Qdrant, git or an agent's client, are not Python and keep their own
connections.

On Windows a path can name another computer, ``\\\\server\\share``, and Windows
itself connects there and signs in, with no socket of this process. The hook
refuses to open or list such a path. Python audits no question about a path,
such as whether it exists, so what takes a path from an agent asks
``check_path`` first.

Imported by every process, the hooks included, so it imports little.
"""
from __future__ import annotations

import ipaddress
import json
import os
import sys

ENV = 'IMPRINT_NETWORK_OFFLINE'
_HOST_FIRST = frozenset({'socket.getaddrinfo', 'socket.gethostbyname', 'socket.gethostbyaddr'})
_ADDRESS_SECOND = frozenset({'socket.connect', 'socket.sendto', 'socket.sendmsg'})
_PATHS = frozenset({'open', 'os.listdir', 'os.scandir', 'os.mkdir', 'os.rmdir', 'os.remove', 'os.rename', 'os.link', 'os.symlink',
                    'os.truncate', 'os.utime', 'os.chmod', 'os.startfile'}) if sys.platform == 'win32' else frozenset()
_installed = False
_overlapped_guarded = False
_own_shares: frozenset = frozenset()


class Offline(OSError):
    """A connection outside this computer that ``network.offline`` refused. An
    OSError, so what asks for one treats it as a network that is not there."""


def _plain() -> bool | None:
    """The setting where config.json says it plainly, else None. Loading the
    settings module takes a third of a second, and every process asks this."""
    if ENV in os.environ:
        return None
    data = os.environ.get('IMPRINT_DATA_DIR') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')
    try:
        with open(os.path.join(data, 'config.json'), 'rb') as file:
            held = json.loads(file.read())
        value = held.get('network', {}).get('offline', False) if 'network.offline' not in held else None
    except FileNotFoundError:
        return False
    except AttributeError:
        return True  # not the object the settings are kept in
    except (OSError, ValueError):
        return None
    return value if isinstance(value, bool) else None


def enabled() -> bool:
    """The setting. Settings that cannot be read keep Istaryo offline."""
    plain = _plain()
    if plain is not None:
        return plain
    from . import config_schema
    try:
        return bool(config_schema.resolve_strict('network.offline'))
    except ValueError:
        return True


def active() -> bool:
    """Whether this process is held offline, whatever the setting says by now."""
    return _installed


def install() -> None:
    """Hold this process offline from here on. It cannot be undone in it."""
    global _installed, _own_shares
    if not _installed:
        _installed = True
        if _PATHS:
            # An installation or a project that itself lies on a share keeps working from it.
            _own_shares = frozenset(filter(None, map(network_share, (
                __file__, sys.prefix, sys.base_prefix, *sys.path, os.getcwd(), os.environ.get('IMPRINT_DATA_DIR', '')))))
        sys.addaudithook(_audit)


def network_share(path) -> str | None:
    """The share of another computer that a Windows path names, as
    ``\\\\server\\share`` in lower case, or None for a path on this one. WSL's
    distributions and named pipes here are on this one. Only the text is read:
    asking Windows about such a path connects to the computer it names."""
    try:
        text = os.fsdecode(path).replace('/', '\\').lower()
    except TypeError:
        return None  # an open file's number
    if text.startswith('\\??\\'):
        text = '\\\\?\\' + text[4:]
    if not text.startswith('\\\\'):
        return None
    parts = [part for part in text.split('\\') if part]
    if parts and parts[0] in ('?', '.'):
        if parts[1:2] == ['globalroot'] and any(part in ('mup', 'lanmanredirector', 'webdavredirector') for part in parts):
            return '\\\\' + '\\'.join(parts[-2:])
        if parts[1:2] != ['unc']:
            return None
        parts = parts[2:]
    if not parts or parts[0] in ('wsl.localhost', 'wsl$') or _here(parts[0]):
        return None
    return '\\\\' + '\\'.join(parts[:2])


def check_path(path) -> None:
    """Refuse a path on another computer while this process is held offline."""
    if _installed and _PATHS:
        share = network_share(path)
        if share and share not in _own_shares:
            _refuse(share)


def _literal(host: str):
    try:
        return ipaddress.ip_address(host.split('%')[0])
    except ValueError:
        return None


def _here(host) -> bool:
    """Whether ``host`` is this computer: a loopback address, or none at all."""
    if isinstance(host, (bytes, bytearray)):
        host = bytes(host).decode('ascii', 'replace')
    if not host:
        return True
    address = _literal(host)
    if address is None:
        name = host.lower().rstrip('.')
        return name == 'localhost' or name.endswith('.localhost')
    address = getattr(address, 'ipv4_mapped', None) or address
    return address.is_loopback or address.is_unspecified


def _refuse(host) -> None:
    raise Offline(f'Istaryo is offline (network.offline), so it did not connect to {host}')


def _is_proxy(port) -> bool:
    """Whether the system or a variable names a proxy on this computer at
    ``port``: it would carry a request further."""
    from urllib.parse import urlsplit
    from urllib.request import getproxies
    for kind, url in getproxies().items():
        try:
            proxy = urlsplit(url if '://' in url else 'http://' + url)
            if kind != 'no' and proxy.port == port and _here(proxy.hostname):
                return True
        except ValueError:
            continue
    return False


def _check(address) -> None:
    # An IP address is (host, port, ...). A Unix socket's is a path, and it stays on this computer.
    if not isinstance(address, tuple) or len(address) < 2 or not isinstance(address[0], (str, bytes, bytearray)):
        return
    if not _here(address[0]):
        _refuse(address[0])
    if _is_proxy(address[1]):
        _refuse(f'the proxy at {address[0]}:{address[1]}')


def _audit(event: str, arguments: tuple) -> None:
    if event in _PATHS:
        for path in arguments[:2]:
            if isinstance(path, (str, bytes)) and path[:1] in ('\\', '/', b'\\', b'/') or hasattr(path, '__fspath__'):
                check_path(path)
        return
    if not event.startswith('socket.'):
        return
    if event in _ADDRESS_SECOND:
        _check(arguments[1])
    elif event in _HOST_FIRST:
        host = arguments[0]
        # Reading an address written as numbers asks no one; a name is looked up outside, and so is the name of an address.
        if not _here(host) and (event == 'socket.gethostbyaddr'
                                or _literal(host if isinstance(host, str) else bytes(host).decode('ascii', 'replace')) is None):
            _refuse(host)
    elif event == 'socket.getnameinfo':
        _check(arguments[0])
    elif event == 'socket.__new__' and not _overlapped_guarded:
        _guard_overlapped()


def _guard_overlapped() -> None:
    """asyncio on Windows connects through calls Python does not audit. Every
    connection makes a socket first, so this runs before the first of them."""
    global _overlapped_guarded
    events = sys.modules.get('asyncio.windows_events')
    proactor = getattr(events, 'IocpProactor', None)
    if proactor is None:
        return
    _overlapped_guarded = True
    connect, sendto = proactor.connect, proactor.sendto

    def guarded_connect(self, conn, address):
        _check(address)
        return connect(self, conn, address)

    def guarded_sendto(self, conn, buf, flags=0, addr=None):
        _check(addr)
        return sendto(self, conn, buf, flags, addr)

    proactor.connect, proactor.sendto = guarded_connect, guarded_sendto
