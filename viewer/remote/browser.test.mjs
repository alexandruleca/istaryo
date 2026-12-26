// The controller page end to end (ADR 0528): the relay built from this
// checkout, the device's remote host (viewer/remote/testdata/device.py) and
// the page from the viewer release, in Chromium at phone size with a
// virtual WebAuthn authenticator. Run from the repository root after
// `python3 scripts/viewer-dist.py --release <name>` and `go build -o build/ .`:
//
//   node --test viewer/remote/browser.test.mjs
//
// RELAY names another relay binary, PYTHON the Python with Istaryo's
// dependencies, PLAYWRIGHT_PATH playwright-core, CHROMIUM a browser binary.
// REMOTE_SCREENSHOTS names a folder to keep the look test's screenshots in.
// The only TLS trust exception is the throwaway proxy's exact public key.
import assert from 'node:assert/strict';
import {after, before, test} from 'node:test';
import {createHash, X509Certificate} from 'node:crypto';
import {execFileSync, spawn} from 'node:child_process';
import {once} from 'node:events';
import {existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync} from 'node:fs';
import {createServer} from 'node:https';
import {connect, createServer as createTcpServer} from 'node:net';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import {createInterface} from 'node:readline';
import {pathToFileURL} from 'node:url';

const ROOT = resolve(import.meta.dirname, '../..');
const SCALE = Number(process.env.IMPRINT_TEST_TIME_SCALE) || (process.env.CI ? 3 : 1);
const VIEWER = 'viewer.example.com';
const RELAY_NAME = 'sync.relay.example.com';
const NAME = 'Sam phone';
const LABEL = `${NAME} (remote control)`;
const QUESTION = 'Which relay should the test use?';
const {chromium} = createRequire(import.meta.url)(
  resolve(ROOT, process.env.PLAYWRIGHT_PATH || 'imprint/ui/node_modules/playwright-core'));

const children = [];
const reached = [];   // what reached the TLS proxy for the relay: only /_remote/ joins
const tunnels = [];   // each join's connection through the proxy, to cut one as a phone's browser would
let dir, server, browser, context, page, cdp, authenticator, device, port, origin, relay, gateway;

// ── Helpers ───────────────────────────────────────────────────────

function freePort() {
  return new Promise((done, fail) => {
    const probe = createTcpServer().once('error', fail).listen(0, '127.0.0.1', () => {
      const {port: found} = probe.address();
      probe.close(() => done(found));
    });
  });
}

async function until(check, what, timeout = 20000) {
  const end = Date.now() + timeout * SCALE;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw Error(`${what} did not happen in time`);
    await new Promise(done => setTimeout(done, 100));
  }
}

/** The device side, one JSON line per command and per answer. */
class Device {
  constructor(proc) {
    this.proc = proc;
    this.lines = createInterface({input: proc.stdout})[Symbol.asyncIterator]();
    this.queue = Promise.resolve();
  }

  async ready() {
    const {value, done} = await this.lines.next();
    if (done) throw Error('the device harness ended before it was ready');
    return JSON.parse(value);
  }

  call(op, fields = {}) {
    const answer = this.queue.then(async () => {
      this.proc.stdin.write(JSON.stringify({op, ...fields}) + '\n');
      const {value, done} = await this.lines.next();
      if (done) throw Error(`the device harness ended during ${op}`);
      const reply = JSON.parse(value);
      if (!reply.ok) throw Error(`device ${op}: ${reply.error}`);
      return reply.body;
    });
    this.queue = answer.catch(() => {});
    return answer;
  }
}

/** The release in dist/viewer must carry the page as it is in this checkout. */
function checkRelease(found) {
  const files = found.releases[found.current].files;
  for (const name of ['remote.mjs', 'remote-channel.mjs', 'remote-limits.mjs', 'remote-conversation.mjs',
    'remote-devices.mjs', 'remote-start.mjs', 'remote-store.mjs', 'remote-push.mjs', 'remote.css', 'remote-sw.js',
    'remote.webmanifest']) {
    const here = createHash('sha256').update(readFileSync(join(ROOT, 'viewer/remote', name))).digest('hex');
    assert.equal(files[name]?.sha256, here,
      `dist/viewer is older than viewer/remote/${name}: run python3 scripts/viewer-dist.py --release <name> first`);
  }
  assert.ok(readFileSync(join(ROOT, 'dist/viewer/gateway.mjs'), 'utf8').endsWith(
    readFileSync(join(ROOT, 'viewer/gateway.mjs'), 'utf8')), 'dist/viewer/gateway.mjs is older than viewer/gateway.mjs');
}

const session = text => page.locator('[data-testid=session]', {hasText: text});
const toastSays = text => page.locator('#toast:not([hidden])', {hasText: text}).waitFor({timeout: 15000 * SCALE});
const reasons = async () => (await page.locator('[data-testid=reason]').allTextContents()).map(s => s.trim());

async function openCard(text) {
  if (await page.locator('.session-view').count()) await back();
  await session(text).click();
  await page.locator('.session-view').waitFor();
}

async function back() {
  await page.getByRole('button', {name: 'Back to sessions'}).click();
  await page.locator('[data-testid=session]').first().waitFor();
}

async function credentials() {
  return (await cdp.send('WebAuthn.getCredentials', {authenticatorId: authenticator})).credentials;
}

async function newPage() {
  const tab = await context.newPage();
  tab.errors = [];
  tab.on('pageerror', error => tab.errors.push(error.message));
  return tab;
}

/** A virtual authenticator for `page`, holding `saved` credentials: one
 * belongs to the page it was added on, so a new page needs its own. */
async function attachAuthenticator(saved = []) {
  cdp = await context.newCDPSession(page);
  await cdp.send('WebAuthn.enable', {enableUI: false});
  ({authenticatorId: authenticator} = await cdp.send('WebAuthn.addVirtualAuthenticator', {options: {
    protocol: 'ctap2', transport: 'internal', hasResidentKey: true, hasUserVerification: true, isUserVerified: true,
    automaticPresenceSimulation: true}}));
  for (const credential of saved) await cdp.send('WebAuthn.addCredential', {authenticatorId: authenticator, credential});
}

// ── Setup ─────────────────────────────────────────────────────────

before(async () => {
  assert.ok(existsSync(join(ROOT, 'dist/viewer/gateway.mjs')),
    'Build the viewer release first: python3 scripts/viewer-dist.py --release <name>');
  gateway = await import(pathToFileURL(join(ROOT, 'dist/viewer/gateway.mjs')));
  checkRelease(gateway);
  dir = mkdtempSync(join(tmpdir(), 'remote-page-'));
  port = Number(process.env.LOCAL_HTTPS_PORT) || await freePort();
  const relayPort = await freePort();
  const suffix = `${VIEWER}:${port}`;
  origin = `https://remote.${suffix}`;
  relay = `wss://${RELAY_NAME}:${port}`;

  const binary = process.env.RELAY || join(ROOT, 'build/imprint');
  assert.ok(existsSync(binary), `No relay at ${binary}: run go build -o build/ . or set RELAY`);
  const relayProc = spawn(binary, ['relay', '--port', String(relayPort)], {stdio: ['ignore', 'ignore', 'inherit']});
  children.push(relayProc);
  await until(() => fetch(`http://127.0.0.1:${relayPort}/health`).then(r => r.ok, () => false), 'the relay starting');

  const proc = spawn(process.env.PYTHON || 'python3',
    ['-P', join(ROOT, 'viewer/remote/testdata/device.py'), String(relayPort), relay, suffix],
    {cwd: ROOT, stdio: ['pipe', 'pipe', 'inherit']});
  children.push(proc);
  device = new Device(proc);
  await device.ready();

  execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-keyout', join(dir, 'key'), '-out', join(dir, 'cert'),
    '-nodes', '-days', '1', '-subj', `/CN=remote.${VIEWER}`], {stdio: 'ignore'});
  const cert = readFileSync(join(dir, 'cert'));
  const pin = createHash('sha256').update(new X509Certificate(cert).publicKey.export({format: 'der', type: 'spki'}))
    .digest('base64');
  const env = {VIEWER_HOST: suffix, BUCKET_ORIGIN: 'https://test.nbg1.your-objectstorage.com'};
  server = createServer({cert, key: readFileSync(join(dir, 'key'))}, async (req, res) => {
    if (req.headers.host !== `remote.${suffix}`) {
      reached.push(`${req.headers.host}${req.url}`);
      res.writeHead(404).end();
      return;
    }
    const result = await gateway.serve(new Request(`https://${req.headers.host}${req.url}`), env, async request => {
      const file = new URL(request.url).pathname;
      const [, , release, name] = file.split('/');
      return new Response(readFileSync(join(ROOT, 'dist/viewer', file)),
        {headers: {'Content-Type': gateway.releases[release].files[name].mime}});
    });
    res.writeHead(result.status, Object.fromEntries(result.headers));
    res.end(Buffer.from(await result.arrayBuffer()));
  });
  server.on('upgrade', (req, socket, head) => {
    reached.push(`${req.headers.host}${req.url}`);
    if (req.headers.host !== `${RELAY_NAME}:${port}`) {
      socket.destroy();
      return;
    }
    const upstream = connect(relayPort, '127.0.0.1', () => {
      upstream.write(`GET ${req.url} HTTP/1.1\r\n` +
        Object.entries(req.headers).map(([key, value]) => `${key}: ${value}`).join('\r\n') + '\r\n\r\n');
      upstream.write(head);
      upstream.pipe(socket);
      socket.pipe(upstream);
    });
    tunnels.push({socket, upstream});
    socket.on('error', () => upstream.destroy());
    upstream.on('error', () => socket.destroy());
  });
  server.listen(port, '127.0.0.1');
  await once(server, 'listening');

  browser = await chromium.launch({executablePath: process.env.CHROMIUM,
    args: ['--no-proxy-server', `--ignore-certificate-errors-spki-list=${pin}`,
      `--host-resolver-rules=MAP remote.${VIEWER} 127.0.0.1, MAP ${RELAY_NAME} 127.0.0.1, MAP * ~NOTFOUND`]});
  context = await browser.newContext({viewport: {width: 390, height: 844}, deviceScaleFactor: 3, isMobile: true,
    hasTouch: true, colorScheme: 'light'});
  page = await newPage();
  await attachAuthenticator();
});

after(async () => {
  await browser?.close();
  if (device) {
    device.proc.stdin.end(JSON.stringify({op: 'quit'}) + '\n');
    let timer;
    await Promise.race([once(device.proc, 'exit'), new Promise(done => { timer = setTimeout(done, 15000); })]);
    clearTimeout(timer);
  }
  server?.close();
  server?.closeAllConnections();
  for (const child of children) if (child.exitCode === null) child.kill();
  if (dir) rmSync(dir, {recursive: true, force: true});
});

// ── The tests, in order: each goes on from the one before ─────────

test('it pairs over the relay, keeps non-extractable keys, registers a passkey and installs', async () => {
  const paired = await device.call('pair');
  assert.ok(paired.url.startsWith(`${origin}/remote#v=1&`), paired.url);
  const documents = [];
  page.on('response', response => {
    if (response.request().resourceType() === 'document') documents.push(response);
  });
  await page.goto(paired.url);
  await page.locator('[data-testid=pairing][data-stage=code]').waitFor({timeout: 20000 * SCALE});

  // The page asked for itself with its relay, and the token left the address bar.
  const wanted = `${origin}/remote?r=${encodeURIComponent(relay)}`;
  assert.equal(page.url(), wanted);
  const shown = documents.find(response => response.url() === wanted);
  const policy = shown.headers()['content-security-policy'];
  assert.match(policy, new RegExp(`connect-src ${relay.replace(/[.]/g, '\\.')}/_remote/;`));
  assert.ok(!/connect-src[^;]*('self'|\*|https:)/.test(policy), policy);

  const code = (await page.getByTestId('pairing-code').textContent()).trim();
  assert.match(code, /^[0-9A-HJKMNP-TV-Z]{6}$/);
  const pairing = await device.call('pairing', {id: paired.pairing});
  assert.equal(pairing.state, 'arrived');
  assert.equal(pairing.code, code, 'the device and the page show the same code');
  await device.call('confirm', {id: paired.pairing, code, name: NAME});

  await page.locator('[data-testid=pairing][data-stage=passkey]').waitFor();
  await page.getByTestId('passkey').click();
  await toastSays('Passkey ready');
  const [controller] = (await device.call('state')).controllers;
  assert.equal(controller.name, NAME);
  assert.equal(controller.passkey, true);
  const [credential] = await credentials();
  assert.equal(credential.rpId, `remote.${VIEWER}`);

  // Its keys live in IndexedDB and cannot be read out, not even by the page.
  const keys = await page.evaluate(async () => {
    const db = await new Promise((done, fail) => {
      const opening = indexedDB.open('istaryo-remote');
      opening.onsuccess = () => done(opening.result);
      opening.onerror = () => fail(opening.error);
    });
    const records = await new Promise((done, fail) => {
      const reading = db.transaction('controllers').objectStore('controllers').getAll();
      reading.onsuccess = () => done(reading.result);
      reading.onerror = () => fail(reading.error);
    });
    const {privateKey} = records[0].keys;
    const exported = await Promise.all(['pkcs8', 'jwk'].map(format =>
      crypto.subtle.exportKey(format, privateKey).then(() => 'exported', error => error.name)));
    return {count: records.length, extractable: privateKey.extractable, algorithm: privateKey.algorithm,
      usages: privateKey.usages, exported};
  });
  assert.deepEqual(keys, {count: 1, extractable: false, algorithm: {name: 'ECDH', namedCurve: 'P-256'},
    usages: ['deriveBits'], exported: ['InvalidAccessError', 'InvalidAccessError']});

  // It installs: a manifest, icons and a service worker Chromium accepts.
  const worker = await page.evaluate(() => navigator.serviceWorker.ready.then(ready => ready.active?.scriptURL));
  assert.equal(worker, `${origin}/remote-sw.js`);
  const manifest = await cdp.send('Page.getAppManifest');
  assert.deepEqual(manifest.errors, []);
  assert.equal(manifest.url, `${origin}/.imprint/viewer/${gateway.current}/remote.webmanifest`);
  assert.deepEqual((await cdp.send('Page.getInstallabilityErrors')).installabilityErrors, []);

  // The policy holds: nothing but the relay's /_remote/ is reachable from the page.
  const blocked = await page.evaluate(async ({relayName, port: at}) => {
    const seen = [];
    document.addEventListener('securitypolicyviolation', event => seen.push(event.effectiveDirective));
    await fetch(`https://${relayName}:${at}/health`).catch(() => {});
    await fetch('https://example.org/').catch(() => {});
    try {
      new WebSocket(`wss://${relayName}:${at}/_share`).close();
    } catch {
      seen.push('connect-src (thrown)');
    }
    await new Promise(done => setTimeout(done, 300));
    return seen;
  }, {relayName: RELAY_NAME, port});
  assert.equal(blocked.length, 3, JSON.stringify(blocked));
  assert.ok(blocked.every(directive => directive.startsWith('connect-src')), JSON.stringify(blocked));

  // Opened again, it comes back as the controller by its own key.
  await page.reload();
  await page.locator('[data-device][data-status=online]').waitFor({timeout: 20000 * SCALE});
  assert.ok(await page.evaluate(() => !!navigator.serviceWorker.controller));
  assert.ok(reached.every(path => path.startsWith(`${RELAY_NAME}:${port}/_remote/`)), JSON.stringify(reached));
});

test('at 390 px it lists sessions, follows one, writes, answers, asks the passkey for Allow and stops', async () => {
  await until(async () => await page.locator('[data-testid=session]').count() === 7, 'the switched-on sessions');
  assert.deepEqual(await page.locator('[data-project]').evaluateAll(sections => sections.map(s => s.dataset.project)),
    ['api', 'imprint-memory-layer', 'web']);
  for (const hidden of ['off-1', 'private-1']) assert.equal(await page.locator(`[data-agent=${hidden}]`).count(), 0);
  assert.equal(await session('grimforge').getAttribute('data-state'), 'working');
  assert.equal(await page.locator('[data-agent=grok-1]').getAttribute('data-state'), 'needs');
  assert.equal(await page.locator('[data-agent=opencode-1]').getAttribute('data-state'), 'idle');
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'no sideways scrolling');

  await openCard('grimforge');
  const log = page.locator('#log');
  await log.getByText('The relay tests pass. Running the rest next.').waitFor({timeout: 15000 * SCALE});
  await device.call('say', {text: 'A reply written while the page watches.'});
  await log.getByText('A reply written while the page watches.').waitFor({timeout: 15000 * SCALE});

  await page.locator('#message').fill('Check the fixture');
  await page.getByTestId('send').click();
  await toastSays('Sent as a message.');
  await log.locator('[data-kind=message]', {hasText: 'Check the fixture'}).waitFor();
  assert.deepEqual((await device.call('state')).messages, [`From ${LABEL}: Check the fixture`]);

  // A permission prompt through the real hook: Allow takes the passkey, and the device checks its signature.
  const signed = (await credentials())[0].signCount;
  const {prompt: permission} = await device.call('prompt', {kind: 'permission'});
  const asked = page.locator(`[data-testid=prompt][data-prompt="${permission}"]`);
  await asked.waitFor({timeout: 15000 * SCALE});
  assert.match(await asked.textContent(), /go test \.\/cmd\/\.\.\. -run Relay/);
  await asked.getByTestId('answer-allow').click();
  await toastSays('Allowed.');
  const allowed = await device.call('hook', {prompt: permission});
  assert.ok(allowed.done);
  assert.equal(allowed.output.hookSpecificOutput.decision.behavior, 'allow');
  assert.ok((await credentials())[0].signCount > signed, 'the passkey signed the Allow');

  const {prompt: question} = await device.call('prompt', {kind: 'question'});
  const choosing = page.locator(`[data-testid=prompt][data-prompt="${question}"]`);
  await choosing.waitFor({timeout: 15000 * SCALE});
  await choosing.getByRole('button', {name: 'Staging'}).click();
  await choosing.getByTestId('answer').click();
  await toastSays('Answered.');
  const answered = await device.call('hook', {prompt: question});
  assert.deepEqual(answered.output.hookSpecificOutput.decision.updatedInput.answers, {[QUESTION]: 'Staging'});
  assert.deepEqual((await device.call('state')).remote_answers, [`Answered from ${LABEL}`, `Answered from ${LABEL}`]);

  // Stop, for the Dispatched run behind this session, after a confirmation.
  await page.getByTestId('stop').click();
  await page.getByTestId('stop-confirm').click();
  await toastSays('Stopping grimforge.');
  const stopped = await until(async () => {
    const state = await device.call('state');
    return !state.run_running && state;
  }, 'the Dispatched run stopping');
  assert.equal(stopped.stop_reason, `was stopped by the person from ${LABEL}`);
});

test('controls a client cannot take are off and say why, per client', async () => {
  if (await page.locator('.session-view').count()) await back();
  const cases = [
    {card: '[data-agent=codex-1]', on: ['answer-allow', 'answer-deny', 'send'], off: ['answer-allow_always', 'stop'],
      reasons: ["Allow always stays in Codex's terminal: Codex takes only Allow or Deny from here (ADR 0533).",
        'Codex in a terminal cannot stop a turn from elsewhere: stop it in its terminal.'],
      note: 'Codex reads it after its next tool call; an idle Codex does not wake for it.'},
    {card: '[data-agent=cursor-1]', on: ['answer-deny', 'answer-terminal', 'send'], off: ['answer-allow', 'stop'],
      reasons: ['Cursor takes Allow only in its terminal: Deny is the one answer from here (ADR 0277).',
        'Cursor in a terminal cannot stop a turn from elsewhere: stop it in its terminal.'],
      note: 'Cursor reads it after its next tool call; an idle Cursor does not wake for it.'},
    {card: '[data-agent=grok-1]', on: ['send'], off: ['answer', 'stop'],
      reasons: ['Grok in a terminal asks in its terminal and sends nothing here to answer: answer it there.',
        'Grok in a terminal cannot stop a turn from elsewhere: stop it in its terminal.'],
      note: 'Grok reads it after its next call to Istaryo; an idle Grok does not wake for it.'},
    {card: '[data-agent=opencode-1]', on: ['send'], off: ['stop'],
      reasons: ['OpenCode in a terminal cannot stop a turn from elsewhere: stop it in its terminal.'],
      note: 'OpenCode reads it after its next call to Istaryo; an idle OpenCode does not wake for it.'},
    {card: '[data-agent=claude-2]', on: ['send'], off: ['stop'],
      reasons: ['Claude Code in a terminal has no documented way to stop a turn from elsewhere: stop it in its terminal.'],
      note: 'Claude Code gets it in its inbox as a message from another session, and an idle session wakes for it.'},
    {card: '[data-agent=hosted-1]', on: ['send'], off: ['stop'],
      reasons: ['No turn is running now, so there is none to stop.'],
      note: 'It goes as a prompt: it starts its next turn now, or when the current one ends.'},
  ];
  for (const expected of cases) {
    if (await page.locator('.session-view').count()) await back();
    await page.locator(expected.card).click();
    await page.locator('.session-view').waitFor();
    if (await page.locator('#message').isEnabled()) await page.locator('#message').fill('x');
    for (const id of expected.on) {
      assert.ok(await page.getByTestId(id).first().isEnabled(), `${expected.card} ${id} should be on`);
    }
    for (const id of expected.off) {
      const button = page.getByTestId(id).first();
      assert.ok(await button.isDisabled(), `${expected.card} ${id} should be off`);
      const reason = await button.getAttribute('title');
      assert.ok(expected.reasons.includes(reason), `${expected.card} ${id}: ${reason}`);
      // The reason is beside the control too, for touch screens and screen readers.
      const describedBy = await button.getAttribute('aria-describedby');
      assert.equal((await page.locator(`#${describedBy}`).textContent()).trim(), reason);
    }
    assert.deepEqual((await reasons()).sort(), [...expected.reasons].sort(), expected.card);
    assert.equal((await page.getByTestId('message-note').textContent()).trim(), expected.note);
    if (process.env.REMOTE_SCREENSHOTS) {
      mkdirSync(process.env.REMOTE_SCREENSHOTS, {recursive: true});
      await page.screenshot({path: join(process.env.REMOTE_SCREENSHOTS,
        `limits-${expected.card.replace(/\W+/g, '-').replace(/^-|-$/g, '')}.png`), fullPage: true});
    }
    await page.locator('#message').fill('');
  }
  await back();
});

test('a hosted session takes the message box as a prompt, its next turn, and Stop cancels the turn', async () => {
  if (await page.locator('.session-view').count()) await back();
  await page.locator('[data-agent=hosted-1]').click();
  await page.locator('.session-view').waitFor();
  await page.locator('#message').fill('Run the hosted tests');
  await page.getByTestId('send').click();
  await toastSays('Sent as a prompt: it started a turn.');
  assert.deepEqual((await device.call('state')).hosted.prompts, [`From ${LABEL}: Run the hosted tests`]);
  const log = page.locator('#log');
  await log.locator('[data-kind=prompt]', {hasText: 'Run the hosted tests'}).waitFor({timeout: 15000 * SCALE});

  // Working now, so Stop is on: it asks first, then cancels the turn.
  await page.locator('[data-testid=session-state]', {hasText: 'Working'}).waitFor({timeout: 15000 * SCALE});
  assert.ok(await page.getByTestId('stop').isEnabled());
  await page.getByTestId('stop').click();
  assert.equal(await page.getByRole('alertdialog').getAttribute('aria-label'), "Stop Cursor (hosted)'s turn?");
  await page.getByTestId('stop-confirm').click();
  await toastSays("Stopping Cursor (hosted)'s turn.");
  const stopped = await until(async () => {
    const {hosted} = await device.call('state');
    return !hosted.turn && hosted;
  }, 'the turn stopping');
  assert.equal(stopped.cancels, 1);
  await log.locator('[data-kind=notice]', {hasText: `You stopped the turn from ${LABEL}`}).waitFor({timeout: 15000 * SCALE});
  await page.locator('[data-testid=session-state]', {hasText: 'Idle'}).waitFor({timeout: 15000 * SCALE});
  assert.ok(await page.getByTestId('stop').isDisabled());
  await back();
});

test('a run of tool calls folds into one row that stays open while the session works (T-macxn)', async () => {
  await openCard('grimforge');
  const log = page.locator('#log');
  const run = log.locator('[data-testid=run]');
  const summary = run.locator('summary').first();
  // The rows kept in view under the folded run.
  const kept = page.locator('#log > [data-testid=run] ~ [data-testid=row][data-kind=tool]');
  const inside = run.locator('.run-body [data-testid=row]');
  const read = (id, file, extra = {}) => ({id, name: 'Read', input: {file_path: file}, result: 'ok', ...extra});
  await device.call('tools', {calls: [read('r1', 'cmd/relay.go'), read('r2', 'cmd/missing.go', {result: 'No such file', error: true}),
    {id: 'r3', name: 'Grep', input: {pattern: 'peerTLS'}, result: 'cmd/relay.go'}]});
  await run.waitFor({timeout: 15000 * SCALE});
  assert.equal(await summary.getAttribute('aria-label'), '3 tool calls: Read 2, Search 1; 1 failed');
  assert.ok((await summary.boundingBox()).height >= 44, 'the summary is a 44 px target');
  // Folded, the failed call and the newest stay in view under it.
  assert.equal(await kept.count(), 2);
  assert.match(await kept.first().textContent(), /missing\.go/);
  assert.match(await kept.last().textContent(), /peerTLS|Grep|Search/);
  // Opened from the keyboard, it stays open through each poll's redraw while more calls come, the newest still running.
  await summary.focus();
  await page.keyboard.press('Enter');
  await inside.nth(2).waitFor();
  const edit = {id: 'r4', name: 'Edit', input: {file_path: 'cmd/relay.go', old_string: 'a', new_string: 'b\nc'}, result: 'ok'};
  await device.call('tools', {calls: [edit, {id: 'r5', name: 'Bash', input: {command: 'go test ./cmd/...'}}]});
  await until(async () => await summary.getAttribute('aria-label') === '5 tool calls: Read 2, Search 1, Edit 1, Shell 1; 2 lines added, 1 removed; 1 failed',
    'the grown summary');
  await page.waitForTimeout(3000);  // more than a poll
  assert.equal(await run.getAttribute('open'), '');
  assert.equal(await inside.count(), 5);
  assert.equal(await page.evaluate(() => document.activeElement?.id), await summary.getAttribute('id'));
  assert.equal(await kept.count(), 0);
  if (process.env.REMOTE_SCREENSHOTS) {
    mkdirSync(process.env.REMOTE_SCREENSHOTS, {recursive: true});
    await page.screenshot({path: join(process.env.REMOTE_SCREENSHOTS, 'run-open.png'), fullPage: true});
  }
  // Closed again, the failed call and the newest show, until a reply follows the run.
  await page.keyboard.press('Enter');
  await until(async () => await kept.count() === 2, 'the kept rows');
  assert.match(await kept.last().textContent(), /running/);
  if (process.env.REMOTE_SCREENSHOTS) await page.screenshot({path: join(process.env.REMOTE_SCREENSHOTS, 'run-folded.png'), fullPage: true});
  await device.call('say', {text: 'The relay builds; the tests run.'});
  await log.getByText('The relay builds; the tests run.').waitFor({timeout: 15000 * SCALE});
  assert.equal(await kept.count(), 1);
  assert.match(await kept.first().textContent(), /missing\.go/);
  await back();
});

test('it looks right from 360 to 430 px, light and dark', async () => {
  const keep = process.env.REMOTE_SCREENSHOTS;
  if (keep) mkdirSync(keep, {recursive: true});
  const backgrounds = new Set();
  for (const scheme of ['light', 'dark']) {
    await page.emulateMedia({colorScheme: scheme});
    for (const width of [360, 430]) {
      await page.setViewportSize({width, height: 800});
      for (const view of ['sessions', 'session']) {
        if (view === 'session') await openCard('grimforge');
        else if (await page.locator('.session-view').count()) await back();
        const fits = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
        assert.ok(fits[0] <= fits[1], `${scheme} ${width} ${view}: ${fits[0]} px wide in ${fits[1]}`);
        backgrounds.add(await page.evaluate(() => getComputedStyle(document.body).backgroundColor));
        await page.evaluate(() => scrollTo(0, 0));
        if (keep) await page.screenshot({path: join(keep, `${view}-${width}-${scheme}.png`), fullPage: true});
      }
      await back();
    }
  }
  assert.equal(backgrounds.size, 2, 'light and dark differ');
  await page.emulateMedia({colorScheme: 'light'});
  await page.setViewportSize({width: 390, height: 844});
});

test('browser push uses this pairing, shows the decrypted notice and opens the prompt or conversation', async () => {
  await context.grantPermissions(['notifications'], {origin});
  // The browser would subscribe at its own push service. Keep the entire test on loopback.
  await page.evaluate(async () => {
    const pair = await crypto.subtle.generateKey({name: 'ECDH', namedCurve: 'P-256'}, true, ['deriveBits']);
    const encode = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes))).replaceAll('+', '-')
      .replaceAll('/', '_').replace(/=+$/, '');
    const keys = {p256dh: encode(await crypto.subtle.exportKey('raw', pair.publicKey)), auth: encode(new Uint8Array(16))};
    let subscription = null;
    PushManager.prototype.getSubscription = async () => subscription;
    PushManager.prototype.subscribe = async options => {
      window.subscribed = {visible: options.userVisibleOnly, key: encode(options.applicationServerKey)};
      subscription = {options, toJSON: () => ({endpoint: 'https://fcm.googleapis.com/send/test', keys}),
        unsubscribe: async () => { subscription = null; return true; }};
      return subscription;
    };
  });
  const choices = () => [page.getByRole('checkbox', {name: 'Needs your answer'}),
    page.getByRole('checkbox', {name: 'Finished its turn'})];
  const [needs, finished] = choices();
  await needs.waitFor({timeout: 15000 * SCALE});
  assert.ok(!await needs.isChecked() && !await finished.isChecked());
  await needs.click();
  await until(() => needs.isEnabled(), 'saving needs your answer');
  assert.ok(await needs.isChecked());
  await finished.click();
  await until(() => finished.isEnabled(), 'saving notification preferences');
  assert.ok(await finished.isChecked() && await needs.isChecked());
  const {vapid} = await device.call('notifications');
  assert.deepEqual(await page.evaluate(() => window.subscribed), {visible: true, key: vapid});
  const worker = await until(async () => {
    for (const worker of context.serviceWorkers()) {
      if (await worker.evaluate(() => self.registration.scope !== self.location.origin + '/')) return worker;
    }
  }, 'a push registration for this device');

  async function notify(agent, state, kind, title, cold) {
    await device.call('turn', {agent, state});
    const payload = await until(async () => (await device.call('notifications')).sent.find(item => item.kind === kind),
      'the device notification');
    assert.deepEqual(payload, {session: 'switch-' + agent, kind, title});
    return worker.evaluate(async ({payload, cold}) => {
      // Dispatch the decrypted PushEvent. Synthetic events have no lifetime
      // extension or user activation, so collect waitUntil ourselves.
      async function dispatch(event) {
        const work = [];
        event.waitUntil = promise => work.push(promise);
        self.dispatchEvent(event);
        await Promise.all(work);
      }
      // Headless Chromium grants the page permission but has no notification
      // tray for the worker. Capture the call and tap that exact notification.
      let notification;
      self.registration.showNotification = async (title, options) => {
        notification = {title, ...options, close() {}};
      };
      await dispatch(new PushEvent('push', {data: JSON.stringify(payload)}));
      if (notification?.title !== payload.title) throw Error('The browser did not show the notification');
      let opened = null;
      let focused = false;
      WindowClient.prototype.focus = async () => { focused = true; };
      if (cold) self.clients.openWindow = async url => { opened = url; };
      await dispatch(Object.assign(new Event('notificationclick'), {notification}));
      if (!cold && !focused) throw Error('The controller did not regain focus');
      return opened;
    }, {payload, cold});
  }

  await notify('notified', 'needs_answer', 'needs_you', 'Codex needs your answer', false);
  await page.locator('[data-prompt=p-notified]').waitFor();
  await back();

  // A phone's browser drops a background page's connection, so the tap's
  // request goes out on a join that is ending. The page reconnects and opens
  // the session then, without first saying it could not.
  await page.evaluate(() => {
    // As for the reopened page below: headless Chromium has no tray and reads
    // the granted permission as denied, which the reconnected page checks.
    Object.defineProperty(Notification, 'permission', {get: () => 'granted'});
    window.toasts = [];
    new MutationObserver(() => {
      const shown = document.querySelector('#toast:not([hidden])');
      if (shown) window.toasts.push(shown.textContent);
    }).observe(document.body, {subtree: true, childList: true, characterData: true, attributes: true});
  });
  const swallowed = [];
  const cut = tunnels.splice(0).filter(({socket}) => !socket.destroyed);
  for (const {socket, upstream} of cut) {
    socket.unpipe(upstream);
    upstream.unpipe(socket);
    socket.on('data', chunk => swallowed.push(chunk.length)).resume();
  }
  await notify('notified', 'needs_answer', 'needs_you', 'Codex needs your answer', false);
  await until(() => swallowed.length, 'the page asking for the session');
  for (const {socket, upstream} of cut) {
    socket.destroy();
    upstream.destroy();
  }
  await page.locator('[data-prompt=p-notified]').waitFor({timeout: 15000 * SCALE});
  assert.deepEqual(await page.evaluate(() => window.toasts.filter(text => /Could not open/.test(text))), []);
  await back();
  await needs.click();
  await until(() => needs.isEnabled(), 'turning off only needs you');
  assert.ok(!await needs.isChecked() && await finished.isChecked());
  assert.deepEqual(page.errors, []);
  const saved = await credentials();
  await page.close();
  const opened = await notify('notified', 'waiting', 'finished', 'Codex finished its turn', true);
  assert.ok(opened);
  page = await newPage();
  await attachAuthenticator(saved);   // the passkey goes on with the person to the page the tap opened
  await page.addInitScript(() => Object.defineProperty(Notification, 'permission', {
    get: () => localStorage.getItem('mockPermission') || 'granted',
  }));
  await page.goto(new URL(opened, origin).href);
  await page.getByRole('log', {name: 'Conversation with Codex'}).waitFor();
  assert.equal(page.url(), origin + '/remote?r=' + encodeURIComponent(relay));
  await back();
  const [needsAgain, finishedAgain] = choices();
  await finishedAgain.waitFor();
  assert.ok(!await needsAgain.isChecked() && await finishedAgain.isChecked());

  // The person can also withdraw permission in the browser's own settings.
  await page.evaluate(() => localStorage.setItem('mockPermission', 'denied'));
  await page.reload();
  await finishedAgain.waitFor();
  assert.ok(!await finishedAgain.isChecked());
});

test('it groups sessions by device, shows offline devices and reaches a linked one through its device', async () => {
  if (await page.locator('.session-view').count()) await back();
  const paired = await page.locator('[data-device]').first().getAttribute('data-device');
  await device.call('link');
  await page.locator('[data-device=buildbox][data-status=online]').waitFor({timeout: 15000 * SCALE});
  const shown = await page.locator('section.device').evaluateAll(sections =>
    sections.map(section => [section.dataset.device, section.dataset.status, section.dataset.via ?? null]));
  assert.deepEqual(shown, [[paired, 'online', null], ['buildbox', 'online', paired], ['den', 'closed', paired],
    ['Mac', 'offline', paired], ['hearth', 'closed', paired]]);
  const reason = name => page.locator(`[data-device="${name}"] [data-testid=linked-reason]`).textContent();
  assert.match(await reason('den'), new RegExp(`^den doesn't let ${paired} answer its agents`));
  assert.match(await reason('Mac'), /^Mac is off, asleep or not linked .* \(last heard 2 h ago\)\.$/);
  assert.equal(await page.locator('[data-device=buildbox] [data-testid=linked-reason]').count(), 0);
  assert.equal(await page.locator('[data-device=buildbox] [data-testid=session]').count(), 1);
  assert.equal(await page.locator(['den', 'Mac', 'hearth'].map(name => `[data-device=${name}] [data-testid=session]`)
    .join(', ')).count(), 0);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'no sideways scrolling');
  if (process.env.REMOTE_SCREENSHOTS) {
    await page.screenshot({path: join(process.env.REMOTE_SCREENSHOTS, 'devices.png'), fullPage: true});
  }

  // Its session opens and takes a message: the paired device forwards each request, naming buildbox.
  await page.locator('[data-device=buildbox] [data-agent=buildbox-1]').click();
  await page.locator('.session-view').waitFor();
  await page.locator('#log').getByText('A reply on buildbox.').waitFor({timeout: 15000 * SCALE});
  assert.match(await page.locator('.session-bar').textContent(), /buildbox/);
  await page.locator('#message').fill('Check buildbox');
  await page.getByTestId('send').click();
  await toastSays('Sent as a message.');
  const {forwarded} = await device.call('forwarded');
  assert.ok(forwarded.every(call => call.device === 'f-buildbox' && call.controller === NAME), JSON.stringify(forwarded));
  assert.ok(forwarded.some(call => call.op === 'trail' && call.body.agent === 'buildbox-1'));
  assert.deepEqual(forwarded.filter(call => call.op === 'message').map(call => call.body),
    [{agent: 'buildbox-1', text: 'Check buildbox'}]);
  assert.deepEqual((await device.call('state')).messages, [`From ${LABEL}: Check the fixture`], 'none reached this device');
  await back();
});

test('with no session open to remote control it offers New session first, at 390 px, and opens what it starts', async () => {
  if (await page.locator('.session-view').count()) await back();
  const paired = await page.locator('[data-device]').first().getAttribute('data-device');
  await device.call('startable');
  await device.call('quiet', {on: true});
  await page.getByTestId('start-first').waitFor({timeout: 15000 * SCALE});
  assert.equal(await page.locator('#app .stack > *').first().getAttribute('data-testid'), 'start-first');

  // Without the start permission it says why and starts nothing.
  await page.getByTestId('new-session').click();
  await page.getByTestId('new-session-form').waitFor();
  await page.getByTestId('start-reason').waitFor();
  assert.match(await page.getByTestId('start-reason').textContent(), /This controller may not start sessions/);
  assert.ok(await page.getByTestId('start').isDisabled());
  await page.getByRole('button', {name: 'Back to sessions'}).click();
  await page.getByTestId('start-first').waitFor();

  await device.call('permit', {permissions: ['see', 'write', 'approve', 'stop', 'start']});
  await page.getByTestId('new-session').click();
  await page.locator('#start-client').waitFor({timeout: 15000 * SCALE});
  const offered = await page.locator('#start-device option').allTextContents();
  assert.deepEqual(offered, [paired, `buildbox · through ${paired}`, `den · through ${paired}`, `Mac · through ${paired}`,
    `hearth · through ${paired}`]);
  await page.locator('#start-device').selectOption({label: `den · through ${paired}`});
  assert.match(await page.getByTestId('start-reason').textContent(),
    new RegExp(`^den doesn't let ${paired} start sessions: turn on “Let ${paired} start sessions here”`));
  assert.ok(await page.getByTestId('start').isDisabled());
  await page.locator('#start-device').selectOption({label: paired});
  await page.locator('#start-client').waitFor({timeout: 15000 * SCALE});

  // A project it knows, or a new idea; one it cannot run now says why.
  await page.getByTestId('start-project').check();
  assert.deepEqual(await page.locator('#start-project option').evaluateAll(options =>
    options.map(option => [option.textContent, option.disabled])), [['web', false], ['api (Ubuntu is not running)', true]]);
  await page.getByTestId('start-idea').check();
  assert.match(await page.locator('#start-idea-hint').textContent(), /\/home\/alex\/istaryo-ideas/);
  assert.deepEqual(await page.locator('#start-client option').allTextContents(), ['Cursor', 'Claude Code']);
  assert.match(await page.getByTestId('start-note').textContent(), /Write the idea/);
  await page.locator('#start-idea').fill('Plant watering app');
  await page.locator('#start-mode').selectOption('plan');
  await page.locator('#start-text').fill('Sketch the screens');
  assert.equal(await page.getByTestId('start-note').textContent(), 'Your passkey confirms the start.');
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'no sideways scrolling');
  if (process.env.REMOTE_SCREENSHOTS) {
    await page.screenshot({path: join(process.env.REMOTE_SCREENSHOTS, 'new-session.png'), fullPage: true});
  }

  // The passkey signs it, the device checks it, and the new session opens.
  await page.getByTestId('start').click();
  await toastSays(`Started on ${paired}, in a new folder for “Plant watering app”.`);
  await page.locator('.session-view[data-agent=started-1]').waitFor({timeout: 15000 * SCALE});
  assert.deepEqual((await device.call('started')).starts, [{workspace: 'default', project: '', idea: 'Plant watering app',
    client: 'cursor', model: '', mode: 'plan', text: 'Sketch the screens', source: LABEL}]);
  await back();
  assert.equal(await page.locator('[data-testid=session][data-agent=started-1]').count(), 1);
  assert.equal(await page.getByTestId('start-first').count(), 0, 'a session runs: New session is offered last');
  assert.equal(await page.locator('#app .stack > *').last().getAttribute('class'), 'row new-session-row');

  // hearth lets this device start sessions there but not answer its agents: it starts, and the page says why it stays closed.
  await page.getByTestId('new-session').click();
  await page.locator('#start-device').waitFor();
  await page.locator('#start-device').selectOption({label: `hearth · through ${paired}`});
  // What hearth can start, asked through the paired device: its ideas go in its WSL distribution.
  await page.locator('#start-idea-hint', {hasText: '~/istaryo-ideas (in Ubuntu)'}).waitFor({timeout: 15000 * SCALE});
  await page.locator('#start-idea').fill('Hearth notes');
  await page.getByTestId('start').click();
  await toastSays(`Started on hearth, in a new folder for “Hearth notes”. It is not shown here: hearth doesn't let ${paired} ` +
    `answer its agents. Turn on “Let ${paired} answer my agents” on hearth’s Devices page to open it.`);
  await page.getByTestId('new-session-form').waitFor({state: 'detached'});
  assert.equal(await page.locator('.session-view').count(), 0, 'a session this page may not answer is not opened');
  const {starts} = await device.call('started');
  assert.deepEqual(starts.at(-1), {workspace: 'default', project: '', idea: 'Hearth notes', client: 'cursor', model: '',
    mode: '', text: 'Hearth notes', source: `${NAME} via fixture-device`, device: 'f-hearth'});
  await device.call('quiet', {on: false});
});

test('revoked on the device, the page says so and offers to forget it', async () => {
  const [controller] = (await device.call('state')).controllers;
  await device.call('revoke', {controller: controller.id});
  await page.locator('[data-device][data-status=revoked]').waitFor({timeout: 15000 * SCALE});
  assert.match(await page.locator('[data-device] [role=alert]').textContent(), /revoked or expired/);
  assert.deepEqual(page.errors, []);
});

test('a QR sorting last replaces the old relay, and a fifth required relay explains the limit', async () => {
  const paired = await device.call('pair');
  const store = `/.imprint/viewer/${gateway.current}/remote-store.mjs`;
  // Four saved relays. The device being paired used to share one with another device.
  await page.routeWebSocket(/^wss:\/\/[a-d]\.example\//, socket => socket.close());
  await page.evaluate(async ({store, device}) => {
    const {controllerFor, save} = await import(store);
    const previous = await controllerFor(device);
    await save({...previous, relay: 'wss://d.example'});
    for (const id of ['a', 'b', 'c', 'd']) {
      await save({...previous, device: id, deviceName: id, relay: `wss://${id}.example`});
    }
  }, {store, device: paired.device});
  await page.goto(paired.url);
  const error = page.locator('[data-testid=pairing][data-stage=failed] [role=alert]');
  assert.match(await error.textContent(), /at most 4 relays/);
  assert.equal((await device.call('pairing', {id: paired.pairing})).state, 'waiting');
  // With the old relay free, the same code reaches the device on the new relay.
  await page.evaluate(async store => (await import(store)).forget('d'), store);
  await page.goto(paired.url);
  await page.getByTestId('pairing-code').waitFor({timeout: 20000 * SCALE});
  assert.deepEqual(new URL(page.url()).searchParams.getAll('r'), ['wss://a.example', 'wss://b.example', 'wss://c.example', relay]);
  assert.equal((await device.call('pairing', {id: paired.pairing})).state, 'arrived');
  assert.deepEqual(page.errors, []);
});
