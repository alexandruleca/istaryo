import { test, expect, type Locator, type Page } from '@playwright/test';
import { slack } from './slack';
import { base as dashboard } from './ui-fixtures';

// Light, Dark or System from the top bar, kept per device and applied before
// first paint by the inline script in app/layout.tsx.

async function base(page: Page) {
  await page.route('**/api/**', route => route.fulfill({ json: {} }));
  await page.route('**/api/stream', route => route.fulfill({ status: 204 }));
  await page.route('**/api/workspaces', route => route.fulfill({ json: { active: 'default', workspaces: ['default'] } }));
}
const dark = (page: Page) => page.evaluate(() => document.documentElement.classList.contains('dark'));

async function chooseTheme(page: Page, name: 'Dark' | 'Light') {
  const trigger = page.getByRole('button', { name: 'Theme: System' });
  // The static button can receive a click before React attaches its handler.
  await expect(async () => {
    if (await trigger.getAttribute('aria-expanded') !== 'true') {
      await trigger.click();
    }
    await expect(trigger).toHaveAttribute('aria-expanded', 'true', { timeout: 1000 });
  }).toPass({ timeout: slack(10_000) });
  await page.getByRole('menuitemradio', { name, exact: true }).click();
}

test('a chosen theme applies at once and on the next load before paint', async ({ page }) => {
  await base(page);
  await page.emulateMedia({ colorScheme: 'light' });
  await page.goto('/search/');
  await chooseTheme(page, 'Dark');
  expect(await dark(page)).toBe(true);
  await expect(page.getByRole('button', { name: 'Theme: Dark' })).toBeVisible();

  // The class is there when the HTML has been parsed, before any script bundle runs.
  await page.route('**/_next/static/**', route => route.abort());
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  expect(await dark(page)).toBe(true);
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme)).toBe('dark');
});

test('System follows the operating system as it changes', async ({ page }) => {
  await base(page);
  await page.emulateMedia({ colorScheme: 'light' });
  await page.goto('/search/');
  await expect(page.getByRole('button', { name: 'Theme: System' })).toBeVisible();
  expect(await dark(page)).toBe(false);
  await page.emulateMedia({ colorScheme: 'dark' });
  await expect.poll(() => dark(page)).toBe(true);

  await chooseTheme(page, 'Light');
  expect(await dark(page)).toBe(false);
  await page.reload();
  await expect(page.getByRole('button', { name: 'Theme: Light' })).toBeVisible();
  expect(await dark(page)).toBe(false);
});

test('windows without the theme menu follow a choice made in another, and the desktop app is told', async ({ context }) => {
  // The orb's ring is a page of its own in the desktop app (ADR 0154).
  const dashboard = await context.newPage();
  const halo = await context.newPage();
  for (const page of [dashboard, halo]) {
    await base(page);
    await page.emulateMedia({ colorScheme: 'light' });
  }
  await dashboard.addInitScript(() => {
    const calls: string[] = [];
    Object.assign(window, { themeCalls: calls, electronAPI: { isElectron: true, platform: 'linux', close() {}, quit() {}, minimize() {}, maximize() {},
      openCompanion() {}, closeCompanion() {}, pinCompanion() {}, setTheme: (choice: string) => calls.push(choice) } });
  });
  await dashboard.goto('/search/');
  await halo.goto('/launcher/halo/');
  expect(await dark(halo)).toBe(false);
  await chooseTheme(dashboard, 'Dark');
  await expect.poll(() => dark(halo)).toBe(true);
  await expect.poll(() => dashboard.evaluate(() => (window as unknown as { themeCalls: string[] }).themeCalls.at(-1))).toBe('dark');
  // The ring's palette keys on the same class.
  const panel = await halo.evaluate(() => {
    const ring = document.createElement('div');
    ring.className = 'imprint-halo';
    document.body.append(ring);
    return getComputedStyle(ring).getPropertyValue('--panel-bg').trim();
  });
  expect(panel).toBe('#0a1822f7');
});

/** The contrast of an element's text on the nearest background behind it that is not see-through (WCAG 2.2). */
const contrast = (text: Locator) => text.evaluate(element => {
  const context = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true })!;
  const rgb = (...layers: string[]) => {  // whatever form the colour is written in, painted over what is behind it
    context.clearRect(0, 0, 1, 1);
    for (const colour of layers) { context.fillStyle = colour; context.fillRect(0, 0, 1, 1); }
    return [...context.getImageData(0, 0, 1, 1).data];
  };
  let behind: Element | null = element;
  while (behind && rgb(getComputedStyle(behind).backgroundColor)[3] < 255) behind = behind.parentElement;
  const background = getComputedStyle(behind ?? document.body).backgroundColor;
  const luminance = (colour: number[]) => colour.slice(0, 3)
    .map(c => c / 255).map(c => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
    .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
  const [low, high] = [luminance(rgb(background, getComputedStyle(element).color)), luminance(rgb(background))].sort((a, b) => a - b);
  return (high + 0.05) / (low + 0.05);
});

for (const theme of ['Light', 'Dark'] as const) {
  test(`a notice can be read in the ${theme.toLowerCase()} theme: its title, its second line and its button`, async ({ page }) => {
    await dashboard(page, { mode: 'advanced', tutorials: false });
    // The system has the other theme: the notice follows the dashboard's.
    await page.emulateMedia({ colorScheme: theme === 'Dark' ? 'light' : 'dark', reducedMotion: 'reduce' });
    await page.addInitScript(choice => localStorage.setItem('imprint.theme', choice), theme.toLowerCase());
    await page.route('**/api/tasks/inbox**', route => route.fulfill({ json: { review: [], comments: [
      { id: 'c1', task: 'T-cccc3', title: 'Upload retries', text: 'Which bucket should I use?', to: ['user'],
        by: { kind: 'agent', name: 'grimforge', client: 'claude-code' }, at: 1_800_000_000 }] } }));
    await page.goto('/search/');
    const notice = page.locator('[data-sonner-toast]');
    await expect(notice).toHaveAttribute('data-mounted', 'true');
    expect(await dark(page)).toBe(theme === 'Dark');
    for (const part of [notice.getByText('grimforge (Claude Code) on T-cccc3'), notice.getByText('Which bucket should I use?'),
      notice.getByRole('button', { name: 'Open' })]) {
      expect(await contrast(part), await part.innerText()).toBeGreaterThanOrEqual(4.5);
    }
  });
}
