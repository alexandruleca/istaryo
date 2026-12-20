// The person's other devices on the controller page (ADR 0535): how each
// linked device shows, offline ones included, and which ones show once.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {linkedDevices, linkedStatus, pageRelays} from './remote-devices.mjs';

const NOW = 1_800_000_000;
const bedrock = {fingerprint: 'b', name: 'bedrock', online: true, granted: true, agents: [{id: 's'}], seen_at: NOW - 1};

test('the QR gets a relay slot before sorting and only a fifth distinct relay hits the limit', () => {
  const records = ['d', 'a', 'c', 'b'].map(device => ({device, relay: `wss://${device}.example`}));
  const qr = {device: 'd', relay: 'wss://z.example'};
  assert.deepEqual(pageRelays(records, qr), {
    relays: ['wss://a.example', 'wss://b.example', 'wss://c.example', qr.relay], limit: null,
  });
  const shared = pageRelays(records, {device: 'new', relay: records[0].relay});
  assert.equal(shared.limit, null);
  assert.deepEqual(shared.relays, records.map(r => r.relay).sort());
  const full = pageRelays(records, {...qr, device: 'new'});
  assert.equal(full.relays.length, 4);
  assert.ok(full.relays.includes(qr.relay));
  assert.deepEqual(full.relays, [...full.relays].sort());
  assert.match(full.limit, /at most 4 relays.*Forget/);
});

test('a refused live view is closed as soon as the paired device reports the withdrawn grant', () => {
  const refused = {...bedrock, granted: false, agents: []};
  const status = linkedStatus(refused, 'Northrend', true, NOW);
  assert.equal(status.status, 'closed');
  assert.match(status.reason, /Let Northrend answer my agents/);
  assert.doesNotMatch(status.reason, /did not answer/);
  assert.deepEqual(linkedStatus({...refused, error: 'withdrawn'}, 'Northrend', true, NOW), status);
});

test('a linked device shows its sessions only while it is online and lets the paired device answer', () => {
  assert.deepEqual(linkedStatus(bedrock, 'Northrend', true, NOW), {status: 'online', reason: ''});

  const closed = linkedStatus({...bedrock, granted: false, agents: []}, 'Northrend', true, NOW);
  assert.equal(closed.status, 'closed');
  assert.match(closed.reason, /^bedrock doesn't let Northrend answer its agents/);
  assert.match(closed.reason, /“Let Northrend answer my agents” on bedrock’s Devices page/);

  const away = linkedStatus({...bedrock, online: false, granted: false, seen_at: NOW - 7200}, 'Northrend', true, NOW);
  assert.deepEqual(away, {status: 'offline',
    reason: 'bedrock is off, asleep or not linked with Northrend now (last heard 2 h ago).'});
  assert.match(linkedStatus({...bedrock, online: false, seen_at: null}, 'Northrend', true, NOW).reason, /now\.$/);

  const failed = linkedStatus({...bedrock, error: 'bedrock did not answer in time'}, 'Northrend', true, NOW);
  assert.equal(failed.status, 'offline');
  assert.match(failed.reason, /did not answer in time$/);

  // The paired device itself is out of reach: what it said last no longer holds.
  assert.deepEqual(linkedStatus(bedrock, 'Northrend', false, NOW),
    {status: 'offline', reason: 'Reached through Northrend, which is not reachable now.'});
});

test('a device this browser reaches directly shows once, as its own', () => {
  const mac = {fingerprint: 'm', name: 'Mac', online: false, granted: false, agents: []};
  const report = {agents: [], devices: [bedrock, mac, null, {name: 'no id'}]};
  assert.deepEqual(linkedDevices(report).map(d => d.name), ['bedrock', 'Mac']);
  assert.deepEqual(linkedDevices(report, new Set(['b'])).map(d => d.name), ['Mac']);
  assert.deepEqual(linkedDevices({agents: []}), []);
  assert.deepEqual(linkedDevices(null), []);
});
