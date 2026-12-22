// ADR 0336: Electron only opens a service it started. Give it a disposable
// imprint.desktop_server on its own port, forwarding to the smoke's fixture.
// Forward bytes so HTTP (including /api/ping), WebSocket upgrades, Host and
// Origin all reach the same fixture unchanged. No fixture means no dashboard.
import { _electron as electron } from '../imprint/ui/node_modules/@playwright/test/index.mjs';
import assert from 'node:assert/strict';
import { once } from 'node:events';
import fs from 'node:fs/promises';
import { createRequire } from 'node:module';
import net from 'node:net';
import path from 'node:path';
import { dashboardURL } from './navigation.js';

const require = createRequire(import.meta.url);
const proxy = `
import os, select, socket, socketserver, sys, threading

fixture = (os.environ["IMPRINT_SMOKE_FIXTURE_HOST"], int(os.environ["IMPRINT_SMOKE_FIXTURE_PORT"]))
os.unlink(os.environ["IMPRINT_DASHBOARD_SECRET_FILE"])

class Forward(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.create_connection(fixture) as upstream:
            peers = {self.request: upstream, upstream: self.request}
            while True:
                readable, _, _ = select.select(list(peers), [], [])
                for source in readable:
                    data = source.recv(65536)
                    if not data:
                        return
                    peers[source].sendall(data)

port = int(sys.argv[sys.argv.index("--port") + 1])
with socketserver.ThreadingTCPServer(("127.0.0.1", port), Forward) as server:
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sys.stdin.buffer.read()  # Electron closes the lifetime pipe on Quit.
`;

async function listen(server) {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  return `http://127.0.0.1:${server.address().port}`;
}

export async function launchSmoke(profile, fixture, extraArgs = []) {
  // The native voice driver supplies its own disposable API. The other
  // smokes keep their HTTP servers in this process to inspect the requests.
  const target = dashboardURL(typeof fixture === 'string' ? fixture : await listen(fixture));
  const project = path.join(profile, 'project');
  await fs.mkdir(path.join(project, 'imprint'), { recursive: true });
  await fs.writeFile(path.join(project, 'imprint', '__init__.py'), '');
  await fs.writeFile(path.join(project, 'imprint', 'desktop_server.py'), proxy);
  const free = net.createServer();
  const origin = await listen(free);
  await new Promise(resolve => free.close(resolve));

  const env = { ...process.env, XDG_CONFIG_HOME: profile,
    IMPRINT_SMOKE_FIXTURE_HOST: target.hostname === '[::1]' ? '::1' : target.hostname,
    IMPRINT_SMOKE_FIXTURE_PORT: target.port || '80' };
  delete env.ELECTRON_RUN_AS_NODE;
  const app = await electron.launch({ executablePath: require('electron'), env,
    args: [path.join(import.meta.dirname, 'main.js'), `--imprint-url=${origin}`, `--user-data-dir=${profile}`,
      `--project-dir=${project}`, `--data-dir=${path.join(profile, 'data')}`,
      `--python=${process.env.IMPRINT_SMOKE_PYTHON || (process.platform === 'win32' ? 'python' : 'python3')}`,
      '--use-fake-device-for-media-stream', ...extraArgs, ...process.platform === 'linux' ? ['--no-sandbox'] : []] });
  try {
    assert.equal(await app.evaluate(({ app }) => app.getPath('userData')), profile);
    return { app, origin };
  } catch (error) {
    await app.close();
    throw error;
  }
}

// The hidden wake listener shares the origin. Wait for the visible dashboard
// at / because navigating during the swap from the startup window aborts requests.
export async function waitForDashboard(app, origin, message = 'dashboard opened', timeout = 10000) {
  const root = origin + '/';
  for (const end = Date.now() + timeout; Date.now() < end;) {
    const page = app.windows().find(page => page.url().startsWith(root) && new URL(page.url()).pathname === '/');
    if (page && await app.evaluate(({ BrowserWindow }, root) => {
      const windows = BrowserWindow.getAllWindows();
      return windows.some(window => window.webContents.getURL().startsWith(root)
        && window.isVisible() && !window.webContents.isLoading())
        && windows.every(window => !window.webContents.getURL().startsWith('file:'));
    }, root)) return page;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  assert.fail(message);
}
