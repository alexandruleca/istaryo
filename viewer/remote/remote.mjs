// The controller page (ADR 0528): pairs this browser with a device by the
// QR's fragment, then lists the device's sessions whose remote-control
// switch is on and lets the person read, write to, answer and stop them,
// on that device and on the devices linked with it (ADR 0535), and start
// a new session on any of them that allows it (ADR 0531).
// Everything goes sealed through the relay's /_remote (ADR 0529); the
// device checks every request, and this page only decides what it offers.
import {Ended, Join, newKeys, readPairing, registerPasskey, signApproval, signStart} from './remote-channel.mjs';
import * as store from './remote-store.mjs';
import {clientName, controls, isHosted, promptChoices, stateOf, stopsTurn} from './remote-limits.mjs';
import {ICONS, ago, callCount, diffCounts, groupRows, merged, messageState, rows, runLabel, toolIcon, when} from './remote-conversation.mjs';
import {loadNotifications, notificationControls} from './remote-push.mjs';
import {linkedDevices, linkedStatus, pageRelays} from './remote-devices.mjs';
import {afterStart, anySession, clientsAt, startBlocked, startRequest, startTargets} from './remote-start.mjs';

const POLL_MS = 2500;        // as Live's conversation panel polls
const START_MS = 120000;     // a start may wait for a WSL distribution to start; the device forwards for 90 s
const RETRY_MAX = 30000;
const WHOAMI_EVERY = 30000;  // permissions changed on the device reach the page this often
const ALLOWING = ['allow', 'allow_always'];
const PAIR_TRIES = 5;        // a QR scanned the moment it shows may beat the device's announcement to the relay
const PAIR_RETRY_MS = 1500;

const app = document.getElementById('app');
const toast = document.getElementById('toast');
const devices = new Map();   // device key hash → {record, join, status, reason, report, retry, timer}
const forms = new Map();     // prompt id → what the person chose so far
let pairing = null;          // the QR this page was opened with, while it pairs
let open = null;             // the session shown
let creating = null;         // the New session form, while it shows
let draft = '';
let toastTimer = null;

// ── Building the page ─────────────────────────────────────────────

function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') element.className = value;
    else if (key.startsWith('on')) element.addEventListener(key.slice(2), value);
    else if (key === 'value') element.value = value;
    else element.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    element.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return element;
}

/** A lucide icon, drawn as the dashboard draws it. */
function icon(name, cls = 'icon') {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  for (const [key, value] of Object.entries({viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '2',
    'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true', class: cls})) svg.setAttribute(key, value);
  for (const [tag, attrs] of ICONS[name] ?? []) {
    const part = document.createElementNS(ns, tag);
    for (const [key, value] of Object.entries(attrs)) part.setAttribute(key, value);
    svg.append(part);
  }
  return svg;
}

let ids = 0;
const newId = prefix => `${prefix}-${++ids}`;

function say(text, kind = 'info') {
  toast.textContent = text;
  toast.dataset.kind = kind;
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.hidden = true; }, 6000);
}

/** A button and, when it is off, the reason beside it (as Live gives a disabled control its reason). */
function control(label, can, onClick, {variant = 'outline', testid, reasons} = {}) {
  const reason = can.ok ? null : can.reason;
  let describedBy;
  if (reason && reasons) {
    // Numbered within the view, not by the page's counter: a render that redraws the same controls
    // keeps each control's aria-describedby pointing at the same reason.
    if (!reasons.has(reason)) reasons.set(reason, `reason-${reasons.size + 1}`);
    describedBy = reasons.get(reason);
  }
  return h('button', {type: 'button', class: `btn ${variant}`, disabled: !can.ok, 'aria-describedby': describedBy,
    'data-testid': testid, title: reason || undefined, onclick: can.ok ? onClick : undefined}, label);
}

function reasonList(reasons) {
  return [...reasons].map(([text, id]) => h('p', {class: 'reason', id, 'data-testid': 'reason'}, text));
}

function render() {
  const focused = document.activeElement?.id;
  const selection = focused && typeof document.activeElement.selectionStart === 'number'
    ? [document.activeElement.selectionStart, document.activeElement.selectionEnd] : null;
  const log = document.getElementById('log');
  const pinned = !log || log.scrollHeight - log.scrollTop - log.clientHeight < 80;
  const scrolled = log?.scrollTop;
  app.replaceChildren(open ? sessionView() : creating ? newSessionView() : home());
  const again = document.getElementById('log');
  if (again) again.scrollTop = pinned ? again.scrollHeight : scrolled;
  if (focused) {
    const element = document.getElementById(focused);
    if (element) {
      element.focus({preventScroll: true});
      if (selection && element.setSelectionRange) element.setSelectionRange(...selection);
    }
  }
}

// ── Home: pairing and the sessions ────────────────────────────────

function home() {
  const parts = [];
  if (pairing) parts.push(pairingView());
  const direct = directlyReached();
  const entries = [...devices.values()];
  const reachable = entries.some(entry => entry.status === 'online');
  // Nothing to control yet: starting something comes first (ADR 0531).
  const first = reachable && !anySession(entries);
  if (first) parts.push(newSessionCard(true));
  for (const entry of entries) parts.push(deviceView(entry), linkedViews(entry, direct));
  if (reachable && !first) parts.push(newSessionCard(false));
  if (!pairing && !devices.size) {
    parts.push(h('section', {class: 'card empty', 'data-testid': 'unpaired'},
      h('h2', {}, 'Pair this browser'),
      h('p', {}, 'On your computer, open Istaryo’s Devices page and choose Add a controller, or run ',
        h('code', {}, 'istaryo rc pair'), '. Then scan the code it shows with this phone.')));
  }
  return h('div', {class: 'stack'}, parts);
}

function pairingView() {
  const {stage, deviceName, code, error, controller} = pairing;
  if (stage === 'failed') {
    return h('section', {class: 'card', 'data-testid': 'pairing', 'data-stage': stage},
      h('h2', {}, 'Not paired'),
      h('p', {class: 'error', role: 'alert'}, error),
      h('p', {class: 'muted'}, 'Start a new pairing on your computer and scan its code again.'),
      h('button', {type: 'button', class: 'btn outline', onclick: () => { pairing = null; render(); }}, 'Close'));
  }
  if (stage === 'joining') {
    return h('section', {class: 'card', 'data-testid': 'pairing', 'data-stage': stage},
      h('h2', {}, 'Pairing'), h('p', {class: 'muted'}, `Reaching your computer through ${pairing.relay}…`));
  }
  if (stage === 'code') {
    return h('section', {class: 'card', 'data-testid': 'pairing', 'data-stage': stage},
      h('h2', {}, `Pairing with ${deviceName}`),
      h('p', {}, 'Check that your computer shows this code, then confirm there and name this browser.'),
      h('p', {class: 'code', 'data-testid': 'pairing-code', 'aria-label': `Code ${code.split('').join(' ')}`}, code),
      h('p', {class: 'muted'}, 'If the codes differ, cancel on your computer: someone else may have the QR code.'));
  }
  // Paired: the passkey, on this join only (ADR 0528).
  return h('section', {class: 'card', 'data-testid': 'pairing', 'data-stage': stage},
    h('h2', {}, `Paired with ${deviceName}`),
    h('p', {}, `This browser is “${controller.name}” there. Allow and Allow always need your passkey every time: `,
      'set it up now, on this page, within 10 minutes of pairing.'),
    pairing.busy ? h('p', {class: 'muted'}, 'Waiting for your passkey…') : null,
    error ? h('p', {class: 'error', role: 'alert'}, error) : null,
    h('div', {class: 'row'},
      h('button', {type: 'button', class: 'btn primary', disabled: !!pairing.busy, onclick: setUpPasskey,
        'data-testid': 'passkey'}, 'Set up passkey'),
      h('button', {type: 'button', class: 'btn ghost', disabled: !!pairing.busy, onclick: () => {
        pairing = null;
        say('Without a passkey this browser cannot allow prompts. Pair it again to add one.');
        render();
      }}, 'Not now')));
}

const STATUS = {connecting: 'Connecting', online: 'Online', offline: 'Not reachable', revoked: 'Revoked'};

function deviceView(entry) {
  const {record, report, status, reason} = entry;
  const name = record.deviceName || 'Your device';
  const agents = report?.agents ?? [];
  const groups = projectGroups(entry, agents);
  return h('section', {class: 'device', 'data-device': name, 'data-status': status, 'aria-label': name},
    h('header', {class: 'device-head'},
      h('span', {class: `dot ${status}`, 'aria-hidden': 'true'}),
      h('h2', {}, name),
      h('span', {class: 'muted small'}, STATUS[status] + (record.controller ? ` · as ${record.controller.name}` : ''))),
    status === 'revoked' ? h('div', {class: 'card'},
      h('p', {role: 'alert'}, reason),
      h('div', {class: 'row'}, h('button', {type: 'button', class: 'btn outline', onclick: () => forgetDevice(entry)},
        'Forget this device'))) : null,
    status === 'offline' ? h('p', {class: 'muted small', role: 'status'}, reason) : null,
    notificationControls(entry, h, ask, render, say),
    groups,
    status === 'online' && !agents.length ? h('p', {class: 'muted empty-list', 'data-testid': 'no-sessions'},
      'No session has remote control on. Turn it on in Live, ask the agent with /istaryo-rc, or run ',
      h('code', {}, 'istaryo rc on'), '.') : null,
    report?.truncated ? h('p', {class: 'muted small'}, `${report.truncated} more did not fit: open Live on ${name}.`) : null);
}

/** A device's sessions by project, those that need the person first. */
function projectGroups(entry, agents) {
  const projects = new Map();
  for (const agent of agents) {
    const project = agent.project || 'No project';
    if (!projects.has(project)) projects.set(project, []);
    projects.get(project).push(agent);
  }
  const order = {needs: 0, working: 1, idle: 2};
  return [...projects].sort(([a], [b]) => a.localeCompare(b)).map(([project, list]) => h('section',
    {class: 'project', 'data-project': project, 'aria-label': project},
    h('h3', {}, project),
    list.sort((a, b) => order[stateOf(a).key] - order[stateOf(b).key]).map(agent => sessionCard(entry, agent))));
}

// ── Devices linked with a paired one (ADR 0535) ───────────────────

const LINKED = {online: 'Online', offline: 'Not reachable', closed: 'Not open to this controller'};

/** The fingerprints of the devices this browser reaches directly now: their
 * sessions show once, under their own name. */
function directlyReached() {
  return new Set([...devices.values()].filter(entry => entry.status === 'online' && entry.record.fingerprint)
    .map(entry => entry.record.fingerprint));
}

/** A device linked with the paired `entry`, shaped as a paired one: its
 * requests go through `entry`'s join and name it in `device`. */
function linkedEntry(entry, linked) {
  const via = entry.record.deviceName || 'your device';
  const {status, reason} = linkedStatus(linked, via, entry.status === 'online');
  return {record: {...entry.record, deviceName: linked.name || 'That device'}, join: entry.join, status, reason,
    report: linked, peer: linked.fingerprint, via};
}

function linkedViews(entry, direct) {
  return linkedDevices(entry.report, direct).map(linked => linkedView(linkedEntry(entry, linked)));
}

function linkedView(view) {
  const {record, report, status, reason, via} = view;
  const name = record.deviceName;
  const agents = status === 'online' ? report.agents ?? [] : [];
  return h('section', {class: 'device linked', 'data-device': name, 'data-status': status, 'data-via': via,
    'aria-label': `${name}, through ${via}`},
  h('header', {class: 'device-head'},
    h('span', {class: `dot ${status}`, 'aria-hidden': 'true'}),
    h('h2', {}, name),
    h('span', {class: 'muted small'}, `${LINKED[status]} · through ${via}`)),
  reason ? h('p', {class: 'muted small', role: 'status', 'data-testid': 'linked-reason'}, reason) : null,
  projectGroups(view, agents),
  status === 'online' && !agents.length ? h('p', {class: 'muted empty-list'},
    `No session on ${name} has remote control on.`) : null,
  status === 'online' && report.truncated ? h('p', {class: 'muted small'},
    `${report.truncated} more did not fit: open Live on ${name}.`) : null);
}

/** The device the open session `current` runs on: the paired one, or one linked with it. */
function entryOf(current) {
  const entry = devices.get(current?.device);
  if (!entry || !current.peer) return entry;
  const linked = entry.report?.devices?.find(device => device.fingerprint === current.peer);
  return linkedEntry(entry, linked ?? {fingerprint: current.peer, name: current.peerName, online: false, agents: []});
}

function sessionCard(entry, agent) {
  const state = stateOf(agent);
  const name = agent.name || clientName(agent.client);
  const detail = state.key === 'needs'
    ? agent.activity?.question || agent.activity?.hint || agent.activity?.label
    : agent.activity?.label;
  return h('button', {type: 'button', class: `session ${state.key}`, 'data-testid': 'session', 'data-agent': agent.id,
    'data-state': state.key, onclick: () => openSession(entry, agent.id)},
    h('span', {class: 'session-head'},
      h('span', {class: `dot ${state.key}`, 'aria-hidden': 'true'}),
      h('span', {class: 'session-name'}, name),
      h('span', {class: `pill ${state.key}`}, state.label)),
    h('span', {class: 'muted small'}, [clientName(agent.client), agent.dispatched ? 'Dispatched' : null,
      agent.task?.id || null, agent.activity?.since ? ago(agent.activity.since) : null].filter(Boolean).join(' · ')),
    detail ? h('span', {class: 'session-detail'}, detail) : null);
}

// ── A new session (ADR 0531) ──────────────────────────────────────

function newSessionCard(first) {
  if (!first) {
    return h('div', {class: 'row new-session-row'},
      h('button', {type: 'button', class: 'btn outline', 'data-testid': 'new-session', onclick: openNew}, '+ New session'));
  }
  return h('section', {class: 'card start-first', 'data-testid': 'start-first'},
    h('h2', {}, 'Start a session'),
    h('p', {}, 'No session has remote control on. Start one on any of your devices that allows it, ',
      'in one of its projects or on a new idea.'),
    h('div', {class: 'row'},
      h('button', {type: 'button', class: 'btn primary', 'data-testid': 'new-session', onclick: openNew}, 'New session')));
}

function targets() {
  return startTargets([...devices.values()], directlyReached());
}

/** What `ask` takes for a start target: its paired device's join, naming the linked device. */
function viaEntry(target) {
  return target.peer ? {...target.entry, peer: target.peer, record: {...target.entry.record, deviceName: target.name}}
    : target.entry;
}

async function openNew() {
  const form = {target: null, options: null, loading: true, error: null, failed: null, busy: false,
    workspace: '', where: 'idea', project: '', idea: '', client: '', mode: '', model: '', text: ''};
  creating = form;
  history.pushState({creating: true}, '', location.href);
  render();
  window.scrollTo(0, 0);
  // Its permissions as the devices have them now, not as last read.
  await Promise.all([...devices.values()].filter(entry => entry.status === 'online').map(async entry => {
    try {
      entry.record.controller = await ask(entry, 'whoami', {});
      void store.save(entry.record);
    } catch {
      // its join's end says why
    }
  }));
  if (creating !== form) return;
  const found = targets();
  const target = found.find(one => one.ok) ?? found[0] ?? null;
  form.target = target?.key ?? null;
  form.loading = false;
  render();
  if (target?.ok) void loadOptions(target);
}

function closeNew() {
  creating = null;
  render();
}

function chooseTarget(key) {
  const form = creating;
  form.target = key;
  form.options = null;
  form.error = null;
  form.failed = null;
  const target = targets().find(one => one.key === key);
  render();
  if (target?.ok) void loadOptions(target);
}

async function loadOptions(target) {
  const form = creating;
  form.loading = true;
  render();
  try {
    const options = await ask(viaEntry(target), 'start_options', {}, START_MS);
    if (creating !== form || form.target !== target.key) return;
    form.options = options;
    if (!options.workspaces.includes(form.workspace)) form.workspace = options.workspaces[0] ?? '';
    fitChoices(form);
  } catch (error) {
    if (creating === form && form.target === target.key) form.error = error.message;
  } finally {
    if (creating === form) {
      form.loading = false;
      render();
    }
  }
}

/** Keep the project, client and mode among what the device offers now. */
function fitChoices(form) {
  const projects = (form.options?.projects ?? []).filter(p => p.workspace === form.workspace && p.available);
  if (form.where === 'project' && !projects.some(p => p.project === form.project)) form.project = projects[0]?.project ?? '';
  const offered = clientsAt(form.options, form);
  if (!offered.some(client => client.client === form.client)) form.client = offered[0]?.client ?? '';
  const modes = offered.find(client => client.client === form.client)?.modes ?? [];
  if (!modes.includes(form.mode)) form.mode = '';
}

function field(id, label, control, hint) {
  return h('div', {class: 'field'}, h('label', {for: id}, label), control,
    hint ? h('p', {class: 'muted small', id: `${id}-hint`}, hint) : null);
}

function choice(id, value, options, onchange, disabled = false) {
  return h('select', {id, class: 'input', onchange, disabled},
    options.map(option => h('option', {value: option.value, selected: option.value === value, disabled: option.disabled,
      title: option.title}, option.label)));
}

function newSessionView() {
  const form = creating;
  const found = targets();
  const target = found.find(one => one.key === form.target) ?? null;
  const {options} = form;
  const blocked = startNote(form, target);
  const offered = clientsAt(options, form);
  const modes = offered.find(client => client.client === form.client)?.modes ?? [];
  const projects = (options?.projects ?? []).filter(project => project.workspace === form.workspace);
  const picked = key => event => {
    form[key] = event.target.value;
    fitChoices(form);
    render();
  };
  // Typing keeps the field: only the note and the button follow it.
  const typed = key => event => {
    form[key] = event.target.value;
    const now = startNote(form, target);
    const note = document.getElementById('start-note');
    const button = document.getElementById('start-button');
    if (note) {
      note.textContent = now || 'Your passkey confirms the start.';
      note.className = now ? 'reason grow' : 'muted small grow';
    }
    if (button) button.disabled = !!now || form.busy;
  };

  return h('div', {class: 'session-view new-session', 'data-testid': 'new-session-form'},
    h('header', {class: 'session-bar'},
      h('button', {type: 'button', class: 'btn ghost back', onclick: () => history.back(), 'aria-label': 'Back to sessions'},
        '‹ Sessions'),
      h('div', {class: 'grow'}, h('h2', {}, 'New session'),
        h('p', {class: 'muted small'}, 'It starts with remote control on and opens here when this page may answer it.'))),
    h('form', {class: 'card start-form', 'aria-label': 'New session', onsubmit: event => {
      event.preventDefault();
      void startSession();
    }},
    field('start-device', 'Device', choice('start-device', form.target, found.map(one => ({value: one.key,
      label: one.via ? `${one.name} · through ${one.via}` : one.name, title: one.reason || undefined})),
    // Until the devices say what this controller may do now, openNew picks the
    // device: a choice made meanwhile would be replaced.
    event => chooseTarget(event.target.value), form.target === null && form.loading)),
    target && !target.ok ? h('p', {class: 'reason', 'data-testid': 'start-reason'}, target.reason) : null,
    options?.workspaces.length > 1 ? field('start-workspace', 'Workspace',
      choice('start-workspace', form.workspace, options.workspaces.map(name => ({value: name, label: name})),
        picked('workspace'))) : null,
    h('fieldset', {class: 'where'}, h('legend', {}, 'Where it works'),
      ['idea', 'project'].map(where => h('label', {class: 'radio'},
        h('input', {type: 'radio', name: 'start-where', value: where, checked: form.where === where,
          'data-testid': `start-${where}`, onchange: () => {
            form.where = where;
            fitChoices(form);
            render();
          }}),
        where === 'idea' ? 'A new idea' : 'A project'))),
    form.where === 'idea'
      ? field('start-idea', 'The idea', h('input', {id: 'start-idea', class: 'input', maxlength: 2000, value: form.idea,
        placeholder: 'A plant-watering reminder app', 'aria-describedby': 'start-idea-hint', oninput: typed('idea')}),
      options?.ideas?.reason || `A new folder in ${options?.ideas?.dir || 'its ideas folder'}` +
        `${options?.ideas?.place ? ` (in ${options.ideas.place})` : ''}, named by today’s date and the idea, made a git repository.`)
      : field('start-project', 'Project', projects.length
        ? choice('start-project', form.project, projects.map(project => ({value: project.project,
          label: project.available ? project.project : `${project.project} (${project.reason})`,
          disabled: !project.available})), picked('project'))
        : h('p', {id: 'start-project', class: 'muted small'}, options ? 'It knows no project folder in this workspace.' : '…')),
    field('start-client', 'Client', offered.length
      ? choice('start-client', form.client, offered.map(client => ({value: client.client, label: client.label})),
        picked('client'))
      : h('p', {id: 'start-client', class: 'muted small'}, options ? 'No client Istaryo hosts is installed there.' : '…')),
    modes.length ? field('start-mode', 'Mode', choice('start-mode', form.mode,
      [{value: '', label: 'Its default'}, ...modes.map(mode => ({value: mode, label: mode}))], picked('mode'))) : null,
    field('start-model', 'Model', h('input', {id: 'start-model', class: 'input', maxlength: 200, value: form.model,
      placeholder: 'Its default', oninput: typed('model')})),
    field('start-text', 'First prompt', h('textarea', {id: 'start-text', rows: 4, maxlength: 20000, value: form.text,
      placeholder: form.where === 'idea' ? 'What to do first. Empty sends the idea itself.' : 'What to do first',
      oninput: typed('text')})),
    options && target ? h('p', {class: 'muted small'},
      `${options.running} of ${options.max} hosted sessions run on ${target.name}.`) : null,
    form.failed ? h('p', {class: 'error', role: 'alert'}, form.failed) : null,
    h('div', {class: 'row'},
      h('p', {id: 'start-note', class: blocked ? 'reason grow' : 'muted small grow', 'data-testid': 'start-note',
        'aria-live': 'polite'}, blocked || 'Your passkey confirms the start.'),
      h('button', {id: 'start-button', type: 'submit', class: 'btn primary', disabled: !!blocked || form.busy,
        'data-testid': 'start'},
        form.busy ? 'Starting…' : 'Start'))));
}

/** Why the form cannot start now, or ''. */
function startNote(form, target) {
  if (!target) return 'Pair a device first.';
  if (!target.ok) return target.reason;
  if (form.loading) return `Asking ${target.name} what it can start…`;
  return form.error || startBlocked(form, form.options);
}

async function startSession() {
  const form = creating;
  const target = form && targets().find(one => one.key === form.target);
  if (!form || form.busy || !target?.ok || startBlocked(form, form.options)) return;
  form.busy = true;
  form.failed = null;
  render();
  try {
    const via = viaEntry(target);
    const request = startRequest(form);
    // A nonce of its own for each start: the device takes a signature once (ADR 0531).
    const {nonce} = await ask(via, 'start_options', {}, START_MS);
    const passkey = await signStart({credential: target.entry.record.credential, deviceHash: target.entry.record.device,
      nonce, target: target.peer ?? '', request});
    const started = await ask(via, 'start', {request, nonce, passkey}, START_MS);
    try {
      target.entry.report = await ask(target.entry, 'live', {});
    } catch {
      // the next push brings it
    }
    if (creating !== form) return;
    const shown = afterStart(target, target.entry.report);
    say(`Started on ${target.name}, ${request.idea ? `in a new folder for “${request.idea}”` : `in ${request.project}`}.` +
      (shown.note ? ` ${shown.note}` : ''));
    if (!shown.open) {
      history.back();   // to the list: popstate closes the form
      return;
    }
    creating = null;
    openSession(target.peer ? linkedEntry(target.entry, shown.linked) : target.entry, started.session.id, {replace: true});
  } catch (error) {
    const why = error.name === 'NotAllowedError' ? 'the passkey was not used' : error.message;
    if (creating === form) {
      form.busy = false;
      form.failed = `Not started: ${why}`;
      render();
    }
    say(`Not started: ${why}`, 'error');
  }
}

// ── One session ───────────────────────────────────────────────────

function agentOf(entry, id) {
  return entry?.report?.agents?.find(agent => agent.id === id) ?? null;
}

function sessionView() {
  const entry = entryOf(open);
  const agent = agentOf(entry, open.agent) ?? open.last;
  if (agentOf(entry, open.agent)) open.last = agent;
  const deviceName = entry?.record.deviceName || 'the device';
  const name = agent ? agent.name || clientName(agent.client) : 'Session';
  const can = agent && entry?.record.controller ? controls(agent, entry.record.controller, deviceName) : null;
  const gone = !agentOf(entry, open.agent);
  const offline = entry?.status !== 'online';
  const reasons = new Map();
  const blocked = offline ? {ok: false, reason: (entry?.peer && entry.reason) || `${deviceName} is not reachable now.`}
    : gone ? {ok: false, reason: 'This session is no longer open to remote control.'} : null;
  const stopCan = blocked || can?.stop || {ok: false, reason: ''};
  const state = agent ? stateOf(agent) : null;

  const header = h('header', {class: 'session-bar'},
    h('button', {type: 'button', class: 'btn ghost back', onclick: () => history.back(), 'aria-label': 'Back to sessions'},
      '‹ Sessions'),
    h('div', {class: 'grow'},
      h('h2', {}, name),
      h('p', {class: 'muted small'}, [agent && clientName(agent.client), agent?.project, deviceName,
        agent?.task ? `${agent.task.id} ${agent.task.title || ''}`.trim() : null].filter(Boolean).join(' · '))),
    state ? h('span', {class: `pill ${state.key}`, 'data-testid': 'session-state'}, state.label) : null);

  const stop = open.confirmStop && stopCan.ok && stopsTurn(agent) ? confirmTurnStop(entry, agent, name)
    : open.confirmStop && stopCan.ok
    ? h('div', {class: 'card confirm', role: 'alertdialog', 'aria-label': `Stop ${name}?`},
      h('p', {}, h('strong', {}, `Stop ${name}?`), ' This Dispatched run ends, with everything its client started. Its worktree stays',
        agent.task ? `, and ${agent.task.id} goes back to the Board.` : '.', ' ', endsWith(agent.dispatched?.children),
        'Other sessions in the same folder keep running.'),
      h('div', {class: 'row'},
        h('button', {type: 'button', class: 'btn destructive', 'data-testid': 'stop-confirm',
          onclick: () => stopRun(entry, agent)}, 'Stop run'),
        h('button', {type: 'button', class: 'btn ghost', onclick: () => { open.confirmStop = false; render(); }},
          'Keep it running')))
    : h('div', {class: 'row'},
      control(agent && stopsTurn(agent) ? 'Stop the turn' : agent?.dispatched ? 'Stop run' : 'Stop', stopCan, () => { open.confirmStop = true; render(); },
        {variant: 'outline danger', testid: 'stop', reasons}),
      stopCan.ok && stopCan.note ? h('span', {class: 'muted small'}, stopCan.note) : null);

  // The permission card or question, pinned between the conversation and the composer as in the
  // dashboard's, so it stays in view while the person scrolls.
  const asking = (title, kind, ...body) => h('section', {class: 'asks', 'aria-label': 'It asks you'},
    h('div', {class: 'asks-head'}, h('span', {class: 'asks-icon'}, icon(kind === 'question' ? 'question' : 'shield')),
      h('p', {class: 'asks-title'}, title)),
    h('div', {class: 'asks-body'}, body));
  const prompts = agent?.prompts?.length && can
    ? asking(agent.prompts[0].kind === 'question' ? 'It asks you to choose' : 'It asks your permission', agent.prompts[0].kind,
      agent.prompts.map(prompt => promptView(entry, agent, prompt, blocked ? blockAll(can, blocked) : can, reasons)))
    : agent?.state === 'needs_answer' && can
      ? asking(agent.activity?.question || agent.activity?.label || 'It waits for your answer', 'question',
        control('Answer', blocked || can.answer, () => {}, {testid: 'answer', reasons}))
      : null;

  const log = h('div', {id: 'log', class: 'log', role: 'log', 'aria-label': `Conversation with ${name}`},
    open.error ? h('p', {class: 'error', role: 'alert'}, open.error) : null,
    !open.loaded && !open.error ? h('p', {class: 'muted'}, 'Loading the conversation…') : null,
    open.loaded && !open.transcript ? h('p', {class: 'muted small'}, 'Its transcript is not found yet, so only your messages show.') : null,
    open.earlier?.more ? h('button', {type: 'button', class: 'btn ghost small center', onclick: () => loadEarlier(entry)},
      'Load earlier') : null,
    groupRows(rows(open.entries, open.messages, open.answers)).map(part => {
      const client = agent ? clientName(agent.client) : 'It';
      if (part.type === 'run') return runRow(part, client);
      return part.row.type === 'message' ? messageRow(part.row.message) : entryRow(part.row.entry, part.row.result, client);
    }));

  const messageCan = blocked || can?.message || {ok: false, reason: ''};
  const messageId = 'message';
  // The dashboard's pill composer: Enter sends, Shift+Enter adds a line. A touch keyboard has no
  // Shift+Enter, so there Enter adds a line and only Send sends; the Enter that confirms an input
  // method's word (WebKit: isComposing false, keyCode 229) never sends.
  const composer = h('form', {class: 'composer', 'aria-label': `Message ${name}`, onsubmit: event => {
    event.preventDefault();
    sendMessage(entry, agent);
  }},
  h('div', {class: 'composer-box'},
    h('label', {for: messageId, class: 'sr-only'}, `Message ${name}`),
    h('textarea', {id: messageId, rows: 1, maxlength: 8000, placeholder: `Message ${name}`, disabled: !messageCan.ok,
      'aria-describedby': 'message-note', value: draft, oninput: event => { draft = event.target.value; },
      onkeydown: event => {
        if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229
          && !matchMedia('(pointer: coarse)').matches) {
          event.preventDefault();
          sendMessage(entry, agent);
        }
      }}),
    h('div', {class: 'composer-row'},
      h('span', {class: 'grow'}),
      h('button', {type: 'submit', class: 'btn primary round', disabled: !messageCan.ok || open.sending, 'data-testid': 'send',
        'aria-label': 'Send', title: 'Send'}, icon('up', 'icon big')))),
  h('p', {id: 'message-note', class: messageCan.ok ? 'muted small note' : 'reason note', 'data-testid': 'message-note'},
    messageCan.ok ? messageCan.note : messageCan.reason));

  return h('div', {class: 'session-view', 'data-agent': open.agent},
    header, stop, log, prompts, composer, reasons.size ? h('div', {class: 'reasons'}, reasonList(reasons)) : null);
}

function blockAll(can, blocked) {
  return Object.fromEntries(Object.keys(can).map(key => [key, blocked]));
}

/** A line under a bubble or a reply: who, how far it got, when. */
function meta(...parts) {
  const shown = parts.flat().filter(Boolean);
  return shown.length ? h('p', {class: 'meta'}, shown.flatMap((part, i) => (i ? [' · ', part] : [part]))) : null;
}

/** Open while the person keeps it open: every poll draws the page again. A
 * run draws again on its toggle, to show or hide the rows kept under it. */
function remembered(key, redraw = false) {
  return {open: open.opened.has(key), ontoggle: event => {
    if (!open || event.target.open === open.opened.has(key)) return;
    if (event.target.open) open.opened.add(key);
    else open.opened.delete(key);
    if (redraw) render();
  }};
}

function diff(added, removed) {
  return added || removed ? h('span', {class: 'diff'}, added ? h('span', {class: 'added'}, `+${added}`) : null,
    added && removed ? ' ' : null, removed ? h('span', {class: 'removed'}, `−${removed}`) : null) : null;
}

/** A run of three or more tool calls folded into one row (T-macxn): how many,
 * of which kinds, the lines they changed and how many failed. It opens to every
 * row; folded, the failed rows and the newest row of a run still growing show
 * under it. */
function runRow(run, client) {
  const {count, kinds, added, removed, failed} = run.summary;
  const opened = open.opened.has(run.key);
  const row = ({entry, result}) => toolRow(entry, result, client, entry.kind);
  return [
    h('details', {class: 'tool run', 'data-testid': 'run', ...remembered(run.key, true)},
      h('summary', {id: run.key, 'aria-label': runLabel(run.summary)},
        icon('layers'),
        h('span', {class: 'tool-label run-count'}, callCount(count)),
        h('span', {class: 'run-kinds'}, kinds.map(k => ` · ${k.kind} ${k.count}`).join('')),
        diff(added, removed),
        icon('chevron', 'icon chevron'),
        failed ? h('span', {class: 'error tiny'}, `${failed} failed`) : null),
      opened ? h('div', {class: 'run-body'}, run.rows.map(row)) : null),
    opened ? [] : run.shown.map(row),
  ];
}

/** A tool call or added context: one quiet line with its icon, what it did and
 * to what, the lines it changed; it opens to its input and result. */
function toolRow(entry, result, client, kind) {
  const context = kind === 'context';
  const label = context ? (entry.origin === 'peer' ? 'A message delivered to its inbox' : 'Context its client added')
    : entry.label || entry.tool || 'Tool';
  const {added, removed} = context ? {} : diffCounts(entry.tool, entry.input);
  const state = context || entry.no_result ? null : result ? (result.error ? 'error' : 'done') : 'running';
  const body = context ? [h('pre', {}, entry.text)] : [
    entry.input ? h('p', {class: 'tool-head'}, entry.tool) : null,
    entry.input ? h('pre', {}, entry.input) : null,
    result?.text ? h('p', {class: 'tool-head'}, 'Result') : null,
    result?.text ? h('pre', {class: result.error ? 'error' : ''}, result.text) : null,
    entry.no_result ? h('p', {class: 'muted tiny'}, `${client} records no tool results.`) : null];
  return h('details', {class: 'tool', 'data-testid': 'row', 'data-kind': kind, ...remembered(entry.id)},
    h('summary', {id: `row-${entry.id}`},
      icon(context ? 'context' : toolIcon(entry.tool)),
      h('span', {class: 'tool-label'}, label),
      !context && entry.detail ? h('code', {class: 'tool-detail'}, entry.detail) : null,
      diff(added, removed),
      icon('chevron', 'icon chevron'),
      state === 'running' ? h('span', {class: 'running'}, 'running') : null,
      state === 'error' ? h('span', {class: 'error tiny'}, 'failed') : null,
      entry.at ? h('time', {class: 'tool-time'}, when(entry.at)) : null),
    h('div', {class: 'tool-body'}, body));
}

function entryRow(entry, result, client) {
  const at = entry.at ? h('time', {}, when(entry.at)) : null;
  if (entry.kind === 'prompt') {
    return h('div', {class: 'turn you', 'data-testid': 'row', 'data-kind': 'prompt'},
      h('p', {class: 'bubble'}, entry.text), meta(at));
  }
  if (entry.kind === 'reply') {
    return h('div', {class: `turn agent${entry.open ? ' writing' : ''}`, 'data-testid': 'row', 'data-kind': 'reply'},
      h('p', {class: 'text'}, entry.text), meta(at));
  }
  if (entry.kind === 'tool' || entry.kind === 'context') return toolRow(entry, result, client, entry.kind);
  if (entry.kind === 'turn') {
    const said = entry.status === 'cancelled' ? 'Turn stopped' : entry.error ? `Turn ended: ${entry.status}` : 'Turn ended';
    return h('div', {class: `divider${entry.error ? ' error' : ''}`, role: 'separator', 'aria-label': said, 'data-testid': 'row',
      'data-kind': 'turn'}, h('span', {}, said, at ? ' ' : null, at));
  }
  return h('p', {class: `notice${entry.error ? ' error' : ''}${entry.decision === 'rejected' ? ' warn' : ''}`, 'data-testid': 'row',
    'data-kind': entry.kind}, entry.text, entry.detail ? h('span', {class: 'tool-detail'}, ` ${entry.detail}`) : null,
  at ? h('span', {class: 'tool-time'}, at) : null);
}

function messageRow(message) {
  return h('div', {class: 'turn you message', 'data-testid': 'row', 'data-kind': 'message'},
    h('p', {class: 'bubble'}, message.text),
    meta('From here or the dashboard', messageState(message), h('time', {}, when(message.sent_at))));
}

function formOf(prompt) {
  if (!forms.has(prompt.id)) {
    forms.set(prompt.id, {chosen: (prompt.questions ?? []).map(() => []), typed: (prompt.questions ?? []).map(() => ''),
      denying: false, reason: '', busy: false, done: false});
  }
  return forms.get(prompt.id);
}

function promptView(entry, agent, prompt, can, reasons) {
  const form = formOf(prompt);
  const client = prompt.client ? clientName(prompt.client) : clientName(agent.client);
  if (form.done || prompt.answered) {
    return h('p', {class: 'muted small', 'data-testid': 'prompt-answered'},
      `Answered${prompt.answered_from ? ` from ${prompt.answered_from}` : ''} · waiting for ${client} to go on.`);
  }
  const choices = promptChoices(prompt, can);
  const busy = form.busy;
  const send = (answer, said) => answerPrompt(entry, agent, prompt, answer, said);
  const deny = form.denying ? h('form', {class: 'row', onsubmit: event => {
    event.preventDefault();
    send({decision: 'deny', message: form.reason.trim() || undefined}, prompt.kind === 'question' ? 'Declined' : 'Denied');
  }},
  h('label', {for: `why-${prompt.id}`, class: 'sr-only'}, 'Why (optional)'),
  h('input', {id: `why-${prompt.id}`, class: 'input grow', maxlength: 2000, value: form.reason,
    placeholder: 'Why, or what to do instead (optional)', oninput: event => { form.reason = event.target.value; }}),
  h('button', {type: 'submit', class: 'btn destructive', disabled: busy}, prompt.kind === 'question' ? 'Decline' : 'Deny'))
    : null;

  if (prompt.kind === 'question') {
    const can_ = busy ? {ok: false} : choices.question;
    const ready = (prompt.questions ?? []).every((q, i) => form.chosen[i].length > 0 || (choices.typed && form.typed[i].trim())
      || (choices.skip && q.options.length === 0));
    return h('form', {class: 'prompt', 'data-testid': 'prompt', 'data-prompt': prompt.id, 'data-kind': 'question',
      onsubmit: event => {
        event.preventDefault();
        send({decision: 'answer', answers: prompt.questions.map((_, i) => ({options: form.chosen[i],
          text: form.typed[i].trim() || undefined}))}, 'Answered');
      }},
    prompt.hosted && prompt.description ? h('p', {class: 'muted small'}, prompt.description) : null,
    (prompt.questions ?? []).map((question, i) => h('fieldset', {},
      h('legend', {}, question.header ? h('span', {class: 'muted small'}, `${question.header} `) : null, question.question,
        question.multi ? h('span', {class: 'muted small'}, ' (choose any)') : null),
      h('div', {class: 'options', role: 'group', 'aria-label': question.question},
        question.options.map((option, o) => {
          const picked = form.chosen[i].includes(o);
          return h('button', {type: 'button', class: `btn ${picked ? 'primary' : 'outline'} small`, 'aria-pressed': String(picked),
            title: option.description || undefined, disabled: !choices.question.ok || busy, onclick: () => {
              form.chosen[i] = question.multi ? (picked ? form.chosen[i].filter(x => x !== o) : [...form.chosen[i], o])
                : (picked ? [] : [o]);
              if (!question.multi) form.typed[i] = '';
              render();
            }}, option.label);
        })),
      choices.typed ? h('input', {id: `typed-${prompt.id}-${i}`, class: 'input', maxlength: 2000, value: form.typed[i],
        disabled: !choices.question.ok, 'aria-label': `Your own answer to: ${question.question}`,
        placeholder: 'Or type your own answer', oninput: event => {
          form.typed[i] = event.target.value;
          if (!question.multi && event.target.value && form.chosen[i].length) {
            form.chosen[i] = [];
            render();
          }
        }}) : null)),
    h('div', {class: 'row'},
      control('Answer', ready ? can_ : {ok: false, reason: can_.reason}, () => {
        send({decision: 'answer', answers: prompt.questions.map((_, i) => ({options: form.chosen[i],
          text: form.typed[i].trim() || undefined}))}, 'Answered');
      }, {variant: 'primary', testid: 'answer', reasons: choices.question.ok ? null : reasons}),
      choices.skip ? control('Skip', busy ? {ok: false} : choices.question, () => send({decision: 'skip'}, 'Skipped'),
        {variant: 'ghost'}) : null,
      choices.decline && !form.denying ? control('Decline', busy ? {ok: false} : can.deny,
        () => { form.denying = true; render(); }, {variant: 'ghost', reasons}) : null),
    deny);
  }

  const buttons = [];
  const offer = (choice, decision, said, variant) => {
    if (!choice) return;
    buttons.push(control(choice.label, busy ? {ok: false} : choice, () => send({decision}, said), {variant, reasons,
      testid: `answer-${decision}`}));
  };
  offer(choices.allow, 'allow', 'Allowed', 'primary');
  offer(choices.always, 'allow_always', 'Allowed always', 'outline');
  if (choices.deny && !form.denying) {
    buttons.push(control(choices.deny.label, busy ? {ok: false} : choices.deny, () => {
      if (prompt.hosted) send({decision: 'deny'}, 'Rejected');
      else {
        form.denying = true;
        render();
      }
    }, {variant: 'ghost danger', reasons, testid: 'answer-deny'}));
  }
  offer(choices.terminal, 'terminal', 'Asked in the terminal', 'outline');
  return h('div', {class: 'prompt', 'data-testid': 'prompt', 'data-prompt': prompt.id, 'data-kind': 'permission'},
    h('p', {}, h('strong', {}, prompt.tool), prompt.description ? `: ${prompt.description}` : ''),
    prompt.preview ? h('pre', {class: 'preview'}, prompt.preview) : null,
    h('div', {class: 'row wrap'}, buttons),
    (prompt.suggestions ?? []).length && !prompt.hosted && choices.always?.ok
      ? h('p', {class: 'muted tiny'}, `Allow always: ${prompt.suggestions.join('; ')}.`) : null,
    choices.allow?.ok ? h('p', {class: 'muted tiny'}, 'Allow asks for your passkey.') : null,
    deny);
}

// ── Acting on a session ───────────────────────────────────────────

async function ask(entry, op, body, timeout) {
  if (!entry?.join || entry.join.ended) throw Error(`${entry?.record.deviceName || 'The device'} is not reachable now`);
  // A session on a linked device: the paired device forwards the request (ADR 0535).
  const answer = await entry.join.request(op, entry.peer ? {...body, device: entry.peer} : body, timeout);
  if (!answer.ok) throw Error(answer.error || 'The device refused it');
  return answer.body;
}

async function answerPrompt(entry, agent, prompt, answer, said) {
  const form = formOf(prompt);
  if (form.busy) return;
  form.busy = true;
  render();
  try {
    const body = {agent: agent.id, prompt: prompt.id, answer};
    if (ALLOWING.includes(answer.decision)) {
      // Allow and Allow always: the passkey signs this prompt and this decision, every time (ADR 0528).
      body.passkey = await signApproval({credential: entry.record.credential, deviceHash: entry.record.device,
        prompt: prompt.id, decision: answer.decision});
    }
    const result = await ask(entry, 'answer', body);
    form.done = true;
    const client = prompt.client ? clientName(prompt.client) : clientName(agent.client);
    say(`${said}. ${result?.state === 'delivered' ? `${client} has it.` : `${client} takes it within a moment.`}`);
  } catch (error) {
    say(`Not answered: ${error.name === 'NotAllowedError' ? 'the passkey was not used' : error.message}`, 'error');
  } finally {
    form.busy = false;
    render();
  }
}

async function sendMessage(entry, agent) {
  if (agent && isHosted(agent)) return sendPrompt(entry, agent);
  const text = draft.trim();
  if (!text || open.sending || !agent) return;
  open.sending = true;
  render();
  try {
    const result = await ask(entry, 'message', {agent: agent.id, text});
    draft = '';
    if (result?.message) open.messages = [...open.messages, result.message];
    say('Sent as a message.');
  } catch (error) {
    say(`Not sent: ${error.message}`, 'error');
  } finally {
    if (open) open.sending = false;
    render();
  }
}

/** The sessions known to end with a run; a device on an earlier release names none, and nothing is said. */
function endsWith(children) {
  if (!children) return '';
  if (!children.length) return 'It used no sub-agent in the last 10 minutes. ';
  const names = children.map(child => [child.name || clientName(child.client), child.task && `on ${child.task}`].filter(Boolean).join(' '));
  return `Sub-agents it started end with it: ${names.join(', ')}. `;
}

async function stopRun(entry, agent) {
  open.confirmStop = false;
  render();
  const name = agent.name || clientName(agent.client);
  try {
    const result = await ask(entry, 'stop', {agent: agent.id, run: agent.dispatched.run});
    say(result?.outcome === 'already_ended' ? `Already ended: ${name}.` : `Stopped ${name}.`);
  } catch (error) {
    say(`Not stopped: ${error.message}`, 'error');
  }
}

// ── A hosted session's turns (ADR 0530) ───────────────────────────

/** The message box's text as the person's next turn: it starts one in an idle
 * session and waits for the one that runs. It shows in the conversation once
 * it goes, read from the session's record. */
async function sendPrompt(entry, agent) {
  const text = draft.trim();
  if (!text || open.sending) return;
  open.sending = true;
  render();
  try {
    const result = await ask(entry, 'prompt', {agent: agent.id, text});
    draft = '';
    say(result?.prompt?.state === 'sent' ? 'Sent as a prompt: it started a turn.'
      : 'Sent as a prompt: it goes when the current turn ends.');
  } catch (error) {
    say(`Not sent: ${error.message}`, 'error');
  } finally {
    if (open) open.sending = false;
    render();
  }
}

function confirmTurnStop(entry, agent, name) {
  return h('div', {class: 'card confirm', role: 'alertdialog', 'aria-label': `Stop ${name}'s turn?`},
    h('p', {}, h('strong', {}, `Stop ${name}'s turn?`),
      ' It stops what it is doing now and answers the requests it waits on as cancelled. The session stays open. ' +
        'Other sessions in the same folder keep running.'),
    h('div', {class: 'row'},
      h('button', {type: 'button', class: 'btn destructive', 'data-testid': 'stop-confirm',
        onclick: () => cancelTurn(entry, agent)}, 'Stop the turn'),
      h('button', {type: 'button', class: 'btn ghost', onclick: () => { open.confirmStop = false; render(); }},
        'Keep it running')));
}

async function cancelTurn(entry, agent) {
  open.confirmStop = false;
  render();
  const name = agent.name || clientName(agent.client);
  try {
    const result = await ask(entry, 'cancel', {agent: agent.id});
    say(result?.cancelled ? `Stopping ${name}'s turn.` : `${name} was not running a turn.`);
  } catch (error) {
    say(`Not stopped: ${error.message}`, 'error');
  }
}

function openSession(entry, agentId, {replace = false} = {}) {
  open = {device: entry.record.device, peer: entry.peer ?? null, peerName: entry.peer ? entry.record.deviceName : null,
    agent: agentId, entries: [], messages: [], answers: [], next: null, loaded: false,
    transcript: true, error: null, conversation: undefined, earlier: {start: 0, more: false},
    opened: new Set()};  // the tool rows and runs the person opened, kept open through each poll's render
  draft = '';
  history[replace ? 'replaceState' : 'pushState']({session: agentId}, '', location.href);
  render();
  window.scrollTo(0, 0);
  void poll(open);
}

function closeSession() {
  if (open) clearTimeout(open.timer);
  open = null;
  render();
}

async function poll(current) {
  if (open !== current) return;
  const entry = entryOf(current);
  try {
    if (entry?.join && !entry.join.ended) {
      let part = await ask(entry, 'trail', {agent: current.agent, ...(current.next === null ? {} : {after: current.next})});
      if (open !== current) return;
      if (current.next !== null && part.conversation !== current.conversation) {
        // The session went on with another conversation (Grok's /new): start over with it.
        current.next = null;
        current.entries = [];
        part = await ask(entry, 'trail', {agent: current.agent});
        if (open !== current) return;
      }
      if (current.next === null) current.earlier = {start: part.start, more: part.more_before};
      current.conversation = part.conversation;
      current.next = part.next;
      current.transcript = part.transcript;
      current.messages = part.messages ?? [];
      current.answers = merged(current.answers, part.remote_actions ?? []);
      current.entries = merged(current.entries, part.entries ?? []);
      current.loaded = true;
      current.error = null;
      render();
    }
  } catch (error) {
    if (open !== current) return;
    current.error = error.message;
    render();
  }
  if (open === current) current.timer = setTimeout(() => poll(current), POLL_MS);
}

async function loadEarlier(entry) {
  const current = open;
  try {
    const part = await ask(entry, 'trail', {agent: current.agent, before: current.earlier.start});
    if (open !== current || part.conversation !== current.conversation) return;
    const known = new Set(current.entries.map(e => e.id));
    current.entries = [...part.entries.filter(e => !known.has(e.id)), ...current.entries];
    current.earlier = {start: part.start, more: part.more_before};
    render();
  } catch (error) {
    say(`Could not load earlier: ${error.message}`, 'error');
  }
}

// ── Remote notifications ──────────────────────────────────────────

// Also covers the free text in a question or denial. No draft leaves this page.
app.addEventListener('input', () => {
  if (!open || Date.now() < open.nextTyping) return;
  open.nextTyping = Date.now() + 2000;
  void ask(devices.get(open.device), 'typing', {agent: open.agent}).catch(() => {});
});

let notification = null;

function openNotification(entry) {
  if (!notification || notification.device !== entry?.record.device || !entry.report) return;
  const agent = entry.report.agents.find(agent => agent.remote_control?.id === notification.session);
  notification = null;
  if (!agent) return say('This session is no longer open to remote control.');
  if (open?.device === entry.record.device && open.agent === agent.id) return;
  if (open) closeSession();
  openSession(entry, agent.id);
}

navigator.serviceWorker?.addEventListener('message', async event => {
  if (event.origin !== location.origin || !event.data?.session) return;
  notification = event.data;
  const entry = devices.get(notification.device);
  const join = entry?.join;
  if (!join || join.ended) return; // attach opens it on reconnection
  try {
    // The notification can arrive before the first Live update for a new session.
    entry.report = await ask(entry, 'live', {});
    openNotification(entry);
  } catch {
    // A phone's browser drops a background page's connection, so the tap
    // often finds its join ending: attach opens the session on reconnection.
    if (!join.ended) say('Could not open this session. Check the device connection.', 'error');
  }
});

// ── Devices ───────────────────────────────────────────────────────

async function connect(entry) {
  clearTimeout(entry.timer);
  if (entry.join && !entry.join.ended) return;
  entry.status = entry.status === 'online' ? 'connecting' : entry.status;
  const join = new Join({relay: entry.record.relay, device: entry.record.device, keys: entry.record.keys});
  try {
    await join.open();
  } catch (error) {
    const reason = error instanceof Ended && error.refused
      ? `${entry.record.deviceName || 'The device'} does not answer: it may be off or asleep, or this browser was revoked there. Trying again.`
      : error.message;
    if (/revoked or expired/.test(error.message)) gone(entry, error.message);
    else retry(entry, reason);
    return;
  }
  attach(entry, join);
}

/** A join that is this device's controller now: watch its sessions. */
async function attach(entry, join) {
  entry.join = join;
  entry.notifications = null;
  entry.retry = 1000;
  const {welcome} = join;
  if (welcome.controller) entry.record.controller = welcome.controller;
  if (welcome.device?.name) entry.record.deviceName = welcome.device.name;
  if (welcome.device?.fingerprint) entry.record.fingerprint = welcome.device.fingerprint;
  void store.save(entry.record);
  entry.status = 'online';
  entry.reason = '';
  join.addEventListener('push', event => {
    const message = event.detail;
    if (message.push === 'live') {
      const before = JSON.stringify([entry.report?.agents, entry.report?.devices]);
      entry.report = message.body;
      if (JSON.stringify([entry.report.agents, entry.report.devices]) !== before) render();
    }
  });
  join.addEventListener('ended', event => {
    if (entry.join !== join) return;
    entry.join = null;
    const reason = event.detail.reason;
    if (/revoked or expired/.test(reason)) gone(entry, reason);
    else if (reason !== 'closed') retry(entry, `${entry.record.deviceName} closed the connection: ${reason}. Trying again.`);
  });
  render();
  try {
    const whoami = await ask(entry, 'whoami', {});
    entry.record.controller = whoami;
    void store.save(entry.record);
    if (whoami.permissions.includes('see')) {
      entry.report = await ask(entry, 'live', {});
      openNotification(entry);
      await ask(entry, 'watch', {on: true});
      await loadNotifications(entry, ask, render);
    }
  } catch (error) {
    if (entry.join === join) say(error.message, 'error');
  }
  render();
  clearInterval(entry.whoami);
  entry.whoami = setInterval(async () => {
    if (entry.join !== join || join.ended) return clearInterval(entry.whoami);
    try {
      const whoami = await ask(entry, 'whoami', {});
      if (JSON.stringify(whoami) !== JSON.stringify(entry.record.controller)) {
        entry.record.controller = whoami;
        void store.save(entry.record);
        render();
      }
    } catch {
      // the join's own end says why
    }
  }, WHOAMI_EVERY);
}

function retry(entry, reason) {
  entry.status = 'offline';
  entry.reason = reason;
  entry.join = null;
  clearTimeout(entry.timer);
  entry.timer = setTimeout(() => connect(entry), entry.retry);
  entry.retry = Math.min(entry.retry * 2, RETRY_MAX);
  render();
}

function gone(entry, reason) {
  entry.status = 'revoked';
  entry.reason = `${entry.record.deviceName || 'The device'} says ${reason.replace(/[.:]?\s*pair it again$/i, '')}: ` +
    'pair this browser again from its Devices page to control it.';
  entry.join = null;
  clearTimeout(entry.timer);
  render();
}

async function forgetDevice(entry) {
  entry.join?.close();
  clearTimeout(entry.timer);
  clearInterval(entry.whoami);
  devices.delete(entry.record.device);
  await store.forget(entry.record.device);
  render();
}

// ── Pairing ───────────────────────────────────────────────────────

async function pair(found) {
  pairing = {stage: 'joining', relay: found.relay, device: found.device, deviceName: 'your computer'};
  render();
  // A browser keeps its key for a device: a revoked controller pairs again with it (ADR 0528).
  const existing = await store.controllerFor(found.device);
  const keys = existing?.keys ?? await newKeys();
  let join;
  try {
    let welcome;
    for (let attempt = 1; ; attempt++) {
      join = new Join({relay: found.relay, device: found.device, keys, token: found.token});
      try {
        welcome = await join.open();
        break;
      } catch (error) {
        // Refused by the relay before the device saw it: the device may not have announced this QR yet.
        if (!(error instanceof Ended && error.refused) || attempt >= PAIR_TRIES) throw error;
        await new Promise(resolve => setTimeout(resolve, PAIR_RETRY_MS));
      }
    }
    pairing.deviceName = welcome.device?.name || 'your computer';
    // The first sealed frame proves the token to the device, which then shows the code too.
    const proof = await join.request('whoami');
    if (proof.ok || !/Confirm the code/.test(proof.error || '')) throw Error(proof.error || 'The device did not take the pairing');
  } catch (error) {
    join.close();
    pairing = {...pairing, stage: 'failed', error: error instanceof Ended && error.refused
      ? 'This pairing code was used or has expired, or your computer is not reachable.' : error.message};
    render();
    return;
  }
  pairing = {...pairing, stage: 'code', code: join.code, join};
  join.addEventListener('ended', event => {
    if (pairing?.join === join && pairing.stage === 'code') {
      pairing = {...pairing, stage: 'failed', error: `Your computer ended the pairing: ${event.detail.reason}.`};
      render();
    }
  });
  join.addEventListener('push', async event => {
    if (event.detail.push !== 'paired' || pairing?.join !== join) return;
    const record = {device: found.device, deviceName: pairing.deviceName, relay: found.relay, keys, hash: join.hash,
      controller: event.detail.controller, credential: null, pairedAt: Date.now()};
    await store.save(record);
    const entry = devices.get(found.device) ?? {record, retry: 1000, status: 'connecting'};
    entry.join?.close();
    entry.record = record;
    devices.set(found.device, entry);
    pairing = {...pairing, stage: 'passkey', controller: record.controller, entry};
    void attach(entry, join);
  });
  render();
}

async function setUpPasskey() {
  const {entry, controller} = pairing;
  pairing.busy = true;
  pairing.error = null;
  render();
  try {
    const passkey = await registerPasskey({controllerHash: entry.record.hash, name: controller.name});
    await ask(entry, 'passkey', passkey);
    entry.record.credential = passkey.credential;
    entry.record.controller = {...entry.record.controller, passkey: true};
    await store.save(entry.record);
    pairing = null;
    say('Passkey ready: Allow asks for it each time.');
  } catch (error) {
    pairing.busy = false;
    pairing.error = error.name === 'NotAllowedError' ? 'The passkey was not created. Try again.' : error.message;
  }
  render();
}

// ── Start ─────────────────────────────────────────────────────────

function wantedAddress(relays) {
  const query = relays.map(relay => `r=${encodeURIComponent(relay)}`).join('&');
  return '/remote' + (query ? `?${query}` : '');
}

async function start() {
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/remote-sw.js', {scope: '/'}).catch(() => {});
  let found = null;
  if (location.hash.startsWith('#device=')) {
    notification = Object.fromEntries(new URLSearchParams(location.hash.slice(1)));
  } else if (location.hash.length > 1) {
    try {
      found = readPairing(location.hash);
    } catch (error) {
      pairing = {stage: 'failed', error: error.message};
    }
  }
  let records = [];
  try {
    records = await store.controllers();
  } catch {
    say('This browser keeps no data for this page, so it cannot stay paired: allow site data and pair again.', 'error');
  }
  const {relays, limit} = pageRelays(records, found);
  // The gateway lets the page reach only the relays its address names (its
  // Content-Security-Policy's connect-src): ask for this page with them.
  const wanted = wantedAddress(relays);
  if (location.pathname + location.search !== wanted) {
    location.replace(wanted + location.hash);
    return;
  }
  // The token stays out of the address bar and history once read.
  if (location.hash) history.replaceState(null, '', wanted);
  if (limit && found && !records.some(record => record.relay === found.relay)) {
    pairing = {stage: 'failed', error: limit};
    found = null;
  } else if (limit) {
    say(limit, 'error');
  }
  for (const record of records) {
    if (!relays.includes(record.relay)) continue;
    const entry = {record, retry: 1000, status: 'connecting'};
    devices.set(record.device, entry);
    void connect(entry);
  }
  render();
  if (found) await pair(found);
}

addEventListener('popstate', () => {
  if (open) closeSession();
  else if (creating) closeNew();
});
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'visible') return;
  for (const entry of devices.values()) {
    if (entry.status === 'offline') {
      entry.retry = 1000;
      void connect(entry);
    }
  }
});

start();
