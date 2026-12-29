import { expect, test, type Page } from '@playwright/test';
import { NotesApi, stored } from './notes-fixtures';
import { androidBack, answerNative, phoneBoard, phonePeers, phoneTask } from './satellite-fixtures';

// The phone and tablet app's shell (T-adgbt): B's sidebar on a landscape
// tablet, A's rail in portrait, C's bottom bar on a phone, and Home.
const SIZES = {
  landscape: { width: 1500, height: 900 },
  portrait: { width: 900, height: 1500 },
  phone: { width: 412, height: 915 },
} as const;
type Size = keyof typeof SIZES;

const now = Math.floor(Date.now() / 1000);
const prompt = { id: 'perm', kind: 'permission', tool: 'Bash', preview: 'npm test', questions: [], suggestions: [],
  created_at: now, expires_at: null };
const agent = (id: string, title: string, state: string, prompts: unknown[] = []) =>
  ({ id, client: 'claude-code', name: 'Field agent', project: 'harbor', workspace: 'team', state, title, task: null, prompts });

/** A page's level-1 heading: Home's is Ranyar in a phone's top bar and Home in its page header from 768 px (ADR 0559). */
const titled = (page: Page, name: string) => name === 'Ranyar' && page.viewportSize()!.width >= 768 ? 'Home' : name;
/** The page's level-1 heading, whose name ends in the page's count where the page header shows one (Recordings 0, read as Recordings0). */
const named = (page: Page, name: string) =>
  page.getByRole('heading', { name: new RegExp(`^${titled(page, name)} ?[\\d,]*$`), level: 1 });

async function open(page: Page, extra: Record<string, unknown> = {}, first = titled(page, 'Ranyar')) {
  const writes: unknown[] = [];
  const notes = new NotesApi([stored({ id: 'n1', title: 'Trip', body: 'Tickets' })]);
  const data: Record<string, unknown> = {
    status: { pairs: [{ name: 'Workstation', workspace: 'team', last: now - 120, error: '', active: false },
      { name: 'MacBook', workspace: 'team', last: now - 60, error: '', active: false },
      { name: 'Old box', workspace: 'team', last: null, error: '', active: false }], pairing: {}, push: null },
    live: [
      { name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: ['team'],
        report: { agents: [agent('a1', 'Rate limits', 'needs_answer', [prompt]), agent('a2', 'Schema move', 'working')] } },
      { name: 'MacBook', fingerprint: 'mb', online: true, answer_workspaces: [], start_workspaces: [], report: { agents: [] } },
    ],
    needs: [{ kind: 'question', id: 'q1', task: 'T-test', project: 'harbor', title: 'Which backoff?', reason: 'Ada asks', workspace: 'default',
      since: now - 600 }],
    board: phoneBoard([{ id: 'T-test', project: 'harbor', status: 'backlog', title: 'Plans', priority: 'P2' }]),
    task: phoneTask({ id: 'T-test', project: 'harbor', status: 'backlog', priority: 'P2', title: 'Plans', description: 'Check the plans',
      acceptance: [], comments: Array.from({ length: 12 }, (_, i) => `Comment ${i}: ` + 'the plans need another look. '.repeat(6)) }),
    artifacts: [], core: { memories: [], budget: 3000, used: 0, kinds: ['preference', 'instruction', 'fact'], max_text: 600 },
    skills: { items: [], report: null, kinds: ['skill', 'persona'], main: { skill: 'SKILL.md', persona: 'PERSONA.md' }, max_name: 64,
      max_description: 1024, max_file: 262144, max_total: 1048576 },
    recordings: { recordings: [], devices: [] },
    schedule: { entries: [], next: null, total: 0 }, 'schedule-alerts': { alerts: [], snooze_minutes: [5, 10, 30] },
    home: { device: 'Workstation', cloud: null, keeps: true }, shares: [], history: [],
    conversation: { client: 'claude', entries: [], start: 0, next: 0, size: 0, more_before: false, messages: [], transcript: true },
    chats: { device: 'Workstation', home: [
      { id: 'c1', title: 'Launch day', updated_at: now, kind: 'chat', device: 'ws' },
      { id: 'c2', title: 'Packing', updated_at: now - 3600, kind: 'chat', device: 'ws' },
    ], phone: [] },
    'chat-open': { where: 'home', id: 'c1', title: 'Launch day', device: 'ws', device_name: 'Workstation',
      messages: [{ role: 'user', content: 'When?' }, { role: 'assistant', content: 'Friday.', source: 'From Workstation' }] },
    ...extra,
  };
  // The device cards from 768 px read the same pairings (ADR 0560).
  data.peers ??= phonePeers((data.status as { pairs?: [] } | undefined)?.pairs);
  await page.route('**/api/**', async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    expect(req.headers()['x-imprint-dashboard']).toBe('unlock');
    if (path.startsWith('/api/satellite/note/')) return notes.answerSatellite(route);
    if (path.includes('/change/')) writes.push([path.split('/').pop(), req.postDataJSON()]);
    // The phone keeps the sidebar's fold in its settings (ui.satellite_sidebar).
    if (path.endsWith('/change/sidebar')) (data.status as { sidebar?: string }).sidebar = req.postDataJSON().sidebar;
    // And its theme (ui.satellite_theme).
    if (path.endsWith('/change/theme')) (data.status as { theme?: string }).theme = req.postDataJSON().theme;
    await route.fulfill({ json: data[path.split('/').pop()!] ?? {} });
  });
  await page.goto('about:blank');
  await page.goto('/satellite/#dashboard=unlock');
  const home = data.status && (data.status as { pairs: [] }).pairs.length;
  await expect(page.getByRole('heading', { name: home ? first : 'Devices', level: 1 })).toBeVisible();
  return { writes, data };
}

/** The app opened again, as after a reload or a rotation, once its settings have been read. */
async function reopen(page: Page) {
  await page.goto('about:blank');
  await page.goto('/satellite/#dashboard=unlock');
  await expect(page.getByRole('region', { name: 'Your devices' }).getByRole('article')).toHaveCount(3);
}

const PAGES = ['Ranyar', 'Ask', 'Search', 'Agents', 'Needs you', 'Board', 'Tokens', 'Notes', 'Recordings', 'Reminders', 'Artifacts',
  'Core memories', 'Skills and personas', 'Settings', 'Devices'];
const exact = (name: string) => new RegExp(`^${name}(,|$)`);

/** One tap on what the size shows, or two through Menu (rail) or More (bottom bar). */
async function reach(page: Page, size: Size, name: string) {
  const label = name === 'Ranyar' ? 'Home' : name;
  if (size === 'landscape') {
    const row = { Ask: 'New chat', Devices: '^Devices' }[label as 'Ask'] ?? label;
    return page.getByRole('complementary').getByRole('button', { name: new RegExp(row.startsWith('^') ? row : `^${row}(,|$)`) }).first().click();
  }
  const bar = page.getByRole('navigation', { name: size === 'phone' ? 'Satellite' : 'Pages' });
  const direct = size === 'portrait' && ['Settings', 'Devices'].includes(label) ? page.getByRole('button', { name: label, exact: true })
    : bar.getByRole('button', { name: exact(label) });
  if (await direct.count()) return direct.click();
  if (size === 'portrait') {
    await page.getByRole('button', { name: 'Menu', exact: true }).click();
    const menu = page.getByRole('dialog', { name: 'Menu' });
    const row = { Ask: 'New chat', Devices: '^Devices' }[label as 'Ask'] ?? `^${label}(,|$)`;
    return menu.getByRole('button', { name: new RegExp(row) }).first().click();
  }
  await bar.getByRole('button', { name: 'More', exact: true }).click();
  return page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: exact(label) }).click();
}

for (const [size, viewport] of Object.entries(SIZES) as [Size, typeof SIZES[Size]][]) {
  test.describe(`at ${size} size`, () => {
    test.use({ viewport, hasTouch: true });

    test('the size shows its navigation, every page within two taps, and 44 px targets', async ({ page }) => {
      await open(page);
      const sidebar = page.getByRole('button', { name: 'New session on a device' });
      const rail = page.getByRole('button', { name: 'Menu', exact: true });
      const bar = page.getByRole('navigation', { name: 'Satellite' });
      await expect(sidebar).toBeVisible({ visible: size === 'landscape' });
      await expect(rail).toBeVisible({ visible: size === 'portrait' });
      await expect(bar).toBeVisible({ visible: size === 'phone' });
      for (const name of PAGES) {
        await open(page);
        await reach(page, size, name);
        await expect(named(page, name)).toBeVisible();
        await page.waitForTimeout(150);  // the page's first read
        const small = await page.locator('button, select, summary, textarea, input:not([type=checkbox]):not([type=radio]):not([aria-hidden=true]), [role=tab]')
          .evaluateAll(elements => elements.flatMap(element => {
            const box = element.getBoundingClientRect();
            if (!box.width || !box.height || getComputedStyle(element).visibility === 'hidden') return [];
            return box.width < 43.5 || box.height < 43.5
              ? [`${element.tagName} "${(element.getAttribute('aria-label') || element.textContent || '').trim().slice(0, 30)}" ${box.width}x${box.height}`] : [];
          }));
        expect(small, `targets on ${name}`).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width);
      }
    });

    test('the keyboard never covers the field being typed in, whether the window or only the visual viewport shrinks', async ({ page }) => {
      // Android pads the WebView by the keyboard's inset (adjustResize); a browser may shrink only the visual viewport.
      await page.addInitScript(() => {
        const view = new EventTarget();
        let shown: number | null = null;
        const fields: Record<string, () => number> = {
          height: () => shown ?? window.innerHeight, width: () => window.innerWidth, scale: () => 1,
          offsetTop: () => 0, offsetLeft: () => 0, pageTop: () => 0, pageLeft: () => 0,
        };
        for (const [key, get] of Object.entries(fields)) Object.defineProperty(view, key, { get });
        Object.defineProperty(window, 'visualViewport', { get: () => view, configurable: true });
        (window as unknown as { keyboard: (h: number | null) => void }).keyboard = h => { shown = h; view.dispatchEvent(new Event('resize')); };
      });
      const keyboard = (h: number | null) => page.evaluate(h => (window as unknown as { keyboard: (h: number | null) => void }).keyboard(h), h);
      const visible = viewport.height - Math.round(viewport.height * 0.42);
      const bottom = async (field: ReturnType<Page['getByLabel']>) => { const box = (await field.boundingBox())!; return box.y + box.height; };
      // Ask's message box, and a comment box at the end of a long Task.
      await open(page);
      await reach(page, size, 'Ask');
      const message = page.getByLabel('Message', { exact: true });
      await message.focus();
      await keyboard(visible);
      await expect.poll(() => bottom(message)).toBeLessThanOrEqual(visible);
      await keyboard(null);
      await open(page);
      await reach(page, size, 'Board');
      await page.getByText('Plans').click();
      const comment = page.getByLabel('Comment', { exact: true });
      await comment.focus();
      // Where a keyboard of that height would cover it, once the long Task's comments are drawn.
      await expect.poll(() => bottom(comment)).toBeGreaterThan(visible);
      await keyboard(visible);
      await expect(page.locator('#satellite-page').locator('..')).toHaveCSS('height', `${visible}px`);
      await expect.poll(() => bottom(comment)).toBeLessThanOrEqual(visible);
      await keyboard(null);
      await page.setViewportSize({ width: viewport.width, height: visible });
      await expect.poll(() => bottom(comment)).toBeLessThanOrEqual(visible);
      await expect(comment).toBeFocused();
    });
  });
}

test.describe('on a phone', () => {
  test.use({ viewport: SIZES.phone, hasTouch: true });

  test('the bottom bar stays out of an open chat and of typing, and Back returns', async ({ page }) => {
    await open(page);
    const bar = page.getByRole('navigation', { name: 'Satellite' });
    await expect(bar.getByRole('button', { name: 'Home, 2 need you' })).toBeVisible();
    await bar.getByRole('button', { name: 'Notes', exact: true }).click();
    await page.getByLabel('Find a note').focus();
    await expect(bar).toBeVisible();  // no keyboard yet
    await page.setViewportSize({ width: SIZES.phone.width, height: 520 });
    await expect(bar).toBeHidden();
    // Android's back key closes the keyboard and leaves the field focused.
    await page.setViewportSize(SIZES.phone);
    await expect(bar).toBeVisible();
    await expect(page.getByLabel('Find a note')).toBeFocused();
    await bar.getByRole('button', { name: 'Ask', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Ask', level: 1 })).toBeVisible();
    await expect(bar).toBeVisible();
    await page.getByRole('button', { name: 'Launch day' }).click();
    await expect(bar).toBeHidden();
    await page.getByRole('button', { name: 'Back' }).click();
    await expect(page.getByRole('heading', { name: 'Ask', level: 1 })).toBeVisible();
    await expect(bar).toBeVisible();
  });

  test('Home asks, shows what needs you and a card per device whose New session starts or says why not', async ({ page }) => {
    await open(page);
    await expect(page.getByRole('heading', { name: "What's on your mind today?" })).toBeVisible();
    const needs = page.getByRole('region', { name: /Needs you/ });
    await expect(needs.getByText('Rate limits')).toBeVisible();
    await expect(needs.getByText('Which backoff?')).toBeVisible();
    const devices = page.getByRole('region', { name: 'Your devices' });
    await expect(devices.getByRole('article')).toHaveCount(3);
    const card = (name: string) => devices.getByRole('article').filter({ has: page.getByRole('heading', { name }) });
    await expect(card('Workstation').getByText('2 running')).toBeVisible();
    await expect(card('MacBook').getByText("MacBook doesn't let this device start sessions.")).toBeVisible();
    await expect(card('MacBook').getByRole('button', { name: 'New session' })).toBeDisabled();
    await expect(card('Old box').getByText('Old box is not reachable.')).toBeVisible();
    // Workstation lets this device start sessions: its card opens the start sheet on it (ADR 0542).
    await card('Workstation').getByRole('button', { name: 'New session' }).click();
    const sheet = page.getByRole('dialog', { name: 'New session' });
    await expect(sheet.getByLabel('Device')).toHaveText('Workstation');
    await sheet.getByRole('button', { name: 'Close' }).click();
    await expect(sheet).toHaveCount(0);
    await needs.getByRole('button', { name: 'T-testWhich backoff?' }).click();
    await expect(page.getByRole('heading', { name: 'Plans' })).toBeVisible();
    await page.getByRole('button', { name: /^Home/ }).click();
    await page.getByRole('button', { name: 'Ask anything' }).click();
    await expect(page.getByRole('heading', { name: 'Ask', level: 1 })).toBeVisible();
    await expect(page.getByLabel('Message', { exact: true })).toBeFocused();
  });

  test('Sync now, the sync status and pairing work from the shell', async ({ page }) => {
    const { writes } = await open(page);
    await page.getByRole('button', { name: 'Sync now' }).click();
    await expect(page.getByText('Sync requested')).toBeVisible();
    await page.getByRole('button', { name: /^Synced \d+ min ago/ }).click();
    await expect(page.getByRole('heading', { name: 'Devices', level: 1 })).toBeVisible();
    // Paired already, so pairing waits behind its action (T-6r6ht).
    await page.getByRole('button', { name: 'Pair another device' }).click();
    await page.getByText('Enter a code instead').click();
    await page.getByLabel('Share code').fill('code-123');
    await page.getByRole('button', { name: 'Connect' }).click();
    await expect.poll(() => writes).toEqual([['sync', {}], ['pair', { code: 'code-123' }]]);
  });

  test('a device paired in two workspaces shows any sync error, else its newest exchange', async ({ page }) => {
    const t = Math.floor(Date.now() / 1000);
    const pair = (name: string, workspace: string, minutes: number, error = '') =>
      ({ name, workspace, last: t - minutes * 60 - 10, error, active: false });
    await open(page, { status: { pairing: {}, push: null, pairs: [pair('Workstation', 'team', 30), pair('Workstation', 'home', 5),
      pair('MacBook', 'team', 1), pair('MacBook', 'home', 40, 'The other device refused the key')] } });
    const devices = page.getByRole('region', { name: 'Your devices' });
    const card = (name: string) => devices.getByRole('article').filter({ has: page.getByRole('heading', { name }) });
    await expect(devices.getByRole('article')).toHaveCount(2);
    await expect(card('Workstation')).toContainText('Synced 5 min ago');
    await expect(card('MacBook')).toContainText('Sync needs a look');
  });

  test('an exchange that found nothing to move counts as synced, in the card and the sync state (T-56tvw)', async ({ page }) => {
    const t = Math.floor(Date.now() / 1000);
    await open(page, { status: { pairing: {}, push: null, pairs: [
      { name: 'Workstation', workspace: 'team', last: t - 17 * 60, checked: t - 10, error: '', active: false }] } });
    const devices = page.getByRole('region', { name: 'Your devices' });
    await expect(devices.getByRole('article')).toContainText('Synced just now');
    await expect(page.getByRole('button', { name: /^Synced just now/ }).first()).toBeVisible();
    await expect(page.getByText('Synced 17 min ago')).toHaveCount(0);
  });

  test('with no device paired the app opens on Devices', async ({ page }) => {
    await open(page, { status: { pairs: [], pairing: {}, push: null } });
    await expect(page.getByRole('button', { name: 'Scan QR code' })).toBeVisible();
    await page.getByRole('button', { name: /^Home/ }).click();
    await expect(page.getByRole('region', { name: 'Your devices' }).getByRole('button', { name: 'Pair a device' })).toBeVisible();
  });
});

// The title wins the top bar: the sync chip, then an open session's device chip, give way for it (T-7jtxn).
const tabletCheck = { id: 't1', client: 'claude-code', name: null, project: 'tablet-check', workspace: 'team', state: 'working',
  title: 'Bash: Run the tablet check, round 2', task: null, prompts: [] };
const longNames = {
  live: [{ name: 'Northgate', fingerprint: 'nr', online: true, answer_workspaces: ['team'], start_workspaces: ['team'],
    report: { agents: [tabletCheck, agent('a2', 'Schema move', 'working')] } }],
  chats: { device: 'Workstation', home: [{ id: 'c1', title: 'Launch day checklist', updated_at: now, kind: 'chat', device: 'ws' }], phone: [] },
  'chat-open': { where: 'home', id: 'c1', title: 'Launch day checklist', device: 'ws', device_name: 'Workstation',
    messages: [{ role: 'user', content: 'When?' }, { role: 'assistant', content: 'Friday.', source: 'From Workstation' }] },
};
const title = (page: Page, name: string) => page.locator('header').getByRole('heading', { name, level: 1, exact: true });
const cut = (heading: ReturnType<typeof title>) => heading.evaluate(h1 => h1.scrollWidth > h1.clientWidth);
const syncChip = (page: Page) => page.locator('header').getByRole('button', { name: /^Synced \d+ min ago/ });
const deviceChip = (page: Page, text: string) => page.locator('header').getByText(text, { exact: true });

/** Whether `control` shows whole inside the top bar. */
async function inBar(page: Page, control: ReturnType<Page['getByRole']>) {
  await expect(control).toBeVisible();
  const bar = (await page.locator('header').boundingBox())!, box = (await control.boundingBox())!;
  return box.x >= bar.x && box.x + box.width <= bar.x + bar.width && box.y >= bar.y && box.y + box.height <= bar.y + bar.height;
}

test.describe('the top bar on a phone', () => {
  test.use({ viewport: SIZES.phone, hasTouch: true });

  test('a page\'s name shows whole, and the sync chip gives way for it but not for a short one', async ({ page }) => {
    await open(page, longNames);
    await expect(syncChip(page)).toBeVisible();  // "Ranyar" leaves it room
    await reach(page, 'phone', 'Skills and personas');
    await expect(title(page, 'Skills and personas')).toBeVisible();
    expect(await cut(title(page, 'Skills and personas'))).toBe(false);
    await expect(syncChip(page)).toBeHidden();
    expect(await inBar(page, page.getByRole('button', { name: 'Sync now' }))).toBe(true);
    await reach(page, 'phone', 'Devices');  // where the sync state shows
    await expect(page.getByText(/^Last synced /).first()).toBeVisible();
  });

  test('an open chat shows its whole title, with Back and Sync now in the bar', async ({ page }) => {
    await open(page, longNames);
    await reach(page, 'phone', 'Ask');
    await page.getByRole('button', { name: 'Launch day checklist' }).click();
    await expect(title(page, 'Launch day checklist')).toBeVisible();
    expect(await cut(title(page, 'Launch day checklist'))).toBe(false);
    expect(await inBar(page, page.getByRole('button', { name: 'Back' }))).toBe(true);
    expect(await inBar(page, page.getByRole('button', { name: 'Sync now' }))).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(SIZES.phone.width);
  });
});

test.describe('the top bar on the tablet in portrait', () => {
  // The Lenovo tablet's CSS pixels in portrait, where T-9e9cw found the session's title cut.
  test.use({ viewport: { width: 800, height: 1293 }, hasTouch: true });

  test('an open session shows its whole title, and its details, Devices and Sync now keep what gave way', async ({ page }) => {
    await open(page, longNames);
    await reach(page, 'portrait', 'Agents');
    await page.locator('#satellite-page').getByText('Bash: Run the tablet check, round 2').click();
    const heading = title(page, 'Bash: Run the tablet check, round 2');
    await expect(heading).toBeVisible();
    expect(await cut(heading)).toBe(false);
    await expect(syncChip(page)).toBeHidden();
    await expect(deviceChip(page, 'Claude Code · tablet-check · Northgate')).toBeHidden();
    for (const name of ['Sync now', 'Session details', 'New session on Northgate'])
      expect(await inBar(page, page.getByRole('button', { name, exact: true })), name).toBe(true);
    await expect(page.getByRole('complementary').getByRole('button', { name: 'Devices', exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Session details' }).click();
    const details = page.getByRole('dialog');
    await expect(details.getByText('Northgate · online')).toBeVisible();
    await expect(details.getByText('tablet-check', { exact: true })).toBeVisible();
  });
});

for (const viewport of [SIZES.portrait, SIZES.landscape]) {
  test.describe(`the top bar at ${viewport.width}x${viewport.height}`, () => {
    test.use({ viewport, hasTouch: true });

    test('a title that fits keeps the sync chip and the session\'s device chip where they show today', async ({ page }) => {
      const wide = viewport.width >= 1024;  // the sidebar holds the sync state until it folds
      await open(page, longNames);
      await reach(page, wide ? 'landscape' : 'portrait', 'Board');
      await expect(title(page, 'Board')).toBeVisible();
      if (wide) {
        await expect(syncChip(page)).toBeHidden();
        await page.getByRole('button', { name: 'Collapse sidebar' }).click();
      }
      await expect(syncChip(page)).toBeVisible();
      await reach(page, wide ? 'landscape' : 'portrait', 'Agents');
      await page.locator('#satellite-page').getByText('Schema move').click();
      await expect(title(page, 'Schema move')).toBeVisible();
      expect(await cut(title(page, 'Schema move'))).toBe(false);
      await expect(deviceChip(page, 'Claude Code · harbor · Northgate')).toBeVisible();
      await expect(syncChip(page)).toBeVisible();
    });
  });
}

test.describe('on a portrait tablet', () => {
  test.use({ viewport: SIZES.portrait, hasTouch: true });

  test('the rail keeps the Needs-you count and its menu opens the sidebar over the page', async ({ page }) => {
    await open(page);
    await expect(page.getByRole('button', { name: 'Needs you, 2' })).toBeVisible();
    await page.getByRole('button', { name: 'Menu', exact: true }).click();
    const menu = page.getByRole('dialog', { name: 'Menu' });
    await expect(menu.getByRole('region', { name: 'Running' }).getByText('Rate limits')).toBeVisible();
    await menu.getByRole('region', { name: 'Running' }).getByText('Rate limits').click();
    await expect(menu).toBeHidden();
    // It opens the agent's session at its prompt (ADR 0539).
    await expect(page.getByRole('heading', { name: 'Rate limits', level: 1 })).toBeVisible();
    await expect(page.locator('[data-focused]')).toContainText('npm test');
    await page.getByRole('button', { name: 'Menu', exact: true }).click();
    await page.keyboard.press('Escape');
    await expect(menu).toBeHidden();
  });

  test('the menu takes the focus, leaves the page behind it inert, and gives the focus back to Menu', async ({ page }) => {
    await open(page);
    const opener = page.getByRole('button', { name: 'Menu', exact: true });
    const menu = page.getByRole('dialog', { name: 'Menu' });
    const close = menu.getByRole('button', { name: 'Close menu' });
    // Whether the top bar's Sync now, behind the menu, can take the focus.
    const behind = () => page.evaluate(() => {
      const button = document.querySelector<HTMLElement>('header button[aria-label="Sync now"]')!;
      button.focus();
      return document.activeElement === button;
    });
    expect(await behind()).toBe(true);
    await opener.click();
    await expect(close).toBeFocused();
    expect(await behind()).toBe(false);
    await expect(close).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(menu).toBeHidden();
    await expect(opener).toBeFocused();
    await opener.click();
    await close.click();
    await expect(menu).toBeHidden();
    await expect(opener).toBeFocused();
    await opener.click();
    await menu.getByRole('button', { name: /^Board/ }).click();
    await expect(page.getByRole('heading', { name: 'Board', level: 1 })).toBeVisible();
    await expect(opener).toBeFocused();
    expect(await behind()).toBe(true);
  });

  test('an answer in Needs you brings the rail\'s count up to date without waiting for its next read', async ({ page }) => {
    const { data } = await open(page);
    page.on('dialog', async dialog => {
      // The laptop takes the answer: its agent no longer asks.
      data.live = [{ name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: ['team'],
        report: { agents: [agent('a1', 'Rate limits', 'working'), agent('a2', 'Schema move', 'working')] } }];
      await answerNative(dialog, { state: 'delivered' });
    });
    const rail = page.getByRole('navigation', { name: 'Pages' });
    await rail.getByRole('button', { name: 'Needs you, 2' }).click();
    await page.getByRole('button', { name: 'Allow', exact: true }).click();
    // The shell reads its counts every 5 s; the answer asks for them at once.
    await expect(rail.getByRole('button', { name: 'Needs you, 1' })).toBeVisible({ timeout: 1500 });
  });
});

test.describe('on a short wide screen', () => {
  // A phone in landscape, or split screen: wide enough for the rail, too short for all its cells.
  test.use({ viewport: { width: 900, height: 400 }, hasTouch: true });

  test('the rail scrolls, so Board, Notes, Settings and Devices can be scrolled into view and tapped', async ({ page }) => {
    await open(page);
    const rail = page.getByRole('complementary');
    const devices = rail.getByRole('button', { name: 'Devices', exact: true });
    expect((await devices.boundingBox())!.y).toBeGreaterThan(400);  // below the screen until the rail scrolls
    for (const name of ['Board', 'Notes', 'Settings', 'Devices']) {
      const cell = rail.getByRole('button', { name, exact: true });
      await cell.scrollIntoViewIfNeeded();
      const box = (await cell.boundingBox())!;
      expect(box.y + box.height, name).toBeLessThanOrEqual(400);
      await cell.click();
      await expect(page.getByRole('heading', { name, level: 1 })).toBeInViewport();
      await expect(page.getByRole('button', { name: 'Menu', exact: true })).toBeInViewport();  // the rail scrolled, not the page
    }
  });
});

// From 1024 px the sidebar folds to icons and stays as the person left it (T-6yd9w).
for (const viewport of [SIZES.landscape, { width: 1024, height: 1366 }]) {
  test.describe(`at ${viewport.width}x${viewport.height}`, () => {
    test.use({ viewport, hasTouch: true });

    test('the sidebar collapses to icons, keeps every page one tap away, and stays collapsed or expanded after a reload', async ({ page }) => {
      const { writes } = await open(page);
      const side = page.getByRole('complementary');
      const expand = side.getByRole('button', { name: 'Expand sidebar' });
      const collapse = side.getByRole('button', { name: 'Collapse sidebar' });
      await collapse.click();
      await expect(expand).toBeFocused();
      expect((await side.boundingBox())!.width).toBeLessThan(100);
      const start = side.getByRole('button', { name: 'New session on a device' });
      await expect(start).toBeVisible();  // one tap from the icons too
      await expect(side.getByRole('region', { name: 'Running' })).toHaveCount(0);
      await expect(side.getByRole('button', { name: 'Needs you, 2' })).toBeVisible();
      await expect(side.getByRole('button', { name: 'Agents, 2' })).toBeVisible();
      await expect(side.getByText('Needs you', { exact: true })).toHaveCount(0);  // icons only: names are labels
      await expect(page.locator('header').getByRole('button', { name: 'Sync now' })).toBeVisible();  // the device row's job
      for (const name of PAGES) {
        const label = ({ Ranyar: 'Home', Ask: 'New chat' } as Record<string, string>)[name] ?? name;
        await side.getByRole('button', { name: exact(label) }).click();
        await expect(named(page, name)).toBeVisible();
        await expect(expand).toBeVisible();
      }
      await start.click();
      await expect(page.getByRole('dialog', { name: 'New session' })).toBeVisible();  // the start sheet (ADR 0542)
      await page.keyboard.press('Escape');
      await expect(page.getByRole('dialog', { name: 'New session' })).toHaveCount(0);
      const small = await side.getByRole('button').evaluateAll(buttons => buttons.flatMap(button => {
        const box = button.getBoundingClientRect();
        return box.width < 43.5 || box.height < 43.5 ? [`${button.getAttribute('aria-label')} ${box.width}x${box.height}`] : [];
      }));
      expect(small).toEqual([]);
      expect(writes).toEqual([['sidebar', { sidebar: 'collapsed' }]]);
      if (viewport.width === 1024) {
        await page.setViewportSize({ width: 1366, height: 1024 });  // turned to landscape
        await expect(expand).toBeVisible();
      }
      await reopen(page);
      await expect(expand).toBeVisible();
      await expand.click();
      await expect(collapse).toBeFocused();
      await expect(page.getByRole('button', { name: 'New session on a device' })).toBeVisible();
      await reopen(page);
      await expect(collapse).toBeVisible();
      await expect(expand).toHaveCount(0);
      expect(writes).toEqual([['sidebar', { sidebar: 'collapsed' }], ['sidebar', { sidebar: 'expanded' }]]);
    });

    test('a folded sidebar does not open wide while the phone reads its setting', async ({ page }) => {
      const { data } = await open(page);
      (data.status as { sidebar?: string }).sidebar = 'collapsed';
      let release!: () => void;
      const held = new Promise<void>(resolve => { release = resolve; });
      await page.route('**/api/**/status', async route => { await held; await route.fallback(); });
      await page.goto('about:blank');
      const asked = page.waitForRequest(req => new URL(req.url()).pathname.endsWith('/status'));
      await page.goto('/satellite/#dashboard=unlock');
      await asked;
      await expect(page.locator('[aria-busy="true"]')).toBeVisible();
      await expect(page.getByRole('complementary')).toHaveCount(0);
      release();
      await expect(page.getByRole('button', { name: 'Expand sidebar' })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Collapse sidebar' })).toHaveCount(0);
    });
  });
}

test('below 1024 px a collapsed sidebar changes nothing: the rail and its menu, and the bottom bar', async ({ page }) => {
  await page.setViewportSize(SIZES.portrait);
  await open(page, { status: { pairs: [{ name: 'Workstation', workspace: 'team', last: now - 120, error: '', active: false }],
    pairing: {}, push: null, sidebar: 'collapsed' } });
  await expect(page.getByRole('button', { name: 'Expand sidebar' })).toHaveCount(0);
  await expect(page.getByRole('navigation', { name: 'Pages' }).getByText('Board', { exact: true })).toBeVisible();  // the rail keeps its names
  await page.getByRole('button', { name: 'Menu', exact: true }).click();
  const menu = page.getByRole('dialog', { name: 'Menu' });
  await expect(menu.getByRole('button', { name: 'New session on a device' })).toBeVisible();
  await expect(menu.getByRole('button', { name: 'Collapse sidebar' })).toHaveCount(0);
  await page.keyboard.press('Escape');
  await page.setViewportSize(SIZES.phone);
  await expect(page.getByRole('navigation', { name: 'Satellite' })).toBeVisible();
  await expect(page.getByRole('complementary')).toHaveCount(0);
});

// Every page has the desktop's page frame from 768 px, and a phone keeps its compact pages (ADR 0559).
const pageHeader = (page: Page) => page.locator('[data-tour="page-header"]');
// The shell's own bar, not the page header nor the headers of the Board's columns (T-3ndz4).
const topBar = (page: Page) => page.locator('header:not([data-tour="page-header"]):not(#satellite-page header)');
/** Pages and their desktop counterparts' widest: the Board's is the window's, Recordings' max-w-4xl, Search's max-w-7xl, Needs you's max-w-5xl. */
const FRAMES: [string, number][] = [['Board', Infinity], ['Recordings', 896], ['Search', 1280], ['Needs you', 1024]];

for (const [size, viewport] of Object.entries(SIZES) as [Size, typeof SIZES[Size]][]) {
  test.describe(`the page frame at ${size} size`, () => {
    test.use({ viewport, hasTouch: true });
    const tablet = size !== 'phone';

    test('a page names itself once, in the desktop\'s page header from 768 px and in the top bar on a phone, at its desktop width', async ({ page }) => {
      await open(page);
      for (const [name, widest] of FRAMES) {
        await reach(page, size, name);
        await expect(named(page, name)).toHaveCount(1);
        await expect(pageHeader(page)).toBeVisible({ visible: tablet });
        await expect((tablet ? pageHeader(page) : topBar(page)).getByRole('heading', { level: 1 })).toHaveText(new RegExp(`^${name}`));
        // The count shows where the desktop page shows one, in the page header.
        if (tablet && name === 'Recordings') await expect(pageHeader(page).getByRole('heading', { level: 1 })).toHaveText('Recordings0');
        // Beside the expanded sidebar the top bar has nothing left to show; beside the rail it keeps the sync state.
        if (size === 'landscape') await expect(topBar(page)).toBeHidden();
        if (size === 'portrait') await expect(topBar(page).getByRole('button', { name: /^Synced/ })).toBeVisible();
        // The desktop page's width where there is room for it, and never the old 768 px column on a tablet.
        const room = await page.locator('#satellite-page').evaluate(scroller => scroller.clientWidth);
        const width = (await page.locator('#satellite-page > div').boundingBox())!.width;
        expect(width, name).toBe(Math.min(widest, room));
        if (tablet) expect(width, name).toBeGreaterThan(768);
      }
    });

    test('sections and list items are the desktop\'s cards, and a page\'s actions head it', async ({ page }) => {
      await open(page);
      await reach(page, size, 'Board');
      // From 768 px the Board is the desktop's, with its Task cards and its drawer (T-3ndz4).
      await expect(page.locator(tablet ? '[data-task]' : '[data-slot="card"]').filter({ hasText: 'Plans' })).toBeVisible();
      const action = page.getByRole('button', { name: 'New Task', exact: true });
      await expect(action).toHaveCount(1);
      await expect(pageHeader(page).getByRole('button', { name: 'New Task' })).toHaveCount(tablet ? 1 : 0);
      await action.click();
      await expect(page.getByLabel('Task title')).toBeVisible();
      await expect(action).toHaveCount(0);  // only on the list
      await page.getByRole('button', { name: '← Back' }).click();
      await page.getByText('Plans').click();
      await expect(page.locator(tablet ? '[role="dialog"]' : '[data-slot="card"]').filter({ has: page.getByRole('heading', { name: 'Comments' }) })).toBeVisible();
      // The drawer is modal, so the page behind it is hidden from the accessibility tree while it is open.
      await expect(tablet ? pageHeader(page).locator('h1') : page.getByRole('heading', { name: 'Board', level: 1, exact: true })).toHaveText(/^Board/);
    });
  });
}

test.describe('More on a phone', () => {
  test.use({ viewport: SIZES.phone, hasTouch: true });

  test('groups its pages by the desktop\'s areas, in the desktop\'s order', async ({ page }) => {
    await open(page);
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'More', level: 1 })).toBeVisible();
    const groups = page.getByRole('navigation', { name: 'More pages' }).getByRole('group');
    const listed = await groups.evaluateAll(all => all.map(group => [group.getAttribute('aria-labelledby') && group.querySelector('h2')!.textContent,
      [...group.querySelectorAll('button')].map(button => button.textContent!.replace(/\d+$/, '').trim())]));
    expect(listed).toEqual([['Imprint', ['Search', 'Core memories']], ['Forge', ['Needs you', 'Board', 'Tokens', 'Skills and personas']],
      ['Artifacts', ['Artifacts']], ['Echo', ['Reminders', 'Recordings']], ['Settings', ['Settings', 'Devices']]]);
    await expect(page.getByRole('group', { name: 'Forge' }).getByRole('button', { name: 'Needs you, 2' })).toBeVisible();
  });
});

// Light, Dark or Android's own, kept on the phone, which the WebView's missing storage could not keep (ADR 0573).
test.describe('the theme', () => {
  test.use({ viewport: SIZES.landscape, hasTouch: true, colorScheme: 'light' });

  test('Settings chooses Light, Dark or System, the phone keeps it from the first paint, and the app is told which theme shows', async ({ page }) => {
    // Whether the shell's first paint was dark: the sidebar shows only once the phone's settings were read.
    await page.addInitScript(() => {
      new MutationObserver((_, watch) => {
        if (!document.querySelector('aside')) return;
        (window as unknown as { firstDark: boolean }).firstDark = document.documentElement.classList.contains('dark');
        watch.disconnect();
      }).observe(document, { childList: true, subtree: true });
    });
    const firstDark = () => page.evaluate(() => (window as unknown as { firstDark?: boolean }).firstDark);
    const { writes } = await open(page);
    const html = page.locator('html');
    expect(await firstDark()).toBe(false);  // System, with Android light
    const appearance = page.getByRole('button', { name: /^Appearance/ });
    await reach(page, 'landscape', 'Settings');
    await appearance.click();
    const theme = page.getByRole('group', { name: 'Theme' });
    await expect(theme.getByRole('radio', { name: 'System' })).toBeChecked();
    await theme.getByText('Dark', { exact: true }).click();
    await expect(html).toHaveClass(/(^| )dark( |$)/);
    await expect(theme.getByRole('radio', { name: 'Dark' })).toBeChecked();
    await expect.poll(() => writes).toContainEqual(['theme', { theme: 'dark' }]);

    await reopen(page);
    expect(await firstDark()).toBe(true);  // dark from the shell's first paint, though Android is light

    await reach(page, 'landscape', 'Settings');
    await appearance.click();
    await theme.getByText('System', { exact: true }).click();
    await expect(html).not.toHaveClass(/(^| )dark( |$)/);
    await page.emulateMedia({ colorScheme: 'dark' });  // Android's Dark theme turned on
    await expect(html).toHaveClass(/(^| )dark( |$)/);

    // An ordinary browser is asked nothing; once the app marks its page, each theme shown is told to it, for its bars.
    const told: string[] = [];
    page.on('dialog', async dialog => {
      expect(dialog.message()).toBe('theme');
      told.push(dialog.defaultValue());
      await dialog.accept('');
    });
    await page.evaluate(() => { document.documentElement.dataset.ranyarBars = ''; dispatchEvent(new Event('ranyar-bars')); });
    await expect.poll(() => told).toEqual(['dark']);
    await theme.getByText('Light', { exact: true }).click();
    await expect(html).not.toHaveClass(/(^| )dark( |$)/);
    await expect.poll(() => told).toEqual(['dark', 'light']);
    expect((writes as [string, unknown][]).filter(([action]) => action === 'theme')).toEqual([
      ['theme', { theme: 'dark' }], ['theme', { theme: 'system' }], ['theme', { theme: 'light' }],
    ]);
  });
});

// Android's Back runs the page's own first, and leaves Ranyar only from a page without one (ADR 0695).
test.describe("Android's Back", () => {
  test.describe('on a phone', () => {
    test.use({ viewport: SIZES.phone, hasTouch: true });

    test('goes back from a chat, a session, a Task and a part of Settings, and leaves only from the page under them', async ({ page }) => {
      await open(page);
      const back = await androidBack(page);
      const heading = (name: string) => page.getByRole('heading', { name, level: 1, exact: true });
      const steps: [string, () => Promise<unknown>, string][] = [
        ['Ask', () => page.getByRole('button', { name: 'Launch day' }).click(), 'Launch day'],
        ['Agents', () => page.locator('#satellite-page').getByText('Schema move').click(), 'Schema move'],
        ['Settings', () => page.getByRole('button', { name: /^Appearance/ }).click(), 'Appearance'],
      ];
      for (const [name, enter, inside] of steps) {
        await reach(page, 'phone', name);
        await expect(heading(name)).toBeVisible();
        expect(await back.press(), name).toBe(true);
        await expect(heading(name)).toBeVisible();
        expect(back.goes, name).toBe(false);
        await enter();
        await expect(heading(inside)).toBeVisible();
        await expect.poll(() => back.goes, inside).toBe(true);
        expect(await back.press(), inside).toBe(false);
        await expect(heading(name)).toBeVisible();
        await expect.poll(() => back.goes, name).toBe(false);
      }
      await reach(page, 'phone', 'Board');
      await page.getByText('Plans').click();
      const comment = page.getByLabel('Comment', { exact: true });
      await expect(comment).toBeVisible();
      await expect.poll(() => back.goes).toBe(true);
      expect(await back.press()).toBe(false);
      await expect(comment).toBeHidden();
      expect(await back.press()).toBe(true);
    });

    test('closes the menu or sheet on top before it goes back in the page below', async ({ page }) => {
      await open(page);
      const back = await androidBack(page);
      const session = page.getByRole('heading', { name: 'Schema move', level: 1 });
      await reach(page, 'phone', 'Agents');
      await page.locator('#satellite-page').getByText('Schema move').click();
      await page.getByRole('button', { name: 'Session details' }).click();
      const details = page.getByRole('dialog');
      await expect(details).toBeVisible();
      expect(await back.press()).toBe(false);
      await expect(details).toBeHidden();
      await expect(session).toBeVisible();
      expect(back.goes).toBe(true);
      expect(await back.press()).toBe(false);
      await expect(session).toBeHidden();
      expect(await back.press()).toBe(true);
    });
  });

  test.describe('on a tablet', () => {
    test.use({ viewport: SIZES.portrait, hasTouch: true });

    test('closes the menu, and leaves from a page that shows no Back', async ({ page }) => {
      await open(page);
      const back = await androidBack(page);
      const menu = page.getByRole('dialog', { name: 'Menu' });
      await page.getByRole('button', { name: 'Menu', exact: true }).click();
      await expect(menu).toBeVisible();
      await expect.poll(() => back.goes).toBe(true);
      expect(await back.press()).toBe(false);
      await expect(menu).toBeHidden();
      await expect.poll(() => back.goes).toBe(false);
      // The session's Back shows on a phone only; the rail leads on from it here.
      await reach(page, 'portrait', 'Agents');
      await page.locator('#satellite-page').getByText('Schema move').click();
      await expect(page.getByRole('heading', { name: 'Schema move', level: 1 })).toBeVisible();
      await page.waitForTimeout(150);
      expect(back.goes).toBe(false);
      expect(await back.press()).toBe(true);
    });

    test('is not asked about in an ordinary browser', async ({ page }) => {
      const asked: string[] = [];
      page.on('dialog', async dialog => { asked.push(dialog.message()); await dialog.accept(''); });
      await open(page);
      await page.getByRole('button', { name: 'Menu', exact: true }).click();
      await expect(page.getByRole('dialog', { name: 'Menu' })).toBeVisible();
      await page.waitForTimeout(150);
      expect(asked).toEqual([]);
    });
  });
});

// Drawn by the screen's real dpi: the phone writes the scale into its page, and Appearance changes it (ADR 0617).
test.describe('the page size', () => {
  // Legion Tab Y700 in portrait: 753 px wide at Android's own size, under the 768 px that brings the tablet's layout.
  test.use({ viewport: { width: 753, height: 1163 }, hasTouch: true, isMobile: true });
  const REAL = { auto: 0.858, compact: 0.772, large: 1 };
  const status = (size: string) => ({ pairs: [{ name: 'Workstation', workspace: 'team', last: now - 120, error: '', active: false }],
    pairing: {}, push: null, size, scales: REAL });
  // Chromium rounds the page's width to whole pixels, and with it the scale's third digit.
  const scale = (page: Page) => page.evaluate(() => Math.round(visualViewport!.scale * 100) / 100);
  const rail = (page: Page) => page.getByRole('button', { name: 'Devices', exact: true });

  /** The page as the phone serves it, with the scale in its viewport tag. */
  async function serve(page: Page, drawn: number) {
    await page.route('**/satellite/', async route => {
      const response = await route.fetch();
      const html = await response.text();
      const tag = '<meta name="viewport" content="width=device-width, initial-scale=1"/>';
      expect(html).toContain(tag);  // what satellite_http.sized looks for
      await route.fulfill({ response, body: html.replace(tag, tag.replace('=1"', `=${drawn}"`)) });
    });
  }

  test('it comes at the phone\'s scale, with the tablet\'s layout, and each size applies at once', async ({ page }) => {
    // Every width the page was laid out at, from its first paint.
    await page.addInitScript(() => {
      const widths = new Set<number>();
      (window as unknown as { widths: Set<number> }).widths = widths;
      const look = () => { if (document.body) widths.add(window.innerWidth); requestAnimationFrame(look); };
      look();
    });
    await serve(page, REAL.auto);
    const { writes } = await open(page, { status: status('auto') }, 'Home');
    await expect(rail(page)).toBeVisible();
    expect(await scale(page)).toBe(0.86);
    const widths = await page.evaluate(() => [...(window as unknown as { widths: Set<number> }).widths]);
    expect(widths.every(width => Math.abs(width - 753 / REAL.auto) <= 1), String(widths)).toBe(true);

    await page.getByRole('button', { name: 'Settings', exact: true }).click();
    await page.getByRole('button', { name: /^Appearance/ }).click();
    const size = page.getByRole('group', { name: 'Size' });
    await expect(size.getByRole('radio', { name: 'Automatic' })).toBeChecked();
    await size.getByText('Compact', { exact: true }).click();
    await expect.poll(() => scale(page)).toBe(0.77);
    await expect.poll(() => writes).toContainEqual(['size', { size: 'compact' }]);
    await size.getByText('Large', { exact: true }).click();
    await expect.poll(() => scale(page)).toBe(1);
    await expect(page.getByRole('navigation', { name: 'Satellite' })).toBeVisible();  // under 768 px again
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(753);
  });

  test('its scale is no pinch: the shell still keeps to what the keyboard leaves', async ({ page }) => {
    await page.addInitScript(() => {
      const view = new EventTarget();
      let shown: number | null = null;
      let scale = 0.858;
      const fields: Record<string, () => number> = { height: () => shown ?? window.innerHeight, scale: () => scale, offsetTop: () => 0 };
      for (const [key, get] of Object.entries(fields)) Object.defineProperty(view, key, { get });
      Object.defineProperty(window, 'visualViewport', { get: () => view, configurable: true });
      (window as unknown as { see: (h: number, s: number) => void }).see = (h, s) => { shown = h; scale = s; view.dispatchEvent(new Event('resize')); };
    });
    const see = (height: number, scale: number) =>
      page.evaluate(([h, s]) => (window as unknown as { see: (h: number, s: number) => void }).see(h, s), [height, scale]);
    await serve(page, REAL.auto);
    await open(page, { status: status('auto') }, 'Home');
    await expect(rail(page)).toBeVisible();
    const shell = page.locator('#satellite-page').locator('..');
    await see(700, 0.858);
    await expect(shell).toHaveCSS('height', '700px');
    await see(700, 1.7);  // pinched in: less shows, with no keyboard
    await expect(shell).not.toHaveCSS('height', '700px');
  });
});
