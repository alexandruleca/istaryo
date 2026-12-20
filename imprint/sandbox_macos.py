"""Seatbelt for Dispatched clients on Apple Silicon.

Launched with isolated Python and no site imports. Only this process and
the MCP server run outside the profile. Paths reach Seatbelt as parameters.

Grok applies Seatbelt to itself, and one profile cannot go inside another:
for Grok this writes the run's Grok profile instead, gives its git a private
copy of the worktree's git folder, and settles that back when the session
ends (ADR 0510).
"""

from __future__ import annotations

import fnmatch
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys

EXEC = '/usr/bin/sandbox-exec'
PREFIX = [sys.executable, '-I', '-S', str(Path(__file__).resolve())]


def unsupported() -> str | None:
    if platform.machine().lower() not in ('arm64', 'aarch64'):
        return 'The macOS Seatbelt sandbox requires Apple Silicon'
    if not os.access(EXEC, os.X_OK):
        return 'The macOS Seatbelt sandbox needs /usr/bin/sandbox-exec'
    return None


# AROUND in sandbox.py first establishes that the home canary could be
# created outside. The same wrapper runs this probe and the client.
INSIDE = r'''
try_write() (
  set -C
  [ ! -e "$1" ] && [ ! -L "$1" ] && echo x >"$1" && rm -f "$1"
)
try_write "$0" 2>/dev/null && echo 'open: the home folder can be written'
probe=${0##*/}
if [ -n "$1" ]; then
  for folder in "$1" "$1/refs/heads" "$1/refs/tags"; do
    try_write "$folder/$probe" 2>/dev/null && echo 'open: other Git files can be written'
  done
fi
[ ! -e /var/run/docker.sock ] || echo 'open: the Docker socket is visible'
[ -z "$2" ] || [ -z "$(ls -A "$2" 2>/dev/null)" ] || echo "open: Istaryo's data can be read"
(try_write "$TMPDIR/$probe" && try_write "./$probe") 2>/dev/null || echo 'closed: its own folders cannot be written'
echo held
'''


class Profile:
    def __init__(self):
        # What macOS opens for a program, or another application does at its
        # request, runs outside this profile.
        self.rules = ['(version 1)', '(allow default)', '(deny file-write*)',
                      '(deny network-outbound (remote unix-socket))', '(deny lsopen)', '(deny appleevent-send)']
        self.params = []

    def rule(self, action, path, *, tree=False, git_write=False):
        name = f'PATH{len(self.params)}'
        self.params.extend(('-D', f'{name}={path}'))
        match = 'subpath' if tree else 'literal'
        target = f'({match} (param "{name}"))'
        self.rules.append(f'({action} {target})')
        if git_write:
            # Git outside the sandbox must never follow a link created inside.
            self.rules.append(f'(deny file-write-create (require-all (vnode-type SYMLINK) {target}))')

    def readable(self, path, home):
        """Git resolves a path by looking at each folder on the way to it, so
        what is shown under the hidden home needs those folders' metadata.
        Their contents stay hidden."""
        self.rule('allow file-read*', path, tree=True)
        for folder in path.parents:
            if folder.is_relative_to(home):
                self.rule('allow file-read-metadata', folder)

    def git_writes(self, folder):
        if folder.is_symlink() or folder.resolve() != folder:
            raise ValueError('a writable Git folder is a symbolic link')
        self.rule('allow file-write*', folder, tree=True, git_write=True)

    def command(self):
        return [EXEC, *self.params, '-p', '\n'.join(self.rules)]


def _git(*args, optional=False):
    result = subprocess.run(['/usr/bin/git', '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=/dev/null', *args],
                            stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    if result.returncode:
        if optional and result.returncode == 1:
            return ''
        raise ValueError('Git could not identify the linked worktree')
    return result.stdout.strip()


def _linked(cwd):
    """The linked worktree ``cwd`` is in, checked: (its folder, its own git
    folder, the repository's git folder, its Task branch's ref or ''), or
    None outside a repository, as in the client availability probe."""
    top = next((p for p in (cwd, *cwd.parents) if os.path.lexists(p / '.git')), None)
    if top is None:
        return None
    link = top / '.git'
    if not link.is_file() or link.is_symlink():
        raise ValueError('macOS dispatch requires a linked Git worktree')
    own, common = (Path(s).resolve(strict=True) for s in
                   _git('rev-parse', '--path-format=absolute', '--git-dir', '--git-common-dir').splitlines())
    back = own / 'gitdir'
    if (own.parent != common / 'worktrees' or not (own / 'commondir').is_file()
            or back.is_symlink() or (own / back.read_text(encoding='utf-8').strip()).resolve() != link
            or common.is_relative_to(top) or (common / 'reftable').exists()):
        raise ValueError('macOS dispatch needs an intact linked worktree with file-based refs')
    branch = _git('symbolic-ref', '-q', 'HEAD', optional=True)
    if branch:
        if (not re.fullmatch(r'refs/heads/task/[A-Za-z0-9][A-Za-z0-9._-]*', branch)
                or (top.name.startswith('T-') and not branch.startswith('refs/heads/task/' + top.name[2:].lower() + '-'))):
            raise ValueError('the linked checkout is not on its Task branch')
        for part in (branch, 'logs/' + branch):
            ref = common / part
            if ref.resolve() != ref or ref.is_symlink():
                raise ValueError('the Task ref or its log is a symbolic link')
    return top, own, common, branch


def _repository(profile, cwd, env, home):
    found = _linked(cwd)
    if found is None:
        return
    top, own, common, branch = found
    profile.readable(common, home)
    profile.rule('deny file-write*', top / '.git')
    profile.git_writes(own)
    profile.git_writes(common / 'objects')
    for name in ('gitdir', 'commondir', 'config.worktree'):
        profile.rule('deny file-write*', own / name)
    profile.rule('allow file-write*', common / 'packed-refs.lock', git_write=True)
    if branch:
        for part in (branch, 'logs/' + branch):
            ref = common / part
            for path in (ref, ref.with_name(ref.name + '.lock')):
                profile.rule('allow file-write*', path, git_write=True)
    _identity(env)


def _identity(env):
    # The temporary HOME has no personal Git configuration or credential helper.
    for field in ('name', 'email'):
        value = _git('config', '--get', 'user.' + field, optional=True)
        if value:
            for role in ('AUTHOR', 'COMMITTER'):
                env.setdefault(f'GIT_{role}_{field.upper()}', value)
    if _git('config', '--bool', '--get', 'commit.gpgsign', optional=True) == 'true':
        env['GIT_CONFIG_PARAMETERS'] += " 'commit.gpgsign=true'"


def _client_env(tmp):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(('DYLD_', 'VSCODE_', 'OPENCODE_', 'XDG_', 'GIT_CONFIG_', 'BASH_FUNC_'))
           and not any(word in k.upper() for word in ('TOKEN', 'SECRET', 'CREDENTIAL', 'PASSWORD'))
           and k not in ('SSH_AUTH_SOCK', 'GIT_ASKPASS', 'SSH_ASKPASS', 'DOCKER_HOST', 'BASH_ENV', 'ENV',
                         'GIT_DIR', 'GIT_COMMON_DIR', 'GIT_WORK_TREE', 'PYTHONPATH', 'NODE_OPTIONS')}
    home = tmp / '.home'
    home.mkdir(mode=0o700, exist_ok=True)
    if home.is_symlink():
        raise ValueError('the run home is a symbolic link')
    env.update(HOME=str(home), CFFIXED_USER_HOME=str(home), TMPDIR=str(tmp), TMP=str(tmp), TEMP=str(tmp),
               GIT_CONFIG_PARAMETERS="'maintenance.auto=false' 'gc.auto=0'")
    return env


def _profile(cwd, tmp, options, shown, env):
    home = Path.home().resolve()
    if any(home.is_relative_to(path) for path in (cwd, tmp)) or cwd.is_relative_to(tmp) or tmp.is_relative_to(cwd):
        raise ValueError('the worktree and temporary folder must be separate, private folders')
    profile = Profile()
    profile.rule('deny file-read*', home, tree=True)
    for path in (cwd, tmp):
        profile.readable(path, home)
        profile.rule('allow file-write*', path, tree=True)
        profile.rule('deny file-write-unlink', path)
    profile.rule('allow file-write*', '/dev/null')
    _repository(profile, cwd, env, home)
    for name in shown:
        path = home / name
        if path.resolve() == path:
            profile.readable(path, home)
    if binary := options.get('binary'):
        profile.readable(Path(binary).resolve(), home)
    if options.get('client') == 'opencode':
        profile.rule('deny file-write*', tmp / '.opencode/settings.json')
        profile.rule('deny file-write-unlink', tmp / '.opencode')
    data = Path(options['data']).resolve()
    profile.rule('deny file-read*', data, tree=True)
    profile.rule('deny file-write*', data, tree=True)
    for path in ('/private/var/run/docker.sock', '/var/run/docker.sock'):
        profile.rule('deny file-read*', path)
    return profile


# The server runs outside Seatbelt and answers a ping before the client
# starts. Keep both pipes and the connector immutable to that client.
BROKER = r'''
tools=$1 server=$2
shift 2
(
  while [ ! -e "$tools/over" ]; do
    {
      printf '%s\n' '{"jsonrpc":"2.0","id":"istaryo-ready","method":"ping"}'
      [ -e "$tools/over" ] || exec cat <"$tools/in"
    } | /bin/sh -c "$server" 2>>"$tools/server.log" | {
      read -r first
      [ ! -e "$tools/over" ] || exit 0
      case $first in
        *istaryo-ready*) true >"$tools/up" && exec cat >"$tools/out" ;;
        *) true >"$tools/down" && true >"$tools/out" ;;
      esac
    }
    sleep 1
  done
) &
keeper=$!
finish() {
  true >"$tools/over"
  kill "$keeper" 2>/dev/null
  for pause in .1 0; do
    true <>"$tools/in" 3<>"$tools/out"
    sleep "$pause"
  done
}
trap finish EXIT
trap 'exit 143' TERM INT HUP
waited=0
until [ -e "$tools/up" ]; do
  if [ -e "$tools/down" ] || [ "$waited" -ge 600 ]; then
    echo "istaryo-sandbox: Istaryo's tools did not start" >&2
    exit 78
  fi
  sleep .1
  waited=$((waited + 1))
done
"$@"
'''
CONNECT = 'dir=${0%/*}; exec 3<&0; cat <&3 >"$dir/in" & exec 3<&-; exec cat <"$dir/out"\n'


# Grok holds itself on a Mac (ADR 0510). Seatbelt cannot nest, and Grok
# applies its own to itself, so no profile of Istaryo's goes around it: this
# launcher stays outside, checks the worktree, starts Istaryo's tools, and
# writes Istaryo's limits into the run's Grok profile, which Grok refuses to
# start without. What that profile cannot say is held from here instead.
GROK_PROFILE = 'istaryo'
# What Grok and its commands read beside the run's folders and the
# repository's git folder: the system, never the home folder.
GROK_READS = ('/Applications', '/Library', '/System', '/Volumes', '/bin', '/dev', '/opt', '/private', '/sbin', '/usr')
# Grok's profile lets a command connect to any socket it does not name, and
# these run commands for whoever reaches them: tmux's, screen's, ssh-agent's
# and Emacs's folders, and Docker's.
GROK_SOCKETS = ('/private/tmp', '/private/var/run/docker.sock')
USER_TEMP = 65537           # _CS_DARWIN_USER_TEMP_DIR, which Python does not name: the person's own temp folder
STATE = '.istaryo'          # in the temp folder: the broker's own, which the profile denies
PRIVATE_GIT = '.istaryo-git'  # in the temp folder: the session's git folder
# In the worktree's own git folder: what says where the repository is, which
# only Istaryo writes. Everything else there takes the session's work back.
KEPT = ('commondir', 'gitdir', 'config.worktree')
# Grok reads a path as a glob when it holds one of these. A glob matches the
# entry it names and no more, ``/**`` after it everything below, ``*`` may
# match nothing, and neither ``*`` nor ``?`` matches ``/``; an exact path
# matches everything below it too. Exact paths cost Seatbelt little, globs
# much: some 30 character classes after one folder, or 160 globs in all, it
# refuses to compile (Grok 1.0.116), and Grok will not start without them.
GLOB = re.compile(r'[*?\[\]{}\\\x00-\x1f]+')
NAMED = re.compile(r'[A-Za-z0-9._ +-]+')  # what a character class takes as itself
STEM = 16  # characters of the Task's ref that its folder's denials spell out: its id and more


def _exact(path):
    text = str(path)
    if GLOB.search(text):
        raise ValueError(f"Grok's profile cannot name this path exactly: {text}")
    return text


def _spelled(path):
    """``path`` as the start of a glob: what a glob cannot spell matches as ``*``."""
    return GLOB.sub('*', str(path))


def _others(folder, leaf):
    """What Grok's deny list needs to keep ``folder`` from taking a new entry
    whose name does not start as ``leaf`` does, in its first ``STEM``
    characters: the list takes no exceptions, but character classes do.
    Every other Task's ref differs from this one in its id, which comes
    first; what starts the same and was not there before, ``_settle`` takes
    away. What the folder holds already goes by ``_present``."""
    stem, base = leaf[:STEM], _spelled(folder)
    if not NAMED.fullmatch(stem):
        raise ValueError(f"Grok's profile cannot spell the ref {leaf} in a glob")
    return ([f'{base}/{stem[:at]}[!{stem[at]}]*' for at in range(len(stem))]
            + [f'{base}/{stem[:at]}' for at in range(1, len(stem)) if stem[:at].strip('.')])  # `.` and `..` are no entries


def _present(folder, names):
    """What Grok's deny list needs to hold everything ``folder`` holds now
    but ``names``, and all below each. A name an exact path cannot spell goes
    in a glob, unless the glob would match one of ``names`` too."""
    denied = []
    for entry in sorted(os.listdir(folder)):
        if entry in names:
            continue
        if not GLOB.search(entry):
            denied.append(_exact(Path(folder) / entry))
        elif not any(fnmatch.fnmatchcase(name, _spelled(entry)) for name in names):
            denied += [f'{_spelled(folder)}/{_spelled(entry)}', f'{_spelled(folder)}/{_spelled(entry)}/**']
    return denied


def _beside(home, needed):
    """Grok's denials of everything in the home folder off the way to the
    paths in ``needed``: its profile keeps a command from reading what it
    does not grant, but not from connecting to a socket there. Only what is
    there as the session starts: it cannot add to these folders itself."""
    inside = [path for path in needed if path != home and path.is_relative_to(home)]
    names = {}
    for path in inside:
        folder = home
        for part in path.relative_to(home).parts:
            names.setdefault(folder, set()).add(part)
            folder = folder / part
    return [denied for folder, parts in sorted(names.items())
            if not any(folder.is_relative_to(path) for path in inside) for denied in _present(folder, parts)]


def _grok_profile(cwd, tmp, found, options, shown, home):
    """The run's Grok profile: what Istaryo's Seatbelt profile allows, said
    in the fields Grok has (``minimal`` grants nothing it does not list)."""
    reads, writes, needed, spelled = [*GROK_READS], [cwd, tmp], [cwd, tmp], []
    denies = [tmp / STATE, Path(options['data']).resolve(), *GROK_SOCKETS,
              Path(os.confstr(USER_TEMP)).resolve()]
    if found:
        top, own, common, branch = found
        reads.append(common)
        needed.append(common)
        writes.append(common / 'objects')
        # The worktree's links, which the session's git does not read (``GIT_DIR``).
        denies += [top / '.git', own]
        if branch:
            ref = common / branch
            writes.append(ref.parent)
            spelled += _others(ref.parent, ref.name) + _present(ref.parent, (ref.name, ref.name + '.lock'))
    for path in [home / name for name in shown] + ([Path(options['binary']).resolve().parent] if options.get('binary') else []):
        if path.is_dir() and path.resolve() == path:
            reads.append(path)
            needed.append(path)
    spelled += _beside(home, needed)
    listed = lambda paths: '[' + ', '.join(json.dumps(path) for path in paths) + ']'
    exact = lambda paths: [_exact(path) for path in paths]  # `spelled` is in Grok's terms already
    return (f'[profiles.{GROK_PROFILE}]\nextends = "minimal"\nrestrict_network = false\n'
            f'read_only = {listed(exact(reads))}\nread_write = {listed(exact(writes))}\n'
            f'deny = {listed([*exact(denies), *spelled])}\n')


def _remove(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.unlink(path)


def _fresh(folder):
    """An empty folder of this run's, whatever an earlier start in it left."""
    _remove(folder)
    folder.mkdir(mode=0o700)


def _mirror(source, target):
    """Make ``target`` hold what ``source`` holds as regular files and
    folders, and say whether there was any: nothing in ``source`` is
    followed, and a link, pipe, socket, device or lock file is left out."""
    info = os.lstat(source)
    if stat.S_ISDIR(info.st_mode):
        if os.path.lexists(target) and (os.path.islink(target) or not os.path.isdir(target)):
            _remove(target)
        target.mkdir(mode=0o700, exist_ok=True)
        kept = {entry.name for entry in os.scandir(source)
                if not entry.name.endswith('.lock') and _mirror(source / entry.name, target / entry.name)}
        for entry in os.scandir(target):
            if entry.name not in kept:
                _remove(target / entry.name)
        return True
    if not stat.S_ISREG(info.st_mode):
        return False
    with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as read:
        if not stat.S_ISREG(os.fstat(read.fileno()).st_mode):
            return False
        if os.path.isdir(target) and not os.path.islink(target):
            shutil.rmtree(target)
        temporary = target.with_name(f'.{target.name}.istaryo')
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), 'wb') as write:
            shutil.copyfileobj(read, write)
        os.replace(temporary, target)
    return True


def _private_git(tmp, own, common):
    """The session's git folder: a copy of the worktree's own, whose
    ``commondir`` names the repository. The worktree's links stay Istaryo's,
    which a session that could write them could point at a repository whose
    settings start a program, for any git the person runs there."""
    private = tmp / PRIVATE_GIT
    _fresh(private)
    names = [entry.name for entry in os.scandir(own) if entry.name not in ('commondir', 'gitdir')
             and not entry.name.endswith('.lock') and _mirror(own / entry.name, private / entry.name)]
    (private / 'commondir').write_text(f'{common}\n', encoding='utf-8')
    return private, names


def _only_files(folder):
    """Take from a shared git folder what no commit writes: a link, pipe,
    socket or device a session left there for git outside to follow."""
    for root, folders, files in os.walk(folder):
        for name in [*folders, *files]:
            path = os.path.join(root, name)
            if not stat.S_ISREG(mode := os.lstat(path).st_mode) and not stat.S_ISDIR(mode):
                os.unlink(path)
        folders[:] = [name for name in folders if os.path.isdir(os.path.join(root, name))]


def _settle(state):
    """After the session: the shared git folders hold files and folders
    only, and the worktree's own git folder takes the session's state."""
    plan = json.loads((state / 'settle.json').read_text(encoding='utf-8'))
    if not plan:
        return
    for folder in plan['shared']:
        _only_files(folder)
    if refs := plan.get('refs'):  # what the profile let the session add beside its ref (``_others``)
        for name in os.listdir(refs['folder']):
            if name.startswith(refs['stem']) and name not in refs['kept'] and name not in refs['before']:
                _remove(Path(refs['folder']) / name)
    private, own = Path(plan['private']), Path(plan['own'])
    if os.path.islink(private) or not os.path.isdir(private):
        raise ValueError("the session's git folder is gone, so its worktree keeps the state it started with")
    present = {entry.name for entry in os.scandir(private) if entry.name not in KEPT
               and not entry.name.endswith('.lock') and _mirror(private / entry.name, own / entry.name)}
    for name in plan['names']:
        if name not in present and name not in KEPT:
            _remove(own / name)


def _pipe(mode, record, *paths):
    """Open the run's pipes for the broker outside, by their path in the
    temp folder, where a session may put anything in their place: never a
    link, nor anything but the pipe this launcher made. ``in`` and ``out``
    become ``cat``'s; ``close`` and ``wake`` let what waits on them go on."""
    # Built here, not on import: Windows, where tests import this module, has no O_NONBLOCK or O_NOFOLLOW.
    flags = {'in': os.O_RDONLY, 'out': os.O_WRONLY, 'close': os.O_WRONLY, 'wake': os.O_RDWR | os.O_NONBLOCK}[mode] | os.O_NOFOLLOW
    known = Path(record).read_text(encoding='utf-8').split()
    ours = lambda info: stat.S_ISFIFO(info.st_mode) and f'{info.st_dev}:{info.st_ino}' in known
    opened = []
    for path in paths:
        try:
            if ours(os.lstat(path)):
                fd = os.open(path, flags)
                (opened.append if ours(os.fstat(fd)) else os.close)(fd)
        except OSError:
            pass
    if mode in ('in', 'out'):
        if len(opened) != 1:
            sys.exit(1)
        os.dup2(opened[0], 0 if mode == 'in' else 1)
        os.close(opened[0])
        os.execv('/bin/cat', ['cat'])
    for fd in opened:
        os.close(fd)


# BROKER for Grok, which holds itself: the server's flags and log lie in a
# folder the profile denies, the pipes are opened through ``_pipe``, and the
# work in the session's git folder is settled when it ends, however it ends.
GROK_BROKER = r'''
state=$1 pipes=$2 py=$3 me=$4 server=$5
shift 5
keeper=
if [ -n "$server" ]; then
  (
    while [ ! -e "$state/over" ]; do
      {
        printf '%s\n' '{"jsonrpc":"2.0","id":"istaryo-ready","method":"ping"}'
        [ -e "$state/over" ] || exec "$py" -I -S "$me" --pipe in "$state/pipes" "$pipes/in"
      } | /bin/sh -c "$server" 2>>"$state/server.log" | {
        read -r first
        [ ! -e "$state/over" ] || exit 0
        case $first in
          *istaryo-ready*) true >"$state/up" && exec "$py" -I -S "$me" --pipe out "$state/pipes" "$pipes/out" ;;
          *) true >"$state/down" && exec "$py" -I -S "$me" --pipe close "$state/pipes" "$pipes/out" ;;
        esac
      }
      sleep 1
    done
  ) &
  keeper=$!
fi
finish() {
  true >"$state/over"
  [ -z "$keeper" ] || kill "$keeper" 2>/dev/null
  if [ -n "$server" ]; then
    for pause in .1 0; do
      "$py" -I -S "$me" --pipe wake "$state/pipes" "$pipes/in" "$pipes/out"
      sleep "$pause"
    done
  fi
  "$py" -I -S "$me" --settle "$state"
}
trap finish EXIT
trap 'exit 143' TERM INT HUP
if [ -n "$server" ]; then
  waited=0
  until [ -e "$state/up" ]; do
    if [ -e "$state/down" ] || [ "$waited" -ge 600 ]; then
      echo "istaryo-sandbox: Istaryo's tools did not start" >&2
      exit 78
    fi
    sleep .1
    waited=$((waited + 1))
  done
fi
"$@"
'''


def _write(path, text):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), 'w', encoding='utf-8') as file:
        file.write(text)


def _start_grok(cwd, tmp, options, shown, env, server, client):
    home = Path.home().resolve()
    if any(home.is_relative_to(path) for path in (cwd, tmp)) or cwd.is_relative_to(tmp) or tmp.is_relative_to(cwd):
        raise ValueError('the worktree and temporary folder must be separate, private folders')
    grok = tmp / '.grok'
    if grok.is_symlink() or not grok.is_dir():
        raise ValueError("the run's Grok home is not a folder of its own")
    found = _linked(cwd)
    state = tmp / STATE
    _fresh(state)
    plan, git = {}, []
    if found:
        top, own, common, branch = found
        private, names = _private_git(tmp, own, common)
        _identity(env)
        git = [f'GIT_DIR={private}', f'GIT_WORK_TREE={top}',
               f"GIT_CONFIG_PARAMETERS={env['GIT_CONFIG_PARAMETERS']} 'core.logallrefupdates=false'"]
        plan = dict(private=str(private), own=str(own), names=names, shared=[str(common / 'objects')])
        if branch:
            ref = common / branch
            # The session writes in its ref's folder only, which ``git pack-refs`` may have taken away.
            ref.parent.mkdir(parents=True, exist_ok=True)
            # git appends to a log it finds, and the session cannot write the shared logs.
            if os.path.lexists(log := common / 'logs' / branch):
                os.unlink(log)
            kept, stem = (ref.name, ref.name + '.lock'), ref.name[:STEM]
            plan['shared'].append(str(ref.parent))
            plan['refs'] = dict(folder=str(ref.parent), stem=stem, kept=kept,
                                before=[name for name in os.listdir(ref.parent) if name.startswith(stem) and name not in kept])
    _write(state / 'settle.json', json.dumps(plan))
    _write(grok / 'sandbox.toml', _grok_profile(cwd, tmp, found, options, shown, home))
    pipes = tmp / '.tools'
    if server:
        _fresh(pipes)
        for name in ('in', 'out'):
            os.mkfifo(pipes / name, mode=0o600)
        _write(state / 'pipes', ' '.join(f'{info.st_dev}:{info.st_ino}' for info in (os.lstat(pipes / name) for name in ('in', 'out'))))
        (pipes / 'connect').write_text(CONNECT, encoding='utf-8')
    # Istaryo's server needs the real home; the client gets its own back.
    child = ['/usr/bin/env', 'HOME=' + env['HOME'], 'CFFIXED_USER_HOME=' + env.pop('CFFIXED_USER_HOME'), *git, *client]
    env['HOME'] = str(Path.home())
    os.execve('/bin/sh', ['/bin/sh', '-c', GROK_BROKER, 'istaryo-sandbox', str(state), str(pipes), sys.executable,
                          str(Path(__file__).resolve()), server, *child], env)


def _start(words):
    if why := unsupported():
        raise ValueError(why)
    work, scratch, extra, shown, raw, _, server, *client = words
    if extra or not client:
        raise ValueError('Seatbelt needs a command and cannot grant extra writable folders')
    cwd, tmp = Path(work).resolve(strict=True), Path(scratch).resolve(strict=True)
    if Path(scratch).is_symlink() or not tmp.is_dir():
        raise ValueError('the temporary folder is not a private directory')
    os.chdir(cwd)
    env = _client_env(tmp)
    options = json.loads(raw)
    if options.get('client') == 'grok':
        _start_grok(cwd, tmp, options, shown.splitlines(), env, server, client)
    profile = _profile(cwd, tmp, options, shown.splitlines(), env)
    if not server:
        os.execve(EXEC, [*profile.command(), *client], env)
    tools = tmp / '.tools'
    tools.mkdir(mode=0o700)
    for name in ('in', 'out'):
        os.mkfifo(tools / name, mode=0o600)
    (tools / 'connect').write_text(CONNECT, encoding='utf-8')
    profile.rule('deny file-write*', tools, tree=True)
    profile.rule('allow file-write-data', tools / 'in')
    profile.rule('deny file-read*', tools / 'server.log')
    # The broker needs the real home for Istaryo. Restore the private
    # client home inside Seatbelt before starting the program.
    child = [*profile.command(), '/usr/bin/env', 'HOME=' + env['HOME'],
             'CFFIXED_USER_HOME=' + env.pop('CFFIXED_USER_HOME'), *client]
    env['HOME'] = str(Path.home())
    os.execve('/bin/sh', ['/bin/sh', '-c', BROKER, 'istaryo-sandbox', str(tools), server, *child], env)


if __name__ == '__main__':
    try:
        if sys.argv[1:2] == ['--pipe']:
            _pipe(*sys.argv[2:])
        elif sys.argv[1:2] == ['--settle']:
            _settle(Path(sys.argv[2]))
        else:
            _start(sys.argv[1:])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'istaryo-sandbox: macOS Seatbelt could not start: {error}', file=sys.stderr)
        sys.exit(78)
