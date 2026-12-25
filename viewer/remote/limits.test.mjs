// A-h26zc's matrix as the controller page applies it: for each client, a
// session in a terminal, hosted by Istaryo or Dispatched gets the controls
// its client can take, and each one it cannot is off with the reason.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {controls, promptChoices, stateOf, stopsTurn} from './remote-limits.mjs';

const ALL = {permissions: ['see', 'write', 'approve', 'stop'], passkey: true};
const agent = (client, extra = {}) => ({id: 'a', client, state: 'working', prompts: [], ...extra});
const summary = can => Object.fromEntries(Object.entries(can).map(([key, value]) => [key, value.ok]));

test('a terminal session gets what its client can take, by client', () => {
  const expected = {
    'claude-code': {message: true, allow: true, always: true, deny: true, question: true, answer: false, stop: false},
    codex: {message: true, allow: true, always: false, deny: true, question: false, answer: false, stop: false},
    cursor: {message: true, allow: false, always: false, deny: true, question: false, answer: false, stop: false},
    grok: {message: true, allow: false, always: false, deny: false, question: false, answer: false, stop: false},
    opencode: {message: true, allow: false, always: false, deny: false, question: false, answer: false, stop: false},
  };
  for (const [client, wanted] of Object.entries(expected)) {
    const can = controls(agent(client), ALL, 'Northgate');
    assert.deepEqual(summary(can), wanted, client);
    for (const [key, value] of Object.entries(can)) {
      if (!value.ok) assert.ok(value.reason && value.reason.length > 20, `${client} ${key} says why`);
    }
  }
  const reason = (client, key) => controls(agent(client), ALL, 'Northgate')[key].reason;
  assert.match(reason('claude-code', 'stop'), /no documented way to stop a turn/);
  assert.match(reason('codex', 'always'), /Allow always stays in Codex's terminal/);
  assert.match(reason('codex', 'question'), /Codex asks its questions in its terminal/);
  assert.match(reason('cursor', 'allow'), /Cursor takes Allow only in its terminal: Deny is the one answer/);
  assert.match(reason('grok', 'answer'), /Grok in a terminal asks in its terminal/);
  assert.match(reason('opencode', 'answer'), /OpenCode in a terminal asks in its terminal/);
  assert.match(reason('opencode', 'stop'), /OpenCode in a terminal cannot stop a turn/);
  // Each client says when a message reaches it and whether an idle one wakes.
  assert.match(controls(agent('claude-code'), ALL).message.note, /inbox.*idle session wakes/);
  for (const client of ['codex', 'cursor']) assert.match(controls(agent(client), ALL).message.note, /after its next tool call/);
  for (const client of ['grok', 'opencode']) assert.match(controls(agent(client), ALL).message.note, /next call to Istaryo/);
});

test('a hosted session takes every answer, a prompt and a stop of its turn, and a Dispatched run of any client stops', () => {
  for (const client of ['claude-code-hosted', 'codex-hosted', 'cursor-hosted', 'grok-hosted', 'opencode-hosted']) {
    const can = controls(agent(client, {hosted: true}), ALL, 'Northgate');
    assert.deepEqual(summary(can),
      {message: true, allow: true, always: true, deny: true, question: true, answer: false, stop: true}, client);
    assert.match(can.message.note, /as a prompt: it starts its next turn now, or when the current one ends/);
    assert.match(can.stop.note, /stops the running turn.*session stays open/);
    assert.equal(stopsTurn(agent(client, {hosted: true})), true);
    // An idle one runs no turn to stop; one that asks you runs one.
    assert.match(controls(agent(client, {hosted: true, state: 'idle'}), ALL).stop.reason, /No turn is running now/);
    assert.equal(controls(agent(client, {hosted: true, state: 'needs_answer'}), ALL).stop.ok, true);
  }
  assert.equal(stopsTurn(agent('claude-code')), false);
  assert.equal(stopsTurn(agent('claude-code', {dispatched: {run: 'r-1'}})), false);
  for (const client of ['claude-code', 'codex', 'cursor', 'grok', 'opencode', 'cursor-hosted']) {
    const can = controls(agent(client, {dispatched: {run: 'r-1'}, hosted: client.endsWith('-hosted')}), ALL);
    assert.equal(can.stop.ok, true, client);
  }
});

test("the controller's permissions and its passkey come first", () => {
  const seeOnly = controls(agent('claude-code', {dispatched: {run: 'r'}}), {permissions: ['see'], passkey: true}, 'Northgate');
  assert.deepEqual(summary(seeOnly),
    {message: false, allow: false, always: false, deny: false, question: false, answer: false, stop: false});
  assert.match(seeOnly.message.reason, /may not write: change its permissions on Northgate's Devices page/);
  assert.match(seeOnly.allow.reason, /may not approve/);
  assert.match(seeOnly.stop.reason, /may not stop/);
  const keyless = controls(agent('claude-code'), {...ALL, passkey: false});
  assert.equal(keyless.allow.ok, false);
  assert.match(keyless.allow.reason, /Allow needs the passkey/);
  assert.equal(keyless.deny.ok, true);
  assert.equal(keyless.question.ok, true);
  const shared = controls(agent('opencode', {served_by: 'server-1'}), ALL);
  assert.match(shared.message.reason, /a message could reach another one/);
});

test("a prompt offers its own kind's answers", () => {
  const can = controls(agent('claude-code'), ALL);
  const claude = promptChoices({kind: 'permission', suggestions: ['Bash(go test:*)']}, can);
  assert.deepEqual([claude.allow.ok, claude.always.ok, claude.deny.ok], [true, true, true]);
  assert.equal(promptChoices({kind: 'permission', suggestions: []}, can).always, null);
  const codex = promptChoices({kind: 'permission', client: 'codex'}, controls(agent('codex'), ALL));
  assert.deepEqual([codex.allow.ok, codex.always.ok, codex.deny.ok], [true, false, true]);
  const cursor = promptChoices({kind: 'permission', terminal_allow: true, client: 'cursor'}, controls(agent('cursor'), ALL));
  assert.deepEqual([cursor.allow.ok, cursor.deny.ok, cursor.terminal.ok], [false, true, true]);
  const hosted = promptChoices({kind: 'permission', hosted: 'h-1', always: 'Allow for this session',
    options: [{name: 'Allow once', kind: 'allow_once'}, {name: 'Always', kind: 'allow_always'}, {name: 'Reject', kind: 'reject_once'}]},
  controls(agent('grok-hosted', {hosted: true}), ALL));
  assert.deepEqual([hosted.allow.label, hosted.always.label, hosted.deny.label], ['Allow once', 'Allow for this session', 'Reject']);
  const question = promptChoices({kind: 'question', hosted: 'h-1'}, controls(agent('grok-hosted', {hosted: true}), ALL));
  assert.deepEqual([question.typed, question.skip, question.decline], [false, true, false]);
});

test('states read as Live groups them', () => {
  assert.equal(stateOf({state: 'needs_answer'}).label, 'Needs you');
  assert.equal(stateOf({state: 'waiting'}).label, 'Needs you');
  assert.equal(stateOf({state: 'working'}).label, 'Working');
  assert.equal(stateOf({state: 'idle'}).label, 'Idle');
});
