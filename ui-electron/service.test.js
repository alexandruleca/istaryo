'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { PassThrough } = require('node:stream');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { DesktopService, RESTART_EXIT_CODE, LOG_LIMIT, LOG_KEEP, trimLog } = require('./service');

function fixture(t, spawnProcess, options = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'imprint desktop '));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  return new DesktopService({
    python: '/runtime with spaces/python', projectDir: root,
    dataDir: path.join(root, 'data'), port: 18420, spawnProcess, ...options,
  });
}

// Lines of ten bytes each: "line 0000\n", "line 0001\n", ...
function numberedLog(file, count) {
  const text = Array.from({ length: count }, (_, i) => `line ${String(i).padStart(4, '0')}\n`).join('');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
  return text;
}

function stagedCopies(dir) {
  return fs.readdirSync(dir).filter(name => name.endsWith('.part'));
}

function child() {
  const proc = new EventEmitter();
  proc.stdin = new PassThrough();
  proc.kill = () => assert.fail('graceful shutdown should not kill a process');
  return proc;
}

test('service is hidden, retains logs and receives resolved paths without a shell', async t => {
  const proc = child();
  const service = fixture(t, (python, args, options) => {
    assert.equal(python, '/runtime with spaces/python');
    assert.deepEqual(args, ['-P', '-m', 'imprint.desktop_server', '--port', '18420']);
    assert.equal(options.windowsHide, true);
    assert.equal(options.detached, false);
    assert.equal(options.shell, undefined);
    assert.equal(options.cwd, options.env.PYTHONPATH);
    assert.equal(options.env.IMPRINT_DATA_DIR, service.dataDir);
    assert.equal(options.env.IMPRINT_DASHBOARD_SECRET, undefined);
    assert.ok(options.env.IMPRINT_DASHBOARD_SECRET_FILE);
    assert.equal(fs.readFileSync(options.env.IMPRINT_DASHBOARD_SECRET_FILE, 'utf8'), service.secret);
    assert.ok(service.secret);
    assert.equal(options.stdio[0], 'pipe');
    fs.writeSync(options.stdio[1], 'startup diagnostics\n');
    return proc;
  });
  service.start(() => assert.fail('unexpected failure'));
  assert.match(fs.readFileSync(service.logPath, 'utf8'), /startup diagnostics/);
  const stopped = service.stop();
  proc.emit('exit', 0);
  await stopped;
});

test('explicit quit closes the lifetime pipe and waits for service exit', async t => {
  const proc = child();
  const service = fixture(t, () => proc);
  service.start(() => assert.fail('quit should not report a startup failure'));
  const stopped = service.stop();
  assert.equal(proc.stdin.writableEnded, true);
  let complete = false;
  stopped.then(() => { complete = true; });
  await Promise.resolve();
  assert.equal(complete, false);
  proc.emit('exit', 0);
  await stopped;
});

test('a restart request starts the service again with the same lifetime pipe contract', async t => {
  const procs = [];
  const service = fixture(t, (_python, args) => {
    assert.deepEqual(args, ['-P', '-m', 'imprint.desktop_server', '--port', '18420']);
    procs.push(child());
    return procs.at(-1);
  });
  service.start(message => assert.fail(`a restart is not a failure: ${message}`));
  procs[0].emit('exit', RESTART_EXIT_CODE, null);
  assert.equal(procs.length, 2);
  assert.match(fs.readFileSync(service.logPath, 'utf8'), /desktop start[\s\S]*desktop start/);
  // Quit now ends the replacement, not the process that already exited.
  const stopped = service.stop();
  assert.equal(procs[1].stdin.writableEnded, true);
  procs[1].emit('exit', 0, null);
  await stopped;
});

test('a service that cannot be started again reports why', async t => {
  let spawns = 0;
  const service = fixture(t, () => {
    if (++spawns > 1) throw new Error('Python was removed');
    return child();
  });
  const failures = [];
  service.start(message => failures.push(message));
  service.proc.emit('exit', RESTART_EXIT_CODE, null);
  assert.deepEqual(failures, ['Python was removed']);
});

test('a restart status during quit does not start the service again', async t => {
  const procs = [];
  const service = fixture(t, () => { procs.push(child()); return procs.at(-1); });
  service.start(() => assert.fail('quit should not report a failure'));
  const stopped = service.stop();
  procs[0].emit('exit', RESTART_EXIT_CODE, null);
  await stopped;
  assert.equal(procs.length, 1);
});

test('setup stops a child in wait_for_runtime and releases one restart after unlocking', async t => {
  const children = [];
  const service = fixture(t, () => { children.push(child()); return children.at(-1); });
  let locked = false;
  service.runtimeBusy = () => locked;
  const failures = [];
  service.start(message => failures.push(message));
  locked = true; // setup won the race after spawn, before registration
  children[0].emit('exit', 1, null); // freeRuntime, not a restart request
  assert.deepEqual(failures, []);
  assert.equal(children.length, 1);
  locked = false;
  await new Promise(resolve => setTimeout(resolve, 450));
  assert.equal(children.length, 2);
  const stopped = service.stop();
  children[1].emit('exit', 0);
  await stopped;
});

test('quit cancels a start held back by setup, including a requested restart', async t => {
  for (const running of [false, true]) {
    let locked = !running;
    let spawned = 0;
    const service = fixture(t, () => { spawned++; return child(); });
    service.runtimeBusy = () => locked;
    service.start(message => assert.fail(message));
    if (running) {
      locked = true;
      service.proc.emit('exit', RESTART_EXIT_CODE);
    }
    await service.stop();
    locked = false;
    await new Promise(resolve => setTimeout(resolve, 450));
    assert.equal(spawned, Number(running));
  }
});

test('spawn and runtime failures become actionable errors', async t => {
  for (const event of ['error', 'exit']) {
    const proc = child();
    const service = fixture(t, () => proc);
    const failures = [];
    service.start(message => failures.push(message));
    if (event === 'error') proc.emit('error', new Error('Python was removed'));
    else proc.emit('exit', 1);
    assert.equal(failures.length, 1);
    assert.match(failures[0], event === 'error' ? /Python was removed/ : /exit 1/);
    await service.stop();
  }
});

test('the log keeps its newest megabyte, from a whole line, past ten megabytes', () => {
  assert.equal(LOG_LIMIT, 10 * 1024 * 1024);
  assert.equal(LOG_KEEP, 1024 * 1024);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'imprint log '));
  try {
    const file = path.join(dir, 'imprint_ui.log');
    numberedLog(file, 20); // 200 bytes
    trimLog(file, 100, 35); // the last 35 bytes start inside line 16
    assert.equal(fs.readFileSync(file, 'utf8'), 'line 0017\nline 0018\nline 0019\n');
    numberedLog(file, 20);
    trimLog(file, 100, 30); // the last 30 bytes start exactly at line 17
    assert.equal(fs.readFileSync(file, 'utf8'), 'line 0017\nline 0018\nline 0019\n');
    assert.deepEqual(stagedCopies(dir), []);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('a start trims a log over the limit before the service writes to it', async t => {
  const options = { logLimit: 100, logKeep: 35 };
  for (const [name, lines, kept] of [
    ['over the limit', 20, 'line 0017\nline 0018\nline 0019\n'],
    ['under the limit', 5, 'line 0000\nline 0001\nline 0002\nline 0003\nline 0004\n'],
    ['missing', 0, ''],
  ]) {
    const proc = child();
    const service = fixture(t, () => proc, options);
    if (lines) numberedLog(service.logPath, lines);
    service.start(message => assert.fail(message));
    const log = fs.readFileSync(service.logPath, 'utf8');
    assert.ok(log.startsWith(`${kept}\n--- Istaryo desktop start @ `), `${name}: ${JSON.stringify(log)}`);
    assert.deepEqual(stagedCopies(service.dataDir), [], name);
    const stopped = service.stop();
    proc.emit('exit', 0);
    await stopped;
  }
});

test('a log that cannot be replaced stays whole and the service still starts', async t => {
  const warnings = [];
  t.mock.method(console, 'warn', (...args) => warnings.push(args.join(' ')));
  t.mock.method(fs, 'renameSync', () => {
    throw Object.assign(new Error('EBUSY: resource busy or locked, rename'), { code: 'EBUSY' });
  });
  const proc = child();
  let spawned = 0;
  const service = fixture(t, () => { spawned++; return proc; }, { logLimit: 100, logKeep: 35 });
  const whole = numberedLog(service.logPath, 20);
  service.start(message => assert.fail(message));
  assert.equal(spawned, 1);
  assert.ok(fs.readFileSync(service.logPath, 'utf8').startsWith(`${whole}\n--- Istaryo desktop start @ `));
  assert.deepEqual(stagedCopies(service.dataDir), []);
  assert.match(warnings.join('\n'), /could not be trimmed: EBUSY/);
  const stopped = service.stop();
  proc.emit('exit', 0);
  await stopped;
});
