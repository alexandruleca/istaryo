import { test, expect, type Page } from '@playwright/test';
import { agentsTab, base } from './ui-fixtures';
import { device, localDates, NOW, series, tokenUse, tokensReport } from './tokens-fixtures';

// The Agents page's Tokens tab and Home's Tokens card (T-c4ew3), on
// /api/agents/tokens (T-xdpj8): today, the last 7 days and the live rate,
// 30 days stacked by client, and the last 7 days by device, client and model.

const advanced = { mode: 'advanced', tutorials: false } as const;
const c = (new_input: number, cached_input: number, output: number) => ({ new_input, cached_input, output });

/** This device and a linked one; today Claude Code (also hosted, on the other device), Codex and Grok. The totals are
 * the server's, given exactly. */
function answer() {
  const workstation = device('Workstation', {
    fingerprint: null, here: true, report_at: null,
    ...tokenUse(ago => ago === 0 ? { 'claude-code': c(100_000, 1_800_000, 100_000), 'codex-mcp-client': c(50_000, 900_000, 50_000) }
      : ago === 1 ? { 'claude-code': c(10_000, 80_000, 10_000) } : {},
    { 'claude-opus-5-5': c(110_000, 1_880_000, 110_000), 'gpt-5-codex': c(50_000, 900_000, 50_000) },
    { output_per_s: 200.5, agents: 3, series: series([0, 50, 120, 200.5]) }),
  });
  const macbook = device('MacBook', {
    ...tokenUse(ago => ago === 0 ? { 'claude-code-hosted': c(50_000, 900_000, 50_000), grok: c(25_000, 450_000, 25_000) } : {},
      { 'grok-code-fast': c(25_000, 450_000, 25_000) }, { output_per_s: 58, agents: 1, series: series([40, 58]) }),
  });
  return tokensReport([workstation, macbook], {
    today: c(120_000, 3_480_000, 45_600),
    week: c(1_250_000, 18_750_000, 412_300),
    rate: { output_per_s: 258.5, agents: 4 },
  });
}

async function mockTokens(page: Page, body: unknown = answer()) {
  await page.route('**/api/agents/tokens', route => route.fulfill({ json: body }));
}

const tile = (page: Page, name: string) => page.locator(`[data-tile="${name}"]`);

test('the tab opens from the navigation and shows today, the last 7 days and the live rate', async ({ page }) => {
  await base(page, advanced);
  await mockTokens(page);
  await page.goto('/agents/');
  await agentsTab(page, 'Tokens').click();
  await expect(page).toHaveURL(/\/agents\/#tokens$/);
  await expect(page.getByRole('heading', { name: 'Tokens', level: 1 })).toBeVisible();

  const today = tile(page, 'Today');
  await expect(today.getByText('3.6M', { exact: true })).toHaveAttribute('title', '3,645,600 tokens');
  await expect(today.getByRole('definition')).toHaveText(['120k', '3.5M', '45.6k']);
  await expect(today).toContainText('97% of input read from the cache');
  const week = tile(page, 'Last 7 days');
  await expect(week.getByText('20.4M', { exact: true })).toHaveAttribute('title', '20,412,300 tokens');
  await expect(week.getByRole('definition')).toHaveText(['1.3M', '18.8M', '412k']);
  await expect(week).toContainText('94% of input read from the cache');
  const live = tile(page, 'Live rate');
  await expect(live).toContainText('259 output tokens/s');
  await expect(live).toContainText('Summed over 4 working agents · 65 per agent');
  // The sparkline's minutes: the two devices' points summed, a minute at a time.
  const minutes = live.getByRole('table', { name: 'Output tokens per second, a minute at a time' }).getByRole('cell');
  await expect(minutes).toHaveCount(15);
  await expect(minutes.last()).toHaveText('259');
  await expect(minutes.nth(13)).toHaveText('160');
});

test('the rate line holds a device\'s last point for two minutes, as its rate now does', async ({ page }) => {
  await base(page, advanced);
  await mockTokens(page, tokensReport([
    device('Workstation', { fingerprint: null, here: true, report_at: null, ...tokenUse(() => ({}), {}, { output_per_s: 40, agents: 1, series: [[NOW - 70, 40]] }) }),
    device('MacBook', { ...tokenUse(() => ({}), {}, { output_per_s: 0, agents: 0, series: [[NOW - 200, 25]] }) }),
  ]));
  await page.goto('/agents/#tokens');
  const minutes = page.locator('[data-tile="Live rate"]').getByRole('table', { name: 'Output tokens per second, a minute at a time' }).getByRole('cell');
  await expect(minutes.last()).toHaveText('40');
});

test('each day stacks its clients in one order, hosted sessions with their client, and the numbers open as a table', async ({ page }) => {
  await base(page, advanced);
  await mockTokens(page);
  await page.goto('/agents/#tokens');
  const today = localDates().at(-1)!;
  const column = page.locator(`[data-day="${today}"]`);
  // Bottom to top: Claude Code (both devices), Codex, Grok, each its height by its share.
  await expect(column.locator('[data-client]')).toHaveCount(3);
  expect(await column.locator('[data-client]').evaluateAll(parts => parts.map(p => p.getAttribute('data-client')))).toEqual(['claude-code', 'codex', 'grok']);
  const heights = await column.locator('[data-client]').evaluateAll(parts => parts.map(p => p.getBoundingClientRect().height));
  expect(heights[0] / heights[1]).toBeCloseTo(3, 0);
  expect(heights[1] / heights[2]).toBeCloseTo(2, 0);
  await expect(page.getByRole('list', { name: 'Clients' }).getByRole('listitem')).toHaveText(['Claude Code', 'Codex', 'Grok']);

  // A day's figures on hover, and from the keyboard.
  await column.hover();
  const tooltip = page.getByTestId('tokens-day-tooltip');
  await expect(tooltip).toContainText('(today)');
  await expect(tooltip.getByRole('listitem')).toHaveText(['500kGrok', '1MCodex', '3MClaude Code']);
  await page.mouse.move(0, 0);
  await expect(tooltip).toHaveCount(0);
  await page.getByRole('group', { name: /Tokens per day/ }).focus();
  await expect(tooltip).toContainText('(today)');
  await page.keyboard.press('ArrowLeft');
  await expect(tooltip).toContainText('100k tokens');
  await expect(tooltip).not.toContainText('(today)');

  await page.getByText('Show the numbers').click();
  const table = page.getByRole('table', { name: 'Tokens per day by client' });
  await expect(table.getByRole('columnheader')).toHaveText(['Day', 'Total', 'Claude Code', 'Codex', 'Grok']);
  await expect(table.getByRole('row', { name: /^Today/ }).getByRole('cell')).toHaveText(['4,500,000', '3,000,000', '1,000,000', '500,000']);
  await expect(table.getByRole('row')).toHaveCount(31);

  // The last 7 days by client and by model.
  const clients = page.getByRole('table', { name: 'Token use by client, last 7 days' });
  await expect(clients.getByRole('rowheader')).toHaveText(['Claude Code', 'Codex', 'Grok']);
  await expect(clients.getByRole('row', { name: /Claude Code/ }).getByRole('cell').first()).toHaveText('3.1M');
  const models = page.getByRole('table', { name: 'Top models by tokens, last 7 days' });
  await expect(models.getByRole('rowheader')).toHaveText(['claude-opus-5-5', 'gpt-5-codex', 'grok-code-fast']);
});

test('a device that is offline, reported over a minute ago or sends no token numbers says so', async ({ page }) => {
  await base(page, advanced);
  const some = (ago: number) => ago < 3 ? { codex: c(1000, 9000, 500) } : {};
  // The page counts the age on its own clock: from this test's start, not the file's NOW, which a slow
  // runner left over a minute behind. Half a minute into the fifth minute leaves room either way.
  const at = Math.floor(Date.now() / 1000);
  await mockTokens(page, {
    ...tokensReport([
      device('Workstation', { fingerprint: null, here: true, report_at: null, ...tokenUse(some) }),
      device('MacBook', { report_at: at - 330, ...tokenUse(some, {}, { output_per_s: 12, agents: 1 }) }),
      device('Outpost', { online: false, report_at: at - 2 * 3600 - 900, ...tokenUse(some) }),
      // An older release reports without token numbers: the server marks it, and the row says so (no zeros).
      device('OldBox', { report_at: at - 5, unreported: true, ...tokenUse(() => ({})) }),
    ]),
    now: at,
  });
  await page.goto('/agents/#tokens');
  const devices = page.getByRole('table', { name: 'Token use by device, last 7 days' });
  const row = (name: string) => devices.locator(`[data-device="${name}"]`);
  await expect(row('Workstation')).toContainText('This device');
  await expect(row('MacBook').locator('[data-state="late"]')).toHaveText('Last report 5 min ago');
  await expect(row('MacBook')).toContainText('12/s');
  await expect(row('Outpost').locator('[data-state="offline"]')).toHaveText('Offline · last report 2 h ago');
  await expect(row('Outpost').getByRole('cell').last()).toHaveText('—');
  await expect(row('OldBox').locator('[data-state="unreported"]')).toHaveText('No token numbers yet');
  await expect(row('OldBox').getByRole('cell').last()).toHaveText('—');
  await expect(row('Workstation').locator('[data-state]')).toHaveCount(0);
});

for (const [name, body] of [
  ['devices with no history', tokensReport([device('Workstation', { fingerprint: null, here: true, report_at: null, ...tokenUse(() => ({})) })])],
  ['an empty answer', {}],
] as const) {
  test(`${name} show how token use appears`, async ({ page }) => {
    await base(page, advanced);
    await mockTokens(page, body);
    await page.goto('/agents/#tokens');
    await expect(page.getByText('No token use yet')).toBeVisible();
    await expect(page.getByRole('group', { name: /Tokens per day/ })).toHaveCount(0);
    await expect(page.locator('[data-tile]')).toHaveCount(0);
  });
}

test('a failed read says so and asks again on Retry', async ({ page }) => {
  await base(page, advanced);
  let fail = true;
  await page.route('**/api/agents/tokens', route => fail
    ? route.fulfill({ status: 500, json: { error: 'The token store could not be read.' } })
    : route.fulfill({ json: answer() }));
  await page.goto('/agents/#tokens');
  await expect(page.getByText('Could not load token use')).toBeVisible();
  fail = false;
  await page.getByRole('button', { name: 'Retry' }).click();
  await expect(tile(page, 'Today')).toContainText('3.6M');
});

test('Home\'s card shows today and the live rate and opens the tab', async ({ page }) => {
  await base(page, advanced);
  await mockTokens(page);
  await page.goto('/');
  const card = page.locator('[data-tour="home-tokens"]');
  await expect(card).toContainText('3.6M today');
  await expect(card).toContainText('259 tokens/s, 4 working');
  await expect(card.getByRole('table', { name: 'Tokens per day, the last 7 days' }).getByRole('row')).toHaveCount(8);
  await card.getByRole('link', { name: 'Tokens' }).click();
  await expect(page).toHaveURL(/\/agents\/#tokens$/);
  await expect(page.getByRole('heading', { name: 'Tokens', level: 1 })).toBeVisible();
  await expect(agentsTab(page, 'Tokens')).toHaveAttribute('aria-current', 'page');
});

test('Home shows no card without token use', async ({ page }) => {
  await base(page, advanced);
  await mockTokens(page, {});
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Dashboard', level: 1 })).toBeVisible();
  await expect(page.locator('[data-tour="home-tokens"]')).toHaveCount(0);
});

test('the simple dashboard has no Tokens card or tab', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  await mockTokens(page);
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Home', level: 1 })).toBeVisible();
  await expect(page.locator('[data-tour="home-tokens"]')).toHaveCount(0);
  await page.goto('/agents/#tokens');
  await expect(page.getByRole('heading', { name: 'Live', level: 1 })).toBeVisible();
  await expect(agentsTab(page, 'Tokens')).toHaveCount(0);
});
