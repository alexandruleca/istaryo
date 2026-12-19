// The page's WebCrypto port against imprint/remote_crypto.py: the same
// hashes, ids, code, frames and passkey challenges from the same keys.
// Run from the repository root with the project's Python (PYTHON).
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {resolve} from 'node:path';
import {
  approvalChallenge, b64, keyHash, pairingHash, readHello, readPairing, registrationChallenge, relayAddress, relayId,
  session, startChallenge, unb64,
} from './remote-channel.mjs';

const python = process.env.PYTHON || 'python3';
const VECTORS = `
import base64, json, sys
sys.path.insert(0, sys.argv[1])
from imprint import remote_crypto as rc, remote_start
START = {'workspace': 'default', 'idea': 'Caf\u00e9 app', 'client': 'cursor', 'mode': 'plan', 'text': 'Sketch it \u2728'}
device, controller = rc.new_private(), rc.new_private()
device_raw, controller_raw = rc.public_raw(device), rc.public_raw(controller)
dn, cn, token = rc.new_nonce(), rc.new_nonce(), rc.new_token()
numbers = controller.private_numbers()
jwk = {'kty': 'EC', 'crv': 'P-256', 'd': rc.b64(numbers.private_value.to_bytes(32, 'big')),
       'x': rc.b64(numbers.public_numbers.x.to_bytes(32, 'big')), 'y': rc.b64(numbers.public_numbers.y.to_bytes(32, 'big'))}
mine = rc.session(device, controller_raw, device=True, device_nonce=dn, controller_nonce=cn, token=token)
theirs = rc.session(controller, device_raw, device=False, device_nonce=dn, controller_nonce=cn, token=token)
back = rc.session(controller, device_raw, device=False, device_nonce=dn, controller_nonce=cn)
hashed = rc.key_hash(controller_raw)
device_hash = rc.key_hash(device_raw)
print(json.dumps({
    'device_raw': rc.b64(device_raw), 'controller_raw': rc.b64(controller_raw), 'jwk': jwk,
    'device_nonce': rc.b64(dn), 'controller_nonce': rc.b64(cn), 'token': rc.b64(token),
    'code': mine.code, 'code_back': back.code, 'key_hash': hashed, 'device_hash': device_hash,
    'pairing_hash': rc.pairing_hash(token), 'relay_id': rc.relay_id(hashed),
    'to_controller': [rc.b64(mine.cipher.seal(b'welcome')), rc.b64(mine.cipher.seal('second \u00e9'.encode()))],
    'to_device': rc.b64(theirs.cipher.seal(b'{"id":"1","op":"whoami","body":{}}')),
    'hello': rc.b64(rc.hello(device_raw, dn)),
    'registration': rc.b64(rc.registration_challenge(hashed)),
    'approval': rc.b64(rc.approval_challenge(device_hash, 'prompt-\u00e9', 'allow_always')),
    'start': rc.b64(remote_start.challenge(device_hash, 'nonce-1', 'bbbbbbbb', remote_start.check(START))),
}))
`;

const vectors = JSON.parse(execFileSync(python, ['-P', '-c', VECTORS, resolve('.')], {encoding: 'utf8'}));

async function controllerKeys() {
  const privateKey = await crypto.subtle.importKey('jwk', vectors.jwk, {name: 'ECDH', namedCurve: 'P-256'}, false,
    ['deriveBits']);
  const publicKey = await crypto.subtle.importKey('raw', unb64(vectors.controller_raw), {name: 'ECDH', namedCurve: 'P-256'},
    true, []);
  return {privateKey, publicKey};
}

test('hashes, the relay id and the passkey challenges match remote_crypto', async () => {
  assert.equal(await keyHash(unb64(vectors.controller_raw)), vectors.key_hash);
  assert.equal(await pairingHash(unb64(vectors.token)), vectors.pairing_hash);
  assert.equal(await relayId(vectors.key_hash), vectors.relay_id);
  assert.match(await relayId(vectors.key_hash), /^[a-z2-7]{24}$/);
  assert.equal(b64(await registrationChallenge(vectors.key_hash)), vectors.registration);
  assert.equal(b64(await approvalChallenge(vectors.device_hash, 'prompt-\u00e9', 'allow_always')), vectors.approval);
  const start = {workspace: 'default', project: '', idea: 'Caf\u00e9 app', client: 'cursor', model: '', mode: 'plan',
    text: 'Sketch it \u2728'};
  assert.equal(b64(await startChallenge(vectors.device_hash, 'nonce-1', 'bbbbbbbb', start)), vectors.start);
});

test('a join derives the device code and opens and seals its frames', async () => {
  const keys = await controllerKeys();
  const hello = readHello(unb64(vectors.hello));
  assert.equal(b64(hello.key), vectors.device_raw);
  const paired = await session(keys, hello.key, hello.nonce, unb64(vectors.controller_nonce), unb64(vectors.token));
  assert.equal(paired.code, vectors.code);
  assert.match(paired.code, /^[0-9ABCDEFGHJKMNPQRSTVWXYZ]{6}$/);
  const opened = [];
  for (const frame of vectors.to_controller) opened.push(new TextDecoder().decode(await paired.cipher.open(unb64(frame))));
  assert.deepEqual(opened, ['welcome', 'second \u00e9']);
  const sealed = await paired.cipher.seal(new TextEncoder().encode('{"id":"1","op":"whoami","body":{}}'));
  assert.equal(b64(sealed), vectors.to_device);
  // A frame out of turn does not open: the counter is the nonce.
  await assert.rejects(paired.cipher.open(unb64(vectors.to_controller[0])));
  // After pairing the token leaves the secret: another code, other keys.
  const back = await session(keys, hello.key, hello.nonce, unb64(vectors.controller_nonce));
  assert.equal(back.code, vectors.code_back);
  assert.notEqual(back.code, vectors.code);
});

test('a pairing fragment is read strictly and names only a public TLS relay', () => {
  const device = vectors.device_hash, token = vectors.token;
  const good = readPairing(`#v=1&r=${encodeURIComponent('wss://Sync.Example.com:443/')}&d=${device}&t=${token}`);
  assert.equal(good.relay, 'wss://sync.example.com');
  assert.equal(good.device, device);
  assert.equal(b64(good.token), token);
  assert.equal(relayAddress('wss://sync.relay.example.com:9443'), 'wss://sync.relay.example.com:9443');
  for (const relay of ['ws://sync.example.com', 'wss://127.0.0.1:8430', 'wss://relay.local', 'https://sync.example.com',
    'wss://sync.example.com/_remote', 'wss://xn--e1a.example.com', 'wss://a.b:99999']) {
    assert.throws(() => relayAddress(relay), /relay/, relay);
    assert.throws(() => readPairing(`#v=1&r=${encodeURIComponent(relay)}&d=${device}&t=${token}`), /public name over TLS/);
  }
  for (const bad of ['', '#', `#v=2&r=wss%3A%2F%2Fa.example.com&d=${device}&t=${token}`,
    `#v=1&r=wss%3A%2F%2Fa.example.com&d=${device}`, `#v=1&v=1&r=wss%3A%2F%2Fa.example.com&d=${device}&t=${token}`,
    `#v=1&r=wss%3A%2F%2Fa.example.com&d=${device}&t=${token}&x=1`, `#v=1&r=wss%3A%2F%2Fa.example.com&d=${device}&t=AAAA`]) {
    assert.throws(() => readPairing(bad), bad);
  }
  assert.throws(() => unb64('AA=='), /base64url/);
  assert.throws(() => unb64('AB'), /base64url/);  // not the one spelling of its byte
});
