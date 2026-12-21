import { expect, test, type Locator, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';

// Home's Newest Artifacts on a tablet (T-nsar5): the desktop's ArtifactsRow in
// the memory column, between the overview and Recently added, read through the
// data seam from the phone's read/artifacts and read/artifact-thumbnail (ADR
// 0554). A card opens in Ranyar's Artifacts viewer, whose Back then returns to
// Home; a phone keeps its short Home.
const SIZES = {
  landscape: { width: 1500, height: 900 },
  portrait: { width: 900, height: 1500 },
  phone: { width: 412, height: 915 },
} as const;

const now = Math.floor(Date.now() / 1000);
const M = 60, H = 3600, D = 86400;

/** A thumbnail as read/artifact-thumbnail answers it: an invented page in the card's colour, base64. */
function thumbnail(title: string, hue: number) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="400" viewBox="0 0 640 400">`
    + `<rect width="640" height="400" fill="hsl(${hue} 40% 97%)"/><rect width="640" height="56" fill="hsl(${hue} 55% 42%)"/>`
    + `<text x="32" y="114" font-family="sans-serif" font-size="30" font-weight="600" fill="hsl(${hue} 45% 22%)">${title}</text>`
    + `<rect x="32" y="136" width="520" height="12" rx="6" fill="hsl(${hue} 20% 88%)"/>`
    + `<rect x="32" y="160" width="470" height="12" rx="6" fill="hsl(${hue} 20% 88%)"/>`
    + `<rect x="32" y="208" width="176" height="140" rx="12" fill="hsl(${hue} 50% 88%)"/>`
    + `<rect x="232" y="208" width="176" height="140" rx="12" fill="hsl(${hue} 50% 84%)"/>`
    + `<rect x="432" y="208" width="176" height="140" rx="12" fill="hsl(${hue} 50% 80%)"/></svg>`;
  return { type: 'image/svg+xml', image: Buffer.from(svg).toString('base64') };
}

const agent = { kind: 'agent', name: 'Quillfox', client: 'claude-code' };
const card = (id: string, kind: string, title: string, description: string, updated: number, extra: Record<string, unknown> = {}) => ({
  id, kind, title, description, project: 'harbor', tags: [], pinned: false, created_at: now - 30 * D, updated_at: now - updated,
  number: 1, latest: `${id}-v1`, by: agent, created_by: agent, thumbnail: true, link: '', latest_note: '', comments_open: 0,
  links_live: 0, demos: 0, ...extra,
});

// As read/artifacts lists them: pinned first, then the newest. The row takes the four changed last.
const CARDS = [
  card('A-z1kq0', 'document', 'Onboarding notes, first draft', 'What new teammates asked in their first week.', 40 * D,
    { pinned: true, project: 'atlas' }),
  card('A-k2v8m', 'page', 'Harbor launch plan', 'Milestones, owners and the launch checklist.', 20 * M,
    { number: 3, latest_note: 'Owners for each milestone' }),
  card('A-d4q1x', 'deck', 'Q3 roadmap review', 'Nine slides for the planning review.', 2 * H, { comments_open: 2, project: 'atlas' }),
  // Says it has a thumbnail, but sync has not brought its file yet.
  card('A-m7p3c', 'canvas', 'Checkout flow, six screens', 'The two-step checkout on a phone.', 5 * H),
  card('A-s9t5b', 'document', 'Retry ceilings explained', 'Why the client stops after five tries, with the numbers.', 1 * D,
    { thumbnail: false }),
];
const NEWEST = ['Harbor launch plan', 'Q3 roadmap review', 'Checkout flow, six screens', 'Retry ceilings explained'];
const THUMBS: Record<string, { type: string | null; image: string | null; missing?: string }> = {
  'A-k2v8m': thumbnail('Harbor launch plan', 205),
  'A-d4q1x': thumbnail('Q3 roadmap review', 265),
  'A-z1kq0': thumbnail('Onboarding notes', 150),
  'A-m7p3c': { type: null, image: null, missing: 'not synced to this device yet' },
};

/** read/artifact's answer for a card: its one Version, an HTML page or a Markdown document. */
function opened(id: string) {
  const found = CARDS.find(c => c.id === id)!;
  const path = found.kind === 'document' ? 'notes.md' : 'index.html';
  const text = found.kind === 'document' ? `# ${found.title}\n\n${found.description}` : `<h1>${found.title}</h1>`;
  const type = found.kind === 'document' ? 'text/markdown' : 'text/html';
  const version = {
    id: found.latest, number: found.number, note: found.latest_note, at: found.updated_at, by: agent, task: null, kind: found.kind,
    entry: path, parent: null, restored_from: null, kept: false, pruned: false, thumbnail: found.thumbnail, shared: 0, concurrent: false,
    files: [{ path, size: text.length, type }], size: text.length, link: '', view: `/artifact/k/${id}/${found.latest}/${path}`, presents: null,
  };
  return { ...found, version: found.latest, path, files: [path], type, image: null, text, comments: [], versions: [version],
    discussion: { artifact: id, version: found.latest, number: found.number, open: 0, comments: [] } };
}

const month = (back: number) => {
  const at = new Date();
  at.setDate(1);
  at.setMonth(at.getMonth() - back);
  return `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, '0')}`;
};
/** The laptop's summary as the phone keeps it (satellite_home._laptop_summary). */
const live = { state: 'live', received_at: now - 5, summary: {
  device: 'Workstation', built_at: now - 300, stale: false, total: 48213, added_7d: 120, project_count: 12, source_count: 340,
  topic_count: 57, lang_count: 9, timeline: Array.from({ length: 12 }, (_, i) => ({ month: month(11 - i), count: 200 + 37 * i })),
  recent: [
    { title: 'Launch plan', project: 'harbor', kind: 'conversation', time: now - 600, memories: 4 },
    { title: 'README.md', project: 'harbor', kind: 'document', time: now - 900, memories: 2 },
  ],
} };
const NONE = 'No laptop has sent its memory summary to this phone yet.';
const none = { state: 'none', reason: NONE };

/** Ranyar on a fake phone with these Artifacts; `thumbs` and `details` list the Artifacts whose thumbnail and body were read. */
async function open(page: Page, { summary = live as unknown, artifacts = CARDS as unknown[], hash = '', hold = undefined as Promise<void> | undefined } = {}) {
  const views: Record<string, unknown> = {
    status: { pairs: [{ name: 'Workstation', workspace: 'team', last: now - 120, error: '', active: false }], pairing: {}, push: null },
    live: [{ name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: ['team'],
      report: { agents: [] } }],
    needs: [], history: [], summary, artifacts,
  };
  const phone = await fakePhone(page, views);
  const thumbs: string[] = [], details: string[] = [];
  // Each answer by the Artifact asked for; the routes added last answer first.
  await page.route('**/api/satellite/read/artifact-thumbnail', async route => {
    const { id } = route.request().postDataJSON() as { id: string };
    thumbs.push(id);
    await route.fulfill({ json: THUMBS[id] ?? { type: null, image: null, missing: 'none made' } });
  });
  await page.route('**/api/satellite/read/artifact', async route => {
    const { id } = route.request().postDataJSON() as { id: string };
    details.push(id);
    await route.fulfill({ json: opened(id) });
  });
  // `hold` keeps the phone's list of Artifacts back until it settles; the fake phone answers it then.
  if (hold) await page.route('**/api/satellite/read/artifacts', async route => { await hold; await route.fallback(); });
  // A Version's files, as the phone's server shows them to the viewer's frame (satellite_files.py).
  await page.route('**/artifact/k/**', route => route.fulfill({
    body: '<!doctype html><body style="font:16px sans-serif;padding:24px"><h1>Harbor launch plan</h1><p>Milestones and owners.</p></body>',
    headers: { 'Content-Type': 'text/html; charset=utf-8', 'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; sandbox allow-scripts" },
  }));
  await page.goto('/satellite/#dashboard=unlock' + hash);
  if (!hash) {
    const width = page.viewportSize()!.width;
    await expect(page.getByRole('heading', { name: width >= 768 ? 'Home' : 'Ranyar', level: 1, exact: true })).toBeVisible();
  }
  return { ...phone, views, thumbs, details };
}

const memory = (page: Page) => page.getByRole('region', { name: 'Your memory' });
const row = (page: Page) => memory(page).getByRole('region', { name: 'Newest Artifacts' });
const cardOf = (scope: Locator, title: string) => scope.getByRole('button', { name: new RegExp(`^${title}`) });
const viewer = (page: Page) => page.getByRole('region', { name: 'Artifact', exact: true });
/** The open Artifact's title, in the viewer's bar. */
const titled = (page: Page, title: string) => viewer(page).getByRole('heading', { name: title, level: 2 });
const box = async (locator: Locator) => (await locator.boundingBox())!;
/** How many columns the row has: the distinct left edges of its cards. */
const columns = (page: Page) => row(page).getByRole('listitem')
  .evaluateAll(items => new Set(items.map(item => Math.round(item.getBoundingClientRect().left))).size);

/** The row stands between the overview and Recently added, inside the memory column. */
async function between(page: Page) {
  const overview = await box(memory(page).getByRole('region', { name: 'Memory', exact: true }));
  const shown = await box(row(page));
  const recent = await box(memory(page).locator('[data-tour="home-recent"]'));
  expect(shown.y).toBeGreaterThanOrEqual(overview.y + overview.height);
  expect(recent.y).toBeGreaterThanOrEqual(shown.y + shown.height);
}

test.describe('on a landscape tablet', () => {
  test.use({ viewport: SIZES.landscape, hasTouch: true });

  test('the memory column shows the desktop\'s Newest Artifacts with their thumbnails or the Kind\'s poster', async ({ page }) => {
    const phone = await open(page);
    await expect(row(page).getByRole('listitem')).toHaveCount(4);
    await between(page);
    // The four changed last, newest first, as the desktop's row: the older pinned one is left for the library.
    await expect(row(page).getByRole('listitem').getByRole('button')).toHaveText(NEWEST.map(title => new RegExp(title)));
    await expect(row(page).getByRole('button', { name: 'All 5', exact: true })).toBeVisible();
    // The desktop's cards: Kind, title, latest Version, project and what waits on it.
    const deck = cardOf(row(page), 'Q3 roadmap review');
    await expect(deck).toHaveAccessibleName('Q3 roadmap review, 2 open Comments');
    await expect(deck.getByText('Deck', { exact: true })).toBeVisible();
    await expect(cardOf(row(page), 'Harbor launch plan').getByText('v3 · Owners for each milestone')).toBeVisible();
    // Thumbnails from read/artifact-thumbnail; the Kind's poster for one without and one sync has not brought yet.
    for (const title of ['Harbor launch plan', 'Q3 roadmap review']) {
      await expect(cardOf(row(page), title).locator('img[data-thumb=image]')).toHaveAttribute('src', /^data:image\/svg\+xml;base64,/);
    }
    for (const title of ['Checkout flow, six screens', 'Retry ceilings explained']) {
      await expect(cardOf(row(page), title).locator('[data-thumb=poster]')).toBeVisible();
      await expect(cardOf(row(page), title).locator('img')).toHaveCount(0);
    }
    await expect(cardOf(row(page), 'Retry ceilings explained')).toContainText('Why the client stops after five tries');
    expect(phone.thumbs.sort()).toEqual(['A-d4q1x', 'A-k2v8m', 'A-m7p3c']);
    // Two cards a row in the column, and nothing on the page leads to a laptop's address.
    expect(await columns(page)).toBe(2);
    await expect(row(page).getByRole('link')).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(SIZES.landscape.width);
    expect(phone.laptop).toEqual([]);
  });

  test('a card just below the column\'s fold reads its thumbnail without being scrolled to', async ({ page }) => {
    // The memory column scrolls by itself. With the Artifacts read after the overview has drawn, the row's
    // second line starts below the column's visible part, and its thumbnail is still read as it is near.
    let release!: () => void;
    const phone = await open(page, { hold: new Promise<void>(resolve => { release = resolve; }) });
    await expect(memory(page).getByRole('region', { name: 'Memory', exact: true })).toBeVisible();
    release();
    await expect(row(page).getByRole('listitem')).toHaveCount(4);
    const checkout = cardOf(row(page), 'Checkout flow, six screens');
    const column = await box(memory(page));
    const below = await box(checkout.locator('[data-thumb]'));
    expect(below.y).toBeGreaterThan(column.y + column.height);
    expect(below.y).toBeLessThan(column.y + column.height + 200);
    await expect(checkout.locator('[data-thumb=poster]')).toBeVisible();
    await expect.poll(() => [...phone.thumbs].sort()).toEqual(['A-d4q1x', 'A-k2v8m', 'A-m7p3c']);
    expect(phone.laptop).toEqual([]);
  });

  test('a card opens in the Artifacts viewer, and Back returns to Home', async ({ page }) => {
    const phone = await open(page);
    await cardOf(row(page), 'Harbor launch plan').click();
    await expect(viewer(page)).toBeVisible();
    await expect(titled(page, 'Harbor launch plan')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Artifacts', level: 1 })).toBeVisible();
    await expect.poll(() => phone.details).toEqual(['A-k2v8m']);
    await viewer(page).getByRole('button', { name: 'Back to Home' }).click();
    await expect(page.getByRole('heading', { name: 'Home', level: 1, exact: true })).toBeVisible();
    await expect(viewer(page)).toHaveCount(0);
    await expect(row(page).getByRole('listitem')).toHaveCount(4);

    // Once the person opens another Artifact from the library beside it, Back returns to the library.
    await cardOf(row(page), 'Q3 roadmap review').click();
    const pane = page.getByRole('complementary', { name: 'Library' });
    await expect(pane.getByRole('button', { name: /^Q3 roadmap review/ })).toHaveAttribute('aria-current', 'true');
    await expect(viewer(page).getByRole('button', { name: 'Back to Home' })).toBeVisible();
    await pane.getByRole('button', { name: /^Retry ceilings explained/ }).click();
    await expect(titled(page, 'Retry ceilings explained')).toBeVisible();
    await viewer(page).getByRole('button', { name: 'All Artifacts' }).click();
    await expect(pane).toHaveCount(0);
    await expect(page.locator('[data-density=gallery] > li')).toHaveCount(5);
    expect(phone.laptop).toEqual([]);
  });

  test('All opens the library, whose Artifacts return to it as before', async ({ page }) => {
    const phone = await open(page);
    await row(page).getByRole('button', { name: 'All 5', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Artifacts', level: 1 })).toBeVisible();
    await expect(page.locator('[data-density=gallery] > li')).toHaveCount(5);
    await page.locator('[data-density=gallery]').getByRole('button', { name: /^Harbor launch plan/ }).click();
    await viewer(page).getByRole('button', { name: 'All Artifacts' }).click();
    await expect(page.locator('[data-density=gallery] > li')).toHaveCount(5);
    await expect(page.getByRole('heading', { name: 'Artifacts', level: 1 })).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });

  test('an Artifact a notification opens still goes back to the library', async ({ page }) => {
    const phone = await open(page, { hash: '&open=artifact:A-s9t5b' });
    await expect(titled(page, 'Retry ceilings explained')).toBeVisible();
    await expect(viewer(page).getByRole('button', { name: /Back to/ })).toHaveCount(0);
    await viewer(page).getByRole('button', { name: 'All Artifacts' }).click();
    await expect(page.locator('[data-density=gallery] > li')).toHaveCount(5);
    expect(phone.laptop).toEqual([]);
  });

  test('the row shows the phone\'s Artifacts when no laptop has sent a summary, and nothing when there are none', async ({ page }) => {
    const phone = await open(page, { summary: none });
    await expect(memory(page).getByText(NONE)).toBeVisible();
    await expect(row(page).getByRole('listitem')).toHaveCount(4);
    expect((await box(row(page))).y).toBeGreaterThan((await box(memory(page).getByText(NONE))).y);
    // The last Artifact goes with the next exchange: the row leaves.
    phone.views.artifacts = [];
    phone.views.status = { ...(phone.views.status as object), pairs: [{ name: 'Workstation', workspace: 'team', last: now, error: '', active: false }] };
    await expect(row(page)).toHaveCount(0);
    await expect(memory(page).getByText(NONE)).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });
});

test.describe('on a portrait tablet', () => {
  test.use({ viewport: SIZES.portrait, hasTouch: true });

  test('the row stacks in the memory section, and a card opens the viewer over the page until Back returns Home', async ({ page }) => {
    const phone = await open(page);
    await expect(row(page).getByRole('listitem')).toHaveCount(4);
    await between(page);
    // Below Needs you and Your devices, as the rest of the memory.
    expect((await box(row(page))).y).toBeGreaterThan((await box(page.getByRole('region', { name: 'Your devices' }))).y);
    await expect(cardOf(row(page), 'Harbor launch plan').locator('img[data-thumb=image]')).toBeVisible();
    expect([2, 4]).toContain(await columns(page));
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(SIZES.portrait.width);
    await cardOf(row(page), 'Retry ceilings explained').click();
    await expect(titled(page, 'Retry ceilings explained')).toBeVisible();
    await expect(page.getByRole('complementary', { name: 'Library' })).toHaveCount(0);
    await expect.poll(() => phone.details).toEqual(['A-s9t5b']);
    await viewer(page).getByRole('button', { name: 'Back to Home' }).click();
    await expect(page.getByRole('heading', { name: 'Home', level: 1, exact: true })).toBeVisible();
    await expect(row(page).getByRole('listitem')).toHaveCount(4);
    expect(phone.laptop).toEqual([]);
  });
});

test.describe('on a phone', () => {
  test.use({ viewport: SIZES.phone, hasTouch: true });

  test('Home stays short, without the row or reading the Artifacts', async ({ page }) => {
    const phone = await open(page);
    await expect(page.getByRole('region', { name: 'Your devices' })).toBeVisible();
    await page.waitForTimeout(500);
    await expect(page.getByRole('region', { name: 'Newest Artifacts' })).toHaveCount(0);
    expect(phone.asked.filter(path => path === 'read/artifacts')).toEqual([]);
    expect(phone.thumbs).toEqual([]);
    expect(phone.laptop).toEqual([]);
  });
});
