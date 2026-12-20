import {latestReleaseAsset} from './chrome-extension.mjs';

// Every release carries the signed arm64 APK of Istaryo Ranyar, the Android app
// (ADRs 0516 and 0536, docs/android.md).
export const androidApkName = 'istaryo-ranyar-arm64.apk';

// The APK of the latest stable release that carries one, else the releases
// page, so the link never 404s before the first such release is published.
export function androidDownload(manifest) {
  const found = latestReleaseAsset(manifest, androidApkName);
  if (found) return {url: found.asset.url, tag: found.release.tag};
  return {url: `https://github.com/${manifest.repo || 'alexandruleca/istaryo'}/releases`, tag: null};
}
