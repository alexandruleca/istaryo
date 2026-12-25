// Which build of the desktop app a visitor gets. The download page's picker
// and the landing page's button share these, so both offer the same file.

export const systems = [
  {id: 'macos', label: 'macOS'},
  {id: 'windows', label: 'Windows'},
  {id: 'linux', label: 'Linux'},
];

// macOS builds are for Apple silicon only (ADR 0111). On Windows and Linux
// most machines are amd64.
const usualArch = (os) => (os === 'macos' ? 'arm64' : 'amd64');

export function buildsFor(release, os) {
  return (release?.assets ?? []).filter((asset) => asset.os === os);
}

/** The build to offer first: the installer where the release has one, else the
 * archive, for the system's usual processor. */
export function primaryBuild(builds, os) {
  for (const kind of ['installer', 'archive']) {
    const same = builds.filter((build) => build.kind === kind);
    if (same.length) return same.find((build) => build.arch === usualArch(os)) ?? same[0];
  }
  return builds[0] ?? null;
}

/** The primary build for one processor, or null when nothing runs there.
 * Windows on Arm runs the amd64 build. */
export function buildForArch(builds, os, arch) {
  const kind = primaryBuild(builds, os)?.kind;
  const find = (wanted) => builds.find((build) => build.kind === kind && build.arch === wanted) ?? null;
  return find(arch) ?? (os === 'windows' ? find('amd64') : null);
}

/** What the download button says and opens for one computer, from each system's
 * label and its build's address per processor. Null where no build runs: the
 * button then opens the download page, and the line below names every system. */
export function offerFor(builds, os, arch) {
  const { label, ...urls } = builds[os] ?? {};
  return urls[arch] ? { href: urls[arch], label: `Download for ${label}` } : null;
}

/** The visitor's desktop system, or null on a phone, a tablet and anything
 * else the desktop app does not run on. */
export function detectOs(navigator) {
  const agent = navigator.userAgent ?? '';
  if (/Android|iPhone|iPad|iPod|CrOS/i.test(agent)) return null;
  // iPadOS calls itself a Mac; no Mac has a touch screen.
  if (/Mac OS X|Macintosh/i.test(agent)) return navigator.maxTouchPoints > 1 ? null : 'macos';
  if (/Windows/i.test(agent)) return 'windows';
  if (/Linux|X11/i.test(agent)) return 'linux';
  return null;
}

/** Best effort: Chromium names the processor, Firefox on Linux names it in the
 * user agent, and Safari and Firefox on a Mac show it in the graphics driver's
 * name. Otherwise the system's usual one. */
export async function detectArch(os, navigator, document) {
  try {
    const hints = await navigator.userAgentData?.getHighEntropyValues?.(['architecture', 'bitness']);
    if (hints?.architecture === 'arm') return 'arm64';
    if (hints?.architecture === 'x86' && hints?.bitness === '64') return 'amd64';
  } catch { /* the browser keeps it to itself */ }

  if (os === 'linux' && /\b(aarch64|arm64|armv8)/i.test(navigator.userAgent ?? '')) return 'arm64';
  if (os === 'macos') {
    try {
      const gl = document.createElement('canvas').getContext('webgl');
      const named = gl?.getExtension('WEBGL_debug_renderer_info');
      const renderer = String(named ? gl.getParameter(named.UNMASKED_RENDERER_WEBGL) : '');
      if (/Apple (M\d|GPU)/i.test(renderer)) return 'arm64';
      if (/Intel|AMD|NVIDIA/i.test(renderer)) return 'amd64';
    } catch { /* no WebGL */ }
  }
  return usualArch(os);
}
