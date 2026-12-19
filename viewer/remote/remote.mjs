// The controller page (ADR 0512): pairs this browser with a device by the
// QR's fragment, then lists the device's sessions whose remote-control
// switch is on and lets the person read, write to, answer and stop them,
// on that device and on the devices linked with it (ADR 0519).
// Everything goes sealed through the relay's /_remote (ADR 0513); the
// device checks every request, and this page only decides what it offers.
import {Ended, Join, newKeys, readPairing, registerPasskey, signApproval} from './remote-channel.mjs';
import * as store from './remote-store.mjs';
import {clientName, controls, isHosted, promptChoices, stateOf, stopsTurn} from './remote-limits.mjs';
import {ago, merged, messageState, rows, when} from './remote-conversation.mjs';
import {loadNotifications, notificationControls} from './remote-push.mjs';
import {linkedDevices, linkedStatus, pageRelays} from './remote-devices.mjs';

const POLL_MS = 2500;        // as Live's conversation panel polls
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
    if (!reasons.has(reason)) reasons.set(reason, newId('reason'));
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
  app.replaceChildren(open ? sessionView() : home());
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
  for (const entry of devices.values()) parts.push(deviceView(entry), linkedViews(entry, direct));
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
  // Paired: the passkey, on this join only (ADR 0512).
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

// ── Devices linked with a paired one (ADR 0519) ───────────────────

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
      h('p', {}, h('strong', {}, `Stop ${name}?`), ' The Dispatcher stops this session and keeps its worktree',
        agent.task ? `; ${agent.task.id} goes back to the Board.` : '.'),
      h('div', {class: 'row'},
        h('button', {type: 'button', class: 'btn destructive', 'data-testid': 'stop-confirm',
          onclick: () => stopRun(entry, agent)}, 'Stop'),
        h('button', {type: 'button', class: 'btn ghost', onclick: () => { open.confirmStop = false; render(); }},
          'Keep it running')))
    : h('div', {class: 'row'},
      control('Stop', stopCan, () => { open.confirmStop = true; render(); },
        {variant: 'outline danger', testid: 'stop', reasons}),
      stopCan.ok && stopCan.note ? h('span', {class: 'muted small'}, stopCan.note) : null);

  const log = h('div', {id: 'log', class: 'log', role: 'log', 'aria-label': `Conversation with ${name}`},
    open.error ? h('p', {class: 'error', role: 'alert'}, open.error) : null,
    !open.loaded && !open.error ? h('p', {class: 'muted'}, 'Loading the conversation…') : null,
    open.loaded && !open.transcript ? h('p', {class: 'muted small'}, 'Its transcript is not found yet, so only your messages show.') : null,
    open.earlier?.more ? h('button', {type: 'button', class: 'btn ghost small center', onclick: () => loadEarlier(entry)},
      'Load earlier') : null,
    rows(open.entries, open.messages, open.answers).map(row => row.type === 'message'
      ? messageRow(row.message) : entryRow(row.entry, row.result, agent ? clientName(agent.client) : 'It')));

  const prompts = agent?.prompts?.length && can ? h('section', {class: 'asks', 'aria-label': 'It asks you'},
    h('p', {class: 'asks-title'}, agent.prompts[0].kind === 'question' ? 'It asks you to choose' : 'It asks your permission'),
    agent.prompts.map(prompt => promptView(entry, agent, prompt, blocked ? blockAll(can, blocked) : can, reasons)))
    : agent?.state === 'needs_answer' && can ? h('section', {class: 'asks', 'aria-label': 'It asks you'},
      h('p', {class: 'asks-title'}, agent.activity?.question || agent.activity?.label || 'It waits for your answer'),
      control('Answer', blocked || can.answer, () => {}, {testid: 'answer', reasons})) : null;

  const messageCan = blocked || can?.message || {ok: false, reason: ''};
  const messageId = 'message';
  const composer = h('form', {class: 'composer', 'aria-label': `Message ${name}`, onsubmit: event => {
    event.preventDefault();
    sendMessage(entry, agent);
  }},
  h('label', {for: messageId, class: 'sr-only'}, `Message ${name}`),
  h('textarea', {id: messageId, rows: 2, maxlength: 8000, placeholder: `Message ${name}`, disabled: !messageCan.ok,
    'aria-describedby': 'message-note', value: draft, oninput: event => { draft = event.target.value; },
    onkeydown: event => {
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        sendMessage(entry, agent);
      }
    }}),
  h('div', {class: 'row'},
    h('p', {id: 'message-note', class: messageCan.ok ? 'muted small grow' : 'reason grow', 'data-testid': 'message-note'},
      messageCan.ok ? messageCan.note : messageCan.reason),
    h('button', {type: 'submit', class: 'btn primary', disabled: !messageCan.ok || open.sending, 'data-testid': 'send'},
      'Send')));

  return h('div', {class: 'session-view', 'data-agent': open.agent},
    header, stop, log, prompts, composer, reasons.size ? h('div', {class: 'reasons'}, reasonList(reasons)) : null);
}

function blockAll(can, blocked) {
  return Object.fromEntries(Object.keys(can).map(key => [key, blocked]));
}

function entryRow(entry, result, client) {
  const at = entry.at ? h('time', {class: 'muted tiny'}, when(entry.at)) : null;
  if (entry.kind === 'prompt') {
    return h('div', {class: 'bubble you', 'data-testid': 'row', 'data-kind': 'prompt'},
      h('p', {class: 'who'}, 'You', at), h('p', {class: 'text'}, entry.text));
  }
  if (entry.kind === 'reply') {
    return h('div', {class: 'bubble agent', 'data-testid': 'row', 'data-kind': 'reply'},
      h('p', {class: 'who'}, client, at), h('p', {class: 'text'}, entry.text));
  }
  if (entry.kind === 'tool') {
    return h('details', {class: 'tool', 'data-testid': 'row', 'data-kind': 'tool'},
      h('summary', {}, h('span', {class: 'tool-label'}, entry.label || entry.tool || 'Tool'),
        entry.detail ? h('span', {class: 'tool-detail'}, entry.detail) : null),
      entry.input ? h('pre', {}, entry.input) : null,
      result?.text ? h('pre', {class: result.error ? 'error' : ''}, result.text) : null);
  }
  if (entry.kind === 'context') {
    return h('p', {class: 'context', 'data-testid': 'row', 'data-kind': 'context'}, entry.text);
  }
  return h('p', {class: `notice${entry.error ? ' error' : ''}`, 'data-testid': 'row', 'data-kind': entry.kind},
    entry.text, entry.detail ? h('span', {class: 'tool-detail'}, ` ${entry.detail}`) : null, at);
}

function messageRow(message) {
  return h('div', {class: 'bubble you message', 'data-testid': 'row', 'data-kind': 'message'},
    h('p', {class: 'who'}, 'You, from here or the dashboard', h('time', {class: 'muted tiny'}, when(message.sent_at))),
    h('p', {class: 'text'}, message.text),
    h('p', {class: 'muted tiny'}, messageState(message)));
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

async function ask(entry, op, body) {
  if (!entry?.join || entry.join.ended) throw Error(`${entry?.record.deviceName || 'The device'} is not reachable now`);
  // A session on a linked device: the paired device forwards the request (ADR 0519).
  const answer = await entry.join.request(op, entry.peer ? {...body, device: entry.peer} : body);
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
      // Allow and Allow always: the passkey signs this prompt and this decision, every time (ADR 0512).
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

async function stopRun(entry, agent) {
  open.confirmStop = false;
  render();
  const name = agent.name || clientName(agent.client);
  try {
    await ask(entry, 'stop', {agent: agent.id, run: agent.dispatched.run});
    say(`Stopping ${name}.`);
  } catch (error) {
    say(`Not stopped: ${error.message}`, 'error');
  }
}

// ── A hosted session's turns (ADR 0514) ───────────────────────────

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
      ' It stops what it is doing now and answers the requests it waits on as cancelled. The session stays open.'),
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

function openSession(entry, agentId) {
  open = {device: entry.record.device, peer: entry.peer ?? null, peerName: entry.peer ? entry.record.deviceName : null,
    agent: agentId, entries: [], messages: [], answers: [], next: null, loaded: false,
    transcript: true, error: null, conversation: undefined, earlier: {start: 0, more: false}};
  draft = '';
  history.pushState({session: agentId}, '', location.href);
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
  // A browser keeps its key for a device: a revoked controller pairs again with it (ADR 0512).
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

addEventListener('popstate', () => { if (open) closeSession(); });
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
