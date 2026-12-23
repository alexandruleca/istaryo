// Real Electron permission handlers and OS consent IPC (ADR 0069) with synthetic
// devices, no fake permission UI, no speech models, no API/user memories, and a
// disposable Electron profile.
import { launchSmoke, waitForDashboard } from './smoke-desktop.mjs';
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
const profile = await fs.mkdtemp(path.join(os.tmpdir(), 'imprint-microphone-'));
const server = http.createServer((request, response) => {
  response.setHeader('Content-Type', 'text/html');
  response.end('<!doctype html><title>Disposable microphone fixture</title>');
});
let app, origin;
try {
  ({ app, origin } = await launchSmoke(profile, server));
  const page = await waitForDashboard(app, origin);
  assert.equal((await page.evaluate(() => window.electronAPI.requestMicrophoneAccess())).status, 'page');
  assert.equal(await page.evaluate(() => window.electronAPI.openMicrophoneSettings()), false);
  if (process.platform !== 'darwin') {
    const capture = async constraints => page.evaluate(async constraints => {
      try {
        const stream = await navigator.mediaDevices.getUserMedia(constraints);
        const tracks = stream.getTracks().map(track => track.kind);
        stream.getTracks().forEach(track => track.stop());
        return tracks;
      } catch (error) { return error.name; }
    }, constraints);
    assert.equal(await capture({ audio: true }), 'NotAllowedError');
    for (const route of ['/voice/', '/companion/', '/notes/', '/chat/']) {
      await page.goto(origin + route);
      const consent = await page.evaluate(() => window.electronAPI.requestMicrophoneAccess());
      assert.ok(['granted', 'unmanaged', 'unknown', 'not-determined'].includes(consent.status), JSON.stringify(consent));
      assert.deepEqual(await capture({ audio: true }), ['audio']);
      assert.equal(await capture({ video: true }), 'NotAllowedError');
      assert.equal(await capture({ audio: true, video: true }), 'NotAllowedError');
      await page.evaluate(() => { const frame = document.createElement('iframe'); frame.src = location.pathname; document.body.append(frame); });
      const frame = await page.waitForSelector('iframe');
      const child = await frame.contentFrame();
      await child.waitForLoadState();
      assert.equal(await child.evaluate(async () => {
        try { const stream = await navigator.mediaDevices.getUserMedia({ audio: true }); stream.getTracks().forEach(track => track.stop()); return 'unexpected grant'; }
        catch (error) { return error.name; }
      }), 'NotAllowedError');
    }
    // A meeting recording's computer audio (ADR 0131): only the Recordings page
    // may ask for a screen capture, and its request reaches the loopback. The
    // machine may have no audio output to loop back, so any outcome but a
    // refusal counts.
    const display = async () => page.evaluate(async () => {
      try {
        const stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true });
        const tracks = stream.getTracks().map(track => track.kind).sort();
        stream.getTracks().forEach(track => track.stop());
        return tracks;
      } catch (error) { return error.name; }
    });
    await page.goto(origin + '/voice/');
    assert.equal(await display(), 'NotAllowedError');
    await page.goto(origin + '/recordings/');
    const recording = await display();
    assert.notEqual(recording, 'NotAllowedError');
    console.log(JSON.stringify({ recordingsDisplayCapture: recording }));
  }
  console.log(JSON.stringify({ platform: process.platform, productionPermissionHandlers: true,
    syntheticCapture: process.platform !== 'darwin', permissionUIBypass: false,
    limits: ['synthetic devices only', ...process.platform === 'darwin' ? ['interactive TCC capture not exercised'] : [],
      ...process.platform === 'linux' ? ['WSL/Xvfb smoke uses no-sandbox'] : []] }));
} finally {
  await app?.close();
  server.close();
  await fs.rm(profile, { recursive: true, force: true });
}
