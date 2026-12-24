import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { rewriteDocImage, rewriteDocLink } from './doc-links.mjs';

const source = path => fileURLToPath(new URL('../../docs/' + path, import.meta.url));

test('repository Markdown links become actual routes including custom slugs and anchors', () => {
  assert.equal(rewriteDocLink('sync.md#direction-who-sends', source('README.md')), '/sync/#direction-who-sends');
  assert.equal(rewriteDocLink('benchmarks.md', source('README.md')), '/docs/benchmarks/');
  assert.equal(rewriteDocLink('adr/README.md', source('README.md')), '/adr/readme/');
  assert.equal(rewriteDocLink('../sync.md', source('adr/0020-explicit-pairing-and-automatic-workspace-sync.md')), '/sync/');
});

test('source references point to GitHub; external URLs, page anchors and absent files stay intact', () => {
  assert.equal(rewriteDocLink('../imprint/sync_ws.py', source('sync.md')), 'https://github.com/alexandruleca/istaryo/blob/main/imprint/sync_ws.py');
  for (const url of ['https://example.com/docs.md', '/benchmarks/', '#section', 'missing.md']) {
    assert.equal(rewriteDocLink(url, source('sync.md')), url);
  }
});

test('an image of the site keeps one path that works on GitHub and through the site\'s symlink', () => {
  // Any file under site/src will do; this one outlives the screenshots.
  const page = fileURLToPath(new URL('../src/content/docs/guides/search-your-memory.md', import.meta.url));
  assert.equal(rewriteDocImage('../../site/src/styles/global.css', page), '../../../styles/global.css');
  assert.equal(rewriteDocImage('../../site/src/styles/global.css', source('guides/search-your-memory.md')), '../../site/src/styles/global.css');
  for (const url of ['https://example.com/a.png', '/a.png', '../assets/voice/echo-companion-preview.png', '../../site/src/assets/missing.png']) {
    assert.equal(rewriteDocImage(url, page), url);
  }
});
