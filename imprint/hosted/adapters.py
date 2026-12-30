"""Claude Code and Codex as hosted sessions, through their ACP adapters (ADR 0530).

Neither client speaks ACP itself. Each is driven through the adapter the
protocol's own organisation maintains, pinned to the version Remote control
02 checked (``docs/evidence/2026-12-19-remote-control-spike.md``) and started
with ``npx`` from the person's Node 22 or later at the session's place:
``@agentclientprotocol/claude-agent-acp`` runs the person's ``claude``
(``CLAUDE_CODE_EXECUTABLE``) and ``@agentclientprotocol/codex-acp`` the
person's ``codex`` (``CODEX_PATH``), found as the Dispatcher finds them, so
their own versions, settings and sign-ins are used.

They run as a terminal session of theirs runs, without Istaryo's sandbox:
Claude Code in its Manual mode, which asks before every edit and command the
person's allow rules leave out, and Codex in its workspace-write sandbox,
which asks before it writes outside the project or uses the network. A mode
or a choice that switches those checks off (``REFUSED_MODES``,
``REFUSED_OPTIONS``) is never set and never offered, and a session that says
it is in one is ended (:mod:`.sessions`).
"""

from __future__ import annotations

import glob
import os
import posixpath
import re
import shutil
import sys
from pathlib import Path

from .. import offline
from ..dispatch import runners
from .clients import Asked, HostedClient, Start

NODE_MAJOR = 22
CLAUDE_ADAPTER = '@agentclientprotocol/claude-agent-acp@0.118.1'
CODEX_ADAPTER = '@agentclientprotocol/codex-acp@2.16.1'
# Modes that let the agent act without the person, by their ACP ids; Istaryo never sets one, and ends a session
# that reports one. Claude Code's ``auto`` and ``acceptEdits`` and Codex's ``agent`` (Auto review) hand the
# decision to the client's own classifier or accept every edit.
REFUSED_MODES = frozenset({'bypassPermissions', 'auto', 'acceptEdits', 'agent-full-access', 'agent'})
# Choices of a permission request that would switch to such a mode: Claude Code's way out of plan mode.
REFUSED_OPTIONS = frozenset({'exit-plan-bypass', 'exit-plan-auto', 'exit-plan-accept-edits'})
# Claude Code's "always" choice, by the adapter's id for every choice that changes the session's permissions. On a
# file write it is "Yes, allow all edits during this session", which switches Claude Code to acceptEdits: it is not
# offered there (T-v6p4n). On other tool calls it adds a session rule, and is offered.
WITH_UPDATES = 'allow-with-updates'


def writes_files(call: dict | None) -> bool:
    """Whether a Claude Code tool call writes files, as the adapter's write
    choices take it: Write and Edit come as kind ``edit``; NotebookEdit comes
    as kind ``other`` titled NotebookEdit (claude-agent-acp 0.118.1, whose
    edit rendering is for one client only), with its ``notebook_path``."""
    if not isinstance(call, dict):
        return False
    raw = call.get('rawInput')
    return (call.get('kind') == 'edit' or call.get('title') == 'NotebookEdit'
            or (isinstance(raw, dict) and 'notebook_path' in raw))
NOTICE = ('No sandbox: it runs as in your terminal, with its own checks, and asks you before each edit or command '
          'your {client} settings do not allow')
CODEX_NOTICE = ("In Codex's own sandbox: it writes only in this project, and asks you before it writes elsewhere or "
                'uses the network')
_VERSION = re.compile(r'^v?(\d+)\.(\d+)\.(\d+)')
# The version folder of a Node that nvm installed: ``~/.nvm/versions/node/v22.23.4/bin/node``.
_NVM_INSTALL = re.compile(r'/versions/node/v(\d+)\.(\d+)\.(\d+)/bin/node$')  # under any NVM_DIR
# What nvm's ``default`` alias may name once its chain of aliases is followed: a version or its prefix
# (``22``, ``v22.23``), or the newest install (``node``, ``stable``). Anything else picks nothing.
_NVM_WANTED = re.compile(r'v?(\d+(?:\.\d+){0,2})')
NVM_NEWEST = ('node', 'stable')
NVM_HOPS = 3  # aliases followed from ``default``: ``lts/*`` names ``lts/jod``, which names ``v22.23.4``
# ``sh -c START sh <folder of node> <VAR=value>... <npx> --yes <adapter>``: npx and the adapter's own
# ``#!/usr/bin/env node`` find that node first.
START = 'PATH="$1:$PATH"; shift; exec env "$@"'


def node(distro: str | None) -> tuple[str, str]:
    """(node, npx) of Node 22 or later at the session's place; LookupError
    otherwise. The place is POSIX: no client runs natively on Windows
    (``unsupported``).

    Every Node there is a candidate, tried in this order (:func:`_ordered`):
    the login shell's PATH, nvm's default, then Homebrew's folders on a Mac and
    the folders under the home where installers put one, nvm's newest install
    first. The first that is 22 or later is used, so an older one met first
    (a system Node, or nvm's oldest install where the app's short PATH has
    none) no longer stops the search. In WSL one call to the distribution
    lists them with their versions."""
    where = f' in {distro}' if distro else ' on this device'
    if distro:
        on_path, found, alias, said = _in_wsl(distro)
        version_of = said.get
    else:
        on_path, found, alias = _here()
        version_of = _local_version
    order = _ordered(on_path, found, _nvm_wanted(alias))
    if not order:
        raise LookupError(f'Node.js {NODE_MAJOR} or later was not found{where}: its ACP adapter runs on it')
    seen: list[tuple[tuple[int, ...], str, str]] = []
    for path in order:
        text = (version_of(path) or '').strip()
        version = _version(text)
        if version and version[0] >= NODE_MAJOR:
            return path, posixpath.join(posixpath.dirname(path), 'npx')
        seen.append((version or (), path, text))
    _, newest, text = max(seen)
    raise LookupError(f'Node.js {NODE_MAJOR} or later is needed{where}, for its ACP adapter: the newest found, {newest}, '
                      f'is {text[:40] or "of no version it says"}')


def _version(said: str) -> tuple[int, int, int] | None:
    """``(22, 23, 4)`` of what ``node --version`` printed, or None."""
    match = _VERSION.match(said.strip())
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def _nvm_install(path: str) -> tuple[int, int, int] | None:
    """The version of a Node nvm installed, by its folder, or None for any other."""
    match = _NVM_INSTALL.search(path.replace('\\', '/'))
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def _nvm_wanted(alias: str | None) -> tuple[int, ...] | None:
    """The version prefix nvm's default alias asks for: ``(22,)`` for ``22``,
    ``()`` for the newest install, None when it names none."""
    alias = (alias or '').strip()
    if alias in NVM_NEWEST:
        return ()
    match = _NVM_WANTED.fullmatch(alias)
    return tuple(int(part) for part in match[1].split('.')) if match else None


def _ordered(on_path: str | None, found: list[str], wanted: tuple[int, ...] | None) -> list[str]:
    """The candidates in the order :func:`node` tries them: PATH's, then the
    installs nvm's default names (newest first), then the others as found,
    with nvm's installs last and newest first. Versions compare as numbers,
    so v9 comes before v18. Each path once."""
    nvm = sorted((path for path in found if _nvm_install(path)), key=_nvm_install, reverse=True)
    default = [path for path in nvm if wanted is not None and _nvm_install(path)[:len(wanted)] == wanted]
    others = [path for path in found if not _nvm_install(path)]
    return list(dict.fromkeys([*([on_path] if on_path else []), *default, *others, *nvm]))


def _nvm_dir() -> Path:
    return Path(os.environ.get('NVM_DIR') or Path.home() / '.nvm')


def _nvm_alias(read) -> str | None:
    """nvm's ``default`` alias with its chain followed: ``read(name)`` gives
    the text of the alias file ``name`` or None. nvm's own aliases name each
    other (``lts/*``, then ``lts/jod``); a version ends the chain."""
    alias = read('default')
    for _ in range(NVM_HOPS):
        if alias is None or _nvm_wanted(alias) is not None:
            break
        following = read(alias.strip())
        if following is None:
            break
        alias = following
    return alias


def _read_alias(name: str) -> str | None:
    """An alias file of nvm on this device, or None. A name is a path under
    ``alias``: nothing above it is read."""
    if not name or '..' in name.split('/') or name.startswith('/'):
        return None
    try:
        return (_nvm_dir() / 'alias' / name).read_text(encoding='utf-8', errors='replace')
    except (OSError, ValueError):  # ValueError: a NUL in the name an alias gave
        return None


def _here() -> tuple[str | None, list[str], str | None]:
    """This device's candidates: PATH's node, every other executable one in
    Homebrew's folders (a Mac's app has none on PATH) and the user folders,
    and nvm's default alias. nvm's installs are looked for under NVM_DIR too."""
    folders = [*(runners.HOMEBREW_BINS if sys.platform == 'darwin' else ()),
               *(str(Path.home() / folder) for folder in runners.USER_BINS),
               str(_nvm_dir() / 'versions' / 'node' / '*' / 'bin')]
    found = list(dict.fromkeys(path for folder in folders for path in sorted(glob.glob(os.path.join(folder, 'node')))
                               if os.path.isfile(path) and os.access(path, os.X_OK)))
    return shutil.which('node'), found, _nvm_alias(_read_alias)


def _local_version(path: str) -> str | None:
    """What ``path --version`` printed, or None when it said nothing usable."""
    from ..dispatch import clients as dispatch_clients
    try:
        code, said = dispatch_clients._call([path, '--version'])
    except (OSError, RuntimeError):
        return None
    return said if code == 0 else None


# One call lists a WSL distribution's candidates, each with its version: ``alias\t<text>``, then ``path\t<node>
# \t<version>`` for the login shell's (a Windows program WSL puts on PATH is none of the distribution's) and
# ``found\t<node>\t<version>`` for each in the user folders and NVM_DIR. As on this device, an alias never reads
# above nvm's alias folder.
_WSL_NODES = r'''d="${NVM_DIR:-$HOME/.nvm}"; a=$(cat "$d/alias/default" 2>/dev/null); i=0
while [ "$i" -lt %(hops)d ] && [ -n "$a" ]; do case "/$a/" in */../* | //*) break ;; esac
[ -f "$d/alias/$a" ] || break; a=$(cat "$d/alias/$a"); i=$((i+1)); done
printf 'alias\t%%s\n' "$a"
p=$(command -v node); case $p in /mnt/[a-z]/*|'') ;; /*) printf 'path\t%%s\t%%s\n' "$p" "$("$p" --version 2>/dev/null)" ;; esac
for f in %(look)s "$d"/versions/node/*/bin/node; do if [ -f "$f" ] && [ -x "$f" ]; then printf 'found\t%%s\t%%s\n' "$f" "$("$f" --version 2>/dev/null)"; fi; done; true'''


def _in_wsl(distro: str) -> tuple[str | None, list[str], str | None, dict[str, str]]:
    """``distro``'s candidates, nvm's default alias and each candidate's version, in one call."""
    from ..dispatch import wsl
    look = ' '.join(f'"$HOME"/{folder}/node' for folder in runners.USER_BINS)
    try:
        listed = wsl.run(distro, ['sh', '-lc', _WSL_NODES % {'hops': NVM_HOPS, 'look': look}])
    except RuntimeError:
        return None, [], None, {}
    on_path, found, alias, said = None, [], None, {}
    for line in listed.splitlines():
        kind, _, rest = line.partition('\t')
        if kind == 'alias':
            alias = rest
            continue
        path, _, version = rest.partition('\t')
        if kind not in ('path', 'found') or not path.startswith('/'):
            continue
        said[path] = version
        if kind == 'path':
            on_path = path
        else:
            found.append(path)
    return on_path, found, alias, said


def _form_option(option: dict) -> dict | None:
    """``{'label', 'value', 'description'}`` of one choice of a form's enum."""
    if not isinstance(option, dict) or not isinstance(option.get('const'), (str, int, float, bool)):
        return None
    label = option.get('title') if isinstance(option.get('title'), str) and option['title'].strip() else str(option['const'])
    shown = {'label': label, 'value': option['const']}
    if isinstance(option.get('description'), str) and option['description'].strip():
        shown['description'] = option['description']
    return shown


def _choices(field: dict) -> tuple[list[dict], bool] | None:
    """A form field's choices and whether several may be taken, or None for a
    field that is not a choice (free text, a number, a yes or no)."""
    multiple = field.get('type') == 'array'
    spec = field.get('items') if multiple and isinstance(field.get('items'), dict) else field
    listed = spec.get('anyOf') or spec.get('oneOf')
    if isinstance(listed, list):
        options = [shown for shown in map(_form_option, listed) if shown]
    elif isinstance(spec.get('enum'), list):
        names = spec.get('enumNames') if isinstance(spec.get('enumNames'), list) else []
        options = [shown for index, value in enumerate(spec['enum'])
                   if (shown := _form_option({'const': value, 'title': names[index] if index < len(names) else None}))]
    else:
        return None
    return (options, multiple) if options else None


def form_questions(params: dict) -> list[dict] | None:
    """The questions of an ACP ``elicitation/create`` form, as the prompt store
    shows them, each with its ``field``; None when it asks what Istaryo cannot
    show: a URL, or a required field that is not a choice. Optional free-text
    companions (Claude Code's "Other", Codex's note) are left out."""
    schema = params.get('requestedSchema') if isinstance(params.get('requestedSchema'), dict) else {}
    properties = schema.get('properties') if isinstance(schema.get('properties'), dict) else {}
    if params.get('mode', 'form') != 'form' or not properties:
        return None
    required = set(schema.get('required') or []) if isinstance(schema.get('required'), list) else set()
    message = str(params.get('message') or '').strip()
    questions = []
    for name, field in properties.items():
        found = _choices(field) if isinstance(field, dict) else None
        if not found:
            if name in required:
                return None
            continue
        options, multiple = found
        prompt = next((str(field[key]).strip() for key in ('description', 'title')
                       if isinstance(field.get(key), str) and field[key].strip()), '')
        questions.append({'prompt': prompt or message or 'Choose', 'allowMultiple': multiple, 'options': options, 'field': name})
    if len(questions) == 1 and message:
        questions[0]['prompt'] = message
    return questions or None


def form_answer(questions: list[dict], chosen: list[list[int]]) -> dict:
    """The ``accept`` reply carrying the values of the options chosen."""
    content = {}
    for question, places in zip(questions, chosen):
        values = [question['options'][place]['value'] for place in places if place < len(question['options'])]
        if values:
            content[question['field']] = values if question['allowMultiple'] else values[0]
    return {'action': 'accept', 'content': content}


def form(params: dict) -> Asked | None:
    """What an ``elicitation/create`` form asks the person to choose: Skip
    declines it, and a turn or session that ends first cancels it."""
    questions = form_questions(params)
    if not questions:
        return None
    title = str(params.get('message') or '').strip() if len(questions) > 1 else ''
    return Asked(title, questions, lambda chosen: form_answer(questions, chosen), {'action': 'decline'}, {'action': 'cancel'})


class Adapter(HostedClient):
    """A client hosted through an ACP adapter that ``npx`` runs."""
    adapter: str = ''
    executable: str = ''     # the variable that names the person's binary to the adapter
    elicits = True
    own_sandbox = False      # whether it runs in a sandbox of its own, which ``start`` then reports as its confinement

    def offer(self, distro: str | None) -> dict:
        try:
            node(distro)
        except LookupError as error:
            return {'models': [], 'choice': False, 'reason': f'{self.label} cannot start here: {error}'}
        return {'models': [], 'choice': False, 'reason': None}

    def argv(self, found: str, distro: str | None) -> list[str]:
        node_binary, npx = node(distro)
        # Offline, npx runs an adapter it already holds and downloads none (ADR 0637).
        cached = ['npm_config_offline=true'] if offline.enabled() else []
        return runners.check(['sh', '-c', START, 'sh', posixpath.dirname(node_binary), f'{self.executable}={found}',
                              *self.variables(), *cached, npx, '--yes', self.adapter])

    def variables(self) -> list[str]:
        return []

    def start(self, found, place, *, session_id, model, task, again) -> Start:
        try:
            argv = self.argv(found, place['distro'])
        except ValueError as error:
            raise LookupError(f'{self.label} cannot start here: {error}') from None
        reason = None if self.own_sandbox else f'{self.label} runs as in your terminal, with its own checks of each action'
        return Start(argv, self.own_sandbox, self.form_notice(), reason)

    def options(self, offered: list[dict], call: dict | None = None) -> list[dict]:
        return [o for o in offered if o.get('optionId') not in REFUSED_OPTIONS]

    def refused(self, update: dict) -> str | None:
        mode = update.get('currentModeId') if update.get('sessionUpdate') == 'current_mode_update' else None
        if update.get('sessionUpdate') == 'config_option_update':
            mode = next((o.get('currentValue') for o in update.get('configOptions') or []
                         if isinstance(o, dict) and o.get('id') == 'mode'), None)
        return mode if mode in REFUSED_MODES else None


class ClaudeCode(Adapter):
    """Claude Code through ``claude-agent-acp``: Manual mode as Istaryo's
    Agent, Plan as Plan. The session is opened without bypass in its catalog
    (``allowDangerouslySkipPermissions: false``), and its "always" lasts the
    session."""
    adapter = CLAUDE_ADAPTER
    executable = 'CLAUDE_CODE_EXECUTABLE'
    MODE_IDS = {'agent': 'default', 'plan': 'plan'}

    def form_notice(self) -> str:
        return NOTICE.format(client='Claude Code')

    def new_session(self) -> dict:
        return {'_meta': {'claudeCode': {'options': {'allowDangerouslySkipPermissions': False}}}}

    def settle(self, opened, session, model, mode, again):
        asked = [('session/set_config_option', {'sessionId': session, 'configId': 'model', 'value': model})] if model else []
        # Set every time: it opens in auto, or in whatever the person's defaultMode says.
        return asked + [('session/set_mode', {'sessionId': session, 'modeId': self.MODE_IDS[mode]})]

    def mode_of(self, update):
        now = update.get('currentModeId') if update.get('sessionUpdate') == 'current_mode_update' else None
        return next((mode for mode, name in self.MODE_IDS.items() if name == now), None)

    def options(self, offered: list[dict], call: dict | None = None) -> list[dict]:
        kept = super().options(offered, call)
        if writes_files(call):
            return [o for o in kept if o.get('optionId') != WITH_UPDATES]
        return kept


class Codex(Adapter):
    """Codex through ``codex-acp``: its workspace-write preset, which asks
    the person (not Codex's own reviewer) for what leaves the sandbox, with
    the default or plan collaboration mode. ``NO_BROWSER`` keeps a sign-in
    from opening a browser."""
    adapter = CODEX_ADAPTER
    executable = 'CODEX_PATH'
    own_sandbox = True
    SANDBOX = 'workspace-write'
    COLLABORATION = {'agent': 'default', 'plan': 'plan'}

    def form_notice(self) -> str:
        return CODEX_NOTICE

    def variables(self) -> list[str]:
        return ['NO_BROWSER=1']

    def settle(self, opened, session, model, mode, again):
        asked = [('session/set_config_option', {'sessionId': session, 'configId': 'model', 'value': model})] if model else []
        return asked + [('session/set_mode', {'sessionId': session, 'modeId': self.SANDBOX}),
                        ('session/set_config_option', {'sessionId': session, 'configId': 'collaboration_mode',
                                                       'value': self.COLLABORATION[mode]})]

    def held(self, error):
        """Codex's terminal shows what a server of Codex's runs in the
        background, which keeps a conversation until it was idle for a minute
        (``thread_unload_delay_secs``), whether its terminal is open or not;
        nobody else may load it before. Checked with Codex 0.178.0 (ADR 0697)."""
        return 'in use by another Codex client' in str(error)

    def mode_of(self, update):
        if update.get('sessionUpdate') != 'config_option_update':
            return None
        now = next((o.get('currentValue') for o in update.get('configOptions') or []
                    if isinstance(o, dict) and o.get('id') == 'collaboration_mode'), None)
        return next((mode for mode, name in self.COLLABORATION.items() if name == now), None)


CLAUDE = ClaudeCode('claude-code', 'Claude Code', runners.CLAUDE_CODE, modes=('agent', 'plan'), always_ends=True)
CODEX = Codex('codex', 'Codex', runners.CODEX, modes=('agent', 'plan'), always_ends=True)

