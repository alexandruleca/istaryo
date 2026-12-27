"""What this installation may reach: its clients, its Claude Code profile and
the folders whose conversations it learns (ADRs 0638, 0639), whether its
sessions are kept in their own workspace (ADR 0640) and whether they need one
the person assigned (ADR 0642).

One computer can hold several installations, such as one for personal work and
one for a job, each with its own data folder. These settings, kept in that
folder's config.json, are what keeps one from reading or writing the other's
clients. They only ever narrow: with none set, everything is reached as before.

A limit that cannot be read is never taken for no limit. The functions here
raise ``ValueError`` then, and ``workspace_locked`` and ``workspace_required`` answer True.

Keep imports stdlib-only, Imprint's own included: hooks load this module.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import config_schema

NO_FOLDER = config_schema.NO_FOLDER


def clients() -> frozenset[str] | None:
    """The only clients this installation connects to and learns from; None for every client."""
    named = config_schema.resolve_strict('clients.only')
    return frozenset(named.split(',')) if named else None


def allows_client(name: str) -> bool:
    only = clients()
    return only is None or name in only


def claude_home() -> Path | None:
    """The Claude Code profile this installation is bound to; None when it follows ``CLAUDE_CONFIG_DIR``."""
    home = config_schema.resolve_strict('clients.claude_home')
    return Path(home) if home else None


def _default_claude_home() -> Path:
    return Path.home() / '.claude'


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def bind_environment() -> None:
    """Point this process, and the clients it starts, at the bound profile.

    ``CLAUDE_CONFIG_DIR`` is how Claude Code is told of a profile, so a bound
    installation overrides one it inherited from the shell it was started in.
    For the default profile the variable is removed rather than set: with it
    Claude Code keeps ``.claude.json`` inside the folder, not beside it.
    Settings that cannot be read leave the environment alone; whatever reads
    a conversation or connects a client refuses then.
    """
    try:
        home = claude_home()
    except ValueError:
        return
    if home is None:
        return
    if _same(home, _default_claude_home()):
        os.environ.pop('CLAUDE_CONFIG_DIR', None)
    else:
        os.environ['CLAUDE_CONFIG_DIR'] = str(home)


def folders() -> tuple[str, ...] | None:
    """The folders whose conversations are learned: None for all of them, empty for none."""
    chosen = config_schema.resolve_strict('learn.folders')
    if not chosen:
        return None
    return () if chosen == NO_FOLDER else tuple(chosen.split(';'))


def allows_folder(directory: str | None) -> bool:
    """Whether a conversation held in ``directory`` may be learned."""
    chosen = folders()
    if chosen is None:
        return True
    if not directory:
        return False
    from .workspace_policy import canonical, contains
    where = canonical(directory)
    return any(contains(canonical(folder), where) for folder in chosen)


def refuses_transcript(path: str) -> str:
    """Why the conversation kept at ``path`` is outside this installation's
    clients, or ''. Its folders are checked with its workspace
    (``workspace_policy.transcript_allowed``)."""
    from .learning_health import client_of
    only, home = clients(), claude_home()
    if only is None and home is None:
        return ''
    client = client_of(str(path))
    if only is not None and client not in only:
        return f"{client or 'its client'} is not one of this installation's clients ({', '.join(sorted(only))})"
    # A WSL profile is registered by name (istaryo wsl setup), not by this computer's folder.
    if client == 'claude-code' and home is not None and not os.environ.get('IMPRINT_WSL_DISTRO'):
        kept = Path(os.path.realpath(path))
        if not kept.is_relative_to(Path(os.path.realpath(home))):
            return f'it is not in the Claude Code profile this installation is bound to ({home})'
    return ''


def workspace_locked() -> bool:
    """Whether a session keeps to its own workspace and those opened to it
    (``workspace_access``). Settings that cannot be read lock it."""
    try:
        return bool(config_schema.resolve_strict('workspace.locked'))
    except ValueError:
        return True


def workspace_required() -> bool:
    """Whether Istaryo stays out of sessions in a folder nobody assigned a
    workspace (``workspace_policy.left_out``). Settings that cannot be read
    keep it out."""
    try:
        return bool(config_schema.resolve_strict('workspace.required'))
    except ValueError:
        return True


def unreadable() -> str:
    """Why Istaryo cannot tell whether a workspace is required, or ''."""
    try:
        config_schema.resolve_strict('workspace.required')
    except ValueError as error:
        return str(error)
    return ''


def describe() -> str:
    """What learning is limited to, in one line; '' without a limit."""
    only, home, chosen = clients(), claude_home(), folders()
    parts = []
    if only is not None:
        parts.append(f"clients: {', '.join(sorted(only))}")
    if home is not None:
        parts.append(f'Claude Code profile: {home}')
    if chosen is not None:
        parts.append(f"folders: {'; '.join(chosen) or 'none chosen yet'}")
    return '. '.join(parts)
