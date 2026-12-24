// The exporter prepends address.mjs and the trusted release manifests.
// No request-derived host, path, headers or query reach Object Storage.
const cdns = 'https://cdnjs.cloudflare.com https://cdn.jsdelivr.net https://unpkg.com https://fonts.googleapis.com https://fonts.gstatic.com';
const baseHeaders = {
  'Cache-Control': 'no-store, no-transform',
  'Referrer-Policy': 'no-referrer',
  'X-Robots-Tag': 'noindex, nofollow',
  'X-Content-Type-Options': 'nosniff',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=(), usb=()',
  'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'",
};
function refuse(status) {
  return new Response(null, {status, headers: baseHeaders});
}

// The controller page (ADR 0528) has one origin of its own on the viewer's
// suffix, remote.<suffix>, so its key and passkey stay bound to it (ADR 0534).
const MAX_RELAYS = 4;

function remoteRole(host, suffix) {
  if (host !== 'remote.' + suffix || suffix.split(':')[0].length > 197 ||
      relayOrigin('https://' + suffix) !== 'https://' + suffix) throw Error('host');
  return {role: 'remote', origin: 'https://' + host};
}

// The relays the controller page may reach, from its public query: each
// r= a wss:// relay with a public DNS name, in its canonical spelling,
// sorted and once. They become the page's only connect-src.
export function remoteRelays(url) {
  if (/%(?![0-9a-f]{2})/i.test(url.search) || url.search.includes('&&') || url.search.endsWith('&')) throw Error('query');
  const relays = [];
  for (const [key, value] of url.searchParams) {
    if (key !== 'r' || !value.startsWith('wss://')) throw Error('query');
    const relay = 'wss://' + relayOrigin('https://' + value.slice(6)).slice(8);
    if (relay !== value || (relays.length && relays[relays.length - 1] >= relay)) throw Error('query');
    relays.push(relay);
  }
  if (relays.length > MAX_RELAYS) throw Error('query');
  return relays;
}

function selectRemote(url, env) {
  const role = remoteRole(url.host, env.VIEWER_HOST);
  let release = current, key;
  if (url.pathname === '/remote') key = 'remote.html';
  else if (url.pathname === '/remote-sw.js') key = 'remote-sw.js';
  else {
    const m = /^\/\.imprint\/viewer\/([A-Za-z0-9._-]+)\/([A-Za-z0-9.-]+)$/.exec(url.pathname);
    if (!m || m[2] === 'remote.html' || m[2] === 'remote-sw.js') throw Error();
    [, release, key] = m;
  }
  if (!Object.hasOwn(releases, release)) throw Error();
  const files = releases[release].files;
  if (!Object.hasOwn(files, key) || !files[key].roles.includes('remote')) throw Error();
  const relays = key === 'remote.html' ? remoteRelays(url) : null;
  if (!relays && url.href.includes('?')) throw Error();
  return {role, relays, release, key, file: files[key]};
}

function select(request, env) {
  const url = new URL(request.url);
  if (url.protocol !== 'https:' || url.username || url.password || url.hash) throw Error();
  if (url.host === 'remote.' + env.VIEWER_HOST) return selectRemote(url, env);
  const entry = url.host === env.VIEWER_HOST;
  const role = entry ? {role: 'entry', origin: url.origin} : roleOf(url.host, env.VIEWER_HOST);
  if ((entry || role.parent) && env.PATH_VIEWER !== 'on') throw Error();
  if (entry && url.href.includes('?')) throw Error();
  const viewer = role.role === 'viewer';
  let release = current, key;
  if (entry && url.pathname === '/') key = 'relay.html';
  else if (entry && !url.pathname.startsWith('/.imprint/viewer/')) {
    role.id = pathID(url, env.VIEWER_HOST);
    key = 'entry.html';
  } else if (url.pathname === '/') key = viewer ? 'viewer.html' : 'bootstrap.html';
  else if (url.pathname === '/sw.js') key = 'sw.js';
  else {
    const m = /^\/\.imprint\/viewer\/([A-Za-z0-9._-]+)\/([A-Za-z0-9.-]+)$/.exec(url.pathname);
    if (!m || ['viewer.html','entry.html','relay.html'].includes(m[2])) throw Error();
    [, release, key] = m;
  }
  if (!Object.hasOwn(releases, release)) throw Error();
  const files = releases[release].files;
  if (!Object.hasOwn(files, key) || !files[key].roles.includes(role.role)) throw Error();
  if (role.parent && url.href.includes('?')) throw Error();
  const params = key === 'viewer.html' ? (role.parent ? {relay: pathRelay(env.VIEWER_HOST)} : routing(url)) : null;
  if (!params && url.href.includes('?')) throw Error();
  return {role, params, release, key, file: files[key]};
}

function security({role, params, relays, release, key, file}) {
  const headers = {...baseHeaders, 'Content-Type': file.mime};
  const common = "default-src 'none'; base-uri 'none'; object-src 'none'; form-action 'none'; ";
  const prefix = role.page + '/.imprint/viewer/' + release + '/';
  const ancestors = role.parent ? role.viewer + ' ' + role.parent : role.viewer;
  if (role.role === 'entry') {
    headers['X-Frame-Options'] = 'DENY';
    headers['Cross-Origin-Opener-Policy'] = 'same-origin';
    if (key === 'relay.html') {
      headers['Content-Security-Policy'] = common + "frame-ancestors 'none'; style-src 'unsafe-inline'; img-src data:;";
    } else if (key === 'entry.html') {
      // The script further narrows frame-src to the exact origin derived
      // from the fragment before creating the only frame.
      headers['Content-Security-Policy'] = common + "frame-ancestors 'none'; style-src 'unsafe-inline'; " +
        'script-src ' + role.origin + '/.imprint/viewer/' + release + "/entry.js; worker-src 'none'; img-src data:; " +
        'frame-src https://*.' + role.origin.slice(8) + ';';
    }
  } else if (role.role === 'remote') {
    const pinned = role.origin + '/.imprint/viewer/' + release + '/';
    if (key === 'remote.html') {
      headers['X-Frame-Options'] = 'DENY';
      headers['Cross-Origin-Opener-Policy'] = 'same-origin';
      // Scripts, styles and images of this release only, and no connection
      // but the named relays' /_remote (ADR 0534).
      headers['Content-Security-Policy'] = common + "frame-ancestors 'none'; script-src " + pinned +
        '; style-src ' + pinned + '; img-src ' + pinned + '; manifest-src ' + pinned + '; worker-src ' + role.origin +
        '/remote-sw.js; connect-src ' + (relays.length ? relays.map(relay => relay + '/_remote/').join(' ') : "'none'") + ';';
    } else if (key === 'remote-sw.js') {
      // The worker fetches only this origin's pages, and only to tell a visit without a network so.
      headers['Content-Security-Policy'] = "default-src 'none'; connect-src 'self'";
    }
  } else if (role.role === 'viewer') {
    if (!role.parent) headers['X-Frame-Options'] = 'DENY';
    headers['Cross-Origin-Opener-Policy'] = 'same-origin';
    if (params) headers['Content-Security-Policy'] = common +
      "script-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors " + (role.parent || "'none'") + "; img-src 'self' data:; " +
      'connect-src ' + params.relay + ' wss:' + params.relay.slice(6) + '; frame-src ' + role.page + ';';
  } else if (key === 'bootstrap.html') {
    headers['Content-Security-Policy'] = common + "worker-src 'self'; script-src " + prefix + 'bootstrap.js; frame-ancestors ' + ancestors;
  } else if (key === 'replica') {
    headers['Content-Security-Policy'] = common + 'script-src ' +
      ['rrweb-replay.js','present.js','replica.js'].map(name => prefix + name).join(' ') +
      "; style-src 'self' 'unsafe-inline' blob: " + cdns + "; font-src 'self' data: blob: " + cdns +
      "; img-src 'self' data: blob: " + cdns + "; media-src 'self' data: blob:; frame-ancestors " + ancestors +
      '; sandbox allow-scripts allow-same-origin';
  } else if (key === 'sw.js') {
    headers['Service-Worker-Allowed'] = '/';
  }
  if (file.immutable) {
    headers['Cross-Origin-Resource-Policy'] = 'same-origin';
    headers['Cache-Control'] = 'public, max-age=31536000, immutable, no-transform';
  }
  return headers;
}

function escapeText(text) {
  return text.replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
}

function viewerHTML(bytes, params, host) {
  // One pass. Replacement text cannot become another placeholder or markup.
  const text = new TextDecoder().decode(bytes);
  const replacements = {
    'Shared with Istaryo': params.title,
    'Open a shared Artifact in your browser with Istaryo.': params.description,
  };
  return text.replace(/Shared with Istaryo|Open a shared Artifact in your browser with Istaryo\./g,
    value => escapeText(replacements[value] || value))
    .replace('<head>', '<head><meta name="viewer-host" content="' + host + '">');
}

async function readBounded(response, limit) {
  const reader = response.body.getReader();
  const bytes = new Uint8Array(limit);
  let length = 0;
  for (;;) {
    const {value, done} = await reader.read();
    if (done) break;
    if (length + value.length > bytes.length) {
      await reader.cancel();
      throw Error();
    }
    bytes.set(value, length);
    length += value.length;
  }
  return bytes.subarray(0, length);
}

async function verified(response, file) {
  if (response.status !== 200 || response.redirected ||
      response.headers.get('Content-Type')?.split(';')[0] !== file.mime.split(';')[0]) throw Error();
  const bytes = await readBounded(response, file.size);
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  if (bytes.length !== file.size || Array.from(digest, b => b.toString(16).padStart(2,'0')).join('') !== file.sha256) throw Error();
  return bytes;
}

async function object(route, env, load, cache, ctx) {
  const {key, file, release} = route;
  const path = '/releases/' + release + '/' + key;
  // A common per-zone key across links, with no visitor data. Only cache
  // verified bytes. Never put the assembled response or its CSP here.
  const cacheKey = new Request('https://viewer-cache.' + env.VIEWER_HOST + path + '/' + file.sha256);
  if (cache) {
    const hit = await cache.match(cacheKey).catch(() => undefined);
    if (hit) return {bytes: await verified(hit, file), result: 'HIT'};
  }
  if (!/^https:\/\/[a-z0-9][a-z0-9-]{1,61}[a-z0-9]\.[a-z0-9-]+\.your-objectstorage\.com$/.test(env.BUCKET_ORIGIN)) throw Error();
  const upstream = await load(new Request(env.BUCKET_ORIGIN + path, {redirect:'manual', credentials:'omit'}));
  const bytes = await verified(upstream, file);
  if (cache) {
    const write = cache.put(cacheKey, new Response(bytes, {headers: {
      'Content-Type': file.mime, 'Cache-Control':'public, max-age=31536000, immutable, no-transform',
    }})).catch(() => undefined);
    if (ctx) ctx.waitUntil(write);
    else await write;
  }
  return {bytes, result: cache ? 'MISS' : 'BYPASS'};
}

// Preview text is public and untrusted. Never pass through provider HTML,
// headers, redirects or a visitor-selected destination. A missing card must
// not prevent the browser from opening the encrypted link.
async function publicPreview(role, suffix, load) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 1500);
  try {
    const target = pathRelay(suffix) + '/api/public-links/v2/' + role.id + '/preview';
    const response = await load(new Request(target, {redirect:'manual', credentials:'omit',
      headers:{Origin:role.origin}, signal:controller.signal}));
    if (response.status !== 200 || response.redirected ||
        response.headers.get('Content-Type')?.split(';')[0] !== 'application/json') return {};
    const bytes = await readBounded(response, 4096);
    const card = JSON.parse(new TextDecoder('utf-8', {fatal:true}).decode(bytes));
    if (!Number.isSafeInteger(card.expires_at) || card.expires_at <= Date.now() / 1000) return {};
    return previewFields(card.title, card.description);
  } catch {
    return {};
  } finally {
    clearTimeout(timeout);
  }
}

export async function serve(request, env, load, cache, ctx) {
  let route;
  try {
    route = select(request, env);
  } catch {
    return refuse(404);
  }
  if (!['GET','HEAD'].includes(request.method)) return refuse(405);
  try {
    const [{bytes, result}, params] = await Promise.all([
      object(route, env, load, cache, ctx),
      route.key === 'entry.html' ? publicPreview(route.role, env.VIEWER_HOST, load) : route.params,
    ]);
    const headers = security(route);
    headers['X-Viewer-Cache'] = result;
    headers['X-Viewer-Release'] = route.release;
    const body = params ? viewerHTML(bytes, params, env.VIEWER_HOST) : bytes;
    return new Response(request.method === 'HEAD' ? null : body, {headers});
  } catch {
    return refuse(503);
  }
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const [label, ...suffix] = url.host.split('.');
    if (env.LEGACY === 'on' && suffix.join('.') === env.VIEWER_HOST &&
        /^[a-z2-7]{24}(-p)?$/.test(label)) return fetch(request);
    return serve(request, env, fetch, caches.default, ctx);
  },
};
