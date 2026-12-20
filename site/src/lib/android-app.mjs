import {latestReleaseAsset} from './chrome-extension.mjs';

// Every release carries the signed arm64 APK of Istaryo Ranyar, the Android app
// (ADRs 0516 and 0536, docs/android.md). Releases made before it was named
// Ranyar carry it only under the old name.
export const androidApkName = 'istaryo-ranyar-arm64.apk';
export const androidApkOldName = 'istaryo-android-arm64.apk';

// The APK of the latest stable release that carries one, under its name or the
// old one, else the releases page, so the link never 404s.
export function androidDownload(manifest) {
  const found = latestReleaseAsset(manifest, androidApkName, androidApkOldName);
  if (found) return {url: found.asset.url, tag: found.release.tag, name: found.asset.name};
  return {url: `https://github.com/${manifest.repo || 'alexandruleca/istaryo'}/releases`, tag: null, name: androidApkName};
}
