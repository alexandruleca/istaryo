// Shared by the static gateway and the external edition of cmd/share.
// Validate the original spelling before URL can remove controls or paths.
export function relayOrigin(input) {
  if (typeof input !== 'string' || /[^\x21-\x7e]/.test(input)) throw Error('origin');
  const match = /^https:\/\/([a-z0-9.-]+)(?::([1-9]\d{0,4}))?\/?$/i.exec(input);
  if (!match) throw Error('origin');
  const [, raw, port] = match;
  const host = raw.toLowerCase();
  if (host.length > 226 || !/\.[a-z]{2,63}$/.test(host) ||
      /\.(localhost|local|internal|home|lan|corp|private|invalid|onion|alt|home\.arpa)$/.test(host) ||
      host.split('.').some(s => !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(s) || s.startsWith('xn--')) ||
      Number(port) > 65535) throw Error('origin');
  return 'https://' + host + (port && port !== '443' ? ':' + port : '');
}

export function roleOf(host, suffix) {
  const label = host.split('.')[0];
  const matched = /^[vs]-([a-z2-7]{24})-([a-z2-7]{26})(-p)?$/.exec(label);
  if (!matched || host !== label + '.' + suffix || suffix.split(':')[0].length > 197 ||
      relayOrigin('https://' + suffix) !== 'https://' + suffix) throw Error('host');
  const base = 'https://' + label.slice(0, 2) + matched[1] + '-' + matched[2];
  const parent = label.startsWith('s-') ? 'https://' + suffix : null;
  return {parent, id: matched[1], tag: matched[2], role: matched[3] ? 'page' : 'viewer',
    viewer: base + '.' + suffix, page: base + '-p.' + suffix};
}

// Path links always use the viewer's fixed sync host. No request can
// choose the relay the gateway contacts for preview text.
export function pathRelay(suffix) {
  return relayOrigin('https://sync.' + suffix);
}

// The person's link name and its code may stand before the id (ADR 0625). They
// are decoration: only the id and the key open a link. As public_link.py's.
const named = /^([a-z0-9]+(?:-[a-z0-9]+)*)-[a-z2-7]{6}$/;

export function pathID(url, suffix) {
  const match = /^\/(?:([a-z0-9-]{9,37})\/)?([a-z2-7]{24})$/.exec(url.pathname);
  const name = match?.[1] && named.exec(match[1])?.[1];
  if (!match || (match[1] && (!name || name.replaceAll('-', '').includes('istaryo'))) || url.origin !== 'https://' + suffix || url.username || url.password ||
      url.href.split('#')[0].includes('?')) throw Error('address');
  return match[2];
}

function decodeKey(hash, path) {
  const match = (path ? /^#([A-Za-z0-9_-]{42}[AEIMQUYcgkosw048])$/ :
    /^#v=2&key=([A-Za-z0-9_-]{42}[AEIMQUYcgkosw048])$/).exec(hash);
  if (!match) throw Error('capability');
  return Uint8Array.from(atob(match[1].replace(/-/g, '+').replace(/_/g, '/') + '='), c => c.charCodeAt(0));
}

export async function pathViewer(url, suffix) {
  const id = pathID(url, suffix);
  const tag = await originTag(id, pathRelay(suffix), decodeKey(url.hash, true));
  return roleOf('s-' + id + '-' + tag + '.' + suffix, suffix).viewer;
}

export function previewFields(title, description) {
  if (typeof title !== 'string' || typeof description !== 'string' ||
      !title.trim() || !description.trim() || [...title].length > 100 || [...description].length > 200 ||
      /[\x00-\x1f\x7f-\x9f\ufffd]/.test(title + description)) throw Error('preview');
  return {title, description};
}

// Original v2 addresses carry the public fields in their query.
export function routing(url) {
  const params = url.searchParams;
  if (/%(?![0-9a-f]{2})/i.test(url.search) || url.search.includes('&&') || url.search.endsWith('&')) throw Error('query');
  for (const [k,v] of params) {
    if (!['r','title','description'].includes(k) || params.getAll(k).length !== 1 ||
        /[\x00-\x1f\x7f-\x9f\ufffd]/.test(v)) throw Error('query');
  }
  const title = params.get('title'), description = params.get('description');
  if (title !== null || description !== null) {
    previewFields(title, description);
  }
  return {relay: relayOrigin(params.get('r')), title, description};
}

async function originTag(id, relay, key) {
  const prefix = new TextEncoder().encode(['istaryo-viewer-origin-v2', id, relay, ''].join('\0'));
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', new Uint8Array([...prefix, ...key])));
  const alphabet = 'abcdefghijklmnopqrstuvwxyz234567';
  let bits = 0, pending = 0, tag = '';
  for (const byte of hash.slice(0, 16)) {
    pending = (pending << 8) | byte;
    bits += 8;
    while (bits >= 5) tag += alphabet[(pending >>> (bits -= 5)) & 31];
  }
  return tag + alphabet[(pending << (5 - bits)) & 31];
}

export async function openLink(url, suffix) {
  const {id, tag, role, page, viewer, parent} = roleOf(url.host, suffix);
  if (role !== 'viewer' || url.origin !== viewer || url.pathname !== '/' ||
      url.username || url.password || (parent && url.href.includes('?'))) throw Error('capability');
  const relay = parent ? pathRelay(suffix) : routing(url).relay;
  const raw = decodeKey(url.hash, !!parent);
  if (raw.length !== 32 || await originTag(id, relay, raw) !== tag) throw Error('capability');
  const api = relay + '/api/public-links/v2/' + id + '/';
  return {id, page, raw, bundle: api + 'bundle', comment: api + 'comment', present: 'wss:' + api.slice(6) + 'present'};
}

export function pairedViewer(location) {
  const match = roleOf(location.host, location.host.slice(location.host.indexOf('.') + 1));
  if (match.role !== 'page' || location.origin !== match.page) throw Error('page');
  return match.viewer;
}

// CSP checks all ancestors, while postMessage still trusts only the
// immediate, per-link viewer. Legacy viewer origins remain top-level only.
export function pageAncestors(location) {
  const viewer = pairedViewer(location);
  return location.host.startsWith('s-') ? viewer + ' https://' + location.host.slice(location.host.indexOf('.') + 1) : viewer;
}
