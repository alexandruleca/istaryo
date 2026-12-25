import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';
import { expectTouchTargets } from './satellite-fixtures';

// Ranyar's Devices page (T-6r6ht, ADR 0560): from 768 px each pairing on the
// desktop's device card, read from and changed through the phone's own views;
// pairing first only while nothing is paired; a phone keeps its short list.
const now = Math.floor(Date.now() / 1000);
const DAY = 86400;

/** read/peers as the phone answers it: sync_pairs.pairs(public=True), the desktop's PairedDevice. */
const pairing = (id: string, hostname: string, os: string, remote: string, extra: Record<string, unknown> = {}) => ({
  id, peer: { hostname, fingerprint: `${id}9f3c2a71`, os, user: 'ada' }, workspace: 'default',
  remote_workspace: remote, relay: 'wss://relay.example.org', direction: 'both', enabled: true,
  lets_peer_answer: false, lets_peer_start: false, state: 'active', created_at: now - 40 * DAY, last_seen: now - 60,
  last_sync: now - 300, last_error: '', last_result: { received: { tasks: 4, notes: 2 }, sent: { notes: 1 } },
  ...extra,
});
const STUDIO = pairing('p1', 'Studio PC', 'windows', 'team');
const TRAVEL = pairing('p2', 'Travel laptop', 'darwin', 'home', { last_sync: now - 2 * 3600, last_result: null, last_checked: now - 120 });

/** read/status's syncing pairs for the same pairings. */
const pair = (name: string, workspace: string, last: number) => ({ name, workspace, last, error: '', active: false });
const PAIRED = { pairs: [pair('Studio PC', 'team', now - 300), pair('Travel laptop', 'home', now - 2 * 3600)], pairing: {}, push: null };
const UNPAIRED = { pairs: [], pairing: {}, push: null };

async function open(page: Page, status: unknown, peers: unknown[], more: Record<string, unknown> = {}) {
  const phone = await fakePhone(page, { status, peers, live: [], needs: [], history: [], ...more });
  // Only the Android host answers the update and scan prompts.
  page.on('dialog', dialog => dialog.dismiss());
  await page.goto('/satellite/#dashboard=unlock');
  return phone;
}

/** Devices from the sidebar (landscape), the rail (portrait) or More (phone). */
async function devices(page: Page) {
  const width = page.viewportSize()!.width;
  if (width >= 1024) await page.getByRole('complementary').getByRole('button', { name: /^Devices/ }).first().click();
  else if (width >= 768) await page.getByRole('button', { name: 'Devices', exact: true }).click();
  else {
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More', exact: true }).click();
    await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: /^Devices/ }).click();
  }
  await expect(page.getByRole('heading', { name: 'Devices', level: 1 })).toBeVisible();
}

const scan = (page: Page) => page.getByRole('button', { name: 'Scan QR code' });
const another = (page: Page) => page.getByRole('button', { name: 'Pair another device' });
const cards = (page: Page) => page.getByRole('region', { name: 'Paired devices' });

test.describe('on a landscape tablet', () => {
  test.use({ viewport: { width: 1500, height: 900 }, hasTouch: true });

  test('each pairing shows on the desktop device card, and its actions go through the phone', async ({ page }) => {
    const phone = await open(page, PAIRED, [STUDIO, TRAVEL]);
    await devices(page);
    const list = cards(page).getByRole('listitem');
    await expect(list).toHaveCount(2);
    const studio = list.filter({ hasText: 'Studio PC' });
    await expect(studio).toContainText('p19f3c2a71');
    await expect(studio).toContainText('Windows');
    await expect(studio).toContainText('Active');
    await expect(studio).toContainText('last sync 5 min ago: received 4 tasks, 2 notes; sent 1 notes');
    await expect(studio).toContainText('relay.example.org');
    await expect(list.filter({ hasText: 'Travel laptop' })).toContainText('macOS');
    await expect(list.filter({ hasText: 'Travel laptop' })).toContainText('up to date, checked 2 min ago');
    await expect(cards(page).getByLabel('Pairings')).toHaveText('2 pairings · 2 devices');
    // The phone runs no agents: no switch letting a laptop answer or start them.
    await expect(cards(page).getByRole('switch')).toHaveCount(0);
    // Paired, so pairing waits behind its action in the page header.
    await expect(scan(page)).toHaveCount(0);
    await expect(another(page)).toBeVisible();
    await expect(another(page)).toHaveAttribute('aria-expanded', 'false');
    await expect(page.getByRole('heading', { name: 'Notifications' })).toBeVisible();

    await page.getByRole('button', { name: 'Actions for Studio PC' }).click();
    // The menu and the confirmation open in a portal, with the page's 44 px controls (ADR 0559).
    await expectTouchTargets(page.getByRole('menu'));
    await page.getByRole('menuitem', { name: 'Sync now' }).click();
    await expect(page.getByText('Sync with Studio PC requested')).toBeVisible();
    // A name for the laptop on this tablet, in the same 44 px controls.
    await page.getByRole('button', { name: 'Actions for Travel laptop' }).click();
    await page.getByRole('menuitem', { name: 'Rename…' }).click();
    const rename = page.getByRole('dialog', { name: 'Rename paired device' });
    await expectTouchTargets(rename);
    await rename.getByRole('textbox', { name: 'Device name' }).fill('Sofa laptop');
    await rename.getByRole('button', { name: 'Save' }).click();
    await expect(page.getByText('Renamed to Sofa laptop')).toBeVisible();
    await page.getByRole('button', { name: 'Actions for Studio PC' }).click();
    await page.getByRole('menuitem', { name: 'Forget on both devices…' }).click();
    await expectTouchTargets(page.getByRole('alertdialog'));
    await page.getByRole('alertdialog').getByRole('button', { name: 'Forget device' }).click();
    await expect(page.getByText('Forgot Studio PC on this device')).toBeVisible();
    await page.getByRole('button', { name: 'Actions for Travel laptop' }).click();
    await page.getByRole('menuitem', { name: 'Pause automatic sync' }).click();
    await expect.poll(() => phone.writes).toEqual([
      ['peer', { id: 'p1', action: 'sync' }],
      ['peer', { id: 'p2', action: 'name', name: 'Sofa laptop' }],
      ['peer', { id: 'p1', action: 'forget', confirm: true }],
      ['peer', { id: 'p2', action: 'enabled', enabled: false }],
    ]);

    await another(page).click();
    await expect(another(page)).toHaveAttribute('aria-expanded', 'true');
    await expect(scan(page)).toBeVisible();
    await page.getByText('Enter a code instead').click();
    await page.getByLabel('Share code').fill('code-123');
    await page.getByRole('button', { name: 'Connect' }).click();
    await expect.poll(() => phone.writes.at(-1)).toEqual(['pair', { code: 'code-123' }]);
    await expect(scan(page)).toHaveCount(0);
    expect(phone.laptop).toEqual([]);
  });

  test('a paused pairing alone still shows its card, with Resume, and pairing behind its action', async ({ page }) => {
    const phone = await open(page, UNPAIRED, [{ ...STUDIO, enabled: false }]);
    await devices(page);
    const studio = cards(page).getByRole('listitem');
    await expect(studio).toContainText('Paused');
    await expect(scan(page)).toHaveCount(0);
    await expect(another(page)).toBeVisible();
    await page.getByRole('button', { name: 'Actions for Studio PC' }).click();
    await expect(page.getByRole('menuitem', { name: 'Sync now' })).toHaveCount(0);
    await page.getByRole('menuitem', { name: 'Resume automatic sync' }).click();
    await expect.poll(() => phone.writes).toEqual([['peer', { id: 'p1', action: 'enabled', enabled: true }]]);
    expect(phone.laptop).toEqual([]);
  });

  test('with nothing paired the app opens on pairing, without device cards', async ({ page }) => {
    const phone = await open(page, UNPAIRED, []);
    await expect(page.getByRole('heading', { name: 'Devices', level: 1 })).toBeVisible();
    await expect(scan(page)).toBeVisible();
    await expect(page.getByText('Enter a code instead')).toBeVisible();
    await expect(another(page)).toHaveCount(0);
    await expect(cards(page)).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'Notifications' })).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });
});

const LAPTOPS = [{ fingerprint: 'st', name: 'Studio PC' }, { fingerprint: 'tr', name: 'Travel laptop' }];
const defaults = (page: Page) => page.getByRole('group', { name: 'Default device' });

test.describe('on a phone', () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true });

  // T-kf07j, ADR 0614: the laptop asked first is the person's choice, kept on the phone.
  test('the default device is chosen among the paired laptops, and Ask follows it at once', async ({ page }) => {
    const status = { ...PAIRED, laptops: LAPTOPS, home_device: '' };
    let kept = true;
    const phone = await open(page, () => status, [], {
      'home-device': (body: { fingerprint: string }) => { if (kept) status.home_device = body.fingerprint; },
      chats: () => ({ device: status.home_device === 'tr' ? 'Travel laptop' : 'Studio PC', home: [
        { id: 'c1', title: status.home_device === 'tr' ? 'Packing list' : 'Launch plan', updated_at: now - 60, device: 'x' }], phone: [] }),
      home: () => ({ device: status.home_device === 'tr' ? 'Travel laptop' : 'Studio PC', cloud: null, keeps: true }),
    });
    await devices(page);
    const choices = defaults(page).getByRole('radio');
    await expect(choices).toHaveCount(3);
    await expect(defaults(page).getByRole('radio', { name: 'Automatic · the laptop seen last' })).toBeChecked();
    for (const row of await defaults(page).locator('label').all()) expect((await row.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await defaults(page).getByText('Travel laptop', { exact: true }).click();
    await expect(defaults(page).getByRole('radio', { name: 'Travel laptop' })).toBeChecked();
    await expect.poll(() => phone.writes).toEqual([['home-device', { fingerprint: 'tr' }]]);
    // Its chats replace the other laptop's, without another unlock.
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'Ask', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Packing list' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Launch plan' })).toHaveCount(0);
    await expect(page.getByText('Answers come from Travel laptop, which keeps your chats.')).toBeVisible();
    // The page shows what the phone kept, and Automatic takes the choice back.
    await devices(page);
    await expect(defaults(page).getByRole('radio', { name: 'Travel laptop' })).toBeChecked();
    await defaults(page).getByText('Automatic').click();
    await expect.poll(() => phone.writes.at(-1)).toEqual(['home-device', { fingerprint: '' }]);
    await expect(defaults(page).getByRole('radio', { name: /^Automatic/ })).toBeChecked();
    // A choice the phone could not keep goes back and says so.
    kept = false;
    await page.route('**/api/satellite/change/home-device', route => route.fulfill({ status: 400, json: { error: 'Choose a laptop that syncs with this device' } }));
    await defaults(page).getByText('Studio PC', { exact: true }).click();
    await expect(page.getByText('This device could not keep the default device')).toBeVisible();
    await expect(defaults(page).getByRole('radio', { name: /^Automatic/ })).toBeChecked();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(412);
    expect(phone.laptop).toEqual([]);
  });

  test('two laptops of one name show their fingerprints, and one laptop leaves nothing to choose', async ({ page }) => {
    const status = { ...PAIRED, laptops: [{ fingerprint: 'aa11', name: 'Laptop' }, { fingerprint: 'bb22', name: 'Laptop' }], home_device: 'bb22' };
    await open(page, () => status, []);
    await devices(page);
    await expect(defaults(page).getByRole('radio', { name: 'Laptop · aa11' })).not.toBeChecked();
    await expect(defaults(page).getByRole('radio', { name: 'Laptop · bb22' })).toBeChecked();
    status.laptops = [status.laptops[0]];
    await expect(defaults(page)).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'Notifications' })).toBeVisible();
  });

  test('paired, the page keeps its short list and pairing waits behind its action', async ({ page }) => {
    const phone = await open(page, PAIRED, [STUDIO, TRAVEL]);
    await devices(page);
    const short = page.getByRole('article').filter({ hasText: /^Studio PC · team/ });
    await expect(short).toContainText('Last synced');
    await expect(page.getByRole('article').filter({ hasText: /^Travel laptop · home/ })).toBeVisible();
    await expect(cards(page)).toHaveCount(0);
    await expect(scan(page)).toHaveCount(0);
    await another(page).click();
    await expect(scan(page)).toBeVisible();
    await page.getByText('Enter a code instead').click();
    await expect(page.getByLabel('Share code')).toBeVisible();
    // A phone does not read the device cards' list.
    expect(phone.asked).not.toContain('read/peers');
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(412);
    expect(phone.laptop).toEqual([]);
  });

  test('with nothing paired the app opens on pairing', async ({ page }) => {
    const phone = await open(page, UNPAIRED, []);
    await expect(page.getByRole('heading', { name: 'Devices', level: 1 })).toBeVisible();
    await expect(scan(page)).toBeVisible();
    await expect(another(page)).toHaveCount(0);
    await page.getByText('Enter a code instead').click();
    await page.getByLabel('Share code').fill('code-456');
    await page.getByRole('button', { name: 'Connect' }).click();
    await expect.poll(() => phone.writes).toEqual([['pair', { code: 'code-456' }]]);
    expect(phone.laptop).toEqual([]);
  });
});

/** The Android host's answers to the face switch, and what the page asked it (ADR 0616). */
async function faceHost(page: Page, state: { offered: boolean; on: boolean }) {
  const asked: string[] = [];
  await fakePhone(page, { status: PAIRED, peers: [STUDIO], live: [], needs: [], history: [] });
  page.on('dialog', async dialog => {
    if (dialog.message() !== 'face') return dialog.dismiss();
    if (dialog.defaultValue()) asked.push(dialog.defaultValue());
    await dialog.accept(JSON.stringify(state));
  });
  await page.goto('/satellite/#dashboard=unlock');
  await devices(page);
  return { asked, change: (on: boolean) => { state.on = on; return page.evaluate(() => { dispatchEvent(new Event('ranyar-face')); }); } };
}

test.describe('the face switch', () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true });
  const face = (page: Page) => page.getByRole('switch', { name: 'Use your face' });

  test('it shows what Android keeps, and moves only once Android has changed it', async ({ page }) => {
    const host = await faceHost(page, { offered: true, on: true });
    await expect(face(page)).toBeChecked();
    await face(page).click();
    await expect.poll(() => host.asked).toEqual(['off']);
    await expect(face(page)).toBeChecked();
    await host.change(false);
    await expect(face(page)).not.toBeChecked();
    await face(page).click();  // Android asks for proof first, and here it is cancelled.
    await expect.poll(() => host.asked).toEqual(['off', 'on']);
    await expect(face(page)).not.toBeChecked();
    await host.change(true);
    await expect(face(page)).toBeChecked();
  });

  test('without a reader Android offers to apps it is off and says why', async ({ page }) => {
    await faceHost(page, { offered: false, on: true });
    await expect(face(page)).toBeDisabled();
    await expect(face(page)).not.toBeChecked();
    await expect(page.getByText('Android offers apps no face recognition on this device')).toBeVisible();
  });
});
