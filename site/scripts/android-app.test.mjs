import {test} from 'node:test';
import assert from 'node:assert/strict';
import {androidApkName, androidDownload} from '../src/lib/android-app.mjs';

const download = (tag, name) => ({name, url: `https://github.com/alexandruleca/istaryo/releases/download/${tag}/${name}`});

test('the Android link is the newest stable Ranyar APK, even when a later release has none', () => {
  assert.equal(androidApkName, 'istaryo-ranyar-arm64.apk');
  const apk = download('v1', androidApkName);
  const manifest = {repo: 'alexandruleca/istaryo', releases: [
    {tag: 'v1', publishedAt: '2026-12-20', assets: [apk]},
    {tag: 'v2', publishedAt: '2026-12-21', assets: [download('v2', 'istaryo-android-arm64.apk')]},
    {tag: 'v3-dev.1', prerelease: true, publishedAt: '2026-12-22', assets: [{...apk, url: 'dev'}]},
  ]};
  assert.deepEqual(androidDownload(manifest), {url: apk.url, tag: 'v1'});
});

test('before any stable release carries the APK, the link opens the releases page', () => {
  assert.deepEqual(androidDownload({repo: 'alexandruleca/istaryo', releases: []}),
    {url: 'https://github.com/alexandruleca/istaryo/releases', tag: null});
  assert.equal(androidDownload({}).url, 'https://github.com/alexandruleca/istaryo/releases');
});
