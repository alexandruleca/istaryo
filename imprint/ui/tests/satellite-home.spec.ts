import { expect, test, type Locator, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';
import { phonePeers } from './satellite-fixtures';

// Ranyar's Home by width (T-yczsy, the mix of A-dbdje): from 1024 px what to
// act on in one column and the paired laptop's memory in another, each
// scrolling on its own; from 768 px the same sections stacked; on a phone the
// short Home. The memory comes from read/summary through the data seam (ADRs
// 0554, 0555), and nothing on the page asks a laptop's /api.
const SIZES = {
  landscape: { width: 1500, height: 900 },
  portrait: { width: 900, height: 1500 },
  phone: { width: 412, height: 915 },
} as const;

const now = Math.floor(Date.now() / 1000);
const month = (back: number) => {
  const at = new Date();
  at.setDate(1);
  at.setMonth(at.getMonth() - back);
  return `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, '0')}`;
};

/** The laptop's summary as satellite_home._laptop_summary keeps it. Each count differs from every other number on the page. */
const laptop = {
  device: 'Workstation', built_at: now - 300, stale: false, total: 48213, added_7d: 120, project_count: 12, source_count: 340,
  topic_count: 57, lang_count: 9, timeline: Array.from({ length: 12 }, (_, i) => ({ month: month(11 - i), count: 200 + 37 * i })),
  recent: [
    { title: 'Launch plan', project: 'harbor', kind: 'conversation', time: now - 600, memories: 4 },
    { title: 'README.md', project: 'harbor', kind: 'document', time: now - 900, memories: 2 },
    // Two sources may share a name: the phone has no paths.
    { title: 'Launch plan', project: 'atlas', kind: 'conversation', time: now - 1200, memories: 1 },
  ],
};
const live = { state: 'live', received_at: now - 5, summary: laptop };
const kept = { state: 'kept', received_at: now - 60, reason: 'Workstation could not answer: timed out', summary: laptop };
const NONE = 'No laptop has sent its memory summary to this phone yet.';
const OFFLINE = 'No paired laptop is reachable. Open Istaryo on your laptop and keep it online.';
const none = { state: 'none', reason: `${OFFLINE} ${NONE}` };

const prompt = { id: 'perm', kind: 'permission', tool: 'Bash', preview: 'npm test', questions: [], suggestions: [],
  created_at: now, expires_at: null };
const agent = (id: string, title: string, state: string, prompts: unknown[] = []) =>
  ({ id, client: 'claude-code', name: 'Field agent', project: 'harbor', workspace: 'team', state, title, task: null, prompts });
const row = (i: number) => ({ kind: 'question', id: `q${i}`, task: `T-q${i}`, project: 'harbor', title: `Which backoff ${i}?`,
  reason: 'Ada asks which retry ceiling to keep.', workspace: 'default', since: now - i * 60 });
const status = (last = now - 120) => ({ pairs: [{ name: 'Workstation', workspace: 'team', last, error: '', active: false },
  { name: 'MacBook', workspace: 'team', last: now - 60, error: '', active: false }], pairing: {}, push: null });

async function open(page: Page, summary: unknown, needs = 2) {
  const views: Record<string, unknown> = {
    status: status(),
    live: [
      { name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: ['team'],
        report: { agents: [agent('a1', 'Rate limits', 'needs_answer', [prompt]), agent('a2', 'Schema move', 'working')] } },
      { name: 'MacBook', fingerprint: 'mb', online: true, answer_workspaces: [], start_workspaces: [], report: { agents: [] } },
    ],
    needs: Array.from({ length: needs }, (_, i) => row(i + 1)),
    summary,
    // The Devices page this spec moves to reads the phone's pairings from 768 px (ADR 0560).
    peers: phonePeers(status().pairs),
  };
  const phone = await fakePhone(page, views);
  await page.goto('/satellite/#dashboard=unlock');
  const width = page.viewportSize()!.width;
  await expect(page.getByRole('heading', { name: width >= 768 ? 'Home' : 'Ranyar', level: 1, exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Your devices' }).getByRole('article')).toHaveCount(2);
  return { ...phone, views, summaries: () => phone.asked.filter(path => path === 'read/summary').length };
}

/** While `on`, read/summary fails as an ordinary read does (not the phone's "none"); `reads` counts those reads. */
async function failSummary(page: Page) {
  const failing = { on: false, reads: 0 };
  await page.route('**/api/satellite/read/summary', async route => {
    if (!failing.on) return route.fallback();
    failing.reads += 1;
    await route.fulfill({ status: 500, json: { error: 'Could not read this device.' } });
  });
  return failing;
}

const memory = (page: Page) => page.getByRole('region', { name: 'Your memory' });
const top = async (locator: Locator) => (await locator.boundingBox())!.y;
/** The entries of Home's Needs you, the desktop Home's list (T-qh2jr). */
const needsEntries = (page: Page) => page.getByRole('region', { name: /Needs you/ }).getByRole('list', { name: 'What needs you' }).getByRole('listitem');
/** A section's heading; Needs you's ends in its count. */
const heading = (page: Page, name: string) =>
  page.getByRole('heading', name === 'Needs you' ? { name: /^Needs you/ } : { name, exact: true });

test.describe('on a landscape tablet', () => {
  test.use({ viewport: SIZES.landscape, hasTouch: true });

  test('what to act on fills the left column, all in view, and the laptop memory the right, in the desktop components', async ({ page }) => {
    const phone = await open(page, live);
    const ask = page.getByRole('button', { name: 'Ask anything' });
    const devices = page.getByRole('region', { name: 'Your devices' });
    const needs = page.getByRole('region', { name: /Needs you/ });
    // Look B's order: the ask box, Your devices, then Needs you, with nothing scrolled.
    expect(await top(ask)).toBeLessThan(await top(devices));
    expect(await top(devices)).toBeLessThan(await top(needs));
    for (const shown of [ask, ...await devices.getByRole('article').all(), heading(page, 'Needs you'), needsEntries(page).first()]) {
      await expect(shown).toBeInViewport({ ratio: 1 });
    }
    // The memory stands beside them, its top level with the ask box's heading.
    const column = memory(page);
    const left = (await needs.boundingBox())!, right = (await column.boundingBox())!;
    expect(right.x).toBeGreaterThanOrEqual(left.x + left.width);
    expect(Math.abs(right.y - await top(heading(page, "What's on your mind today?")))).toBeLessThan(16);
    // The desktop's MemoryHero and StatTiles: each tile its own count, without the details the laptop keeps.
    const overview = column.getByRole('region', { name: 'Memory', exact: true });
    await expect(overview.getByRole('heading', { name: 'Memories' })).toBeVisible();
    await expect(overview.getByText('48,213', { exact: true })).toBeVisible();
    await expect(overview.getByText('+120')).toBeVisible();
    for (const [label, value] of [['Projects', '12'], ['Sources', '340'], ['Topics', '57'], ['Languages', '9']]) {
      await expect(overview.getByText(label, { exact: true }).locator('xpath=ancestor::div[1]')).toHaveText(new RegExp(`^${label}${value}`));
    }
    await expect(overview.getByText(/Largest|Most common/)).toHaveCount(0);
    await expect(overview.getByRole('table', { name: 'Memories added per month' }).getByRole('row')).toHaveCount(13);
    // Recently added: a conversation and a document by name, which open nothing on the phone.
    const recent = column.locator('[data-tour="home-recent"]');
    await expect(recent.getByRole('heading', { name: 'Recently added' })).toBeVisible();
    await expect(recent.getByRole('listitem')).toHaveCount(3);
    await expect(recent.getByRole('listitem').nth(0)).toContainText('Launch plan');
    await expect(recent.getByRole('listitem').nth(0)).toContainText('harbor · 4 memories');
    await expect(recent.getByRole('listitem').nth(1)).toContainText('README.md');
    await expect(recent.getByRole('link')).toHaveCount(0);
    // Freshness names the laptop and when it built this summary.
    await expect(column.getByText('Memory on Workstation')).toBeVisible();
    await expect(column.getByText('Updated 5 min ago')).toBeVisible();
    await expect(column.getByText(/As of/)).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(SIZES.landscape.width);
    expect(phone.laptop).toEqual([]);
  });

  test('the two columns scroll on their own, and the page does not', async ({ page }) => {
    await open(page, live, 8);
    const column = memory(page);
    const acting = page.getByRole('region', { name: /Needs you/ }).locator('xpath=..');
    for (const pane of [acting, column]) {
      expect(await pane.evaluate(element => getComputedStyle(element).overflowY)).toBe('auto');
    }
    expect(await acting.evaluate(element => element.scrollHeight > element.clientHeight)).toBe(true);
    const before = await top(heading(page, 'Your memory'));
    await needsEntries(page).last().scrollIntoViewIfNeeded();
    expect(await acting.evaluate(element => element.scrollTop)).toBeGreaterThan(0);
    expect(await top(heading(page, 'Your memory'))).toBe(before);
    expect(await column.evaluate(element => element.scrollTop)).toBe(0);
    expect(await page.locator('#satellite-page').evaluate(element => element.scrollTop)).toBe(0);
    // And the memory column scrolls without moving the other.
    await page.setViewportSize({ width: SIZES.landscape.width, height: 600 });
    const ask = await top(page.getByRole('button', { name: 'Ask anything' }));
    await column.locator('[data-tour="home-recent"]').getByRole('listitem').last().scrollIntoViewIfNeeded();
    expect(await column.evaluate(element => element.scrollTop)).toBeGreaterThan(0);
    expect(await top(page.getByRole('button', { name: 'Ask anything' }))).toBe(ask);
  });

  test('the summary is read again every 60 s while Home is open, and not when the page moves on', async ({ page }) => {
    await page.clock.install();
    const phone = await open(page, live);
    await expect(memory(page).getByText('Memory on Workstation')).toBeVisible();
    expect(phone.summaries()).toBe(1);
    await page.clock.fastForward(30_000);
    expect(phone.summaries()).toBe(1);
    await page.clock.fastForward(30_000);
    await expect.poll(phone.summaries).toBe(2);
    await page.getByRole('complementary').getByRole('button', { name: /^Devices/ }).first().click();
    await expect(page.getByRole('heading', { name: 'Devices', level: 1, exact: true })).toBeVisible();
    await page.clock.fastForward(120_000);
    await page.waitForTimeout(300);
    expect(phone.summaries()).toBe(2);
    expect(phone.laptop).toEqual([]);
  });

  test('with no laptop reachable the kept summary shows as of when it came', async ({ page }) => {
    const phone = await open(page, kept);
    const column = memory(page);
    await expect(column.getByText('Memory on Workstation')).toBeVisible();
    await expect(column.getByText(/^As of .*\d{1,2}:\d{2}/)).toBeVisible();
    await expect(column.getByText(/Updated/)).toHaveCount(0);
    await expect(column.getByRole('region', { name: 'Memory', exact: true }).getByText('48,213', { exact: true })).toBeVisible();
    // The laptop's pair is paused: the phone drops the kept summary, and so does the page at the next exchange.
    phone.views.summary = none;
    phone.views.status = status(now);
    await expect(column.getByText(NONE)).toBeVisible();
    await expect(column.getByRole('region', { name: 'Memory', exact: true })).toHaveCount(0);
    await expect(column).not.toContainText(/\d/);
    expect(phone.laptop).toEqual([]);
  });

  test('a kept summary whose refresh fails says so beside its time', async ({ page }) => {
    const phone = await open(page, kept);
    const failing = await failSummary(page);
    const column = memory(page);
    await expect(column.getByText(/^As of .*\d{1,2}:\d{2}(?!.*Not refreshed)/)).toBeVisible();
    failing.on = true;
    phone.views.status = status(now);
    await expect(column.getByText(/^As of .*\d{1,2}:\d{2}.* · Not refreshed$/)).toBeVisible();
    await expect(column.getByText('48,213', { exact: true })).toBeVisible();
    // The next read answers again.
    failing.on = false;
    phone.views.status = status(now + 60);
    await expect(column.getByText(/^As of .*\d{1,2}:\d{2}(?!.*Not refreshed)/)).toBeVisible();
    await expect(column.getByText(/Not refreshed/)).toHaveCount(0);
    expect(phone.laptop).toEqual([]);
  });

  test('a summary the phone dropped stays dropped through a failed read and a reload', async ({ page }) => {
    const phone = await open(page, live);
    const failing = await failSummary(page);
    const column = memory(page);
    await expect(column.getByText('48,213', { exact: true })).toBeVisible();
    // The laptop's pair goes: the phone answers none at the next exchange.
    phone.views.summary = none;
    phone.views.status = status(now);
    await expect(column.getByText(NONE)).toBeVisible();
    // The read after the next exchange fails: what the phone said last still stands.
    failing.on = true;
    phone.views.status = status(now + 60);
    await expect.poll(() => failing.reads).toBe(1);
    await page.waitForTimeout(300);
    const dropped = async () => {
      await expect(column.getByText(NONE)).toBeVisible();
      await expect(column.getByText(/Memory on|Not refreshed|As of|Updated/)).toHaveCount(0);
      await expect(column).not.toContainText(/\d/);
    };
    await dropped();
    // Reloaded, the copy kept for the tab is that none, and a first read that fails leaves it.
    await page.reload();
    await expect(page.getByRole('region', { name: 'Your devices' }).getByRole('article')).toHaveCount(2);
    await expect.poll(() => failing.reads).toBe(2);
    await page.waitForTimeout(300);
    await dropped();
    expect(phone.laptop).toEqual([]);
  });

  test('when no summary was ever received it says so, and shows no counts', async ({ page }) => {
    const phone = await open(page, none);
    const column = memory(page);
    await expect(column.getByText(NONE)).toBeVisible();
    await expect(column.getByText(OFFLINE)).toBeVisible();
    await expect(column.getByRole('region', { name: 'Memory', exact: true })).toHaveCount(0);
    await expect(column.locator('[data-tour="home-recent"]')).toHaveCount(0);
    await expect(column.getByText(/Memory on|Updated|As of/)).toHaveCount(0);
    await expect(column).not.toContainText(/\d/);
    // A summary arrives with the next exchange.
    phone.views.summary = kept;
    phone.views.status = status(now);
    await expect(column.getByText('48,213', { exact: true })).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });
});

test.describe('on a portrait tablet', () => {
  test.use({ viewport: SIZES.portrait, hasTouch: true });

  test('the same sections stack: ask, Needs you, Your devices, then the laptop memory', async ({ page }) => {
    const phone = await open(page, kept);
    const order = ["What's on your mind today?", 'Needs you', 'Your devices', 'Your memory'];
    const tops = [];
    for (const name of order) tops.push(await top(heading(page, name)));
    expect(tops).toEqual([...tops].sort((a, b) => a - b));
    // Each section starts at the column's edge; Needs you is the desktop's card, its heading inside.
    const lefts = [];
    for (const name of order.slice(1)) {
      lefts.push((await page.getByRole('region', name === 'Needs you' ? { name: /^Needs you/ } : { name, exact: true }).boundingBox())!.x);
    }
    expect(new Set(lefts).size).toBe(1);
    await expect(memory(page).getByRole('region', { name: 'Memory', exact: true }).getByText('48,213', { exact: true })).toBeVisible();
    await expect(memory(page).getByText(/^As of /)).toBeVisible();
    // One page that scrolls as a whole.
    expect(await memory(page).evaluate(element => getComputedStyle(element).overflowY)).toBe('visible');
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(SIZES.portrait.width);
    expect(phone.laptop).toEqual([]);
  });
});

test.describe('on a phone', () => {
  test.use({ viewport: SIZES.phone, hasTouch: true });

  test('Home stays short: ask, Needs you and Your devices, without asking for the laptop memory', async ({ page }) => {
    const phone = await open(page, live);
    const order = ["What's on your mind today?", 'Needs you', 'Your devices'];
    const tops = [];
    for (const name of order) tops.push(await top(heading(page, name)));
    expect(tops).toEqual([...tops].sort((a, b) => a - b));
    await page.waitForTimeout(500);
    await expect(memory(page)).toHaveCount(0);
    expect(phone.summaries()).toBe(0);
    expect(phone.laptop).toEqual([]);
  });
});
