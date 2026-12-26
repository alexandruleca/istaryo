// Starting a session from the controller page (ADR 0531): which devices it
// offers, why not the others, and the request the form sends.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {afterStart, anySession, clientsAt, startBlocked, startRequest, startTargets} from './remote-start.mjs';

const controller = permissions => ({permissions, passkey: true});
const paired = (permissions, devices = [], extra = {}) => ({status: 'online', report: {agents: [], devices},
  record: {device: 'dev-hash', deviceName: 'Northgate', controller: controller(permissions)}, ...extra});
const buildbox = {fingerprint: 'f-buildbox', name: 'buildbox', online: true, granted: true, starts: true, agents: []};
const den = {fingerprint: 'f-den', name: 'den', online: true, granted: true, starts: false, agents: []};
const mac = {fingerprint: 'f-mac', name: 'Mac', online: false, granted: false, starts: false, agents: []};

test('it offers the paired device and the linked ones that let it start sessions, and says why not the rest', () => {
  const found = startTargets([paired(['see', 'start'], [buildbox, den, mac])]);
  assert.deepEqual(found.map(t => [t.name, t.peer, t.ok]),
    [['Northgate', null, true], ['buildbox', 'f-buildbox', true], ['den', 'f-den', false], ['Mac', 'f-mac', false]]);
  assert.equal(found[2].reason, "den doesn't let Northgate start sessions: turn on “Let Northgate start sessions here” " +
    'on den’s Devices page.');
  assert.equal(found[3].reason, 'Mac is not reachable through Northgate now.');
  assert.equal(found[1].via, 'Northgate');

  const without = startTargets([paired(['see'], [buildbox])]);
  assert.deepEqual(without.map(t => t.ok), [false, false]);
  assert.match(without[0].reason, /may not start sessions: change its permissions on Northgate's Devices page/);

  const offline = startTargets([paired(['start'], [buildbox], {status: 'offline'})]);
  assert.deepEqual(offline.map(t => [t.name, t.ok, t.reason]), [['Northgate', false, 'Northgate is not reachable now.']]);
  // A device this browser reaches directly shows once, as its own paired device.
  assert.equal(startTargets([paired(['start'], [buildbox])], new Set(['f-buildbox'])).length, 1);
});

test('New session comes first only while no session has remote control on', () => {
  assert.equal(anySession([paired(['see'])]), false);
  assert.equal(anySession([paired(['see'], [{...buildbox, agents: [{id: 'a'}]}])]), true);
  assert.equal(anySession([{...paired(['see']), report: {agents: [{id: 'a'}]}}]), true);
});

test('the form sends a project or an idea, and an idea is its own first prompt when none is written', () => {
  const form = {workspace: 'default', where: 'idea', idea: '  Plant app ', project: 'web', client: 'cursor', mode: 'plan',
    model: ' ', text: ''};
  assert.deepEqual(startRequest(form), {workspace: 'default', project: '', idea: 'Plant app', client: 'cursor', model: '',
    mode: 'plan', text: 'Plant app'});
  assert.deepEqual(startRequest({...form, where: 'project', text: 'Check it'}), {workspace: 'default', project: 'web',
    idea: '', client: 'cursor', model: '', mode: 'plan', text: 'Check it'});

  const options = {running: 0, max: 4, projects: [{workspace: 'default', project: 'web', place: 'Ubuntu'}],
    ideas: {place: ''}, clients: {'': [{client: 'cursor', available: true}, {client: 'codex', available: false}],
      Ubuntu: [{client: 'claude-code', available: true}]}};
  assert.deepEqual(clientsAt(options, form).map(c => c.client), ['cursor']);
  assert.deepEqual(clientsAt(options, {...form, where: 'project'}).map(c => c.client), ['claude-code']);
  assert.equal(startBlocked(form, options), '');
  assert.equal(startBlocked({...form, idea: ' '}, options), 'Write the idea.');
  assert.equal(startBlocked({...form, where: 'project', project: ''}, options), 'Choose a project.');
  assert.equal(startBlocked({...form, client: ''}, options), 'No client Istaryo hosts is installed there.');
  assert.equal(startBlocked(form, {...options, running: 4}),
    '4 hosted sessions run there already, the most it allows: stop one first.');
  assert.equal(startBlocked(form, null), 'Choose a device first.');
  // Where a hosted session cannot run, an idea says why; a project still starts.
  const refused = {...options, ideas: {dir: '', place: '', reason: 'On Windows hosted sessions run inside WSL'}};
  assert.equal(startBlocked(form, refused), 'On Windows hosted sessions run inside WSL');
  assert.equal(startBlocked({...form, where: 'project', text: 'Check it'}, refused), '');
});

test('a started session opens here only where this page may answer it', () => {
  const own = {peer: null, name: 'Northgate', via: null};
  const onBuildbox = {peer: 'f-buildbox', name: 'buildbox', via: 'Northgate'};
  const onDen = {peer: 'f-den', name: 'den', via: 'Northgate'};
  const report = {agents: [], devices: [buildbox, {...den, granted: false, starts: true}]};
  assert.deepEqual(afterStart(own, report), {open: true, linked: null, note: ''});
  assert.deepEqual(afterStart(onBuildbox, report), {open: true, linked: buildbox, note: ''});
  const closed = afterStart(onDen, report);
  assert.equal(closed.open, false);
  assert.equal(closed.note, "It is not shown here: den doesn't let Northgate answer its agents. " +
    'Turn on “Let Northgate answer my agents” on den’s Devices page to open it.');
  // A device the latest answer does not list is not opened on a guess.
  assert.equal(afterStart({...onDen, peer: 'f-gone'}, report).open, false);
});
