import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';
import { phonePeers } from './satellite-fixtures';
import { localDates, NOW, series, tokenUse, type TokenUse } from './tokens-fixtures';

// Ranyar's Tokens page (T-c4ew3): the desktop's Tokens tab, built from the
// `tokens` of each paired device's live report (read/live), folded as a
// desktop's server folds its peers' (ADR 0567). Ranyar runs no agents: every
// device adds the days it last sent, only devices whose report is under 30 s
// old add to the live rate, and one whose release sends no token numbers is
// listed without them. Nothing on the page asks a laptop's /api.
const SIZES = { portrait: { width: 412, height: 915 }, landscape: { width: 1333, height: 800 } } as const;
const c = (new_input: number, cached_input: number, output: number) => ({ new_input, cached_input, output });

type State = 'online' | 'late' | 'offline';
/** A device as read/live answers it at `at`: an offline one's report is the last token use it sent, if any. */
const peer = (name: string, fingerprint: string, state: State, tokens?: TokenUse) => (at: number) => ({
  name, fingerprint, online: state !== 'offline', since: at - 3600, seen_at: at, agents: [],
  report_at: { online: at - 4, late: at - 120, offline: at - 3 * 3600 }[state],
  counts: { needs_answer: 0, waiting: 0, working: 0, idle: 0 }, truncated: 0, error: null, answer_workspaces: [], start_workspaces: [],
  report: state === 'offline' ? (tokens ? { agents: [], token_workspaces: ['default'], tokens } : null) : { agents: [], ...(tokens ? { tokens } : {}) },
});
type Peer = ReturnType<typeof peer>;
/** read/live, its report times taken when the page asks. */
const live = (peers: Peer[]) => () => peers.map(p => p(Math.floor(Date.now() / 1000)));

/** Workstation and MacBook report now; Lab's report is two minutes old and Outpost is offline, both with the days
 * they last sent; Studio runs an older release. */
const LIVE = live([
  peer('Workstation', 'ws', 'online', tokenUse(ago => ago === 0 ? { 'claude-code': c(100_000, 2_000_000, 50_000) } : ago === 3 ? { codex: c(20_000, 300_000, 10_000) } : {},
    { 'claude-opus-5-5': c(120_000, 2_300_000, 60_000) }, { output_per_s: 120, agents: 2, series: series([90, 120]) })),
  peer('MacBook', 'mb', 'online', tokenUse(ago => ago === 0 ? { codex: c(50_000, 1_000_000, 25_000) } : {},
    { 'gpt-5-codex': c(50_000, 1_000_000, 25_000) }, { output_per_s: 30, agents: 1, series: series([30]) })),
  peer('Lab', 'lb', 'late', tokenUse(ago => ago === 0 ? { grok: c(5_000, 30_000, 5_000) } : {}, {}, { output_per_s: 80, agents: 2 })),
  peer('Outpost', 'op', 'offline', tokenUse(ago => ago === 2 ? { codex: c(10_000, 100_000, 5_000) } : {}, {}, { output_per_s: 500, agents: 5 })),
  peer('Studio', 'st', 'online'),
]);
const PAIRS = ['Workstation', 'MacBook', 'Lab', 'Outpost', 'Studio'].map(name => ({ name, workspace: 'default', last: NOW - 120, error: '', active: false }));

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

    test('adds up every device\'s last days and the rate of those reporting now, with 44 px targets', async ({ page }) => {
      const phone = await open(page, size);
      // Today: Workstation's Claude Code, MacBook's Codex and the Grok of Lab's last report; Outpost's day is older.
      const today = page.locator('[data-tile="Today"]');
      await expect(today.getByText('3.3M', { exact: true })).toHaveAttribute('title', '3,265,000 tokens');
      await expect(today.getByRole('definition')).toHaveText(['155k', '3M', '80k']);
      await expect(page.locator('[data-tile="Last 7 days"]').getByText('3.7M', { exact: true })).toHaveAttribute('title', '3,710,000 tokens');
      // The rate: only the devices reporting now.
      const rate = page.locator('[data-tile="Live rate"]');
      await expect(rate).toContainText('150 output tokens/s');
      await expect(rate).toContainText('Summed over 3 working agents · 50 per agent');

      const day = page.locator(`[data-day="${localDates().at(-1)}"] [data-client]`);
      expect(await day.evaluateAll(parts => parts.map(p => p.getAttribute('data-client')))).toEqual(['claude-code', 'codex', 'grok']);
      // A tapped day stays shown after the finger lifts.
      await page.locator(`[data-day="${localDates().at(-1)}"]`).tap();
      await expect(page.getByTestId('tokens-day-tooltip')).toContainText('(today)');
      const devices = page.getByRole('table', { name: 'Token use by device, last 7 days' });
      await expect(devices.locator('[data-device="Lab"] [data-state="offline"]')).toHaveText('Offline · last report 2 min ago');
      await expect(devices.locator('[data-device="Outpost"] [data-state="offline"]')).toHaveText('Offline · last report 3 h ago');
      // A phone's column leaves out the new and cached tokens.
      await expect(devices.locator('[data-device="Outpost"]').getByRole('cell'))
        .toHaveText(size === 'portrait' ? ['115k', '5k', '—'] : ['115k', '10k', '100k', '5k', '—']);
      await expect(devices.locator('[data-device="Studio"] [data-state="unreported"]')).toHaveText('No token numbers yet');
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
    const phone = await open(page, 'portrait', live([peer('Studio', 'st', 'online'), peer('Outpost', 'op', 'offline')]));
    await expect(page.getByText('No token use yet')).toBeVisible();
    const devices = page.getByRole('table', { name: 'Token use by device, last 7 days' });
    await expect(devices.locator('[data-device="Studio"] [data-state="unreported"]')).toBeVisible();
    await expect(devices.locator('[data-device="Outpost"] [data-state="offline"]')).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });
});
