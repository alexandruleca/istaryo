import { expect, test, type Page } from '@playwright/test';

// Ranyar's Artifacts library (T-kmp10): the desktop's cards in a grid, C's
// rows as the list option, B's list pane beside the open Artifact on a
// landscape tablet, thumbnails read lazily from the phone, the Kind's poster
// when there is none.
const SIZES = {
  landscape: { width: 1500, height: 900 },
  portrait: { width: 900, height: 1500 },
  phone: { width: 412, height: 915 },
} as const;
type Size = keyof typeof SIZES;
const COLUMNS: Record<Size, number> = { landscape: 3, portrait: 2, phone: 1 };

const now = Math.floor(Date.now() / 1000);
const H = 3600, D = 86400;
// A 16x10 PNG: what read/artifact-thumbnail answers, base64.
const PNG = 'iVBORw0KGgoAAAANSUhEUgAAABAAAAAKCAIAAAAy3EnLAAAAE0lEQVR4nGMQyWsiCTGMahiaGgBKv6KBeN+T4wAAAABJRU5ErkJggg==';

const agent = { kind: 'agent', name: 'Quillfox', client: 'claude-code' };
const card = (id: string, kind: string, title: string, description: string, extra: Record<string, unknown> = {}) => ({
  id, kind, title, description, project: 'tidewater-web', tags: [], pinned: false, created_at: now - 30 * D, updated_at: now - 2 * H,
  number: 1, latest: `${id}-v1`, by: agent, created_by: agent, thumbnail: true, link: '', latest_note: '', comments_open: 0,
  links_live: 0, demos: 0, ...extra,
});

// Pinned first, then the newest, as read/artifacts lists them.
const CARDS = [
  card('A-w3e7r', 'page', 'Weekly metrics: bookings and refunds', 'Bookings, conversion and refunds for the week.', { pinned: true, number: 12 }),
  card('A-r7k2m', 'deck', 'Tidewater Q1 roadmap review', 'Eight slides for the product review on 14 January.',
    { number: 4, comments_open: 3, links_live: 1, latest_note: 'Funnel slide with December numbers' }),
  card('A-n9u2f', 'deck', 'Onboarding interviews: what we heard', 'Twelve interviews grouped into five themes.', { thumbnail: false }),
  // Says it has a thumbnail, but sync has not brought its file yet.
  card('A-c4n8p', 'canvas', 'Checkout redesign: six screens', 'The two-step checkout on a phone.', { comments_open: 2, updated_at: now - 5 * H }),
  // Its thumbnail read fails.
  card('A-p2q9w', 'page', 'Pricing page: three tiers', 'Starter, Team and Business.', { updated_at: now - 6 * H }),
  ...Array.from({ length: 10 }, (_, i) => card(`A-e${i}`, 'document', `Archive note ${i}`, `An older document, number ${i}.`,
    { updated_at: now - (20 + i) * D, project: 'orchard-api' })),
];

type Reads = { thumbs: string[]; opened: string[] };

async function open(page: Page, size: Size, hash = '', extra: Record<string, (body: Record<string, string>) => unknown> = {}) {
  const reads: Reads = { thumbs: [], opened: [] };
  const answers: Record<string, (body: Record<string, string>) => unknown> = {
    status: () => ({ pairs: [{ name: 'Workstation', workspace: 'team', last: now - 120, error: '', active: false }], pairing: {}, push: null }),
    live: () => [], needs: () => [], history: () => [], artifacts: () => CARDS,
    'artifact-thumbnail': body => {
      reads.thumbs.push(body.id);
      if (body.id === 'A-c4n8p') return { type: null, image: null, missing: 'not synced to this device yet' };
      if (body.id === 'A-p2q9w') return null;
      return { type: 'image/png', image: PNG };
    },
    artifact: body => {
      reads.opened.push(body.id);
      const found = CARDS.find(c => c.id === body.id)!;
      return { ...found, version: found.latest, path: 'notes.txt', files: ['notes.txt'], type: 'text/plain', image: null,
        text: `Body of ${body.id}`, comments: [], versions: [], discussion: { comments: [] } };
    },
    ...extra,
  };
  await page.route('**/api/**', async route => {
    const req = route.request();
    const name = new URL(req.url()).pathname.split('/').pop()!;
    const answer = answers[name]?.(req.postDataJSON() ?? {});
    if (answer === null) return route.fulfill({ status: 500, json: { error: 'Could not read this device.' } });
    await route.fulfill({ json: answer ?? {} });
  });
  await page.goto('about:blank');
  await page.goto('/satellite/#dashboard=unlock' + hash);
  if (!hash) {
    // A phone names Home in its top bar; from 768 px the page frame's header does (ADR 0559).
    await expect(page.getByRole('heading', { name: /^(Ranyar|Home)$/, level: 1 })).toBeVisible();
    await reach(page, size);
  }
  // An Artifact opened at once fills a phone, its own bar in place of the page's header (T-x3qvx).
  await expect(hash ? page.getByRole('region', { name: 'Artifact' }) : page.getByRole('heading', { name: 'Artifacts', level: 1 })).toBeVisible();
  return reads;
}

/** Artifacts from the sidebar, the rail's menu or the phone's More. */
async function reach(page: Page, size: Size) {
  if (size === 'landscape') return page.getByRole('complementary').getByRole('button', { name: /^Artifacts/ }).click();
  if (size === 'portrait') {
    await page.getByRole('button', { name: 'Menu', exact: true }).click();
    return page.getByRole('dialog', { name: 'Menu' }).getByRole('button', { name: /^Artifacts/ }).click();
  }
  await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More', exact: true }).click();
  return page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: /^Artifacts/ }).click();
}

const cardOf = (page: Page, title: string) => page.getByRole('button', { name: new RegExp(`^${title}`) });
const library = (page: Page) => page.locator('[data-layout=gallery], [data-layout=list]');
const back = (page: Page) => page.getByRole('button', { name: /Back|All Artifacts/ }).first();

/** Buttons, fields and chips smaller than 44 px, in the page below the header. */
async function smallTargets(page: Page) {
  return page.locator('#satellite-page').locator('button, input, select, [role=tab]').evaluateAll(elements => elements.flatMap(element => {
    const box = element.getBoundingClientRect();
    if (!box.width || !box.height || getComputedStyle(element).visibility === 'hidden') return [];
    return box.width < 43.5 || box.height < 43.5
      ? [`${element.tagName} "${(element.getAttribute('aria-label') || element.textContent || '').trim().slice(0, 30)}" ${box.width}x${box.height}`] : [];
  }));
}

/** How many columns the gallery has: the distinct left edges of its cards. */
async function columns(page: Page) {
  const lefts = await page.locator('[data-density=gallery] > li').evaluateAll(items => items.map(item => Math.round(item.getBoundingClientRect().left)));
  return new Set(lefts).size;
}

for (const [size, viewport] of Object.entries(SIZES) as [Size, typeof SIZES[Size]][]) {
  test.describe(`at ${size} size`, () => {
    test.use({ viewport, hasTouch: true });

    test('the library shows the desktop cards with their thumbnails or posters, in the chosen columns', async ({ page }) => {
      const reads = await open(page, size);
      expect(await columns(page)).toBe(COLUMNS[size]);
      // One grid, pinned first and then the newest, as the desktop's gallery.
      await expect(page.locator('[data-density=gallery]')).toHaveCount(1);
      await expect(page.locator('[data-density=gallery] > li').first()).toContainText('Weekly metrics');

      // Kind, title, description, when it changed and its Comments.
      const deck = cardOf(page, 'Tidewater Q1 roadmap review');
      await expect(deck).toHaveAccessibleName('Tidewater Q1 roadmap review, 3 open Comments, 1 live Public link');
      await expect(deck.getByText('Deck', { exact: true })).toBeVisible();
      await expect(deck.getByText('Eight slides for the product review on 14 January.')).toBeVisible();
      await expect(deck.getByText('v4 · Funnel slide with December numbers')).toBeVisible();
      await expect(deck.locator('time')).toHaveText('2 h ago');
      await expect(deck.locator('[data-signal=comments]')).toContainText('3');
      await expect(deck.locator('img[data-thumb=image]')).toHaveAttribute('src', `data:image/png;base64,${PNG}`);

      // No thumbnail, one not synced yet, and one whose read failed: each the Kind's poster.
      await cardOf(page, 'Pricing page: three tiers').scrollIntoViewIfNeeded();
      for (const title of ['Onboarding interviews: what we heard', 'Checkout redesign: six screens', 'Pricing page: three tiers']) {
        await expect(cardOf(page, title).locator('[data-thumb=poster]')).toBeVisible();
        await expect(cardOf(page, title).locator('img')).toHaveCount(0);
      }
      expect(reads.thumbs).not.toContain('A-n9u2f');
      expect(await smallTargets(page)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width);
    });

    test('the list option shows compact rows with thumbnails, and search and Kind narrow the library', async ({ page }) => {
      await open(page, size);
      await page.getByRole('button', { name: 'List', exact: true }).click();
      await expect(page.locator('[data-density=list]').first()).toBeVisible();
      await expect(page.locator('[data-density=gallery]')).toHaveCount(0);
      // Rows come grouped by when they changed.
      await expect(page.getByRole('region', { name: 'Pinned' }).getByRole('button')).toHaveText([/^Weekly metrics/]);
      await expect(page.getByRole('region', { name: 'This week' }).getByRole('button')).toHaveCount(4);
      await expect(page.getByRole('region', { name: 'Earlier' }).getByRole('button')).toHaveCount(10);
      const row = cardOf(page, 'Tidewater Q1 roadmap review');
      await expect(row.locator('img[data-thumb=image]')).toBeVisible();
      await expect(row.getByText('Eight slides for the product review on 14 January.')).toBeVisible();
      expect(await smallTargets(page)).toEqual([]);
      await page.getByRole('button', { name: 'Gallery', exact: true }).click();
      await expect(page.locator('[data-density=gallery]').first()).toBeVisible();

      const kinds = page.getByRole('group', { name: 'Kind' });
      await expect(kinds.getByRole('button')).toHaveText(['All15', 'Decks2', 'Canvases1', 'Pages2', 'Documents10']);
      await kinds.getByRole('button', { name: /^Decks/ }).click();
      await expect(page.locator('[data-density=gallery] > li')).toHaveCount(2);
      await kinds.getByRole('button', { name: /^All/ }).click();
      await page.getByLabel('Search Artifacts').fill('checkout PHONE');
      await expect(page.locator('[data-density=gallery] > li')).toHaveCount(1);
      await expect(cardOf(page, 'Checkout redesign: six screens')).toBeVisible();
      await page.getByLabel('Search Artifacts').fill('nothing like this');
      await expect(page.getByText('No Artifact matches.')).toBeVisible();
    });
  });
}

test.describe('on a landscape tablet', () => {
  test.use({ viewport: SIZES.landscape, hasTouch: true });

  test('an open Artifact sits beside the list pane, which switches it, and Back returns to the grid', async ({ page }) => {
    const reads = await open(page, 'landscape');
    await cardOf(page, 'Tidewater Q1 roadmap review').click();
    const pane = page.getByRole('complementary', { name: 'Library' });
    await expect(pane).toBeVisible();
    expect((await pane.boundingBox())!.width).toBe(400);
    await expect(pane.getByRole('button', { name: /^Tidewater Q1 roadmap review/ })).toHaveAttribute('aria-current', 'true');
    await expect(page.locator('[data-density=gallery]')).toHaveCount(0);
    await expect.poll(() => reads.opened).toEqual(['A-r7k2m']);
    await expect(pane.locator('img[data-thumb=image]').first()).toBeVisible();
    expect(await smallTargets(page)).toEqual([]);

    await pane.getByRole('button', { name: /^Weekly metrics/ }).click();
    await expect(pane.getByRole('button', { name: /^Weekly metrics/ })).toHaveAttribute('aria-current', 'true');
    await expect(pane.getByRole('button', { name: /^Tidewater Q1 roadmap review/ })).not.toHaveAttribute('aria-current', /.*/);
    await expect.poll(() => reads.opened.at(-1)).toBe('A-w3e7r');

    // The list pane searches too.
    await pane.getByLabel('Search Artifacts').fill('pricing');
    await expect(pane.locator('[data-density=list] > li')).toHaveCount(1);

    // Back keeps the search, in the full-width grid.
    await back(page).click();
    await expect(pane).toHaveCount(0);
    await expect(page.getByLabel('Search Artifacts')).toHaveValue('pricing');
    await expect(page.locator('[data-density=gallery] > li')).toHaveCount(1);
    await page.getByLabel('Search Artifacts').fill('');
    expect(await columns(page)).toBe(3);
  });
});

test.describe('on a phone', () => {
  test.use({ viewport: SIZES.phone, hasTouch: true });

  test('the library draws 24 cards at a time, and keeps what nothing changed for 30 days in the Archive', async ({ page }) => {
    const many = [
      ...Array.from({ length: 30 }, (_, i) => card(`A-more${i}`, 'page', `Sheet ${i + 1}`, 'One of many.', { updated_at: now - 2 * D - i })),
      card('A-attic', 'document', 'Attic plan', 'An old one.', { updated_at: now - 70 * D, archived: true }),
    ];
    await open(page, 'phone', '', { artifacts: () => many });
    const cards = page.locator('[data-density=gallery] > li');
    await expect(cards).toHaveCount(24);
    await expect(page.getByText('24 of 30')).toBeVisible();
    await page.getByRole('button', { name: 'Show 6 more' }).click();
    await expect(cards).toHaveCount(30);
    await expect(page.getByRole('button', { name: /^Show \d+ more/ })).toHaveCount(0);

    const archive = page.getByRole('button', { name: /^Archive/ });
    await expect(archive).toHaveText(/1$/);
    await archive.click();
    await expect(cards).toHaveCount(1);
    await expect(cardOf(page, 'Attic plan')).toHaveAccessibleName('Attic plan, In the Archive');
    expect(await smallTargets(page)).toEqual([]);
    await archive.click();
    await expect(cards).toHaveCount(24);  // a change of view starts at its first cards
    await page.getByLabel('Search Artifacts').fill('plan');
    await expect(cards).toHaveCount(1);  // a search looks through the Archive too
  });

  test('thumbnails load as their cards come into view', async ({ page }) => {
    const reads = await open(page, 'phone');
    await expect(cardOf(page, 'Weekly metrics: bookings and refunds').locator('img[data-thumb=image]')).toBeVisible();
    await page.waitForTimeout(300);
    expect(reads.thumbs).not.toContain('A-e9');
    expect(reads.thumbs.length).toBeLessThan(5);
    await cardOf(page, 'Archive note 9').scrollIntoViewIfNeeded();
    await expect(cardOf(page, 'Archive note 9').locator('img[data-thumb=image]')).toBeVisible();
    expect(new Set(reads.thumbs).size).toBe(reads.thumbs.length);
  });

  test('an open Artifact takes the page, and Back returns to the same place in the library', async ({ page }) => {
    const reads = await open(page, 'phone');
    await cardOf(page, 'Archive note 3').scrollIntoViewIfNeeded();
    const scrolled = await library(page).evaluate(element => element.scrollTop);
    expect(scrolled).toBeGreaterThan(1000);
    await cardOf(page, 'Archive note 3').click();
    await expect.poll(() => reads.opened).toEqual(['A-e3']);
    await expect(library(page)).toHaveCount(0);
    await expect(page.getByRole('complementary', { name: 'Library' })).toHaveCount(0);
    await back(page).click();
    await expect(cardOf(page, 'Archive note 3')).toBeVisible();
    expect(Math.abs(await library(page).evaluate(element => element.scrollTop) - scrolled)).toBeLessThan(2);
  });

  test('a notification opens its Artifact, after unlock and while the page is open', async ({ page }) => {
    const reads = await open(page, 'phone', '&open=artifact:A-c4n8p');
    await expect.poll(() => reads.opened).toEqual(['A-c4n8p']);
    expect(page.url()).not.toContain('open=');
    await page.evaluate(() => { window.location.hash = 'open=artifact:A-r7k2m'; });
    await expect.poll(() => reads.opened.at(-1)).toBe('A-r7k2m');
    await back(page).click();
    await expect(cardOf(page, 'Tidewater Q1 roadmap review')).toBeVisible();
    // Where several wait and all are visitors' Comments, the lock screen's line opens the library.
    await page.evaluate(() => { window.location.hash = 'open=page:needs'; });
    await expect(page.getByRole('heading', { name: 'Needs you', level: 1 })).toBeVisible();
    await page.evaluate(() => { window.location.hash = 'open=page:artifacts'; });
    await expect(cardOf(page, 'Tidewater Q1 roadmap review')).toBeVisible();
  });

  test('Android hears which Artifact the person looks at, so that its notification goes', async ({ page }) => {
    await page.addInitScript(() => {
      const looked: string[] = [];
      Object.assign(window, { looked });
      window.prompt = (message, value) => { if (message === 'looked-at') looked.push(value!); return ''; };
    });
    const looked = () => page.evaluate(() => (window as unknown as { looked: string[] }).looked);
    const reads = await open(page, 'phone');
    await expect(cardOf(page, 'Tidewater Q1 roadmap review')).toBeVisible();
    expect(await looked()).toEqual([]);
    await cardOf(page, 'Tidewater Q1 roadmap review').click();
    await expect.poll(() => reads.opened).toEqual(['A-r7k2m']);
    await expect.poll(looked).toEqual(['artifact:A-r7k2m']);
  });

  test('a search result opens its Artifact', async ({ page }) => {
    const reads = await open(page, 'phone', '', {
      search: () => ({ source: 'local', reason: 'No paired laptop is reachable.',
        results: [{ kind: 'Note', id: 'n1', title: 'Trip', excerpt: 'Roadmap tickets' },
          { kind: 'Artifact', id: 'A-r7k2m', title: 'Tidewater Q1 roadmap review', excerpt: 'Eight slides' }] }),
    });
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More', exact: true }).click();
    await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: /^Search/ }).click();
    // Search is the desktop's Search page (T-hn0qf).
    const form = page.getByRole('form', { name: 'Search memories' });
    await form.getByLabel('Search query', { exact: true }).fill('roadmap');
    await form.getByRole('button', { name: 'Search', exact: true }).click();
    await expect(page.getByRole('button', { name: /Trip/ })).toHaveCount(0);
    await page.getByRole('button', { name: /Tidewater Q1 roadmap review/ }).click();
    await expect(page.getByRole('region', { name: 'Artifact' })).toBeVisible();
    await expect.poll(() => reads.opened).toEqual(['A-r7k2m']);
  });
});
