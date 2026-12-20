// The controller page's service worker: what makes it an installable web
// app. It keeps no copy of the page: every visit loads the release the
// gateway serves now (ADR 0506), and only a visit without a network gets a
// short page saying so. It never sees a controller key or a relay frame.
'use strict';

const OFFLINE = `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark"><title>Istaryo remote control</title>
<body style="font: 16px/1.5 system-ui, sans-serif; margin: 2rem 1.25rem"><h1 style="font-size: 1.25rem">You are offline</h1>
<p>The controller reaches your computer through its relay. Connect to the internet, then open it again.</p></body>`;

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

// Each device has its own push registration. The browser has already
// decrypted the RFC 8291 message when this worker receives it.
self.addEventListener('push', event => {
  const device = new URL(self.registration.scope).pathname.match(/^\/push\/([\w-]{43})\/$/)?.[1];
  if (!device || !event.data) return;
  let notice;
  try { notice = event.data.json(); } catch { return; }
  const {kind, session, title} = notice ?? {};
  if (!['needs_you', 'finished'].includes(kind) || typeof session !== 'string' || !/^[\w-]{1,200}$/.test(session)
      || typeof title !== 'string' || !title || title.length > 80) return;
  event.waitUntil(self.registration.showNotification(title, {tag: device + '/' + session, renotify: true, data: {device, session}}));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil(openSession(event.notification.data));
});

async function openSession({device, session}) {
  const pages = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
  const page = pages.find(client => new URL(client.url).pathname === '/remote');
  if (page) {
    page.postMessage({device, session});
    await page.focus();
  } else {
    await self.clients.openWindow('/remote#' + new URLSearchParams({device, session}));
  }
}

self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate') return;
  event.respondWith(fetch(event.request).catch(() => new Response(OFFLINE, {headers: {
    'Content-Type': 'text/html; charset=utf-8',
    'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
    'Cache-Control': 'no-store',
  }})));
});
