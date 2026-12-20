// Starting a new session from the controller page (ADR 0531): which devices
// the person can start one on, and why not on the others. The device it
// would run on checks everything again: the controller's start permission
// and passkey on the paired device, and on a linked one its own grant "Let
// <paired device> start sessions here". This decides only what the page offers.
import {linkedDevices} from './remote-devices.mjs';

/** Every device a session could start on, paired ones first, each with the
 * paired `entry` its requests go through, the linked device's `peer` and
 * `ok` or the `reason` it cannot be chosen. `entries`: the paired devices. */
export function startTargets(entries, direct = new Set()) {
  const targets = [];
  for (const entry of entries) {
    const name = entry.record.deviceName || 'Your device';
    const permitted = (entry.record.controller?.permissions ?? []).includes('start');
    const lacks = `This controller may not start sessions: change its permissions on ${name}'s Devices page.`;
    const online = entry.status === 'online';
    targets.push({key: entry.record.device, entry, peer: null, name, via: null,
      ...(!online ? off(`${name} is not reachable now.`) : !permitted ? off(lacks)
        : entry.record.controller?.passkey === false ? off('This browser has no passkey, so it cannot start a session: pair it again.')
        : {ok: true, reason: ''})});
    if (!online) continue;
    for (const linked of linkedDevices(entry.report, direct)) {
      const other = linked.name || 'That device';
      targets.push({key: `${entry.record.device}/${linked.fingerprint}`, entry, peer: linked.fingerprint, name: other,
        via: name,
        ...(!permitted ? off(lacks) : !linked.online ? off(`${other} is not reachable through ${name} now.`)
          : !linked.starts ? off(`${other} doesn't let ${name} start sessions: turn on “Let ${name} start sessions here” ` +
            `on ${other}’s Devices page.`)
            : entry.record.controller?.passkey === false ? off('This browser has no passkey, so it cannot start a session: pair it again.')
              : {ok: true, reason: ''})});
    }
  }
  return targets;
}

function off(reason) {
  return {ok: false, reason};
}

/** Whether any session the page lists has remote control on: when none
 * does, the page offers New session first. */
export function anySession(entries) {
  return entries.some(entry => (entry.report?.agents ?? []).length ||
    (entry.report?.devices ?? []).some(device => (device?.agents ?? []).length));
}

/** The request the form describes, in the shape the device checks
 * (imprint/remote_start.py): a project or an idea, and the first prompt,
 * which for an idea is the idea itself when left empty. */
export function startRequest(form) {
  const idea = form.where === 'idea' ? form.idea.trim() : '';
  return {workspace: form.workspace || '', project: form.where === 'project' ? form.project || '' : '', idea,
    client: form.client || '', model: (form.model || '').trim(), mode: form.mode || '',
    text: form.text.trim() ? form.text : idea};
}

/** Why the form cannot start yet, or ''. */
export function startBlocked(form, options) {
  if (!options) return 'Choose a device first.';
  if (options.running >= options.max) {
    return `${options.running} hosted session${options.running === 1 ? ' runs' : 's run'} there already, ` +
      'the most it allows: stop one first.';
  }
  if (form.where === 'project' && !form.project) return 'Choose a project.';
  if (form.where === 'idea' && options.ideas?.reason) return options.ideas.reason;
  if (form.where === 'idea' && !form.idea.trim()) return 'Write the idea.';
  if (!form.client) return 'No client Istaryo hosts is installed there.';
  if (!startRequest(form).text.trim()) return 'Write the first prompt.';
  return '';
}

/** What the page does once a session started on `target`: open it, or, on a
 * linked device that doesn't let the paired one answer its agents, which a
 * start does not need, say where it runs and which switch shows it here.
 * `report`: the paired device's latest Live answer. */
export function afterStart(target, report) {
  if (!target.peer) return {open: true, linked: null, note: ''};
  const linked = linkedDevices(report).find(device => device.fingerprint === target.peer) ?? null;
  if (linked?.granted) return {open: true, linked, note: ''};
  return {open: false, linked, note: `It is not shown here: ${target.name} doesn't let ${target.via} answer its agents. ` +
    `Turn on “Let ${target.via} answer my agents” on ${target.name}’s Devices page to open it.`};
}

/** The clients the form offers where the session would run. */
export function clientsAt(options, form) {
  if (!options) return [];
  const project = form.where === 'project'
    ? options.projects.find(p => p.workspace === form.workspace && p.project === form.project) : null;
  const place = project ? project.place : options.ideas?.place ?? '';
  return (options.clients?.[place] ?? []).filter(client => client.available);
}
