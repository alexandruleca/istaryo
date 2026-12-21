import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';

// Ranyar's Search on the desktop Search page's body, over the laptop's memory
// nodes (ADR 0558), and Shared on the desktop's Add to memory card through the
// share outbox (T-hn0qf); a Close a finger can tap, Back from an Artifact to the
// same matches, and answers that come late (T-kd96z). Nothing on the phone page
// asks a laptop's /api.

const now = Math.floor(Date.now() / 1000);
const OFFLINE = 'No paired laptop is reachable. Open Istaryo on your laptop and keep it online.';
const tags = (topics: string[]) => ({ lang: 'markdown', layer: '', kind: 'source', domain: [], topics });
const node = (id: string, title: string, project: string, type: string, source: string, snippet: string, match: string) =>
  ({ id, title, project, type, source, tags: tags(['retries']), time: now - 86400, snippet, score: 0.81, match });

/** ask/search as a laptop of this release answers it through the phone (satellite_home._search_nodes). */
const FOUND = {
  source: 'home', device: 'Studio PC', fingerprint: 'fp-studio', notes: [],
  nodes: [
    node('m-backoff', 'Backoff with jitter for relay uploads', 'orchard-api', 'pattern', 'orchard-api/relay/backoff.go',
      'func nextDelay(try int) time.Duration { base := time.Second << min(try, 6) …', 'hybrid'),
    node('m-ceiling', 'Decision: a ceiling of six tries, then Needs you', 'harbor', 'decision',
      'claude-code/2026-12-01-relay-retry.jsonl', 'Uploads that keep failing stop after six tries…', 'semantic'),
    node('m-resume', 'Resume an upload from the last acknowledged frame', 'harbor', 'finding', 'harbor/sync_ws.py',
      '…resume from the last acknowledged frame instead of the start…', 'lexical'),
  ],
};
/** ask/memory: the whole memory, read on the laptop that found it. */
const memory = (id: string) => {
  const found = FOUND.nodes.find(n => n.id === id)!;
  return { id, title: found.title, project: found.project, type: found.type, source: found.source, tags: found.tags,
    time: found.time, content: `The whole memory ${id}: uploads back off with jitter and stop after six tries.`,
    length: 80, truncated: false, device: 'Studio PC' };
};

type Reply = unknown | ((body: Record<string, unknown>) => unknown);

/** Ranyar unlocked on a fake phone. `replies` answers the phone's views by name, from the request's body when a
 * function, and `asked` keeps each request's view and body; the rest is fakePhone's. */
async function open(page: Page, replies: Record<string, Reply> = {}) {
  const phone = await fakePhone(page, {
    status: { pairs: [{ name: 'Studio PC', workspace: 'team', last: now - 60, error: '', active: false }], pairing: {}, push: null },
    live: [], needs: [], home: { device: 'Studio PC', cloud: null, keeps: true }, chats: { device: 'Studio PC', home: [], phone: [] },
    shares: [], artifacts: [],
  });
  const asked: [string, unknown][] = [];
  await page.route('**/api/satellite/**', async route => {
    const path = new URL(route.request().url()).pathname.slice('/api/satellite/'.length);
    const name = path.split('/').pop()!;
    if (!(name in replies)) return route.fallback();
    const body = route.request().postDataJSON() ?? {};
    asked.push([path, body]);
    const reply = replies[name];
    await route.fulfill({ json: typeof reply === 'function' ? reply(body) : reply });
  });
  await page.goto('/satellite/#dashboard=unlock');
  await expect(page.getByRole('heading', { name: page.viewportSize()!.width >= 768 ? 'Home' : 'Ranyar', level: 1 })).toBeVisible();
  return { ...phone, asked };
}

/** Search: in the sidebar on a landscape tablet, under More on a phone. */
async function search(page: Page) {
  if (page.viewportSize()!.width >= 1024) {
    await page.getByRole('complementary').getByRole('button', { name: /^Search(,|$)/ }).click();
  } else {
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: /^More/ }).click();
    await page.getByRole('button', { name: /^Search(,|$)/ }).click();
  }
  await expect(page.getByRole('heading', { name: 'Search', level: 1 })).toBeVisible();
}

/** Home: in the sidebar on a landscape tablet, in the bottom bar on a phone. */
async function home(page: Page) {
  const wide = page.viewportSize()!.width >= 1024;
  const nav = wide ? page.getByRole('complementary') : page.getByRole('navigation', { name: 'Satellite' });
  await nav.getByRole('button', { name: /^Home(,|$)/ }).first().click();
  await expect(page.getByRole('heading', { name: wide ? 'Home' : 'Ranyar', level: 1, exact: true })).toBeVisible();
}

/** The project, memory type and method filters, set to what `filtered` checks. */
async function filter(page: Page) {
  await page.getByLabel('Filter by project').fill('harbor');
  await page.getByRole('combobox', { name: 'Memory type' }).click();
  await page.getByRole('option', { name: 'decision' }).click();
  await page.getByRole('combobox', { name: 'Search method' }).click();
  await page.getByRole('option', { name: 'Semantic only' }).click();
}

async function filtered(page: Page) {
  await expect(page.getByLabel('Filter by project')).toHaveValue('harbor');
  await expect(page.getByRole('combobox', { name: 'Memory type' })).toHaveText('decision');
  await expect(page.getByRole('combobox', { name: 'Search method' })).toHaveText('Semantic only');
}

/** Shared: Ask's + menu. */
async function shared(page: Page) {
  if (page.viewportSize()!.width >= 1024) await page.getByRole('complementary').getByRole('button', { name: 'New chat' }).click();
  else await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: /^Ask/ }).click();
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Shared' }).click();
  await expect(page.getByRole('heading', { name: 'Shared', level: 1 })).toBeVisible();
}

async function find(page: Page, query: string) {
  const form = page.getByRole('form', { name: 'Search memories' });
  await form.getByLabel('Search query', { exact: true }).fill(query);
  await form.getByRole('button', { name: 'Search', exact: true }).click();
}

const SIZES = { landscape: { width: 1500, height: 900 }, phone: { width: 412, height: 915 } } as const;

for (const [size, viewport] of Object.entries(SIZES)) {
  test.describe(`at ${size} size`, () => {
    test.use({ viewport, hasTouch: true });
    const beside = size === 'landscape';

    test('Search lists the laptop\'s memory nodes with the desktop\'s filters, and a result opens its preview', async ({ page }) => {
      const phone = await open(page, { search: FOUND, memory: (body: { id: string }) => memory(body.id) });
      await search(page);
      // The desktop's query and filters, under the frame's one heading.
      await expect(page.getByRole('heading', { name: 'Search your memory' })).toHaveCount(0);
      await filter(page);
      await find(page, 'relay retry');
      await expect(page.getByRole('status').filter({ hasText: '3 results for “relay retry”' })).toBeVisible();
      expect(phone.asked.filter(([path]) => path === 'ask/search')).toEqual([['ask/search',
        { query: 'relay retry', mode: 'search', nodes: true, filters: { project: 'harbor', type: 'decision', method: 'semantic' } }]]);
      const results = page.getByRole('region', { name: 'Search results' });
      const first = results.getByRole('button', { name: /1\. Backoff with jitter for relay uploads/ });
      await expect(first).toContainText('orchard-api/relay/backoff.go');
      await expect(first).toContainText('hybrid');
      await expect(first).toContainText('func nextDelay');
      await expect(results.getByRole('button', { name: /3\. Resume an upload/ })).toContainText('lexical');
      // The graph is on the laptop.
      await expect(page.getByRole('link', { name: 'Open in graph' })).toHaveCount(0);

      const details = page.getByRole('region', { name: 'Memory details' });
      const opened = () => phone.asked.filter(([path]) => path === 'ask/memory').map(([, body]) => body);
      if (beside) {
        // The first result's preview stands beside the list, read from the laptop that found it.
        await expect(details.getByText('The whole memory m-backoff')).toBeVisible();
        const [list, pane] = [await results.boundingBox(), await details.boundingBox()];
        expect(pane!.x).toBeGreaterThan(list!.x + list!.width - 1);
        await expect(details.getByRole('button', { name: 'Back to results' })).toBeHidden();
      } else {
        // A phone lists the results; nothing is read until one is opened.
        await expect(details).toBeHidden();
        expect(opened()).toEqual([]);
      }
      await results.getByRole('button', { name: /2\. Decision: a ceiling of six tries/ }).click();
      await expect(details.getByText('The whole memory m-ceiling')).toBeVisible();
      await expect(details.getByRole('heading', { name: 'Decision: a ceiling of six tries, then Needs you' })).toBeVisible();
      expect(opened().at(-1)).toEqual({ id: 'm-ceiling', device: 'fp-studio' });
      if (beside) {
        await expect(results).toBeVisible();
      } else {
        // On a phone the preview is the page, and Back returns to the results.
        await expect(results).toBeHidden();
        await expect(page.getByLabel('Search query', { exact: true })).toBeHidden();
        await details.getByRole('button', { name: 'Back to results' }).click();
        await expect(results).toBeVisible();
        await expect(details).toBeHidden();
        await results.getByRole('button', { name: /2\. Decision/ }).click();
      }
      // Open full memory shows what the laptop sent, without the laptop's source reader.
      await details.getByRole('button', { name: 'Open full memory' }).click();
      const dialog = page.getByRole('dialog');
      await expect(dialog).toContainText('The whole memory m-ceiling');
      await expect(dialog.getByRole('button', { name: /Read source/ })).toHaveCount(0);
      // It closes with one Close a finger can tap, in place of the desktop's small X (T-kd96z).
      const close = dialog.getByRole('button', { name: 'Close' });
      await expect(close).toHaveCount(1);
      // Measured once the dialog's zoom-in has ended.
      await dialog.evaluate(el => Promise.all(el.getAnimations({ subtree: true }).map(animation => animation.finished)));
      const box = (await close.boundingBox())!;
      expect(box.width).toBeGreaterThanOrEqual(44);
      expect(box.height).toBeGreaterThanOrEqual(44);
      await close.click();
      await expect(dialog).toHaveCount(0);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
      expect(phone.laptop).toEqual([]);
    });

    test('a laptop that cannot open a memory says why in the preview, and Try again reads it again', async ({ page }) => {
      let refuse = true;
      const phone = await open(page, { search: FOUND, memory: (body: { id: string }) => refuse ? null : memory(body.id) });
      await page.route('**/api/satellite/ask/memory', route => refuse
        ? route.fulfill({ status: 400, json: { error: 'Studio PC is not reachable, and it holds this memory.' } }) : route.fallback());
      await search(page);
      await find(page, 'relay retry');
      await page.getByRole('region', { name: 'Search results' }).getByRole('button', { name: /1\. Backoff/ }).click();
      const details = page.getByRole('region', { name: 'Memory details' });
      await expect(details.getByRole('alert', { name: 'Memory error' })).toContainText('Studio PC is not reachable, and it holds this memory.');
      await expect(details.getByRole('button', { name: 'Open full memory' })).toHaveCount(0);
      refuse = false;
      await details.getByRole('button', { name: 'Try again' }).click();
      await expect(details.getByText('The whole memory m-backoff')).toBeVisible();
      expect(phone.laptop).toEqual([]);
    });

    test('an older laptop\'s text shows as text', async ({ page }) => {
      const phone = await open(page, { search: { source: 'home', device: 'Studio PC', text: '[1] decision: six tries, then Needs you' } });
      await search(page);
      await find(page, 'relay retry');
      await expect(page.getByText('From Studio PC')).toBeVisible();
      await expect(page.getByText('[1] decision: six tries, then Needs you')).toBeVisible();
      await expect(page.getByRole('region', { name: 'Search results' })).toHaveCount(0);
      await expect(page.getByText(/results? for/)).toHaveCount(0);
      expect(phone.laptop).toEqual([]);
    });

    test('with no laptop reachable it searches the phone\'s own Notes, Board and Artifacts, says so, and an Artifact opens and goes back to them', async ({ page }) => {
      const phone = await open(page, {
        search: { source: 'local', reason: OFFLINE, results: [
          { kind: 'Note', id: 'n-trip', title: 'Relay trip notes', excerpt: 'retry the relay after six tries' },
          { kind: 'Task', id: 'T-relay', title: 'Retry uploads when the relay drops', excerpt: 'relay retry with backoff' },
          { kind: 'Artifact', id: 'A-relay', title: 'Relay retry diagram', excerpt: 'How the relay retries' },
        ] },
        artifact: { title: 'Relay retry diagram', version: 'v1', files: ['index.md'], path: 'index.md', type: 'text/markdown',
          text: '# Relay retry\n\nSix tries, then Needs you.', comments: [], versions: [], discussion: { comments: [] } },
      });
      await search(page);
      await filter(page);
      await find(page, 'relay retry');
      const local = page.getByRole('region', { name: 'Matches on this device' });
      await expect(local.getByRole('alert')).toHaveText(OFFLINE);
      await expect(local.getByRole('status')).toHaveText('Searched this phone\'s own Notes, Board and Artifacts instead, for exact matches.');
      await expect(local.getByRole('article').filter({ hasText: 'Relay trip notes' })).toContainText('Note · n-trip');
      await expect(local.getByRole('article').filter({ hasText: 'Retry uploads when the relay drops' })).toContainText('Task · T-relay');
      await expect(page.getByRole('region', { name: 'Search results' })).toHaveCount(0);
      await local.getByRole('button', { name: /Relay retry diagram/ }).click();
      // It opens in the Artifacts page's viewer (T-27c02), which reads it from this phone; its rendering has its own specs.
      await expect(page.getByRole('region', { name: 'Artifact' })).toBeVisible();
      await expect.poll(() => phone.asked.filter(([path]) => path === 'read/artifact').map(([, body]) => (body as { id: string }).id))
        .toEqual(['A-relay']);

      // Its Back returns to Search as it was: the query, the filters and the matches, without searching again (T-kd96z).
      await page.getByRole('region', { name: 'Artifact' }).getByRole('button', { name: 'Back to Search' }).click();
      await expect(page.getByRole('heading', { name: 'Search', level: 1 })).toBeVisible();
      await expect(page.getByRole('region', { name: 'Artifact' })).toHaveCount(0);
      await expect(page.getByLabel('Search query', { exact: true })).toHaveValue('relay retry');
      await filtered(page);
      await expect(local.getByRole('alert')).toHaveText(OFFLINE);
      await expect(local.getByRole('article')).toHaveCount(2);
      await expect(local.getByRole('article').filter({ hasText: 'Relay trip notes' })).toContainText('Note · n-trip');
      await expect(local.getByRole('button', { name: /Relay retry diagram/ })).toBeVisible();
      expect(phone.asked.filter(([path]) => path === 'ask/search')).toHaveLength(1);

      // Search chosen from the menu starts empty, as the desktop's /search does.
      await home(page);
      await search(page);
      await expect(page.getByLabel('Search query', { exact: true })).toHaveValue('');
      await expect(page.getByLabel('Filter by project')).toHaveValue('');
      await expect(local).toHaveCount(0);
      expect(phone.laptop).toEqual([]);
    });

    test('Shared is the desktop\'s Add to memory card for a web page or text, sent through the share outbox', async ({ page }) => {
      let outbox: object[] = [];
      const phone = await open(page, {
        shares: () => outbox,
        share: (body: { text: string }) => (outbox = [{ id: `s${outbox.length + 1}`, at: now, state: 'waiting', error: '', device: '',
          kind: body.text.startsWith('http') ? 'URL' : 'Text', preview: body.text }, ...outbox]),
      });
      await shared(page);
      const card = page.locator('[data-slot="card"]').filter({ has: page.getByRole('heading', { name: 'Add to memory' }) });
      await expect(card).toBeVisible();
      // Only what the outbox carries, and none of the laptop's own pages.
      const ways = card.getByRole('group', { name: 'Add to memory' }).getByRole('button');
      await expect(ways).toHaveCount(2);
      await expect(ways.nth(0)).toContainText('Web page');
      await expect(ways.nth(1)).toContainText('Text');
      await expect(card.getByRole('link')).toHaveCount(0);
      await expect(page.getByRole('link', { name: 'Open in graph' })).toHaveCount(0);

      await ways.filter({ hasText: 'Web page' }).click();
      await expect(card.getByLabel('Project (optional)')).toHaveCount(0);
      await card.getByLabel('URL').fill('the relay guide');
      await card.getByRole('button', { name: 'Send to memory' }).click();
      await expect(card).toContainText('Enter a web address that starts with https:// or http://.');
      await card.getByLabel('URL').fill('https://example.org/relay-guide');
      await card.getByRole('button', { name: 'Send to memory' }).click();
      await expect(card.getByRole('status')).toContainText('Kept on this phone for your laptop.');
      await expect(page.getByRole('article').filter({ hasText: 'https://example.org/relay-guide' })).toContainText('Waiting for your laptop');

      await ways.filter({ hasText: 'Text' }).click();
      await card.getByLabel('Text', { exact: true }).fill('The relay retries six times, then asks.');
      await card.getByRole('button', { name: 'Send to memory' }).click();
      await expect(page.getByRole('article').filter({ hasText: 'The relay retries six times, then asks.' })).toBeVisible();
      expect(phone.asked.filter(([path]) => path === 'ask/share').map(([, body]) => body)).toEqual([
        { text: 'https://example.org/relay-guide' }, { text: 'The relay retries six times, then asks.' }]);
      expect(phone.laptop).toEqual([]);
    });
  });
}

/** A reply the route holds until `release`; `sent` settles once the held reply has reached the page. */
function held() {
  let release!: () => void, sent!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const done = new Promise<void>(resolve => { sent = resolve; });
  return { gate, release, sent, done };
}

/** Lets the page take a reply that has reached it: its fetch, its JSON and the render after. */
async function settle(page: Page) {
  await page.evaluate(() => new Promise(resolve => setTimeout(resolve, 150)));
}

test.describe('answers that come late', () => {
  test.use({ viewport: SIZES.landscape, hasTouch: true });

  test('a first search answered after a second one leaves only the second\'s results', async ({ page }) => {
    const phone = await open(page, { memory: (body: { id: string }) => memory(body.id) });
    const first = held();
    await page.route('**/api/satellite/ask/search', async route => {
      const { query } = route.request().postDataJSON() as { query: string };
      if (query !== 'relay backoff') return route.fulfill({ json: { ...FOUND, nodes: FOUND.nodes.slice(1) } });
      await first.gate;
      await route.fulfill({ json: { ...FOUND, nodes: FOUND.nodes.slice(0, 1) } });
      first.sent();
    });
    await search(page);
    await find(page, 'relay backoff');
    const status = page.getByRole('status').filter({ hasText: /Searching for|results? for/ });
    await expect(status).toHaveText('Searching for “relay backoff”…');
    // A second search while the first is in flight.
    const box = page.getByLabel('Search query', { exact: true });
    await box.fill('retry ceiling');
    await box.press('Enter');
    const results = page.getByRole('region', { name: 'Search results' });
    await expect(status).toHaveText('2 results for “retry ceiling”');
    await expect(results.getByRole('button')).toHaveCount(2);
    // The first answer comes now, and changes nothing.
    first.release();
    await first.done;
    await settle(page);
    await expect(status).toHaveText('2 results for “retry ceiling”');
    await expect(results.getByRole('button')).toHaveCount(2);
    await expect(results).not.toContainText('Backoff with jitter');
    await expect(results.getByRole('button', { name: /1\. Decision: a ceiling of six tries/ })).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });

  test('a result tapped while another\'s memory is read shows the tapped one', async ({ page }) => {
    const phone = await open(page, { search: FOUND });
    const first = held();
    await page.route('**/api/satellite/ask/memory', async route => {
      const { id } = route.request().postDataJSON() as { id: string };
      if (id !== 'm-backoff') return route.fulfill({ json: memory(id) });
      await first.gate;
      await route.fulfill({ json: memory(id) });
      first.sent();
    });
    await search(page);
    await find(page, 'relay retry');
    // The first result opens beside the list, and its memory is still being read.
    const details = page.getByRole('region', { name: 'Memory details' });
    await expect(details.getByRole('status')).toHaveText('Opening this memory…');
    await page.getByRole('region', { name: 'Search results' }).getByRole('button', { name: /2\. Decision/ }).click();
    await expect(details.getByText('The whole memory m-ceiling')).toBeVisible();
    first.release();
    await first.done;
    await settle(page);
    await expect(details.getByText('The whole memory m-ceiling')).toBeVisible();
    await expect(details).not.toContainText('The whole memory m-backoff');
    expect(phone.laptop).toEqual([]);
  });
});
