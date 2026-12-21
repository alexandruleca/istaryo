'use strict';

const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { spawn } = require('node:child_process');

// The service exits with this status when asked to restart (`imprint ui
// restart`, or `imprint update` once a release is installed). Starting it again
// serves the installed code under the same owner (ADR 0050). EX_TEMPFAIL.
const RESTART_EXIT_CODE = 75;

// The service's log keeps its newest part, as qdrant.log does (ADR 0204):
// past LOG_LIMIT at a start, only its last LOG_KEEP bytes stay, from the
// first whole line among them.
const LOG_LIMIT = 10 * 1024 * 1024;
const LOG_KEEP = 1024 * 1024;

// Keeps only the last `keep` bytes of a log larger than `limit`, from the
// first whole line among them. It writes them beside the log and renames that
// over it, so a log it cannot replace (held open, or locked on Windows) stays
// whole. A missing log stays missing.
function trimLog(logPath, limit = LOG_LIMIT, keep = LOG_KEEP) {
  let fd;
  try { fd = fs.openSync(logPath, 'r'); } catch (err) {
    if (err.code === 'ENOENT') return;
    throw err;
  }
  let tail;
  let mode;
  try {
    const stat = fs.fstatSync(fd);
    if (stat.size <= limit) return;
    mode = stat.mode & 0o777;
    // The byte before the kept part says whether that part starts a line.
    tail = Buffer.alloc(keep + 1);
    tail = tail.subarray(0, fs.readSync(fd, tail, 0, keep + 1, stat.size - keep - 1));
  } finally {
    fs.closeSync(fd);
  }
  const newline = tail.indexOf(0x0a);
  // One line longer than keep leaves no whole line to keep.
  tail = newline >= 0 ? tail.subarray(newline + 1) : Buffer.alloc(0);
  const staged = `${logPath}.${process.pid}.part`;
  try {
    fs.writeFileSync(staged, tail, { mode });
    fs.renameSync(staged, logPath);
  } catch (err) {
    try { fs.unlinkSync(staged); } catch { /* never written */ }
    throw err;
  }
}

class DesktopService {
  constructor({
    python, projectDir, dataDir, port, secret, spawnProcess = spawn, logLimit = LOG_LIMIT, logKeep = LOG_KEEP,
  }) {
    Object.assign(this, { python, projectDir, dataDir, port, spawnProcess, logLimit, logKeep });
    // The desktop app holds the person-acting secret (ADR 0320); never on HTTP.
    this.secret = secret || crypto.randomBytes(32).toString('base64url');
    this.logPath = path.join(dataDir, 'imprint_ui.log');
    this.proc = null;
    this.failure = null;
    this.stopping = false;
  }

  runtimeBusy() {
    if (process.platform !== 'win32') return false;
    // HoldRuntime uses LockFileEx over the whole file, writes the holder and
    // leaves an empty file on release. Existence alone says nothing (ADR 0084).
    try { fs.readFileSync(path.join(this.dataDir, 'runtime.lock')); }
    catch (err) { return err.code === 'EBUSY'; }
    return false;
  }

  start(onFailure) {
    if (this.stopping) return;
    if (this.runtimeBusy()) {
      this.waiting = setTimeout(() => {
        this.waiting = null;
        try { this.start(onFailure); } catch (err) { onFailure(err.message); }
      }, 250);
      return;
    }
    fs.mkdirSync(this.dataDir, { recursive: true });
    // No server writes to the log here: the app stops one it finds before it
    // starts its own, and a restart or a wait for setup follows the exit of
    // this service's own child.
    try { trimLog(this.logPath, this.logLimit, this.logKeep); } catch (err) {
      console.warn('Kept the whole service log, which could not be trimmed:', err.code || err.message);
    }
    const log = fs.openSync(this.logPath, 'a', 0o600);
    const secretFile = path.join(this.dataDir, `dashboard-secret.${process.pid}.${Date.now()}`);
    fs.writeFileSync(secretFile, this.secret, { mode: 0o600 });
    try {
      fs.writeSync(log, `\n--- Istaryo desktop start @ ${new Date().toISOString()} ---\n`);
      this.proc = this.spawnProcess(
        this.python,
        ['-P', '-m', 'imprint.desktop_server', '--port', String(this.port)],
        {
          cwd: this.projectDir,
          env: {
            ...process.env,
            PYTHONPATH: this.projectDir,
            IMPRINT_DATA_DIR: this.dataDir,
            // Path only: the secret never sits in the child's environment (ADR 0320 / T-qr0ww).
            IMPRINT_DASHBOARD_SECRET_FILE: secretFile,
          },
          windowsHide: true,
          detached: false,
          // EOF is the cross-platform shutdown signal. Keep the pipe open
          // for the app's lifetime, and retain diagnostics outside a console.
          stdio: ['pipe', log, log],
        },
      );
    } finally {
      fs.closeSync(log);
    }
    const failed = message => {
      if (this.stopping || this.failure) return;
      this.failure = message;
      onFailure(message);
    };
    // Closing an already-exited child's pipe can raise EPIPE.
    this.proc.stdin.on('error', () => {});
    this.closed = new Promise(resolve => {
      const proc = this.proc;
      const finish = (restart, message) => {
        if (this.proc !== proc) return;
        this.proc = null;
        // The child normally consumes this on startup, unless setup stopped it.
        try { fs.unlinkSync(secretFile); } catch (err) {
          if (err.code !== 'ENOENT') console.warn('Cannot remove the dashboard secret file:', err.code);
        }
        // Setup may have stopped a child before it could register, including
        // one waiting for the lock in wait_for_runtime. That exit is not 75.
        if (!this.stopping && (restart || this.runtimeBusy())) {
          try { this.start(onFailure); } catch (err) { failed(err.message); }
        } else failed(message);
        resolve();
      };
      proc.once('error', err => finish(false, err.message));
      proc.once('exit', (code, signal) =>
        finish(code === RESTART_EXIT_CODE, `Local service stopped (${signal || `exit ${code}`}).`));
    });
  }

  async stop() {
    this.stopping = true;
    clearTimeout(this.waiting);
    if (!this.proc) return;
    this.proc.stdin.end();
    let timer;
    await Promise.race([
      this.closed,
      new Promise(resolve => {
        timer = setTimeout(() => {
          // The Python parent watcher normally enforces its own 10s bound.
          // Avoid process-tree kills: Qdrant may serve other Imprint clients.
          this.proc.kill();
          resolve();
        }, 12000);
      }),
    ]);
    clearTimeout(timer);
  }
}

module.exports = { DesktopService, RESTART_EXIT_CODE, LOG_LIMIT, LOG_KEEP, trimLog };
