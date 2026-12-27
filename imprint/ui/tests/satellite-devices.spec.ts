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

    // By its device: the menu before it may still be closing.
    const menu = (device: string) => page.getByRole('menu', { name: `Actions for ${device}` });
    await page.getByRole('button', { name: 'Actions for Studio PC' }).click();
    // The menu and the confirmation open in a portal, with the page's 44 px controls (ADR 0559).
    await expectTouchTargets(menu('Studio PC'));
    await menu('Studio PC').getByRole('menuitem', { name: 'Sync now' }).click();
    await expect(page.getByText('Sync with Studio PC requested')).toBeVisible();
    // A name for the laptop on this tablet, in the same 44 px controls.
    await page.getByRole('button', { name: 'Actions for Travel laptop' }).click();
    await menu('Travel laptop').getByRole('menuitem', { name: 'Rename…' }).click();
    const rename = page.getByRole('dialog', { name: 'Rename paired device' });
    await expectTouchTargets(rename);
    await rename.getByRole('textbox', { name: 'Device name' }).fill('Sofa laptop');
    await rename.getByRole('button', { name: 'Save' }).click();
    await expect(page.getByText('Renamed to Sofa laptop')).toBeVisible();
    await page.getByRole('button', { name: 'Actions for Studio PC' }).click();
    await menu('Studio PC').getByRole('menuitem', { name: 'Forget on both devices…' }).click();
    await expectTouchTargets(page.getByRole('alertdialog'));
    await page.getByRole('alertdialog').getByRole('button', { name: 'Forget device' }).click();
    await expect(page.getByText('Forgot Studio PC on this device')).toBeVisible();
    await page.getByRole('button', { name: 'Actions for Travel laptop' }).click();
    await menu('Travel laptop').getByRole('menuitem', { name: 'Pause automatic sync' }).click();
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

test.describe('the PIN', () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true });

  test('the page says how often Android asks for it and has Android change it', async ({ page }) => {
    const asked: string[] = [];
    await fakePhone(page, { status: PAIRED, peers: [STUDIO], live: [], needs: [], history: [] });
    page.on('dialog', async dialog => {
      if (dialog.message() !== 'pin') return dialog.dismiss();
      if (dialog.defaultValue()) asked.push(dialog.defaultValue());
      await dialog.accept(JSON.stringify({ minutes: 30 }));
    });
    await page.goto('/satellite/#dashboard=unlock');
    await devices(page);
    await expect(page.getByText('each time you open it or come back to it')).toContainText('at most once every 30 minutes');
    expect(asked).toEqual([]);
    await page.getByRole('button', { name: 'Change PIN' }).click();
    await expect.poll(() => asked).toEqual(['change']);
  });

  test('a browser without the Android host has no PIN to change', async ({ page }) => {
    await fakePhone(page, { status: PAIRED, peers: [STUDIO], live: [], needs: [], history: [] });
    await page.goto('/satellite/#dashboard=unlock');
    await devices(page);
    await expect(page.getByRole('heading', { name: 'Appearance' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Unlocking' })).toHaveCount(0);
  });
});

test.describe('the floating button', () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true });

  test('Devices turns it on, says while Android does not allow it, and follows its notification', async ({ page }) => {
    const state = { on: false, allowed: false };
    const asked: string[] = [];
    await fakePhone(page, { status: PAIRED, peers: [STUDIO], live: [], needs: [], history: [] });
    page.on('dialog', async dialog => {
      if (dialog.message() !== 'floating-button') return dialog.dismiss();
      const action = dialog.defaultValue();
      if (action !== 'status') asked.push(action);
      if (action === 'on' || action === 'off') state.on = action === 'on';
      if (action === 'allow') state.allowed = true;
      await dialog.accept(JSON.stringify(state));
    });
    await page.goto('/satellite/#dashboard=unlock');
    await devices(page);
    const shown = page.getByRole('switch', { name: 'Show it over other apps' });
    await expect(shown).not.toBeChecked();
    await expect(page.getByText('Display over other apps')).toHaveCount(0);
    await shown.click();
    await expect(shown).toBeChecked();
    await expect(page.getByText('Display over other apps')).toBeVisible();
    await page.getByRole('button', { name: "Open Android's setting" }).click();
    await expect(page.getByText('Display over other apps')).toHaveCount(0);
    expect(asked).toEqual(['on', 'allow']);
    // Turned off in its notification, over the open page.
    state.on = false;
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await expect(shown).not.toBeChecked();
    await shown.click();
    await shown.click();
    await expect(shown).not.toBeChecked();
    expect(asked).toEqual(['on', 'allow', 'on', 'off']);
  });
});

for (const width of [360, 900]) {
  test(`the Lights card connects a Google Home, shows its lights by room and disconnects, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    const asked: string[] = [];
    const off = { available: true, on: false, reading: false, problem: '', lights: [] };
    const found = [{ name: 'Ceiling', room: 'Kitchen' }, { name: 'Counter', room: 'Kitchen' }, { name: 'Porch light', room: '' }];
    let state: Record<string, unknown> = off;
    await fakePhone(page, { status: PAIRED, peers: [STUDIO], live: [], needs: [], history: [] });
    page.on('dialog', async dialog => {
      if (dialog.message() !== 'lights') return dialog.dismiss();
      const action = dialog.defaultValue();
      asked.push(action);
      if (action === 'off') state = off;
      await dialog.accept(JSON.stringify(state));
      // The next read has them.
      if (state.reading) state = { ...state, reading: false, lights: found };
    });
    await page.goto('/satellite/#dashboard=unlock&open=page:devices');
    const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Lights', exact: true }) });
    await expect(card).toContainText('only the accounts on its test list can connect');
    await card.getByRole('button', { name: 'Connect Google Home' }).click();
    await expect.poll(() => asked).toContain('connect');
    // Google's consent closes the page; it opens again on Devices, which reads the lights.
    state = { ...off, on: true, reading: true };
    await page.reload();
    await page.evaluate(() => { window.location.hash = 'open=page:devices'; });
    await expect(card).toContainText('Kitchen · Ceiling, Counter');
    await expect(card).toContainText('No room · Porch light');
    await expect(card).toContainText('turn off the kitchen lights');
    await expectTouchTargets(card);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    await card.getByRole('button', { name: 'Disconnect' }).click();
    await expect(card.getByRole('button', { name: 'Connect Google Home' })).toBeVisible();
    await expect(card).not.toContainText('Ceiling');
  });
}

test('a build without lights shows no Lights card', async ({ page }) => {
  await fakePhone(page, { status: PAIRED, peers: [STUDIO], live: [], needs: [], history: [] });
  page.on('dialog', dialog => dialog.message() === 'lights'
    ? dialog.accept('{"available":false,"on":false,"reading":false,"problem":"","lights":[]}') : dialog.dismiss());
  await page.goto('/satellite/#dashboard=unlock&open=page:devices');
  await expect(page.getByRole('heading', { name: 'Notifications' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Lights', exact: true })).toHaveCount(0);
});

for (const width of [360, 900]) {
  test(`the Listen Echo card leads through the microphone, the assistant and the charger, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    const asked: string[] = [];
    let state = { available: true, on: false, assistant: false, microphone: false, charging: false, listening: false, problem: '' };
    await fakePhone(page, { status: PAIRED, peers: [STUDIO], live: [], needs: [], history: [] });
    page.on('dialog', async dialog => {
      if (dialog.message() !== 'listen-echo') return dialog.dismiss();
      const action = dialog.defaultValue();
      if (action !== 'status') asked.push(action);
      if (action === 'on' || action === 'off') state = { ...state, on: action === 'on', listening: false };
      await dialog.accept(JSON.stringify(state));
    });
    await page.goto('/satellite/#dashboard=unlock&open=page:devices');
    const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Listen Echo', exact: true }) });
    await expect(card).toContainText('for anyone it hears');
    await expect(card.getByRole('button')).toHaveCount(0);
    await card.getByRole('switch').click();
    await card.getByRole('button', { name: 'Allow the microphone' }).click();
    // Android's own screens answer each step; the card reads the new state by itself.
    state = { ...state, microphone: true };
    await expect(card).toContainText('takes the place of your assistant now');
    await card.getByRole('button', { name: 'Choose the assistant' }).click();
    state = { ...state, assistant: true };
    await expect(card).toContainText('once this device charges');
    state = { ...state, charging: true, listening: true };
    await expect(card).toContainText('Listen Echo, set a timer for ten minutes');
    await expectTouchTargets(card);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    state = { ...state, on: false, listening: false, problem: 'Android has no English speech pack on this device yet.' };
    await expect(card.getByRole('alert')).toContainText('no English speech pack');
    await expect(card.getByRole('switch')).not.toBeChecked();
    expect(asked).toEqual(['on', 'microphone', 'assistant']);
  });
}

test('a device that cannot hear the phrase by itself shows no Listen Echo card', async ({ page }) => {
  await fakePhone(page, { status: PAIRED, peers: [STUDIO], live: [], needs: [], history: [] });
  page.on('dialog', dialog => dialog.message() === 'listen-echo'
    ? dialog.accept('{"available":false,"on":false,"assistant":false,"microphone":false,"charging":true,"listening":false,"problem":""}') : dialog.dismiss());
  await page.goto('/satellite/#dashboard=unlock&open=page:devices');
  await expect(page.getByRole('heading', { name: 'Notifications' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Listen Echo', exact: true })).toHaveCount(0);
});

test('a person chooses where Echo shows over other apps', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await fakePhone(page, { status: PAIRED, peers: [STUDIO], live: [], needs: [], history: [] });
  let place = 'card';
  page.on('dialog', async dialog => {
    if (dialog.message() !== 'echo-place') return dialog.dismiss();
    place = dialog.defaultValue() || place;
    await dialog.accept(JSON.stringify({ available: true, place }));
  });
  await page.goto('/satellite/#dashboard=unlock&open=page:devices');
  const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Echo over other apps' }) });
  await expect(card.getByRole('radio', { name: 'Card' })).toBeChecked();
  await card.getByText('Beside').click();
  await expect(card.getByRole('radio', { name: 'Beside' })).toBeChecked();
  expect(place).toBe('beside');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
});

for (const width of [360, 1280]) {
  test(`a choice far down Devices leaves the app where it is, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 700 });
    await fakePhone(page, { status: { ...PAIRED, laptops: [{ fingerprint: 'studio', name: 'Studio' }, { fingerprint: 'field', name: 'Field' }], home_device: '' },
      peers: [STUDIO], live: [], needs: [], history: [] });
    const looks = ['echo', 'iris', 'kai'].map(id => ({ id, title: id, says: 'A voice' }));
    let look = 'echo', place = 'card';
    page.on('dialog', async dialog => {
      const value = dialog.defaultValue();
      if (dialog.message() === 'voices') {
        if (value.startsWith('look:')) look = value.slice(5);
        return dialog.accept(JSON.stringify({ bytes: 1, installed: true, downloading: null, kept: 1, error: null, licence: '', look, looks }));
      }
      if (dialog.message() !== 'echo-place') return dialog.dismiss();
      place = value || place;
      await dialog.accept(JSON.stringify({ available: true, place }));
    });
    await page.goto('/satellite/#dashboard=unlock&open=page:devices');
    const pageBox = page.locator('#satellite-page');
    await expect(page.locator('input[type=radio][value=kai]')).toBeAttached();
    const names = await pageBox.locator('input[type=radio]').evaluateAll(all => [...new Set(all.map(radio => (radio as HTMLInputElement).name))]);
    expect(names).toEqual(expect.arrayContaining(['satellite-look', 'echo-place', 'satellite-home-device']));
    for (const name of names) {
      // A tap gives the focus to the radio, which is not drawn, and the browser scrolls to it.
      await pageBox.locator(`label:has(input[name="${name}"]:not(:checked))`).last().click();
      const box = (await pageBox.boundingBox())!;
      expect(box.y, `${name} moved the app off the screen`).toBeGreaterThanOrEqual(0);
      expect(box.y + box.height, name).toBeLessThanOrEqual(700);
      expect(await page.locator('#main-content').evaluate(main => main.scrollHeight - main.clientHeight), 'only the page scrolls').toBe(0);
    }
  });
}

for (const width of [360, 900]) {
  test(`Echo's voices download, are heard and chosen, and are removed, at ${width} px (ADR 0653)`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    const asked: string[] = [];
    const absent = { bytes: 399228798, installed: false, downloading: null as number | null, kept: 0, error: null as string | null };
    let state = { ...absent, licence: 'https://models.example.org/licence', look: 'echo', looks: [
      { id: 'echo', title: 'Echo', says: "A man's voice with a robotic sound" }, { id: 'iris', title: 'Iris', says: "A woman's voice" },
      { id: 'kai', title: 'Kai', says: "A man's voice" }] };
    await fakePhone(page, { status: PAIRED, peers: [STUDIO], live: [], needs: [], history: [] });
    page.on('dialog', async dialog => {
      if (dialog.message() === 'open-link') { asked.push(dialog.defaultValue()); return dialog.accept(''); }
      if (dialog.message() !== 'voices') return dialog.dismiss();
      const action = dialog.defaultValue();
      if (action) asked.push(action);
      if (action === 'download') state = { ...state, downloading: 0, error: null };
      else if (action === 'cancel') state = { ...state, downloading: null, kept: 199614399 };
      else if (action === 'remove') state = { ...state, ...absent };
      else if (action.startsWith('look:')) state = { ...state, look: action.slice(5) };
      await dialog.accept(JSON.stringify(state));
    });
    await page.goto('/satellite/#dashboard=unlock&open=page:devices');
    const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: "Echo's voice", exact: true }) });
    await expect(card).toContainText("Android's own voice reads for all three");
    await expect(card.getByRole('radio', { name: 'Echo' })).toBeChecked();
    // Without the voices all three would sound alike.
    await expect(card.getByRole('button', { name: /^Listen/ })).toHaveCount(0);
    await card.getByRole('link', { name: 'OpenRAIL-M licence' }).click();
    await card.getByRole('button', { name: 'Download, 399 MB' }).click();
    await expect(card).toContainText('Waiting for Wi-Fi…');
    state = { ...state, downloading: 199614399 };
    await expect(card.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '50');
    await expectTouchTargets(card);
    await card.getByRole('button', { name: 'Pause' }).click();
    state = { ...state, error: 'The voices could not be downloaded' };
    await card.getByRole('button', { name: 'Go on, 50 % of 399 MB done' }).click();
    state = { ...state, downloading: null, kept: 0, installed: true };  // the host has finished and checked the files
    await card.getByRole('button', { name: 'Listen to Iris' }).click();
    await expect(card.getByRole('radio', { name: 'Echo' })).toBeChecked();
    await card.getByText('Iris', { exact: true }).click();
    await expect(card.getByRole('radio', { name: 'Iris' })).toBeChecked();
    await expect(card).toContainText('in English and Romanian');
    await expectTouchTargets(card);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    if (process.env.SHOTS) await card.screenshot({ path: `${process.env.SHOTS}/voices-${width}.png` });
    await card.getByRole('button', { name: 'Remove', exact: true }).click();
    await card.getByRole('button', { name: 'Remove voices' }).click();
    await expect(card.getByRole('button', { name: 'Download, 399 MB' })).toBeVisible();
    if (process.env.SHOTS) await card.screenshot({ path: `${process.env.SHOTS}/voices-off-${width}.png` });
    expect(asked).toEqual(['https://models.example.org/licence', 'download', 'cancel', 'download', 'listen:iris', 'look:iris', 'remove']);
  });
}
