"""What `istaryo workspace delete` and `istaryo wipe` do to what this device
keeps for a workspace, besides its memories (ADR 0704).

Deleting a workspace takes everything that a later one of its name would
find, its chats and the files attached to them with it. A wipe keeps those;
`wipe --all` takes the workspaces off the list as well, so what lets others
reach them goes too.

A delete is done only once all of it is gone: while something stays, so does
the workspace, and the person repeats the command. What writes to a workspace
looks for it on the list after writing, and a delete looks for files again
after taking it off, so nothing written meanwhile is left behind.

On Windows an open file cannot be deleted, and the dashboard, like every MCP
server, keeps the stores of each workspace it has read open. Such a store is
emptied at once and noted, and the dashboard deletes it when it next starts.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from . import config

_SUFFIXES = ('', '-shm', '-wal')
_TRIES = 5   # for a file another program reads for a moment, which Windows refuses to delete meanwhile


def _noted() -> Path:
    return config.get_data_dir() / 'removed-workspaces.json'


def _read() -> dict[str, list[str]]:
    try:
        noted = json.loads(_noted().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {name: [str(store) for store in stores] for name, stores in noted.items()
            if isinstance(stores, list)} if isinstance(noted, dict) else {}


def _write(noted: dict[str, list[str]]) -> None:
    path = _noted()
    if not noted:
        path.unlink(missing_ok=True)
        return
    fresh = path.with_suffix('.tmp')
    fresh.write_text(json.dumps(noted, indent=2) + '\n', encoding='utf-8')
    os.replace(fresh, path)


def stores(workspace: str) -> list[Path]:
    """The workspace's SQLite stores: those a wipe takes (``workspaceDatabases``
    in cmd/tasks.go), and its chats."""
    from . import chat_store
    return [find(workspace) for find in (config.graph_db_path, config.tasks_db_path, config.notes_db_path,
                                         config.artifacts_db_path, config.person_notes_db_path)] + [chat_store.places(workspace)[0]]


def _others(workspace: str) -> list[Path]:
    """The workspace's other files and folders: those a wipe takes
    (``workspaceFolders`` and ``workspaceFiles`` in cmd/tasks.go), the files
    attached to its chats, and its vectors that upkeep is still replacing."""
    from . import chat_store, upkeep
    return [chat_store.places(workspace)[1], config.artifacts_files_dir(workspace), config.wal_path(workspace),
            config.get_data_dir() / f'desktop_exports_{workspace}.json', upkeep.provisional_path(workspace)]


def _delete(store: Path) -> bool:
    """Delete a store with its -shm and -wal; False when one of them stays."""
    gone = True
    for suffix in _SUFFIXES:
        try:
            Path(f'{store}{suffix}').unlink(missing_ok=True)
        except OSError:
            gone = False
    return gone


def _empty(store: Path) -> None:
    """Delete every row and give the space back, so nothing readable stays in
    a file that has to wait. Its tables stay: whoever has it open uses them."""
    with closing(sqlite3.connect(str(store), timeout=10)) as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'"
                                                 " AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\'")]
        with conn:
            for table in tables:
                conn.execute('DELETE FROM "{}"'.format(table.replace('"', '""')))
        with contextlib.suppress(sqlite3.OperationalError):  # a reader in the way only delays this
            conn.execute('VACUUM')
        conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')


def _leave(left: list[Path], workspace: str) -> None:
    """Empty the stores that could not be deleted, and note them for ``finish``."""
    noted = _read()
    noted[workspace] = sorted({*noted.get(workspace, []), *(store.name for store in left)})
    _write(noted)
    for store in left:
        try:
            if store.exists():
                _empty(store)
        except sqlite3.Error as error:
            raise RuntimeError(f'{store.name} is in use, and could not be emptied: {error}') from error


def _gone(path: Path) -> bool:
    """Delete a file or a folder with what it holds; whether there was one.
    OSError when it stays."""
    if not os.path.lexists(path):
        return False
    for last in range(1 - _TRIES, 1):
        try:
            shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink(missing_ok=True)
            break
        except OSError:
            if last == 0:
                raise
            time.sleep(0.2)
    return True


def held(workspace: str) -> dict:
    """What deleting a workspace would take that no wipe does: how many chats
    (None when they cannot be counted) and sessions of the Agents page, and
    ``running``, why it cannot be deleted now."""
    from . import chat_store
    from .hosted import sessions
    running = None
    try:
        sessions.refuse_running(workspace)
    except sessions.StillRuns as error:
        running = str(error)
    return {'chats': chat_store.count(workspace), 'sessions': len(sessions.in_workspace(workspace)), 'running': running}


def _clear(workspace: str) -> list[str]:
    """Delete everything kept in files of the workspace's own, and its
    sessions on the Agents page; says what went. Raises when something stays."""
    from . import message_files
    from .hosted import sessions
    sessions.refuse_running(workspace)
    there = [store for store in stores(workspace) if any(Path(f'{store}{suffix}').exists() for suffix in _SUFFIXES)]
    left = [store for store in there if not _delete(store)]
    if left:
        _leave(left, workspace)
    data = config.get_data_dir()
    said = [f'removed {store.name}' for store in there if store not in left]
    if left:
        said.append(f"emptied {', '.join(store.name for store in left)}, which Istaryo has open; the dashboard deletes "
                    f"{'it' if len(left) == 1 else 'them'} when it next starts")
    said += [f'removed {path.relative_to(data).as_posix()}' for path in _others(workspace) if _gone(path)]
    if count := sessions.delete_workspace(workspace):
        said.append(f"removed {count} agent session{'' if count == 1 else 's'} of the Agents page")
    message_files.forget_workspace(workspace)
    return said


def delete(workspace: str) -> list[str]:
    """Delete a workspace whose connectors, pairings and memories are gone:
    its files, what other stores hold of it, and its name; says what went.
    Raises when something stays, and the workspace is then still listed."""
    from . import workspace_policy
    if workspace == 'default' or config.validate_workspace_name(workspace):
        raise ValueError(f'{workspace!r} is no workspace that can be deleted')
    said = _clear(workspace)
    workspace_policy.remove_workspace(workspace)
    config.remove_workspace(workspace)
    try:
        _clear(workspace)   # what was still written until its name was gone
        workspace_policy.remove_workspace(workspace)
    except BaseException:
        config.register_workspace(workspace)   # so that no new one of its name finds the rest
        raise
    return said


def wiped(workspace: str) -> None:
    """Drop what was made from the memories of a workspace that is being wiped, or points at them."""
    from . import organize, project_associations, workspace_copies
    organize.forget_workspace(workspace)
    project_associations.forget_workspace(workspace)
    workspace_copies.forget_workspace(workspace, target=False)


def drop_others() -> list[str]:
    """For `wipe --all`, which takes every workspace but default off the
    list: end their pairings and drop their approved folders, exclusions and
    settings, also of one that an earlier wipe took off it. Their chats stay.
    Says which pairings ended."""
    from . import sync_pairs, workspace_policy
    try:
        names = set(config.get_known_workspaces())
    except config.WorkspaceFileError:   # it goes with this wipe
        names = set()
    paired = sync_pairs.pairs() if (config.get_data_dir() / 'sync-pairs.sqlite3').exists() else []
    names |= {record['workspace'] for record in paired} | workspace_policy.assigned_workspaces()
    said = []
    for name in sorted(names - {'default'}):
        if any(record['workspace'] == name for record in paired):
            said += [f'{name} no longer syncs with {host}' for host in _unpair(name)]
        workspace_policy.remove_workspace(name)
    return said


def _unpair(workspace: str) -> list[str]:
    from .sync_pairs import end_workspace
    return [record['peer'].get('hostname') or record['id'] for record in end_workspace(workspace)]


def finish() -> None:
    """Delete what ``leave`` noted. The dashboard calls it as it starts, before
    it opens a store. A workspace made again under the same name keeps its files."""
    noted = _read()
    if not noted:
        return
    known = config.get_known_workspaces()
    still = {}
    for workspace, names in noted.items():
        if workspace in known or config.validate_workspace_name(workspace):
            continue
        if left := [store.name for store in stores(workspace) if store.name in names and not _delete(store)]:
            still[workspace] = left
    if still != noted:
        _write(still)


def main() -> None:
    """``python -m imprint.workspace_removal look|connectors|unpair|delete|wiped <workspace>``, for ``istaryo workspace
    delete`` and ``istaryo wipe``, and ``drop-others`` for ``istaryo wipe --all``."""
    from .text_files import utf8_output
    utf8_output()  # connector names and host names, which `istaryo` reads through a pipe
    os.environ.pop('IMPRINT_WORKSPACE', None)  # each step names its workspace, which a session here may be pinned to
    action, *names = sys.argv[1:]
    try:
        if action == 'drop-others':
            print('\n'.join(drop_others()))
            return
        workspace, = names
        if action == 'look':
            print(json.dumps(held(workspace)))
        elif action == 'connectors':
            from .connectors.store import remove_workspace
            for name, confirmed in remove_workspace(workspace):   # a locked keychain: the workspace stays, and so does what is left
                print(name + ('' if confirmed else ' (its service did not confirm the sign-out; you can end it there)'), flush=True)
        elif action == 'unpair':
            print('\n'.join(_unpair(workspace)))
        elif action == 'delete':
            print('\n'.join(delete(workspace)))
        elif action == 'wiped':
            wiped(workspace)
        else:
            raise ValueError(f'unknown action {action!r}')
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as error:
        raise SystemExit(str(error)) from None


if __name__ == '__main__':
    main()
