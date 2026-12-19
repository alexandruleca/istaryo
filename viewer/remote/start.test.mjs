// Starting a session from the controller page (ADR 0515): which devices it
// offers, why not the others, and the request the form sends.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {afterStart, anySession, clientsAt, startBlocked, startRequest, startTargets} from './remote-start.mjs';

const controller = permissions => ({permissions, passkey: true});
const paired = (permissions, devices = [], extra = {}) => ({status: 'online', report: {agents: [], devices},
  record: {device: 'dev-hash', deviceName: 'Northrend', controller: controller(permissions)}, ...extra});
const bedrock = {fingerprint: 'f-bedrock', name: 'bedrock', online: true, granted: true, starts: true, agents: []};
const den = {fingerprint: 'f-den', name: 'den', online: true, granted: true, starts: false, agents: []};
const mac = {fingerprint: 'f-mac', name: 'Mac', online: false, granted: false, starts: false, agents: []};

test('it offers the paired device and the linked ones that let it start sessions, and says why not the rest', () => {
  const found = startTargets([paired(['see', 'start'], [bedrock, den, mac])]);
  assert.deepEqual(found.map(t => [t.name, t.peer, t.ok]),
    [['Northrend', null, true], ['bedrock', 'f-bedrock', true], ['den', 'f-den', false], ['Mac', 'f-mac', false]]);
  assert.equal(found[2].reason, "den doesn't let Northrend start sessions: turn on “Let Northrend start sessions here” " +
    'on den’s Devices page.');
  assert.equal(found[3].reason, 'Mac is not reachable through Northrend now.');
  assert.equal(found[1].via, 'Northrend');

  const without = startTargets([paired(['see'], [bedrock])]);
  assert.deepEqual(without.map(t => t.ok), [false, false]);
  assert.match(without[0].reason, /may not start sessions: change its permissions on Northrend's Devices page/);

  const offline = startTargets([paired(['start'], [bedrock], {status: 'offline'})]);
  assert.deepEqual(offline.map(t => [t.name, t.ok, t.reason]), [['Northrend', false, 'Northrend is not reachable now.']]);
  // A device this browser reaches directly shows once, as its own paired device.
  assert.equal(startTargets([paired(['start'], [bedrock])], new Set(['f-bedrock'])).length, 1);
});

test('New session comes first only while no session has remote control on', () => {
  assert.equal(anySession([paired(['see'])]), false);
  assert.equal(anySession([paired(['see'], [{...bedrock, agents: [{id: 'a'}]}])]), true);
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
  const own = {peer: null, name: 'Northrend', via: null};
  const onBedrock = {peer: 'f-bedrock', name: 'bedrock', via: 'Northrend'};
  const onDen = {peer: 'f-den', name: 'den', via: 'Northrend'};
  const report = {agents: [], devices: [bedrock, {...den, granted: false, starts: true}]};
  assert.deepEqual(afterStart(own, report), {open: true, linked: null, note: ''});
  assert.deepEqual(afterStart(onBedrock, report), {open: true, linked: bedrock, note: ''});
  const closed = afterStart(onDen, report);
  assert.equal(closed.open, false);
  assert.equal(closed.note, "It is not shown here: den doesn't let Northrend answer its agents. " +
    'Turn on “Let Northrend answer my agents” on den’s Devices page to open it.');
  // A device the latest answer does not list is not opened on a guess.
  assert.equal(afterStart({...onDen, peer: 'f-gone'}, report).open, false);
});
