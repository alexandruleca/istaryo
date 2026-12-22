import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';
import { phonePeers } from './satellite-fixtures';
import { localDates, NOW, series, tokenUse, type TokenUse } from './tokens-fixtures';

// Ranyar's Tokens page (T-c4ew3): the desktop's Tokens tab, built from the
// `tokens` of each paired device's live report (read/live). Ranyar runs no
// agents, so it sums its online devices; an offline device and one whose
// release sends no token numbers are listed without them. Nothing on the page
// asks a laptop's /api.
const SIZES = { portrait: { width: 412, height: 915 }, landscape: { width: 1333, height: 800 } } as const;
const c = (new_input: number, cached_input: number, output: number) => ({ new_input, cached_input, output });

const peer = (name: string, fingerprint: string, online: boolean, tokens?: TokenUse) => ({
  name, fingerprint, online, since: NOW - 3600, seen_at: NOW, report_at: online ? NOW - 4 : NOW - 3 * 3600, agents: [],
  counts: { needs_answer: 0, waiting: 0, working: 0, idle: 0 }, truncated: 0, error: null, answer_workspaces: [], start_workspaces: [],
  report: { agents: [], ...(tokens ? { tokens } : {}) },
});

/** Workstation and MacBook online with token numbers, Outpost offline with an old report, Studio online on an
 * older release. */
const LIVE = [
  peer('Workstation', 'ws', true, tokenUse(ago => ago === 0 ? { 'claude-code': c(100_000, 2_000_000, 50_000) } : ago === 3 ? { codex: c(20_000, 300_000, 10_000) } : {},
    { 'claude-opus-5-5': c(120_000, 2_300_000, 60_000) }, { output_per_s: 120, agents: 2, series: series([90, 120]) })),
  peer('MacBook', 'mb', true, tokenUse(ago => ago === 0 ? { codex: c(50_000, 1_000_000, 25_000) } : {},
    { 'gpt-5-codex': c(50_000, 1_000_000, 25_000) }, { output_per_s: 30, agents: 1, series: series([30]) })),
  peer('Outpost', 'op', false, tokenUse(ago => ago === 0 ? { grok: c(900_000, 9_000_000, 90_000) } : {}, {}, { output_per_s: 500, agents: 5 })),
  peer('Studio', 'st', true),
];
const PAIRS = ['Workstation', 'MacBook', 'Outpost', 'Studio'].map(name => ({ name, workspace: 'default', last: NOW - 120, error: '', active: false }));

async function open(page: Page, size: keyof typeof SIZES, live: unknown = LIVE) {
  await page.setViewportSize(SIZES[size]);
  const phone = await fakePhone(page, { status: { pairs: PAIRS, pairing: {}, push: null }, peers: phonePeers(PAIRS), live, needs: [],
    history: [], summary: { state: 'none' } });
  await page.goto('/satellite/#dashboard=unlock');
  await expect(page.getByRole('heading', { name: size === 'portrait' ? 'Ranyar' : 'Home', level: 1, exact: true })).toBeVisible();
  // The sidebar's Tokens on a tablet in landscape, More's on a phone.
  if (size === 'landscape') {
    await page.getByRole('complementary').getByRole('button', { name: 'Tokens', exact: true }).click();
  } else {
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More', exact: true }).click();
    await page.getByRole('navigation', { name: 'More pages' }).getByRole('group', { name: 'Forge' })
      .getByRole('button', { name: 'Tokens', exact: true }).click();
  }
  await expect(page.getByRole('heading', { name: 'Tokens', level: 1, exact: true })).toBeVisible();
  return phone;
}

for (const size of Object.keys(SIZES) as (keyof typeof SIZES)[]) {
  test.describe(`at ${size} size`, () => {
    test.use({ viewport: SIZES[size], hasTouch: true });

    test('sums the online devices\' reports, lists the others without numbers, and keeps 44 px targets', async ({ page }) => {
      const phone = await open(page, size);
      // Today: Workstation's Claude Code and MacBook's Codex; Outpost is offline, Studio sends no numbers.
      const today = page.locator('[data-tile="Today"]');
      await expect(today.getByText('3.2M', { exact: true })).toHaveAttribute('title', '3,225,000 tokens');
      await expect(today.getByRole('definition')).toHaveText(['150k', '3M', '75k']);
      await expect(page.locator('[data-tile="Last 7 days"]').getByText('3.6M', { exact: true })).toHaveAttribute('title', '3,555,000 tokens');
      const live = page.locator('[data-tile="Live rate"]');
      await expect(live).toContainText('150 output tokens/s');
      await expect(live).toContainText('Summed over 3 working agents · 50 per agent');

      const day = page.locator(`[data-day="${localDates().at(-1)}"] [data-client]`);
      expect(await day.evaluateAll(parts => parts.map(p => p.getAttribute('data-client')))).toEqual(['claude-code', 'codex']);
      const devices = page.getByRole('table', { name: 'Token use by device, last 7 days' });
      await expect(devices.locator('[data-device="Outpost"] [data-state="offline"]')).toHaveText('Offline · last report 3 h ago');
      await expect(devices.locator('[data-device="Studio"] [data-state="unreported"]')).toContainText('No token numbers yet');
      await expect(devices.locator('[data-device="Studio"]').getByRole('cell')).toHaveText(['—']);
      await expect(page.getByRole('table', { name: 'Top models by tokens, last 7 days' }).getByRole('rowheader'))
        .toHaveText(['claude-opus-5-5', 'gpt-5-codex']);

      // Every control is a 44 px target and nothing runs off the side.
      await page.getByText('Show the numbers').click();
      await expect(page.getByRole('table', { name: 'Tokens per day by client' })).toBeVisible();
      const small = await page.locator('#satellite-page').locator('button, summary, select, input, [tabindex="0"]').evaluateAll(all => all.flatMap(el => {
        const box = el.getBoundingClientRect();
        if (!box.width || !box.height || el.matches('[role=group]')) return [];
        return box.width < 43.5 || box.height < 43.5 ? [`${el.tagName} ${(el.textContent || '').trim().slice(0, 20)} ${box.width}x${box.height}`] : [];
      }));
      expect(small).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(SIZES[size].width);
      expect(await page.locator('#satellite-page').evaluate(el => el.scrollWidth - el.clientWidth)).toBe(0);
      expect(phone.laptop).toEqual([]);
    });
  });
}

test.describe('at portrait size, with no numbers yet', () => {
  test.use({ viewport: SIZES.portrait, hasTouch: true });

  test('devices that sent no token numbers show how they appear', async ({ page }) => {
    const phone = await open(page, 'portrait', [peer('Studio', 'st', true), peer('Outpost', 'op', false)]);
    await expect(page.getByText('No token use yet')).toBeVisible();
    const devices = page.getByRole('table', { name: 'Token use by device, last 7 days' });
    await expect(devices.locator('[data-device="Studio"] [data-state="unreported"]')).toBeVisible();
    await expect(devices.locator('[data-device="Outpost"] [data-state="offline"]')).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });
});
