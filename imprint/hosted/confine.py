"""A hosted Cursor session's confinement: Cursor's own sandbox helper (ADRs 0322, 0703).

In ACP mode Cursor ignores its sandbox (ADR 0278), so Istaryo starts the
whole ``cursor-agent acp`` process under ``cursorsandbox``, the helper Cursor
ships beside its real binary (the one ADR 0247's probe runs). Everything the
agent starts inherits it: its worker-server, its language server, the shell
commands it runs and the MCP servers of ``~/.cursor/mcp.json``.

A confined session writes only in its project, temporary folders, Cursor's
sign-in folder, a folder of its own, and what Cursor keeps of its sessions in
``~/.cursor`` (``Places.written``). The rest of ``~/.cursor`` steers the
person's other, unconfined sessions, and is not granted: a file there stays
read-only when a program outside replaces it, and one that is not there cannot
be made.

Cursor does not open a session when it cannot save its settings, so the
session reads them through links in the folder of its own
(``CURSOR_CONFIG_DIR``) and saves there; the folder goes when the session
ends. What the person allows always is therefore saved for them from outside
(:mod:`.allowlist`).

Reads and the network stay open. From WSL no Windows program starts, so
Istaryo's own server, which on a Windows runtime is a Windows program, does
not run inside, and natively it could not write Istaryo's data folder: a
session started from a Task, which needs Istaryo's tools to claim it (ADR
0297), is not confined.

Each start checks the helper's preflight with the session's own policy.
The check verifies that it can create and remove a canary in the home folder
before asking the helper to deny that write and allow a marker in ``/tmp``.
If any check fails, the session runs as before and its notice says why
(the person's choice on T-2v0wr, 2026-12-02).
"""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

HELPER = 'cursorsandbox'
# The files of Cursor's settings folder that say what runs without asking.
SETTINGS = ('cli-config.json', 'permissions.json')
# Held read-only where the project, or Cursor's sign-in folder, is what holds them: elsewhere nothing grants them.
# The helper mounts each over itself, which ends when a program outside replaces the file, so nothing else rests on it.
LOCKED = ('mcp.json', 'hooks.json', 'rules', 'skills', 'agents', 'commands', 'imprint-wsl', 'imprint-prompt', *SETTINGS)
CONFINED_NOTICE = ("Confined: writes only in this project, temporary folders and Cursor's own session files; your Cursor "
                   "settings are read-only, reads and the network are open, and Istaryo's tools do not run inside. "
                   "Commands outside your allowlist ask you")
FORM_NOTICE = ("Confined where Cursor's sandbox runs: writes only in the project, temporary folders and Cursor's own session "
               "files. Commands outside your allowlist ask you")
# What the helper lets every command write (measured on Linux, 2026-12-29).
TEMPORARY = ('/tmp', '/var/tmp', '/dev/shm')
# Where a variable of the person's puts Cursor's settings among what a session writes (its sign-in folder, mostly).
EXPOSED = 'except that Cursor keeps your settings in {folder}, where this session can write: it could change your allowlist'
TASK_REASON = "a session for a Task needs Istaryo's tools, which do not run inside Cursor's sandbox"

# Run where the session runs, as ``sh -c CHECK <binary> <policy> <canary> <own folder> <folder Cursor writes>...``.
# 0: confined; 2: the helper cannot confine here (no Landlock, Seatbelt
# refused); 3: no helper beside the binary; 4: a folder could not be made;
# 5: the canary was written; 6: the command inside did not run; 7: no
# temporary file could be made; 8: the canary could not be created and removed
# outside the helper. The helper confines nothing while a folder it should
# grant is missing, so they are made first; the session's own has to be new,
# since an earlier session could write in one that is there.
# The helper deletes each policy file once it has read it.
CHECK = ('helper="$(dirname "$(readlink -f "$0")")/cursorsandbox"; [ -x "$helper" ] || exit 3; '
         'policy=$1 canary=$2 own=$3; shift 3; '
         'mkdir -p -m 700 -- "$@" && mkdir -p -- "${own%/*}" && mkdir -m 700 -- "$own" || exit 4; '
         'set -- "$policy" "$canary"; '
         'p=$(mktemp) || exit 7; printf %s "$1" > "$p"; '
         '"$helper" --policy "$p" --preflight-only -- /bin/sh -c : >/dev/null; code=$?; rm -f "$p"; '
         '[ "$code" = 0 ] || exit 2; '
         '(set -C; echo canary > "$2") 2>/dev/null && rm -f "$2" || exit 8; '
         'p=$(mktemp) && ok=$(mktemp /tmp/imprint-hosted-ok.XXXXXX) || exit 7; rm -f "$ok"; '
         'printf %s "$1" > "$p"; '
         '"$helper" --policy "$p" -- /bin/sh -c \'(set -C; echo canary > "$2") 2>/dev/null; echo ok > "$1"\' sh "$ok" "$2"; '
         'rm -f "$p"; '
         'if [ -e "$2" ]; then rm -f "$2" "$ok"; exit 5; fi; '
         '[ -s "$ok" ] || exit 6; rm -f "$ok"')
# Run as ``sh -c LAUNCH <binary> <policy> <settings folder> <own folder> <argv…>``: the checked command line under
# the helper beside the binary, with a fresh policy file. Cursor's settings are linked into the session's own folder,
# never copied.
LAUNCH = ('helper="$(dirname "$(readlink -f "$0")")/cursorsandbox"; '
          'for f in "$2"/* "$2"/.[!.]*; do [ ! -e "$f" ] || ln -s -- "$f" "$3/" || exit; done; '
          'CURSOR_CONFIG_DIR=$3; export CURSOR_CONFIG_DIR; '
          'p=$(mktemp) && printf %s "$1" > "$p" && shift 3 && exec "$helper" --policy "$p" -- "$@"')

REASONS = {
    2: "Cursor's sandbox cannot run here (on Linux it needs Landlock; on macOS, Seatbelt)",
    3: "Cursor's sandbox helper, cursorsandbox, is not beside its binary",
    4: 'a folder its session writes in could not be made',
    5: "Cursor's sandbox let a test write outside the project through",
    6: "Cursor's sandbox did not run its test command",
    7: 'no temporary file could be made for its policy',
    8: 'the sandbox test path could not be created and removed before confinement',
}


@dataclass(frozen=True)
class Places:
    """Where Cursor keeps its files at a session's place, as its command line
    finds them there."""
    cursor: str      # ~/.cursor: its MCP servers, hooks, rules, skills
    sign_in: str
    settings: str    # cli-config.json and acp-sessions: ~/.cursor unless a variable says otherwise
    projects: str    # what it keeps of each project: its trust, terminals and transcripts

    def written(self) -> list[str]:
        """The folders Cursor writes while a session runs. In
        ``credential-locks`` it renews a sign-in that a company's own token
        command gives."""
        return [self.sign_in, f'{self.settings}/acp-sessions', self.projects, f'{self.cursor}/credential-locks']


@dataclass(frozen=True)
class Confinement:
    confined: bool
    reason: str | None = None    # why not, when not
    policy: str | None = None    # the helper's policy, as JSON, when confined
    places: Places | None = None
    own: str | None = None       # the session's own folder, when confined
    exposed: bool = False        # whether the session can write the person's settings all the same

    def notice(self) -> str:
        if self.confined:
            return f'{CONFINED_NOTICE}; {EXPOSED.format(folder=self.places.settings)}' if self.exposed else CONFINED_NOTICE
        return f'No sandbox ({self.reason}): commands outside your allowlist ask you'

    def wrap(self, argv: list[str]) -> list[str]:
        """``argv`` (already checked, its binary first) under the helper
        beside that binary; ``argv`` as it is when not confined."""
        if not self.confined:
            return list(argv)
        return ['sh', '-c', LAUNCH, argv[0], self.policy, self.places.settings, self.own, *argv]

    def as_meta(self) -> dict:
        return {'confined': self.confined, 'reason': self.reason}


def unconfined(reason: str) -> Confinement:
    return Confinement(False, reason)


def policy(cwd: str, places: Places, own: str) -> str:
    """The helper's policy for a session in ``cwd`` with the folder ``own``;
    reads and the network open. The helper takes read-only paths as
    ``{root: [paths under it]}`` (observed, 2026-12-02)."""
    return json.dumps({'sandbox': {
        'type': 'workspace_readwrite', 'cwd': cwd, 'networkAccess': True,
        'additionalReadwritePaths': [own, *places.written()],
        'additionalReadonlyPaths': {places.cursor: list(LOCKED), places.sign_in: list(SETTINGS)},
    }}, separators=(',', ':'))


def _places(home: str, distro: str | None) -> Places:
    """Cursor's folders, natively by the variables the session will have."""
    from ..dispatch.runners import cursor_settings_folder

    def said(name: str) -> str:
        return '' if distro else os.environ.get(name, '').strip().rstrip('/')
    cursor = f'{home}/.cursor'
    return Places(cursor, f"{said('XDG_CONFIG_HOME') or f'{home}/.config'}/cursor",
                  cursor_settings_folder(distro).rstrip('/'), f"{said('CURSOR_DATA_DIR') or cursor}/projects")


def _exposed(cwd: str, places: Places) -> bool:
    """Whether what a session writes holds the person's settings."""
    return any(f'{places.settings}/'.startswith(f"{root.rstrip('/')}/") for root in (cwd, *TEMPORARY, places.sign_in))


def _home(distro: str | None) -> str:
    if distro:
        from ..dispatch import wsl
        return wsl.home(distro)
    return str(Path.home())


def check(binary: str, cwd: str, distro: str | None, session_id: str, call=None) -> Confinement:
    """Whether a session of ``binary`` in ``cwd`` (as the client sees it) can
    run confined at its place: its policy when it can, the reason when not."""
    from ..dispatch import run_temp
    if call is None:
        from ..dispatch import clients as dispatch_clients
        call = dispatch_clients._call
    try:
        home, own = _home(distro), run_temp.path(session_id, distro)
    except Exception as error:  # noqa: BLE001 - without the home folder there is no policy to check
        return unconfined(f'its home folder could not be found: {error}')
    if not home or not home.startswith('/'):
        return unconfined('its home folder could not be found')
    home = home.rstrip('/')
    places = _places(home, distro)
    text = policy(cwd, places, own)
    canary = f'{home}/.imprint-hosted-canary-{secrets.token_hex(6)}'
    try:
        code, output = call(['sh', '-c', CHECK, binary, text, canary, own, *places.written()], distro)
    except (OSError, RuntimeError, ValueError) as error:
        return unconfined(f"Cursor's sandbox could not be checked: {error}")
    if code == 0:
        return Confinement(True, None, text, places, own, _exposed(cwd, places))
    detail = ' '.join(str(output).split())[:200]
    reason = REASONS.get(code, f"Cursor's sandbox check failed (exit {code})")
    if detail and code not in (3, 5, 7):   # what the helper said, where it said something
        reason = f'{reason}: {detail}'
    return unconfined(reason)
