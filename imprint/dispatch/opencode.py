"""OpenCode for Dispatched sessions, confined by Istaryo's sandbox (ADR 0455).
Hosted sessions, which the person watches, use the same confinement (ADR 0477).

OpenCode has no sandbox and asks only for what its rules name, so it runs
inside Istaryo's (ADR 0448), always with ``--standalone``: without it the
command hands its work to OpenCode's background service, which runs outside.

A run works on copies, mounted where OpenCode looks for the person's
folders: their settings, and their sign-in without the part that renews it.
Their own database is never in its reach. It holds approvals, the addresses
of remote settings and paired machines, which the person's OpenCode acts on
later, outside any sandbox.

A command that reads the person's settings outside the sandbox starts in
``/``: a project's ``.opencode`` folder holds plugins, and they run in
whatever reads it. What the project adds is read inside.

No session starts without Istaryo's tools. OpenCode waits two seconds for its
MCP servers, then has the model start without those of a later one, so before
a session, and in the check of whether OpenCode can work here, Istaryo's
server has to list them in that time, inside the sandbox (ADR 0592).
"""

from __future__ import annotations

import fnmatch
import json
import os
import posixpath
import re
import shlex
import sys
import time
from dataclasses import dataclass, field

from .. import sandbox
from .confined import NEEDED, STORE, TIMEOUT, Unready, home as _home, run as _run, tried

# OpenCode's folders: the variable that moves each, and where it is without one.
FOLDERS = {'config': ('XDG_CONFIG_HOME', '.config'), 'data': ('XDG_DATA_HOME', '.local/share'),
           'state': ('XDG_STATE_HOME', '.local/state'), 'cache': ('XDG_CACHE_HOME', '.cache')}
# What OpenCode reads of Claude Code's: the sandbox hides the rest of that folder.
SHOWN = ('.claude/CLAUDE.md', '.claude/skills')
FREE = 'opencode'          # the provider of OpenCode's own models, some of them free and open to anyone
# What the sandbox holds, whoever allows it. "Ask me first" for everything of one of these would leave a session that
# nobody watches unable to work.
HELD = frozenset({'*', 'shell', 'edit', 'read', 'glob', 'grep', 'external_directory', 'skill', 'subagent', 'todowrite',
                  'webfetch', 'websearch'})
RENEWED_WITHIN = 300       # seconds before the end in which OpenCode renews a sign-in
EVERYTHING = re.compile(r'\*+( \*)?')   # as OpenCode's isUniversalPattern
# The last rule that matches counts, so these come after all others. Nobody can answer a question or give a secret, a
# published artifact leaves the device, and pictures and videos cost money.
REFUSED = [{'action': action, 'resource': '*', 'effect': 'deny'}
           for action in ('question', 'request_secret', 'artifact_publish', 'generate_image', 'generate_video')]
# The two that OpenCode cannot show over ACP either. The person who watches a session is asked about the others.
UNSHOWN = ('question', 'request_secret')
# Agents that a session never works as: it is started as ``build``, and others are asked as subagents.
SESSION_AGENT = 'build'
# ``sh -c COPY sh <the run's folders> <the person's settings> <their cache>``. A link that leads nowhere is left out.
# The services' files (service.json, and service-<name>.json of other channels) hold the password that has commands run
# outside.
COPY = ('umask 077; for kind in config data state cache; do mkdir -p -- "$1/$kind/opencode" || exit; done; '
        '[ ! -d "$2" ] || cp -RL -- "$2/." "$1/config/opencode/" || [ -n "$(find -L "$2" -type l | head -n 1)" ] || exit; '
        'rm -f -- "$1/config/opencode/"service*.json*; '
        '[ ! -d "$3/bin" ] || cp -R -- "$3/bin" "$1/cache/opencode/"')
# ``sh -c START sh <the run's settings> <OpenCode> <words>...``: rules for every agent can outgrow a command line.
START = 'OPENCODE_CONFIG_CONTENT=$(cat -- "$1") && export OPENCODE_CONFIG_CONTENT && shift && exec "$@"'
PATIENCE = 2               # seconds from the start of an MCP server in which OpenCode 2.5.1 takes its tools for the first turn
# ``sh -c LISTED sh <seconds> <command of the MCP entry>...``: what OpenCode says to a server as it starts one, each
# once the one before is answered, and the server's answers, as far as they came in time. No OpenCode command lists a
# server's tools, and a client has no other program that is sure to be there, so a shell asks.
# The clock is one ``sleep`` of whole seconds beside the loop, which POSIX has everywhere, and which the loop needs
# anyway: ``date`` has no fractions of a second on macOS. As it ends it keeps what the server had said by then, so an
# answer counts by when it came, however long a busy computer takes to look (T-2xzct).
LISTED = r'''seconds=$1 dir=$TMPDIR/.tools-listed; shift
rm -rf -- "$dir" && mkdir -- "$dir" && : >"$dir/said" || exit
(sleep "$seconds"; exec cp -- "$dir/said" "$dir/at-the-end") </dev/null >/dev/null 2>&1 &
clock=$!
answered() {
  until grep -q "\"id\": *\"$1\"" "$dir/said" && [ -z "$(tail -c 1 -- "$dir/said")" ]; do  # to the end of its line
    [ ! -e "$dir/at-the-end" ] || return 1
    sleep .1
  done
}
{
  printf '%s\n' '{"jsonrpc":"2.0","id":"discover","method":"server/discover","params":{"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientInfo":{"name":"istaryo","version":"1"},"io.modelcontextprotocol/clientCapabilities":{}}}}'
  answered discover &&
    printf '%s\n' '{"jsonrpc":"2.0","id":"initialize","method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"istaryo","version":"1"}}}' &&
    answered initialize &&
    printf '%s\n' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":"list","method":"tools/list"}' &&
    answered list && [ ! -e "$dir/at-the-end" ] && cp -- "$dir/said" "$dir/in-time"
} | "$@" >"$dir/said"
if [ -e "$dir/in-time" ]; then
  { kill "$clock"; wait "$clock"; } 2>/dev/null  # some shells tell of the end
  cat -- "$dir/in-time"
else
  wait "$clock"
  cat -- "$dir/at-the-end"
fi
rm -rf -- "$dir"'''
# When a session whose model's provider cannot be reached is stopped (ADR 0607). OpenCode 2.5.1 tries again for an hour,
# half a minute apart once it has failed five times.
UNREACHED_FOR = 300        # seconds from the first failed try to the last
UNREACHED_TRIES = 3
# A try that lasts longer had a connection, perhaps to a slow model: the systems give one up that is not answered after
# some 75 (macOS) to 130 seconds (Linux).
CONNECTED_AFTER = 180
LONGEST = 120_000          # Linux starts no program with a variable of 131,072 bytes


@dataclass(frozen=True)
class Person:
    """What a run takes from the person's own OpenCode."""
    binary: str
    home: str
    model: str = ''                  # "provider/model", with "#variant" when they chose one
    server: str = ''                 # the shell command of Istaryo's server for this client
    others: tuple[str, ...] = ()     # the names of their other MCP servers
    folders: dict[str, str] = field(default_factory=dict)

    @property
    def provider(self) -> str:
        return self.model.partition('/')[0]


def _ask(binary: str, where: str | None, *words: str, given: str = '', settings: tuple[str, ...] = ()) -> str:
    return _run(where, ['sh', '-c', 'cd / && exec "$@"', 'sh', 'env', *settings, binary, *words, '--standalone'], given)


def _folders(home: str, where: str | None) -> dict[str, str]:
    """The person's own OpenCode folders, as OpenCode finds them."""
    environ = {} if where else os.environ
    found = {kind: posixpath.join(environ.get(variable) or posixpath.join(home, usual), 'opencode')
             for kind, (variable, usual) in FOLDERS.items()}
    return {**found, 'config': environ.get('OPENCODE_CONFIG_DIR') or found['config']}


def read(binary: str, where: str | None = None) -> Person:
    """The person's settings as OpenCode itself puts them together."""
    try:
        documents = [entry['info'] for entry in json.loads(_ask(binary, where, 'debug', 'config')) if entry.get('type') == 'document']
    except Unready as error:
        raise Unready(f'its settings could not be read: {error}') from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Unready('its settings could not be read: this version prints them in another form') from None
    model, servers = '', {}
    for info in documents:
        chosen = info.get('model') or {}
        if chosen.get('model'):
            model = f"{chosen['providerID']}/{chosen['model']}" + (f"#{chosen['variant']}" if chosen.get('variant') else '')
        servers.update((info.get('mcp') or {}).get('servers') or {})
    command = (servers.pop('imprint', None) or {}).get('command') or []
    home = _home(where)
    launcher = command[0] if where and len(command) == 2 and command[1] == 'mcp' else None
    server = '' if where and not launcher else sandbox.server_command(launcher)
    return Person(binary, home, model, server, tuple(servers), _folders(home, where))


def _answered(rules: list[dict]) -> list[dict]:
    """An agent's ``rules`` with a question about everything of a ``HELD``
    action answered with yes. OpenCode turns every other question of an
    unattended run down and lets it go on, so what is singled out to be asked
    about (``git push *``, a ``.env`` file) is not done without the person.

    Such a question also covers what earlier rules say about parts of it, and
    a yes must not: those rules are said again after it."""
    made: list[dict] = []
    for rule in rules:
        made.append(rule)
        if rule['effect'] == 'ask' and rule['action'] in HELD and EVERYTHING.fullmatch(rule['resource']):
            *earlier, _ = made
            again = [{**old, 'action': old['action'] if rule['action'] == '*' else rule['action']}
                     for old in earlier if _part(old, rule)]
            made = [old for old in earlier if old not in again] + [{**rule, 'effect': 'allow'}, *again]
    return made


def _part(old: dict, rule: dict) -> bool:
    """Whether ``old`` speaks of a part of what ``rule`` is about: of one
    action where that is about all, or of some of its files or commands."""
    everything = bool(EVERYTHING.fullmatch(old['resource']))
    if rule['action'] == '*':
        return old['action'] != '*' or not everything
    return fnmatch.fnmatchcase(rule['action'], old['action']) and not everything


def settings(person: Person, tmp: str, agents: list[dict] | None = None, watched: bool = False) -> dict:
    """A run's settings, which OpenCode puts after the person's and the
    project's. ``agents`` are its agents with all their rules, as OpenCode
    itself puts them together; their own rules count after these. In a
    ``watched`` session every question of those rules reaches the person."""
    # Their other servers act with the person's own accounts elsewhere, which no sandbox holds.
    servers = {name: {'type': 'local', 'command': ['true'], 'disabled': True} for name in person.others}
    used = [agent for agent in agents or () if watched or agent['id'] == SESSION_AGENT or agent.get('mode') != 'primary']
    last = [{**rule, 'effect': 'ask'} if watched and rule['action'] not in UNSHOWN else rule for rule in REFUSED]
    return {'mcp': {'servers': {**servers, 'imprint': {'type': 'local', 'command': sandbox.connect(tmp), 'codemode': False}}},
            'plugins': ['-imprint'],  # Istaryo's own plugin: the session gets its instructions in the prompt
            'permissions': last,
            'agents': {agent['id']: {'permissions': (agent['permissions'] if watched else _answered(agent['permissions'])) + last}
                       for agent in used},
            'share': 'disabled', 'update': 'disable', 'automations': False, 'snapshots': False, 'warming': False}


def _own(tmp: str, kind: str) -> str:
    return posixpath.join(tmp, '.opencode', kind)


def confine(person: Person, words: list[str], *, cwd: str, tmp: str, server: str = '') -> list[str]:
    """OpenCode with ``words``, inside the sandbox and on the run's own
    folders and settings (``lay_out``). ``acp`` takes no ``--standalone``: it
    always starts a server of its own."""
    variables = {'OPENCODE_DB': 'opencode.db',  # in its data folder, whatever the person's variable says
                 'OPENCODE_DISABLE_AUTOUPDATE': '1'}
    if person.provider != FREE:
        # Otherwise a title or a subtask could send the project's text to a provider the person never chose.
        variables['OPENCODE_DISABLE_FREE_MODELS'] = '1'
    if sys.platform == 'darwin':
        # Use the same private folders as auth import. Seatbelt cannot bind
        # them over the person's XDG paths as bubblewrap does.
        variables.update({variable: _own(tmp, kind) for kind, (variable, _) in FOLDERS.items()})
    return sandbox.wrap(['env', *(f'{name}={value}' for name, value in variables.items()), 'sh', '-c', START, 'sh',
                         _own(tmp, 'settings.json'), person.binary, *words, *([] if words[0] == 'acp' else ['--standalone'])],
                        cwd=cwd, tmp=tmp, shown=SHOWN, server=server, client='opencode', binary=person.binary,
                        over=tuple((posixpath.join(_own(tmp, kind), 'opencode'), path) for kind, path in person.folders.items()))


def command(binary: str, context: dict) -> list[str]:
    """The command line of a Dispatched session; its prompt comes on standard input."""
    person = context.get('opencode') or Person(binary, '')
    words = ['run', '--format', 'json', '--agent', 'build', '--session', 'ses_' + context['session_id'].replace('-', ''),
             '--title', f"Dispatched session {context['session_id'][:8]}"]
    if person.model:
        words += ['--model', person.model]
    # OpenCode names no conversation to its MCP servers, so Istaryo's gets the run's from here.
    server = f"IMPRINT_CLIENT_SESSION={shlex.quote(context['session_id'])} {person.server}" if person.server else ''
    return confine(person, words, cwd=context['cwd'], tmp=context['tmp_dir'], server=server)


def refused(argv: list[str]) -> str | None:
    """Why a command line is no Dispatched session of OpenCode's, or None."""
    if not sandbox.confined(argv):
        return "without Istaryo's sandbox"
    inner = sandbox.inner(argv)
    if '--standalone' not in inner or any(word.partition('=')[0] == '--server' for word in inner):
        return 'without a server of its own (--standalone)'
    return None


class Startup:
    """What the log of a session says, as it grows, of whether the provider
    of its model was reached before the first turn (ADR 0607). OpenCode
    prints nothing while a model works, so only its own reports of failed
    tries count, and anything a provider answered settles it."""

    def __init__(self, path) -> None:
        self.path, self.read_to = path, 0
        self.reached = False         # it answered with a part of a turn: nothing later is about the start
        self.gone = ''               # why OpenCode gave up, when it could not reach it
        self._again()

    def _again(self) -> None:
        self.tries, self.first, self.last, self.next, self.why = 0, 0.0, 0.0, 0.0, ''

    def _read(self) -> None:
        if self.reached:
            return
        try:
            with open(self.path, 'rb') as log:
                log.seek(self.read_to)
                new = log.read()
        except OSError:
            return
        whole = new[:new.rfind(b'\n') + 1]
        self.read_to += len(whole)
        for line in whole.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue  # not OpenCode's
            if isinstance(event, dict) and not self.reached:
                self._take(event)

    def _take(self, event: dict) -> None:
        kind, error = event.get('type'), event.get('error')
        if kind not in ('retry', 'error'):
            # A step starts before its first try has failed or been answered.
            self.reached = kind not in ('istaryo_session', 'step_start')
            return
        if not isinstance(error, dict) or error.get('type') != 'provider.transport':
            self._again()  # it answered, if only that it is busy
            return
        why = ' '.join(str(error.get('message') or 'no reason given').split())[:300]
        if kind == 'error':
            self.gone = why
            return
        try:
            at, following = float(event['timestamp']) / 1000, float(event['nextRetryAt']) / 1000
        except (KeyError, TypeError, ValueError):
            return
        if self.tries and at - self.next > CONNECTED_AFTER:
            self._again()
        self.tries, self.first = self.tries + 1, self.first if self.tries else at
        self.last, self.next, self.why = at, following, why

    def unreachable(self, now: float) -> str | None:
        """Why the session is to be stopped, or None. Never during a try,
        which a slow model may be answering: only while OpenCode waits for
        the next one."""
        self._read()
        if self.reached or self.tries < UNREACHED_TRIES or self.last - self.first < UNREACHED_FOR or now >= self.next:
            return None
        return f'could not reach the provider of its model for {UNREACHED_FOR / 60:g} minutes and was stopped: {self.why}'

    def gave_up(self) -> str | None:
        """Why a session that ended by itself never had a turn, when it could
        not reach the provider."""
        self._read()
        return f'could not reach the provider of its model: {self.gone}' if self.gone and not self.reached else None


def last_words(lines: list[str]) -> str:
    """How a session ended, from its log: its last text or error, else its
    last step or failed try, or why the sandbox did not start it; '' when it
    says none."""
    step = ''
    for line in reversed(lines):
        try:
            event = json.loads(line)
        except ValueError:
            if line.startswith(f'{sandbox.NAME}: '):
                return line.partition(': ')[2]
            continue
        kind = event.get('type') if isinstance(event, dict) else None
        if kind == 'retry' and isinstance(event.get('error'), dict):
            step = step or str(event['error'].get('message') or '').strip()
            continue
        said = event.get('error' if kind == 'error' else 'part') if kind in ('text', 'error', 'tool_use') else None
        if not isinstance(said, dict):
            continue
        if kind == 'tool_use':
            given = (said.get('state') or {}).get('input') or {}
            what = given.get('command') or given.get('action') or given.get('path') or ''
            step = step or ' '.join(f"Its last step: {said.get('tool')} {what}".split())
            continue
        text = str(said.get('message' if kind == 'error' else 'text') or '').strip()
        if text:
            return f'The provider of its model refused the sign-in: {text}' if said.get('type') == 'provider.auth' else text
    return step


def lend(entries: list[dict], now: float) -> tuple[list[dict], list[str]]:
    """The person's sign-ins as a run may have them, and the providers whose
    sign-in is over. One that OpenCode renews goes without what renews it: a
    run that renewed it would end the person's own."""
    lent, over = [], []
    for entry in entries:
        value = entry['value']
        if value.get('type') == 'oauth' and value.get('expires'):
            if value['expires'] <= (now + RENEWED_WITHIN) * 1000:
                over.append(entry['integrationID'])
                continue
            entry = {**entry, 'value': {**value, 'refresh': '', 'expires': 0}}
        lent.append(entry)
    return lent, over


def borrow(person: Person, tmp: str, where: str | None = None, watched: bool = False) -> float | None:
    """Make the folders and settings in ``tmp`` of a run, which so has the
    person's providers and models; Unready when the sign-in for its model is
    over. Returns when that one ends, None when it does not say."""
    own = posixpath.join(tmp, '.opencode')
    try:
        _run(where, ['sh', '-c', COPY, 'sh', own, person.folders['config'], person.folders['cache']])
    except Unready as error:
        raise Unready(f'its settings could not be copied: {error}') from None
    try:
        entries = json.loads(_ask(person.binary, where, 'auth', 'export') or '[]')
        lent, over = lend(entries, time.time())
        if person.provider in over:
            raise Unready(f'its sign-in to {person.provider} has to be renewed: open OpenCode once and send a message')
        if lent:
            _ask(person.binary, where, 'auth', 'import', given=json.dumps(lent), settings=(
                '-u', 'OPENCODE_CONFIG_DIR', '-u', 'OPENCODE_CONFIG_CONTENT', 'OPENCODE_DB=opencode.db',
                *(f'{variable}={_own(tmp, kind)}' for kind, (variable, _) in FOLDERS.items())))
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Unready('its sign-in could not be read: this version prints it in another form') from None
    _store(where, tmp, settings(person, tmp, watched=watched))
    return max((entry['value']['expires'] / 1000 for entry in entries if entry['integrationID'] == person.provider
                and entry['value'].get('type') == 'oauth' and entry['value'].get('expires')), default=None)


def lay_out(person: Person, cwd: str, tmp: str, where: str | None = None, watched: bool = False) -> float | None:
    """The same for a run that works in ``cwd``, with the rules that each of
    its agents has there."""
    ends = borrow(person, tmp, where, watched)
    try:
        agents = json.loads(_run(where, confine(person, ['debug', 'agents'], cwd=cwd, tmp=tmp)))
        full = settings(person, tmp, agents, watched)
    except Unready as error:
        raise Unready(f'its permission rules could not be read: {error}') from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Unready('its permission rules could not be read: this version prints them in another form') from None
    if SESSION_AGENT not in full['agents']:
        raise Unready(f'its agent "{SESSION_AGENT}", which a session works as, is switched off in its settings')
    _store(where, tmp, full)
    return ends


def _store(where: str | None, tmp: str, made: dict) -> None:
    text = json.dumps(made, separators=(',', ':'))
    if len(text.encode()) > LONGEST:
        raise Unready('its permission rules are too many for a session in the sandbox')
    _run(where, ['sh', '-c', STORE, 'sh', _own(tmp, 'settings.json')], text)


def listed(said: str) -> set[str]:
    """The tools in what ``LISTED`` printed."""
    for line in said.splitlines():
        try:
            answer = json.loads(line)
            if answer['id'] == 'list':
                return {tool['name'] for tool in answer['result']['tools']}
        except (ValueError, KeyError, TypeError):
            continue  # another answer, a refusal, or a line that time cut off
    return set()


def tools(person: Person, *, cwd: str, tmp: str, where: str | None = None) -> str | None:
    """Why a session that starts now would lack Istaryo's tools, or None:
    its server, started as for a session, lists them inside the sandbox as
    fast as OpenCode wants them (ADR 0592)."""
    if not person.server:
        return "Istaryo's tools would not reach it: Istaryo is not connected to OpenCode here"
    asked = sandbox.wrap(['sh', '-c', LISTED, 'sh', str(PATIENCE), *sandbox.connect(tmp)], cwd=cwd, tmp=tmp, shown=SHOWN,
                         server=person.server, client='opencode', binary=person.binary)
    try:
        found = listed(_run(where, asked, limit=sandbox.STARTING + TIMEOUT))
    except Unready as error:
        return f"Istaryo's tools do not reach it: {error}"
    if missing := [name for name in NEEDED if name not in found]:
        return (f"Istaryo's tools do not reach it: its server did not list {', '.join(missing)} within {PATIENCE} seconds, "
                'and OpenCode starts without the tools of a server that takes longer')
    return None


def prepare(context: dict, call, where: str | None = None) -> None:
    """Before a session starts: its folders, the sandbox tried with exactly
    the folders it gets, and Istaryo's tools listed in it (``tools``)."""
    person = context['opencode']
    open_ = sandbox.check(call, home=person.home, cwd=context['cwd'], tmp=context['tmp_dir'], git_dir=context.get('git_dir') or '', shown=SHOWN)
    if open_:
        raise Unready(open_)
    lay_out(person, context['cwd'], context['tmp_dir'], where)
    if why := tools(person, cwd=context['cwd'], tmp=context['tmp_dir'], where=where):
        raise Unready(why)


def problem(binary: str, call, where: str | None = None) -> str | None:
    """Why OpenCode cannot work unattended here, found by having it list its
    models inside the sandbox as a session would, then Istaryo's server its
    tools (``tools``); None when it can. Where Istaryo is not connected to
    OpenCode the tools are not tried: the client list says to connect it."""
    def attempt(work: str, tmp: str) -> str | None:
        person = read(binary, where)
        if not person.model:
            return ('no model is set for it: put "model": "provider/model" in OpenCode\'s opencode.json, '
                    'so that a session nobody watches uses one you chose')
        lay_out(person, work, tmp, where)
        models = _run(where, confine(person, ['models'], cwd=work, tmp=tmp)).split()  # its server starts for the tools, which come next
        if person.model.partition('#')[0] not in models:
            return (f'its model {person.model} cannot be used in a Dispatched session: sign in to {person.provider} '
                    f'with `opencode auth login`, or set another "model" in its opencode.json')
        return tools(person, cwd=work, tmp=tmp, where=where) if person.server else None
    return tried(call, SHOWN, attempt)
