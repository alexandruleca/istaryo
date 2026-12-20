import {test} from 'node:test';
import assert from 'node:assert/strict';
import {androidApkName, androidApkOldName, androidDownload} from '../src/lib/android-app.mjs';

const download = (tag, name) => ({name, url: `https://github.com/alexandruleca/istaryo/releases/download/${tag}/${name}`});

test('the Android link is the newest stable APK, even when a later release has none', () => {
  const apk = download('v1', androidApkName);
  const manifest = {repo: 'alexandruleca/istaryo', releases: [
    {tag: 'v1', publishedAt: '2026-12-20', assets: [apk]},
    {tag: 'v2', publishedAt: '2026-12-21', assets: []},
    {tag: 'v3-dev.1', prerelease: true, publishedAt: '2026-12-22', assets: [{...apk, url: 'dev'}]},
  ]};
  assert.deepEqual(androidDownload(manifest), {url: apk.url, tag: 'v1', name: androidApkName});
});

test('a release that carries both names links the Ranyar one', () => {
  assert.equal(androidApkName, 'istaryo-ranyar-arm64.apk');
  const manifest = {releases: [
    {tag: 'v1.0.0', publishedAt: '2026-12-21', assets: [download('v1.0.0', androidApkOldName), download('v1.0.0', androidApkName)]},
  ]};
  assert.deepEqual(androidDownload(manifest),
    {url: download('v1.0.0', androidApkName).url, tag: 'v1.0.0', name: androidApkName});
});

test('a release made before the rename links its APK under the old name', () => {
  const manifest = {releases: [
    {tag: 'v0.81.0', publishedAt: '2026-12-19', assets: [download('v0.81.0', androidApkOldName)]},
    {tag: 'v0.80.0', publishedAt: '2026-12-18', assets: [download('v0.80.0', androidApkName)]},
  ]};
  assert.deepEqual(androidDownload(manifest),
    {url: download('v0.81.0', androidApkOldName).url, tag: 'v0.81.0', name: androidApkOldName});
});

test('before any stable release carries the APK, the link opens the releases page', () => {
  assert.deepEqual(androidDownload({repo: 'alexandruleca/istaryo', releases: []}),
    {url: 'https://github.com/alexandruleca/istaryo/releases', tag: null, name: androidApkName});
  assert.equal(androidDownload({}).url, 'https://github.com/alexandruleca/istaryo/releases');
});
