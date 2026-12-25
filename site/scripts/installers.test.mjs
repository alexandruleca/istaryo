import {test} from 'node:test';
import assert from 'node:assert/strict';
import {buildForArch, buildsFor, detectArch, detectOs, offerFor, primaryBuild} from '../src/lib/installers.mjs';

const asset = (name, os, arch, kind) => ({name, os, arch, kind, url: `https://example.com/${name}`});
const release = {assets: [
  asset('mac.tar.gz', 'macos', 'arm64', 'archive'), asset('mac.pkg', 'macos', 'arm64', 'installer'),
  asset('win.zip', 'windows', 'amd64', 'archive'), asset('win.exe', 'windows', 'amd64', 'installer'),
  asset('linux-arm.tar.gz', 'linux', 'arm64', 'archive'), asset('linux.tar.gz', 'linux', 'amd64', 'archive'),
  asset('app.apk', 'other', null, 'other'),
]};
const primary = (os) => primaryBuild(buildsFor(release, os), os)?.name;
const forArch = (os, arch) => buildForArch(buildsFor(release, os), os, arch)?.name;

test('an installer comes before an archive, for the usual processor', () => {
  assert.deepEqual(['macos', 'windows', 'linux'].map(primary), ['mac.pkg', 'win.exe', 'linux.tar.gz']);
  assert.equal(primaryBuild([], 'linux'), null);
  assert.deepEqual(buildsFor(undefined, 'linux'), []);
});

test('a processor without a build gets none, except Windows on Arm', () => {
  assert.equal(forArch('macos', 'arm64'), 'mac.pkg');
  assert.equal(forArch('macos', 'amd64'), undefined, 'no build for an Intel Mac (ADR 0111)');
  assert.equal(forArch('windows', 'arm64'), 'win.exe');
  assert.equal(forArch('linux', 'arm64'), 'linux-arm.tar.gz');
  const fresh = buildsFor(release, 'linux').filter((build) => build.arch !== 'arm64');
  assert.equal(buildForArch(fresh, 'linux', 'arm64'), null, 'a new release has no Linux Arm build until the night after it (ADR 0334)');
});

test('only a computer the desktop app runs on is detected', () => {
  const mac = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15';
  const seen = (userAgent, maxTouchPoints = 0) => detectOs({userAgent, maxTouchPoints});
  assert.equal(seen(mac), 'macos');
  assert.equal(seen(mac, 5), null, 'an iPad asking for desktop pages');
  assert.equal(seen('Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X)'), null);
  assert.equal(seen('Mozilla/5.0 (Windows NT 10.0; Win64; x64)', 10), 'windows');
  assert.equal(seen('Mozilla/5.0 (X11; Linux x86_64)'), 'linux');
  assert.equal(seen('Mozilla/5.0 (Linux; Android 16; Pixel 9)'), null);
  assert.equal(seen(''), null);
});

test('the processor comes from the browser, then a Mac\'s graphics driver, then the usual one', async () => {
  const hints = (values) => ({userAgentData: {getHighEntropyValues: async () => values}});
  const driver = (name) => ({createElement: () => ({getContext: () => ({getExtension: () => ({UNMASKED_RENDERER_WEBGL: 1}), getParameter: () => name})})});
  assert.equal(await detectArch('windows', hints({architecture: 'arm'}), null), 'arm64');
  assert.equal(await detectArch('macos', hints({architecture: 'x86', bitness: '64'}), null), 'amd64');
  assert.equal(await detectArch('macos', {}, driver('Intel Iris')), 'amd64');
  assert.equal(await detectArch('macos', {}, driver('Apple GPU')), 'arm64');
  assert.equal(await detectArch('macos', {}, null), 'arm64');
  assert.equal(await detectArch('linux', {}, null), 'amd64');
  const firefox = (processor) => ({userAgent: `Mozilla/5.0 (X11; Linux ${processor}; rv:146.0) Gecko/20100101 Firefox/146.0`});
  assert.equal(await detectArch('linux', firefox('aarch64'), null), 'arm64');
  assert.equal(await detectArch('linux', firefox('x86_64'), null), 'amd64');
});

test('the download button offers a build only where one runs', () => {
  const builds = {macos: {label: 'macOS', arm64: 'mac.pkg'}, linux: {label: 'Linux', amd64: 'linux.tar.gz', arm64: undefined}, windows: {label: 'Windows'}};
  assert.deepEqual(offerFor(builds, 'macos', 'arm64'), {href: 'mac.pkg', label: 'Download for macOS'});
  assert.equal(offerFor(builds, 'macos', 'amd64'), null);
  assert.equal(offerFor(builds, 'linux', 'arm64'), null);
  assert.equal(offerFor(builds, 'windows', 'amd64'), null);
  assert.equal(offerFor(builds, 'beos', 'amd64'), null);
});
