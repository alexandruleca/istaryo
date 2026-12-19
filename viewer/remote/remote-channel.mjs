// The controller's side of remote control (ADRs 0511, 0512) in WebCrypto:
// what imprint/remote_crypto.py derives and tests/remote_client.py does,
// for a browser. Every constant here is that module's.
//
// A join starts with one clear hello each way, the device's first. Both
// sides then derive, with HKDF over their P-256 ECDH secret (followed by
// the pairing QR's token while pairing), one AES-256-GCM key per direction
// and the 6-letter code both screens show. Every later frame is sealed as
// imprint/sync_crypto.py's Cipher seals it: the frame's number is its nonce.

const text = new TextEncoder();
export const VERSION = 1;
const KEY_LABEL = text.encode('imprint-remote-key-v1\0');
const ID_LABEL = text.encode('imprint-remote-v1\0');
const PAIR_LABEL = text.encode('imprint-remote-pair-v1\0');
const SESSION_LABEL = text.encode('imprint-remote-session-v1 ');
const REGISTER_LABEL = text.encode('imprint-remote-register-v1\0');
const APPROVE_LABEL = text.encode('imprint-remote-approve-v1\0');
const START_LABEL = text.encode('imprint-remote-start-v1\0');
/** The fields of a start request, in the order the passkey signs them (imprint/remote_start.py). */
export const START_FIELDS = ['workspace', 'project', 'idea', 'client', 'model', 'mode', 'text'];
const NONCE_BYTES = 16;
const TOKEN_BYTES = 32;
const PUBLIC_BYTES = 65;
const CODE_ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';
const BASE32 = 'abcdefghijklmnopqrstuvwxyz234567';
export const ES256 = -7;
const FRAME_LIMIT = 1 << 20;   // what the relay passes in one frame (ADR 0512)
const WAIT_MS = 10000;          // for the device's hello and welcome, as tests/remote_client.py waits

export class Ended extends Error {
  /** The device ended the join, or the relay refused it. ``refused``: no
   * device answers for the id now (it is offline, or withdrew it). */
  constructor(reason, {refused = false} = {}) {
    super(reason);
    this.refused = refused;
  }
}

// ── Bytes ─────────────────────────────────────────────────────────

export function b64(bytes) {
  let binary = '';
  for (const byte of new Uint8Array(bytes)) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

/** base64url without padding, one spelling for each value, as remote_crypto.unb64 reads it. */
export function unb64(value, size) {
  if (typeof value !== 'string' || !value || value.length > 1 << 16 || !/^[A-Za-z0-9_-]+$/.test(value)) {
    throw Error('expected base64url without padding');
  }
  let bytes;
  try {
    const binary = atob(value.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat(-value.length & 3));
    bytes = Uint8Array.from(binary, c => c.charCodeAt(0));
  } catch {
    throw Error('expected base64url without padding');
  }
  if (b64(bytes) !== value || (size !== undefined && bytes.length !== size)) {
    throw Error(size === undefined ? 'expected base64url without padding' : `expected ${size} bytes`);
  }
  return bytes;
}

function concat(...parts) {
  const out = new Uint8Array(parts.reduce((n, part) => n + part.length, 0));
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
}

async function sha256(...parts) {
  return new Uint8Array(await crypto.subtle.digest('SHA-256', concat(...parts)));
}

function random(size) {
  return crypto.getRandomValues(new Uint8Array(size));
}

// ── Keys and ids ──────────────────────────────────────────────────

/** A controller's key pair: its private half cannot leave the browser. */
export function newKeys() {
  return crypto.subtle.generateKey({name: 'ECDH', namedCurve: 'P-256'}, false, ['deriveBits']);
}

export async function publicRaw(keys) {
  return new Uint8Array(await crypto.subtle.exportKey('raw', keys.publicKey));
}

/** What the device announces for a key: the relay never sees the key. */
export async function keyHash(raw) {
  return b64(await sha256(KEY_LABEL, raw));
}

/** What the device announces while a pairing QR is valid. */
export async function pairingHash(token) {
  return b64(await sha256(PAIR_LABEL, token));
}

/** The id the relay joins a controller by (remoteID in cmd/relay_remote.go). */
export async function relayId(hash) {
  const digest = (await sha256(ID_LABEL, unb64(hash, 32))).slice(0, 15);
  let bits = 0, pending = 0, id = '';
  for (const byte of digest) {
    pending = (pending << 8) | byte;
    bits += 8;
    while (bits >= 5) id += BASE32[(pending >>> (bits -= 5)) & 31];
  }
  return id;
}

/** A relay the page may reach: ``wss://`` and a public DNS name, with an
 * optional port, as the gateway's ``remoteRelay`` admits it into the page's
 * Content-Security-Policy. Returns its canonical spelling. */
export function relayAddress(value) {
  if (typeof value !== 'string' || /[^\x21-\x7e]/.test(value)) throw Error('relay');
  const match = /^wss:\/\/([a-z0-9.-]+)(?::([1-9]\d{0,4}))?\/?$/i.exec(value);
  if (!match) throw Error('relay');
  const host = match[1].toLowerCase(), port = match[2];
  if (host.length > 226 || !/\.[a-z]{2,63}$/.test(host) ||
      /\.(localhost|local|internal|home|lan|corp|private|invalid|onion|alt|home\.arpa)$/.test(host) ||
      host.split('.').some(s => !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(s) || s.startsWith('xn--')) ||
      Number(port) > 65535) throw Error('relay');
  return 'wss://' + host + (port && port !== '443' ? ':' + port : '');
}

/** What a pairing QR's URL carries in its fragment:
 * ``#v=1&r=<relay>&d=<device key hash>&t=<token>``. */
export function readPairing(hash) {
  if (typeof hash !== 'string' || !hash.startsWith('#')) throw Error('This is not a pairing code');
  const fields = new URLSearchParams(hash.slice(1));
  const keys = [...fields.keys()];
  if (keys.length !== 4 || ['v', 'r', 'd', 't'].some(key => fields.getAll(key).length !== 1)) {
    throw Error('This is not a pairing code');
  }
  if (fields.get('v') !== String(VERSION)) throw Error('This pairing code is for another version of Istaryo');
  let relay;
  try {
    relay = relayAddress(fields.get('r'));
  } catch {
    throw Error(`This pairing names the relay ${fields.get('r').slice(0, 120)}: the controller page reaches only a relay ` +
      'with a public name over TLS (wss://)');
  }
  unb64(fields.get('d'), 32);
  return {relay, device: fields.get('d'), token: unb64(fields.get('t'), TOKEN_BYTES)};
}

// ── A join ────────────────────────────────────────────────────────

export function hello(raw, nonce) {
  return text.encode(JSON.stringify({remote: VERSION, key: b64(raw), nonce: b64(nonce)}));
}

export function readHello(frame) {
  let message;
  try {
    message = JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(frame));
  } catch {
    throw Error('the first frame is a hello');
  }
  if (!message || typeof message !== 'object' || message.remote !== VERSION) {
    throw Error(`this page speaks remote control version ${VERSION}`);
  }
  return {key: unb64(message.key, PUBLIC_BYTES), nonce: unb64(message.nonce, NONCE_BYTES)};
}

function nonceOf(counter) {
  const nonce = new Uint8Array(12);
  new DataView(nonce.buffer).setBigUint64(4, BigInt(counter));
  return nonce;
}

/** One join's frame protection: a key and a frame counter per direction.
 * Callers seal and open one frame at a time, in the order frames go. */
export class Cipher {
  constructor(sendKey, receiveKey) {
    this.sendKey = sendKey;
    this.receiveKey = receiveKey;
    this.sent = 0;
    this.received = 0;
  }

  async seal(plain) {
    const iv = nonceOf(this.sent++);
    return new Uint8Array(await crypto.subtle.encrypt({name: 'AES-GCM', iv}, this.sendKey, plain));
  }

  async open(frame) {
    const iv = nonceOf(this.received);
    const plain = new Uint8Array(await crypto.subtle.decrypt({name: 'AES-GCM', iv}, this.receiveKey, frame));
    this.received++;
    return plain;
  }
}

/** Derive a join's cipher and code, as remote_crypto.session does for the
 * controller's side. ``token`` is the QR's while pairing, else empty. */
export async function session(keys, deviceRaw, deviceNonce, controllerNonce, token = new Uint8Array()) {
  const peer = await crypto.subtle.importKey('raw', deviceRaw, {name: 'ECDH', namedCurve: 'P-256'}, false, []);
  const shared = new Uint8Array(await crypto.subtle.deriveBits({name: 'ECDH', public: peer}, keys.privateKey, 256));
  const secret = await crypto.subtle.importKey('raw', concat(shared, token), 'HKDF', false, ['deriveBits']);
  const salt = await sha256(deviceNonce, controllerNonce);
  const transcript = concat(deviceRaw, await publicRaw(keys));
  const derive = async purpose => new Uint8Array(await crypto.subtle.deriveBits(
    {name: 'HKDF', hash: 'SHA-256', salt, info: concat(SESSION_LABEL, text.encode(purpose), new Uint8Array([0]), transcript)},
    secret, 256));
  const aes = raw => crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt', 'decrypt']);
  const toDevice = await aes(await derive('controller to device'));
  const toController = await aes(await derive('device to controller'));
  return {cipher: new Cipher(toDevice, toController), code: code(await derive('pairing code'))};
}

/** Six of Crockford's base32 letters: 30 bits from the derived secret. */
function code(material) {
  const number = new DataView(material.buffer, material.byteOffset).getUint32(0) >>> 2;
  let out = '';
  for (let shift = 25; shift >= 0; shift -= 5) out += CODE_ALPHABET[(number >>> shift) & 31];
  return out;
}

// ── Passkeys ──────────────────────────────────────────────────────

/** What the controller's passkey creation signs: its own key hash. */
export function registrationChallenge(controllerHash) {
  return sha256(REGISTER_LABEL, text.encode(controllerHash));
}

/** What a passkey signs to allow one prompt on one device with one decision. */
export function approvalChallenge(deviceHash, prompt, decision) {
  const zero = new Uint8Array([0]);
  return sha256(APPROVE_LABEL, text.encode(deviceHash), zero, text.encode(prompt), zero, text.encode(decision));
}

/** What the passkey signs to start one session (ADR 0514): the paired
 * device, the nonce it gave for this start, the device that runs it ('' for
 * the paired one) and every field of the request, joined by NUL. */
export function startChallenge(deviceHash, nonce, target, request) {
  const zero = new Uint8Array([0]);
  const parts = [deviceHash, nonce, target, ...START_FIELDS.map(field => request[field] ?? '')];
  return sha256(START_LABEL, ...parts.flatMap((part, i) => i ? [zero, text.encode(part)] : [text.encode(part)]));
}

/** A passkey assertion over one start, as the device's ``start`` takes it. */
export async function signStart({credential, deviceHash, nonce, target = '', request,
                                 credentials = navigator.credentials, rpId = location.hostname}) {
  const assertion = await credentials.get({publicKey: {
    challenge: await startChallenge(deviceHash, nonce, target, request),
    rpId, allowCredentials: [{type: 'public-key', id: unb64(credential)}],
    userVerification: 'required', timeout: 120000,
  }});
  return {credential: b64(assertion.rawId), authenticator_data: b64(assertion.response.authenticatorData),
    client_data: b64(assertion.response.clientDataJSON), signature: b64(assertion.response.signature)};
}

/** Create the controller's passkey for this page's origin, with user
 * verification, and return it as the device's ``passkey`` request takes it. */
export async function registerPasskey({controllerHash, name, credentials = navigator.credentials, rpId = location.hostname}) {
  const credential = await credentials.create({publicKey: {
    rp: {id: rpId, name: 'Istaryo remote control'},
    user: {id: random(16), name, displayName: name},
    challenge: await registrationChallenge(controllerHash),
    pubKeyCredParams: [{type: 'public-key', alg: ES256}],
    authenticatorSelection: {userVerification: 'required', residentKey: 'preferred'},
    attestation: 'none',
    timeout: 120000,
  }});
  return {credential: b64(credential.rawId), algorithm: ES256,
    client_data: b64(credential.response.clientDataJSON),
    attestation_object: b64(credential.response.attestationObject)};
}

/** A passkey assertion over one prompt's decision, as the device's
 * ``answer`` takes it for Allow and Allow always. */
export async function signApproval({credential, deviceHash, prompt, decision, credentials = navigator.credentials,
                                    rpId = location.hostname}) {
  const assertion = await credentials.get({publicKey: {
    challenge: await approvalChallenge(deviceHash, prompt, decision),
    rpId, allowCredentials: [{type: 'public-key', id: unb64(credential)}],
    userVerification: 'required', timeout: 120000,
  }});
  return {credential: b64(assertion.rawId), authenticator_data: b64(assertion.response.authenticatorData),
    client_data: b64(assertion.response.clientDataJSON), signature: b64(assertion.response.signature)};
}

// ── Talking to the device ─────────────────────────────────────────

/** One join with a device through its relay: pairing by a QR's token, or
 * coming back as its controller. Emits ``push`` (a sealed push the device
 * sent) and ``ended`` (with ``detail.reason``) events. */
export class Join extends EventTarget {
  constructor({relay, device, keys, token = null, WebSocketType = globalThis.WebSocket}) {
    super();
    this.relay = relay;
    this.device = device;
    this.keys = keys;
    this.token = token;
    this.WebSocketType = WebSocketType;
    this.code = null;
    this.welcome = null;
    this.ended = null;
    this.asked = 0;
    this.answers = new Map();
    this.sending = Promise.resolve();
    this.receiving = Promise.resolve();
  }

  /** Join and read the welcome; throws ``Ended`` when the relay refuses or the device says no. */
  async open() {
    const raw = await publicRaw(this.keys);
    this.hash = await keyHash(raw);
    const joinBy = this.token ? await pairingHash(this.token) : this.hash;
    const ws = new this.WebSocketType(`${this.relay}/_remote/${await relayId(joinBy)}`);
    ws.binaryType = 'arraybuffer';
    this.ws = ws;
    const frames = [];
    let wake = null, closed = null, opened = false;
    ws.onopen = () => { opened = true; };
    ws.onmessage = event => {
      frames.push(new Uint8Array(event.data));
      wake?.();
    };
    ws.onclose = event => {
      closed = event;
      wake?.();
    };
    const next = async () => {
      const deadline = Date.now() + WAIT_MS;
      while (!frames.length) {
        if (closed) throw new Ended(opened ? 'The device closed the join' : 'refused', {refused: !opened});
        if (Date.now() > deadline) throw new Ended('The device did not answer in time');
        await new Promise(resolve => {
          wake = resolve;
          setTimeout(resolve, 250);
        });
        wake = null;
      }
      return frames.shift();
    };
    try {
      const {key, nonce: deviceNonce} = readHello(await next());
      if (await keyHash(key) !== this.device) throw new Ended('That is not the device this pairing names');
      const nonce = random(NONCE_BYTES);
      ws.send(hello(raw, nonce));
      const joined = await session(this.keys, key, deviceNonce, nonce, this.token || new Uint8Array());
      this.cipher = joined.cipher;
      this.code = joined.code;
      const welcome = JSON.parse(new TextDecoder().decode(await this.cipher.open(await next())));
      if (welcome.push === 'ended') throw new Ended(String(welcome.reason || 'The device ended the join'));
      this.welcome = welcome;
    } catch (error) {
      this.ended = error.message;
      ws.onmessage = ws.onclose = null;
      ws.close();
      if (error instanceof Ended) throw error;
      throw new Ended(`The join did not open: ${error.message}`);
    }
    ws.onmessage = event => {
      const frame = new Uint8Array(event.data);
      this.receiving = this.receiving.then(() => this.received(frame));
    };
    ws.onclose = () => { this.receiving = this.receiving.then(() => this.finish('The connection ended')); };
    for (const frame of frames) this.receiving = this.receiving.then(() => this.received(frame));
    return this.welcome;
  }

  async received(frame) {
    if (this.ended) return;
    let message;
    try {
      message = JSON.parse(new TextDecoder().decode(await this.cipher.open(frame)));
    } catch {
      this.finish('A frame from the device did not open');
      this.ws.close();
      return;
    }
    if (message && typeof message.push === 'string') {
      if (message.push === 'ended') {
        this.finish(String(message.reason || 'The device ended the join'));
        return;
      }
      this.dispatchEvent(new CustomEvent('push', {detail: message}));
    } else if (message && this.answers.has(message.id)) {
      const waiting = this.answers.get(message.id);
      this.answers.delete(message.id);
      waiting.resolve(message);
    }
  }

  finish(reason) {
    if (this.ended) return;
    this.ended = reason;
    for (const waiting of this.answers.values()) waiting.reject(new Ended(reason));
    this.answers.clear();
    this.dispatchEvent(new CustomEvent('ended', {detail: {reason}}));
  }

  /** The device's answer: ``{ok: true, body}`` or ``{ok: false, error}``. */
  request(op, body = {}, timeout = 30000) {
    if (this.ended) return Promise.reject(new Ended(this.ended));
    const id = String(++this.asked);
    const answer = new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.answers.delete(id);
        reject(new Ended('The device did not answer in time'));
      }, timeout);
      this.answers.set(id, {
        resolve: value => { clearTimeout(timer); resolve(value); },
        reject: error => { clearTimeout(timer); reject(error); },
      });
    });
    const plain = text.encode(JSON.stringify({id, op, body}));
    // One frame at a time, so the frame counter and the socket stay in step.
    this.sending = this.sending.then(async () => {
      if (this.ended) return;
      const frame = await this.cipher.seal(plain);
      if (frame.length > FRAME_LIMIT) throw Error('That request is too large to send');
      this.ws.send(frame);
    }).catch(error => this.answers.get(id)?.reject(error));
    return answer;
  }

  close() {
    this.finish('closed');
    this.ws?.close();
  }
}
