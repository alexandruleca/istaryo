'use strict';
// The shared top-level origin has no Artifact files, storage or service
// worker. Only the derived viewer origin receives the browser fragment.
// Pasting the complete link into a tab open at its keyless address
// changes only the fragment. Recompute the policy in a fresh document.
window.addEventListener('hashchange', () => location.reload());
(async () => {
  const suffix = document.querySelector('meta[name=viewer-host]').content;
  const url = new URL(location.href);
  const viewer = await ExternalViewer.pathViewer(url, suffix);
  const policy = document.createElement('meta');
  policy.httpEquiv = 'Content-Security-Policy';
  policy.content = 'frame-src ' + viewer;
  document.head.append(policy);
  const frame = document.createElement('iframe');
  frame.title = 'Shared Istaryo Artifact';
  frame.referrerPolicy = 'no-referrer';
  frame.src = viewer + '/' + url.hash;
  document.body.replaceChildren(frame);
})().catch(() => {
  document.querySelector('[role=status]').textContent =
    'Open the complete link you received, including the key after the # sign.';
});
