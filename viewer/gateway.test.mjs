import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {serve, current, releases} from '../dist/viewer/gateway.mjs';

const suffix = 'quentistaryo.com';
const id = 'a'.repeat(24);
const label = 'v-' + id + '-' + 'b'.repeat(26);
const root = 'https://' + label + '.' + suffix + '/';
const page = root.replace(label, label + '-p');
const base = root + '?r=https%3A%2F%2Fsync.example.com%3A9443';
const pinned = '.imprint/viewer/' + current + '/';
const env = {VIEWER_HOST: suffix, BUCKET_ORIGIN: 'https://test.nbg1.your-objectstorage.com'};
function get(url, options = {}, fetcher) {
  return serve(new Request(url,options), env, fetcher || (async request => {
    assert.equal(request.headers.get('cookie'), null);
    assert.equal(request.headers.get('authorization'), null);
    assert.equal(request.redirect, 'manual');
    const key = request.url.split('/').pop();
    assert.equal(request.url, env.BUCKET_ORIGIN + '/releases/' + current + '/' + key);
    const file = releases[current].files[key];
    return new Response(readFileSync('dist/viewer/releases/' + current + '/' + key), {headers:{'Content-Type':file.mime}});
  }));
}

test('chat crawlers read escaped opt-out preview fields from the first HTML response', async () => {
  const title = 'Știință & <script>alert("x")</script>';
  const response = await get(base + '&title=' + encodeURIComponent(title) + '&description=Plan%20nou',
    {headers:{cookie:'secret', authorization:'secret'}});
  const html = await response.text();
  assert.equal(response.status, 200);
  assert.match(html,/property="og:title" content="Știință &amp; &lt;script&gt;/);
  assert.match(html,/name="twitter:description" content="Plan nou"/);
  assert.ok(!html.includes(title));
  assert.ok(!html.includes('secret'));
  assert.ok(html.includes(pinned + 'viewer.js'));
  assert.ok(response.headers.get('Content-Security-Policy').includes('connect-src https://sync.example.com:9443 wss://sync.example.com:9443;'));
  const generic = await get(base);
  assert.match(await generic.text(),/property="og:title" content="Shared with Istaryo"/);
  assert.equal((await get(base,{method:'HEAD'})).status,200);
});

test('roles and routes are closed and storage errors never proxy to a relay', async () => {
  let calls = 0;
  const fail = async () => { calls++; return Response.redirect('https://sync.example.com'); };
  for (const bad of [root,base+'&r=x',root+'?r=https://localhost',root+'viewer.js?x',root+'sw.js',
    root+pinned+'sw.js', page+pinned+'viewer.js',page+'?r=https://a.com',page+'/.imprint/secret',
    root+pinned+'%2fviewer.js',root+pinned+'constructor',root.replace(label,'random'),base.replace(suffix,suffix+'.evil')]) {
    assert.equal((await get(bad,{},fail)).status,404,bad);
  }
  assert.equal((await get(base,{method:'POST'},fail)).status,405);
  assert.equal(calls,0);
  assert.equal((await get(base,{},fail)).status,503);
  assert.equal(calls,1);
  assert.equal((await get(base,{},async () => new Response('forged',{headers:{'Content-Type':'text/html'}}))).status,503);
  for (const [role,host] of [['viewer',root],['page',page]]) {
    for (const key of Object.keys(releases[current].files)) {
      if (!releases[current].files[key].roles.includes(role) || key === 'viewer.html') continue;
      const response = await get(host+pinned+key);
      assert.equal(response.status,200,key);
      if (key === 'sw.js') assert.equal(response.headers.get('Service-Worker-Allowed'),'/');
      if (key==='bootstrap.html'||key==='replica') assert.ok(response.headers.get('Content-Security-Policy').includes('frame-ancestors '+root.slice(0,-1)));
    }
  }
});

test('two links and different relay origins reuse only the verified object', async () => {
  const values = new Map();
  const cache = {async match(k) {return values.get(k.url)?.clone();}, async put(k,v) {values.set(k.url,v);}};
  let calls = 0;
  async function load() {
    calls++;
    return new Response(readFileSync('dist/viewer/releases/' + current + '/viewer.html'), {headers:{'Content-Type':'text/html'}});
  }
  const first = await serve(new Request(base+'&title=Private&description=Notes'),env,load,cache);
  assert.match(await first.text(),/Private/);
  const next = await serve(new Request(base.replace(id,'b'.repeat(24)).replace('sync.','other.')),env,load,cache);
  assert.equal(next.headers.get('X-Viewer-Cache'),'HIT');
  assert.match(next.headers.get('Content-Security-Policy'),/other\.example/);
  assert.doesNotMatch(await next.text(),/Private|Notes/);
  assert.equal(calls,1);
});

test('the bootstrap, worker and replica stay on the selected release', async () => {
  const script = async name => (await get(page + pinned + name)).text();
  const bootstrap = await script('bootstrap.js');
  assert.ok(bootstrap.includes('/' + pinned + 'sw.js'));
  for (const name of ['bootstrap.html', 'replica']) {
    const html = await script(name);
    const dependencies = [...html.matchAll(/(?:src|href)="([^"]+)"/g)];
    assert.ok(dependencies.length);
    for (const [, path] of dependencies) {
      assert.ok(path.startsWith('/' + pinned), path);
      assert.equal((await get(page + path.slice(1))).status,200);
    }
  }
  assert.match((await get(page + pinned + 'sw.js')).headers.get('Cache-Control'), /no-store/);
  assert.match((await get(root + pinned + 'viewer.js')).headers.get('Cache-Control'), /immutable/);
  assert.equal((await get(page + pinned.replace(current,'missing') + 'sw.js')).status,404);
});

test('the controller page has its own origin, this release only and no connection but its relays', async () => {
  const remote = 'https://remote.' + suffix;
  const relays = ['wss://sync.example.com:9443', 'wss://sync.quentistaryo.com'];
  const shown = await get(remote + '/remote?' + relays.map(r => 'r=' + encodeURIComponent(r)).join('&'));
  assert.equal(shown.status, 200);
  const csp = shown.headers.get('Content-Security-Policy');
  const prefix = remote + '/' + pinned;
  assert.match(csp, new RegExp(`script-src ${prefix.replace(/\./g, '\\.')};`));
  assert.ok(csp.includes(`connect-src wss://sync.example.com:9443/_remote/ wss://sync.quentistaryo.com/_remote/;`), csp);
  assert.ok(csp.includes("frame-ancestors 'none'") && csp.includes('worker-src ' + remote + '/remote-sw.js;'), csp);
  assert.doesNotMatch(csp, /unsafe|'self'|\*/);
  assert.equal(shown.headers.get('X-Frame-Options'), 'DENY');
  assert.equal(shown.headers.get('Cache-Control'), 'no-store, no-transform');
  const html = await shown.text();
  for (const name of ['remote.mjs', 'remote.css', 'remote.webmanifest', 'remote-icon-192.png']) {
    assert.ok(html.includes('"/' + pinned + name + '"'), name);
  }
  // Without a relay it reaches nothing; the page asks for itself with its relays.
  assert.match((await get(remote + '/remote')).headers.get('Content-Security-Policy'), /connect-src 'none';/);
  const worker = await get(remote + '/remote-sw.js');
  assert.equal(worker.status, 200);
  assert.match(worker.headers.get('Cache-Control'), /no-store/);
  assert.equal(worker.headers.get('Content-Security-Policy'), "default-src 'none'; connect-src 'self'");
  for (const name of ['remote.mjs', 'remote-channel.mjs', 'remote.webmanifest', 'remote-icon-512.png']) {
    const response = await get(remote + '/' + pinned + name);
    assert.equal(response.status, 200, name);
    assert.match(response.headers.get('Cache-Control'), /immutable/);
    assert.equal(response.headers.get('Content-Type'), releases[current].files[name].mime);
  }
  const manifest = await (await get(remote + '/' + pinned + 'remote.webmanifest')).json();
  assert.equal(manifest.start_url, '/remote');
  assert.equal(manifest.display, 'standalone');
  for (const bad of [
    remote + '/', remote + '/remote?r=ws%3A%2F%2Fsync.example.com', remote + '/remote?r=wss%3A%2F%2F127.0.0.1%3A8430',
    remote + '/remote?r=wss%3A%2F%2Fsync.example.com%2F', remote + '/remote?r=wss%3A%2F%2Fsync.example.com%3A443',
    remote + '/remote?r=wss%3A%2F%2Fb.example.com&r=wss%3A%2F%2Fa.example.com',
    remote + '/remote?r=wss%3A%2F%2Fa.example.com&r=wss%3A%2F%2Fa.example.com',
    remote + '/remote?' + ['a', 'b', 'c', 'd', 'e'].map(l => 'r=wss%3A%2F%2F' + l + '.example.com').join('&'),
    remote + '/remote?title=x', remote + '/remote-sw.js?x', remote + '/' + pinned + 'remote.html',
    remote + '/' + pinned + 'remote-sw.js', remote + '/' + pinned + 'viewer.js', remote + '/' + pinned + 'sw.js',
    root + pinned + 'remote.mjs', page + pinned + 'remote.mjs',
    'https://remote.' + suffix + '.evil.example/remote', 'https://remote2.' + suffix + '/remote',
  ]) {
    assert.equal((await get(bad)).status, 404, bad);
  }
});

test('path links render only the live public card, with no visitor data in the lookup', async () => {
  const url = 'https://' + suffix + '/' + id;
  const active = {...env, PATH_VIEWER:'on'};
  const card = {title:'Plans <script> & "notes"',description:'It’s public',expires_at:Math.floor(Date.now()/1000)+3600};
  const calls = [];
  let preview = () => Response.json(card);
  const load = async request => {
    calls.push(request);
    if (request.url.endsWith('/preview')) return preview();
    const path = new URL(request.url).pathname;
    return new Response(readFileSync('dist/viewer'+path), {headers:{'Content-Type':'text/html'}});
  };
  const entry = async (target=url, method='GET') => serve(new Request(target,{method,headers:{
    Cookie:'secret', Authorization:'secret', Referer:'https://example.com/secret',
  }}), active, load);
  assert.equal((await get(url)).status,404);
  // Not a name made of a to f: the addresses hold the release, whose commit ID could spell it.
  const named = url.replace(id, 'zoe-4k7m2x/' + id);
  for (const bad of [named+'/', named+'?title=spoof', named.replace('zoe','istaryo'), named.replace('-4k7m2x',''),
    url+'/', url+'?title=spoof', url+'?r=https://evil.com', url.toUpperCase(),
    url.replace(id,'sw.js'),url.replace(id,pinned+'entry.html'),url.replace(id,pinned+'viewer.js')]) {
    assert.equal((await entry(bad)).status,404,bad);
  }
  assert.equal((await entry(url,'POST')).status,405);
  assert.equal(calls.length,0);
  const result = await entry();
  assert.equal(result.status,200);
  assert.equal(result.headers.get('Cache-Control'),'no-store, no-transform');
  assert.equal(result.headers.get('Referrer-Policy'),'no-referrer');
  assert.equal(result.headers.get('X-Frame-Options'),'DENY');
  assert.equal(calls.length,2);
  const lookup = calls.find(r=>r.url.endsWith('/preview'));
  assert.equal(lookup.url, 'https://sync.' + suffix + '/api/public-links/v2/' + id + '/preview');
  assert.equal(lookup.redirect,'manual');
  assert.equal(lookup.credentials,'omit');
  assert.deepEqual(Object.fromEntries(lookup.headers),{origin:'https://'+suffix});
  const html = await result.text();
  assert.ok(html.includes('property="og:title" content="Plans &lt;script&gt; &amp; &quot;notes&quot;"'));
  assert.ok(html.includes('name="twitter:description" content="It’s public"'));
  assert.ok(html.includes(pinned+'entry.js'));
  assert.doesNotMatch(html,/secret|<script>|v=2|\?r=/);
  for (preview of [()=>Response.json({...card,expires_at:1}), ()=>Response.json({...card,title:'x'.repeat(101)}),
    ()=>Response.json({...card,description:'a\nb'}), ()=>Response.json({...card,pad:' '.repeat(4096)}),
    ()=>Response.redirect('https://evil.com/'),()=>new Response('not json'),()=>{throw Error('offline');},
    ...[404,410,503].map(status=>()=>new Response('',{status}))]) {
    const generic = await entry();
    assert.equal(generic.status,200);
    assert.match(await generic.text(),/property="og:title" content="Shared with Istaryo"/);
  }
  assert.equal(await (await entry(url,'HEAD')).text(),'');
  // A link name in the path opens the same card, and the relay is not told it.
  preview = () => Response.json(card);
  const before = calls.length;
  assert.match(await (await entry(named)).text(),/property="og:title" content="Plans/);
  assert.ok(calls.slice(before).some(r=>r.url===lookup.url));
  assert.ok(calls.every(r=>!r.url.includes('zoe')));
});
