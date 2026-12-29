import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';
import { expectTouchTargets } from './satellite-fixtures';

// Ranyar's Settings (T-cv1hd, ADR 0672): a list that says what each part is set to, which a tablet opens beside it and
// a phone in its place; the settings themselves, which stood on Devices and in Ask before.
const now = Math.floor(Date.now() / 1000);
const pair = (name: string, workspace: string, last: number) => ({ name, workspace, last, error: '', active: false });
const PAIRED = { pairs: [pair('Studio PC', 'team', now - 300), pair('Travel laptop', 'home', now - 7200)], pairing: {}, push: null };
const LAPTOPS = [{ fingerprint: 'st', name: 'Studio PC' }, { fingerprint: 'tr', name: 'Travel laptop' }];
const NONE = { peers: [], live: [], needs: [], history: [] };

const row = (page: Page, title: string) => page.getByRole('navigation', { name: 'Settings', exact: true }).getByRole('button', { name: new RegExp(`^${title}`) });
const part = (page: Page, title: string) => page.getByRole('region', { name: title, exact: true });
const phoneWide = (page: Page) => page.viewportSize()!.width < 768;

/** Settings from the sidebar's gear, the rail or More, then one of its parts. */
async function settings(page: Page, title?: string) {
  const width = page.viewportSize()!.width;
  if (width >= 768) await page.getByRole('complementary').getByRole('button', { name: 'Settings', exact: true }).click();
  else {
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More', exact: true }).click();
    await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: 'Settings', exact: true }).click();
  }
  await expect(page.getByRole('heading', { name: 'Settings', level: 1 })).toBeVisible();
  if (!title) return;
  await row(page, title).click();
  await expect(part(page, title)).toBeVisible();
}

/** From a part to the list; a tablet shows both. */
async function back(page: Page) {
  if (phoneWide(page)) await page.getByRole('button', { name: 'Back', exact: true }).click();
  await expect(row(page, 'Appearance')).toBeVisible();
}

/** The Android host: what it answers for each setting, which its actions change. */
async function host(page: Page, replies: Record<string, unknown | ((action: string) => unknown)>) {
  const asked: string[] = [];
  page.on('dialog', async dialog => {
    const reply = replies[dialog.message()], action = dialog.defaultValue();
    if (reply === undefined) return dialog.dismiss();
    if (action && action !== 'status' && action !== 'read') asked.push(dialog.message() + ' ' + action);
    await dialog.accept(JSON.stringify(typeof reply === 'function' ? reply(action) : reply));
  });
  return asked;
}

const VOICES = { bytes: 1, installed: true, downloading: null, kept: 0, error: null, licence: '', look: 'iris',
  looks: [{ id: 'echo', title: 'Echo', says: 'low' }, { id: 'iris', title: 'Iris', says: 'clear' }] };
const PIN = { minutes: 30, choices: [0, 5, 15, 30, 60, 120, 240], asking: false };
const LISTEN = { available: true, on: false, assistant: true, microphone: true, charging: false, listening: false, problem: '' };
const CLOUD = { kind: 'server', title: 'Your server', model: 'local-model', host: '10.0.0.7', key: true, first: true, private: true };
const MODEL = { able: true, title: 'Qwen3.5 2B', bytes: 1329934944, installed: false, downloading: null, kept: 0, first: true, window: 65536, error: null };

/** Everything a device can have to set. */
async function everything(page: Page) {
  let listen = LISTEN, floating = { on: false, allowed: true };
  const asked = await host(page, {
    voices: VOICES, 'echo-place': { available: true, place: 'beside' }, pin: PIN,
    'listen-echo': (action: string) => { if (/^o/.test(action)) listen = { ...listen, on: action === 'on' }; return listen; },
    'floating-button': (action: string) => { if (/^o/.test(action)) floating = { ...floating, on: action === 'on' }; return floating; },
    lights: { available: true, on: true, reading: false, problem: '', lights: [{ name: 'Ceiling', room: 'Kitchen' }, { name: 'Fan', room: 'Study' }] },
    update: { version: '1.12.0', status: 'Up to date', checked: 1, ready: null },
  });
  const phone = await fakePhone(page, { ...NONE, status: { ...PAIRED, laptops: LAPTOPS, home_device: 'st', push: 'push.quentistaryo.com', theme: 'dark' },
    home: { device: 'Studio PC', cloud: CLOUD, model: { ...MODEL, installed: true }, keeps: true } });
  await page.goto('/satellite/#dashboard=unlock');
  return { asked, phone };
}

for (const [width, height] of [[360, 800], [800, 1200], [1280, 800]]) {
  test.describe(`the list at ${width} px`, () => {
    test.use({ viewport: { width, height }, hasTouch: true });

    test('says what each part is set to, and opens it', async ({ page }) => {
      const { phone } = await everything(page);
      await settings(page);
      for (const [title, says] of [['Who answers', 'Your server, then Studio PC, then this device'], ['Echo', 'Iris · beside other apps'],
        ['Google Home', 'Connected · 2 devices'], ['Notifications', 'At once'], ['Appearance', 'Dark theme · automatic size'],
        ['PIN', 'Counts for 30 minutes'], ['Updates', 'Ranyar 1.12.0'], ['Devices', 'Your paired laptops']]) await expect(row(page, title)).toContainText(says);
      await expectTouchTargets(page.locator('#satellite-page'));
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/settings-${width}.png` });
      if (width >= 768) {
        // The first part stands beside the list, and another takes its place.
        await expect(part(page, 'Who answers')).toBeVisible();
        await expect(row(page, 'Who answers')).toHaveAttribute('aria-current', 'true');
        await row(page, 'Appearance').click();
        await expect(row(page, 'Who answers')).toBeVisible();
        await expect(part(page, 'Who answers')).toHaveCount(0);
      } else {
        await row(page, 'Appearance').click();
        await expect(page.getByRole('heading', { name: 'Appearance', level: 1 })).toBeVisible();
        await expect(row(page, 'Appearance')).toHaveCount(0);
      }
      await expect(part(page, 'Appearance').getByRole('radio', { name: 'Dark' })).toBeChecked();
      if (width < 768) {
        await page.getByRole('button', { name: 'Back', exact: true }).click();
        await expect(row(page, 'Appearance')).toBeFocused();
        await expect(page.getByRole('heading', { name: 'Settings', level: 1 })).toBeVisible();
      }
      // The gear leads back to the list from any part, and Devices is one tap away.
      await row(page, 'Echo').click();
      await expect(part(page, 'Echo')).toBeVisible();
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/settings-echo-${width}.png` });
      await settings(page);
      await row(page, 'Devices').click();
      await expect(page.getByRole('heading', { name: 'Devices', level: 1 })).toBeVisible();
      // Android's own settings, opened from Echo's part, lead back to it.
      await page.evaluate(() => { window.location.hash = 'open=page:echo'; });
      await expect(part(page, 'Echo')).toBeVisible();
      expect(phone.laptop).toEqual([]);
    });

    test('its search finds a part by its name, its state and what it holds', async ({ page }) => {
      await everything(page);
      await settings(page);
      const search = page.getByRole('searchbox', { name: 'Search settings' });
      const found = page.getByRole('navigation', { name: 'Settings', exact: true }).getByRole('button');
      for (const [query, titles] of [['heating', ['Google Home']], ['dark', ['Appearance']], ['Studio PC', ['Who answers']], ['pair', ['Devices']]] as const) {
        await search.fill(query);
        await expect(found).toHaveCount(titles.length);
        for (const title of titles) await expect(row(page, title)).toBeVisible();
      }
      await search.fill('wake word');
      await expect(page.getByRole('switch', { name: 'Listen Echo' })).toBeVisible();
      await expect(found).toHaveCount(0);
      await search.fill('dragon');
      await expect(page.getByText('No setting matches.')).toBeVisible();
    });
  });
}

test.describe('the switches in the list', () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true });

  test('Listen Echo and the floating button turn on and off without opening anything', async ({ page }) => {
    const { asked } = await everything(page);
    await settings(page);
    for (const [title, on, off] of [['Listen Echo', 'Waits for the charger', 'Off'], ['Floating button', 'Over other apps', 'Off']]) {
      const toggle = page.getByRole('switch', { name: title });
      await expect(toggle).not.toBeChecked();
      await toggle.click();
      await expect(toggle).toBeChecked();
      await expect(page.getByText(on, { exact: true })).toBeVisible();
      await toggle.click();
      await expect(toggle).not.toBeChecked();
      await expect(page.getByText(on, { exact: true })).toHaveCount(0);
      expect(off).toBe('Off');
    }
    expect(asked).toEqual(['listen-echo on', 'listen-echo off', 'floating-button on', 'floating-button off']);
  });

  test('one that Android does not allow yet opens the part that says what is missing', async ({ page }) => {
    await fakePhone(page, { ...NONE, status: PAIRED });
    let floating = { on: false, allowed: false };
    let listen = { ...LISTEN, assistant: false };
    await host(page, { 'floating-button': (action: string) => { if (action === 'on') floating = { ...floating, on: true }; return floating; },
      'listen-echo': (action: string) => { if (action === 'on') listen = { ...listen, on: true }; return listen; } });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page);
    await page.getByRole('switch', { name: 'Floating button' }).click();
    await expect(part(page, 'Echo').getByRole('button', { name: "Open Android's setting" })).toBeVisible();
    await back(page);
    await expect(page.getByText('Android does not allow it yet')).toBeVisible();
    await page.getByRole('switch', { name: 'Listen Echo' }).click();
    await expect(part(page, 'Echo').getByRole('button', { name: 'Choose the assistant' })).toBeVisible();
    await back(page);
    await expect(page.getByText("Needs to be Android's assistant")).toBeVisible();
  });
});

test.describe('who answers', () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true });
  const steps = (page: Page) => page.getByRole('list', { name: 'Who answers, in this order' }).getByRole('listitem');

  test('the order is the one Chat follows, and changes with what the person sets', async ({ page }) => {
    const cloud = { ...CLOUD }, asked: unknown[] = [];
    let device: string | null = 'Studio PC';
    await fakePhone(page, { ...NONE, status: { ...PAIRED, laptops: LAPTOPS, home_device: 'st' },
      home: () => ({ device, cloud, model: { ...MODEL, installed: true }, keeps: true }),
      'cloud-first': (body: { on: boolean }) => { asked.push(body); cloud.first = body.on; return cloud; } });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page, 'Who answers');
    await expect(steps(page)).toHaveText([/Your server.*with what a laptop finds in your memory/, /Studio PC.*When the server is away.*Online/, /This device.*Qwen3\.5 2B.*Ready/]);
    const first = page.getByRole('checkbox', { name: 'Answer first, with my memory' });
    await expect(first).toBeChecked();
    await expect(page.getByText('what it finds goes to 10.0.0.7')).toBeVisible();
    await expect(page.getByText('is outside your own network')).toHaveCount(0);
    cloud.private = false;
    device = null;
    await first.click();
    await expect(page.getByText('10.0.0.7 is outside your own network. Turn this on only if your memories may go there.')).toBeVisible();
    // The model on this device stands before a server that no longer leads.
    await expect(steps(page)).toHaveText([/Studio PC.*With your memory.*Away/, /This device/, /^Your server.*only for pictures/]);
    await first.click();
    await expect(first).toBeChecked();
    expect(asked).toEqual([{ on: false }, { on: true }]);
    // No laptop finds memories for it now, and the page notices by itself when one comes back.
    await expect(steps(page)).toHaveText([/Your server.*without your memory until a laptop is online/, /Studio PC.*Away/, /This device/]);
    device = 'Studio PC';
    await expect(steps(page)).toHaveText([/with what a laptop finds in your memory/, /Studio PC.*Online/, /This device/]);
    await back(page);
    await expect(row(page, 'Who answers')).toContainText('Your server, then Studio PC, then this device');
  });

  test('a cloud key is saved and removed, and nobody answers without a laptop, a model or a key', async ({ page }) => {
    let cloud: unknown = null;
    const phone = await fakePhone(page, { ...NONE, status: { pairs: [], pairing: {}, push: null }, home: () => ({ device: null, cloud, model: null, keeps: false }),
      'cloud-save': (body: Record<string, unknown>) => (cloud = { kind: body.kind, title: 'OpenAI', model: body.model, host: 'api.openai.com', key: true }),
      'cloud-clear': () => { cloud = null; return null; } });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page);
    await expect(row(page, 'Who answers')).toContainText('Nobody yet');
    await row(page, 'Who answers').click();
    await expect(page.getByText('Nobody answers yet. Pair a laptop on Devices, or connect a server or provider of your own.')).toBeVisible();
    // A device that cannot run the model does not offer it.
    await expect(page.getByRole('heading', { name: 'The model on this device' })).toHaveCount(0);
    await page.getByLabel('Provider').selectOption('openai');
    await page.getByLabel('Model').fill('gpt-x');
    await expect(page.getByLabel('Key')).toHaveAttribute('type', 'password');
    await page.getByLabel('Key').fill('sk-fake');
    await page.getByRole('button', { name: 'Save connection' }).click();
    await expect(page.getByText('OpenAI · gpt-x · key saved')).toBeVisible();
    await expect(steps(page)).toHaveText([/OpenAI.*gpt-x, when no laptop is reachable, without your memory/]);
    await page.getByRole('button', { name: 'Remove', exact: true }).click();
    await expect(page.getByText('Nobody answers yet.')).toBeVisible();
    expect(phone.asked.filter(name => name.startsWith('ask/cloud'))).toEqual(['ask/cloud-save', 'ask/cloud-clear']);
    expect(phone.laptop).toEqual([]);
  });

  for (const width of [360, 900]) {
    test(`the model on this device downloads, takes its place and is removed, at ${width} px (ADR 0646)`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      let state: Record<string, unknown> = { ...MODEL };
      const sent = await host(page, { model: (action: string) => {
        if (action === 'download') state = { ...state, downloading: 0 };
        else if (action === 'cancel') state = { ...state, downloading: null, kept: 664967472 };
        else if (action === 'remove') state = { ...MODEL };
        else if (action === 'first' || action === 'last') state = { ...state, first: action === 'first' };
        else if (state.downloading === 0) state = { ...state, downloading: 664967472 };
        return state;
      } });
      await fakePhone(page, { ...NONE, status: PAIRED,
        home: () => ({ device: null, cloud: { kind: 'openai', title: 'OpenAI', model: 'gpt-x', host: 'api.openai.com', key: true }, model: state, keeps: false }) });
      await page.goto('/satellite/#dashboard=unlock');
      await settings(page, 'Who answers');
      const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'The model on this device' }) });
      await expect(steps(page)).toHaveText([/OpenAI/]);
      await card.getByRole('button', { name: 'Download, 1.3 GB' }).click();
      await expect(card.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '50');
      await expect(card.getByText('50 % of 1.3 GB')).toBeVisible();
      await card.getByRole('button', { name: 'Pause' }).click();
      await card.getByRole('button', { name: 'Go on, 50 % of 1.3 GB done' }).click();
      await expect(card.getByRole('progressbar')).toBeVisible();
      state = { ...state, downloading: null, kept: 0, installed: true };  // the host has finished and checked the file
      await expect(card.getByText('It can hold about 49,000 words at once with the memory free now.')).toBeVisible();
      // It reads no pictures, so those go to the provider still.
      await expect(steps(page)).toHaveText([/^1This device/, /^OpenAI.*only for pictures/]);
      await card.getByLabel('Who answers without a laptop').selectOption('OpenAI');
      await expect(steps(page)).toHaveText([/^1OpenAI.*gpt-x, when no laptop is reachable/]);
      await card.getByLabel('Who answers without a laptop').selectOption('This device');
      await expect(steps(page)).toHaveText([/^1This device/, /^OpenAI/]);
      await expectTouchTargets(card);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
      await card.getByRole('button', { name: 'Remove', exact: true }).click();
      await card.getByRole('button', { name: 'Keep' }).click();
      await card.getByRole('button', { name: 'Remove', exact: true }).click();
      await card.getByRole('button', { name: 'Remove model' }).click();
      await expect(card.getByRole('button', { name: 'Download, 1.3 GB' })).toBeVisible();
      expect(sent).toEqual(['download', 'cancel', 'download', 'last', 'first', 'remove'].map(action => 'model ' + action));
    });
  }

  test('a download that ends while another part is open shows in the list', async ({ page }) => {
    let model = { ...MODEL, downloading: 1 as number | null };
    await host(page, { model: () => model });
    await fakePhone(page, { ...NONE, status: { pairs: [], pairing: {}, push: null }, home: () => ({ device: null, cloud: null, model, keeps: false }) });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page, 'Who answers');
    await expect(page.getByText('Nobody answers yet. Pair a laptop on Devices, download the model for this device, or')).toBeVisible();
    await back(page);
    await expect(row(page, 'Who answers')).toContainText('Nobody yet');
    await row(page, 'Appearance').click();
    model = { ...MODEL, installed: true };
    await back(page);
    await expect(row(page, 'Who answers')).toContainText('This device');
  });

  test('turning the device keeps the open part and what is typed in it', async ({ page }) => {
    await page.setViewportSize({ width: 900, height: 600 });
    await fakePhone(page, { ...NONE, status: { ...PAIRED, laptops: LAPTOPS }, home: { device: 'Studio PC', cloud: null, model: null, keeps: true } });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page);
    // The tablet shows this part by itself.
    await page.getByLabel('Provider').selectOption('server');
    await page.getByLabel('Address').fill('https://models.example.org/v1');
    await page.setViewportSize({ width: 600, height: 900 });
    await expect(page.getByRole('heading', { name: 'Who answers', level: 1 })).toBeVisible();
    await expect(page.getByLabel('Address')).toHaveValue('https://models.example.org/v1');
    await page.setViewportSize({ width: 900, height: 600 });
    await expect(row(page, 'Who answers')).toHaveAttribute('aria-current', 'true');
    await expect(page.getByLabel('Address')).toHaveValue('https://models.example.org/v1');
  });

  test('the model says when too little memory is free and why a download failed', async ({ page }) => {
    const error = 'Not enough space: the model needs 1.3 GB, and some to spare.';
    await fakePhone(page, { ...NONE, status: PAIRED, home: { device: null, cloud: null, model: { ...MODEL, installed: true, window: 0, error }, keeps: false } });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page, 'Who answers');
    await expect(page.getByText('Too little memory is free for it now. Close other apps to use it.')).toBeVisible();
    await expect(steps(page)).toHaveText([/This device.*Too little memory free/]);
    await expect(page.getByRole('alert').filter({ hasText: error })).toBeVisible();
  });

  const defaults = (page: Page) => page.getByRole('group', { name: 'Default device' });

  // T-kf07j, ADR 0614: the laptop asked first is the person's choice, kept on the phone.
  test('the default device is chosen among the paired laptops, and Ask follows it at once', async ({ page }) => {
    const status = { ...PAIRED, laptops: LAPTOPS, home_device: '' };
    let kept = true;
    const phone = await fakePhone(page, { ...NONE, status: () => status,
      'home-device': (body: { fingerprint: string }) => { if (kept) status.home_device = body.fingerprint; },
      chats: () => ({ device: status.home_device === 'tr' ? 'Travel laptop' : 'Studio PC', home: [
        { id: 'c1', title: status.home_device === 'tr' ? 'Packing list' : 'Launch plan', updated_at: now - 60, device: 'x' }], phone: [] }),
      home: () => ({ device: status.home_device === 'tr' ? 'Travel laptop' : 'Studio PC', cloud: null, keeps: true }),
    });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page, 'Who answers');
    const choices = defaults(page).getByRole('radio');
    await expect(choices).toHaveCount(3);
    await expect(defaults(page).getByRole('radio', { name: 'Automatic · the laptop seen last' })).toBeChecked();
    for (const row of await defaults(page).locator('label').all()) expect((await row.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await defaults(page).getByText('Travel laptop', { exact: true }).click();
    await expect(defaults(page).getByRole('radio', { name: 'Travel laptop' })).toBeChecked();
    await expect.poll(() => phone.writes).toEqual([['home-device', { fingerprint: 'tr' }]]);
    await expect(steps(page)).toHaveText([/Travel laptop/]);
    // Its chats replace the other laptop's, without another unlock.
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'Ask', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Packing list' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Launch plan' })).toHaveCount(0);
    await expect(page.getByText('Answers come from Travel laptop, which keeps your chats.')).toBeVisible();
    // The page shows what the phone kept, and Automatic takes the choice back.
    await settings(page, 'Who answers');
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
    await fakePhone(page, { ...NONE, status: () => status, home: { device: null, cloud: null, model: null } });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page, 'Who answers');
    await expect(defaults(page).getByRole('radio', { name: 'Laptop · aa11' })).not.toBeChecked();
    await expect(defaults(page).getByRole('radio', { name: 'Laptop · bb22' })).toBeChecked();
    status.laptops = [status.laptops[0]];
    await expect(defaults(page)).toHaveCount(0);
    await expect(page.getByLabel('Provider')).toBeVisible();
  });
});

test.describe('the PIN', () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true });

  test('the page says how often Android asks for it and has Android change it', async ({ page }) => {
    const asked: string[] = [];
    await fakePhone(page, { ...NONE, status: PAIRED });
    page.on('dialog', async dialog => {
      if (dialog.message() !== 'pin') return dialog.dismiss();
      if (dialog.defaultValue()) asked.push(dialog.defaultValue());
      await dialog.accept(JSON.stringify(PIN));
    });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page, 'PIN');
    await expect(page.getByText('each time you open it or come back to it')).toContainText('one PIN covers what you do on agents for 30 minutes');
    expect(asked).toEqual([]);
    await page.getByRole('button', { name: 'Change PIN' }).click();
    await expect.poll(() => asked).toEqual(['change']);
  });

  test('the person chooses how long a PIN counts, and a longer time shows once Android took the PIN', async ({ page }) => {
    let state = PIN;
    const asked: string[] = [];
    await fakePhone(page, { ...NONE, status: PAIRED });
    page.on('dialog', async dialog => {
      if (dialog.message() === 'echo-place') return dialog.accept(JSON.stringify({ available: true, place: 'card' }));
      if (dialog.message() !== 'pin') return dialog.dismiss();
      const minutes = Number(dialog.defaultValue());
      if (dialog.defaultValue()) {
        asked.push(dialog.defaultValue());
        // As MainActivity.kt answers: a shorter time counts at once, and for a longer one its keypad opens.
        state = minutes < state.minutes ? { ...state, minutes } : { ...state, asking: true };
      }
      await dialog.accept(JSON.stringify(state));
    });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page, 'PIN');
    const time = page.getByLabel('How long one PIN counts');
    const says = page.getByText('each time you open it or come back to it');
    const words = page.getByText('still takes a PIN from the last 30 minutes');
    await expect(time.locator('option')).toHaveText(['Ask every time', '5 minutes', '15 minutes', '30 minutes', '1 hour', '2 hours', '4 hours']);
    await expect(time).toHaveValue('30');
    await expectTouchTargets(page.locator('#satellite-page'));
    await time.selectOption('5');
    await expect(says).toContainText('for 5 minutes');
    // Cancelled on the lock screen: the shorter time stays.
    await time.selectOption('120');
    await expect.poll(() => asked).toEqual(['5', '120']);
    await expect(time).toHaveValue('5');
    state = { ...state, asking: false };
    await expect(time).toHaveValue('5');
    // Entered: the page hears of it without a tap.
    await time.selectOption('120');
    await expect(time).toHaveValue('5');
    state = { ...state, minutes: 120, asking: false };
    await expect(time).toHaveValue('120');
    await expect(says).toContainText('for 2 hours');
    await expect(words).toBeVisible();
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/settings-pin.png` });
    await back(page);
    await expect(row(page, 'PIN')).toContainText('Counts for 2 hours');
    await row(page, 'Echo').click();
    await expect(page.getByText('not again for 2 hours unless you lock the device')).toBeVisible();
    await back(page);
    await row(page, 'PIN').click();
    await time.selectOption('0');
    await expect(says).toContainText('It also asks for each thing you do on an agent');
    await expect(words).toHaveCount(0);
    await back(page);
    await expect(row(page, 'PIN')).toContainText('Asks every time');
  });

  test('a browser without the Android host has no PIN to change', async ({ page }) => {
    await fakePhone(page, { ...NONE, status: PAIRED });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page);
    await expect(row(page, 'Appearance')).toBeVisible();
    await expect(row(page, 'PIN')).toHaveCount(0);
  });
});

test.describe('the floating button', () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true });

  test('its part turns it on, says while Android does not allow it, and follows its notification', async ({ page }) => {
    const state = { on: false, allowed: false };
    const asked: string[] = [];
    await fakePhone(page, { ...NONE, status: PAIRED });
    page.on('dialog', async dialog => {
      if (dialog.message() !== 'floating-button') return dialog.dismiss();
      const action = dialog.defaultValue();
      if (action !== 'status') asked.push(action);
      if (action === 'on' || action === 'off') state.on = action === 'on';
      if (action === 'allow') state.allowed = true;
      await dialog.accept(JSON.stringify(state));
    });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page, 'Echo');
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
  test(`Google Home connects, shows its lights by room and disconnects, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    const asked: string[] = [];
    const off = { available: true, on: false, reading: false, problem: '', lights: [] };
    const found = [{ name: 'Ceiling', room: 'Kitchen' }, { name: 'Counter', room: 'Kitchen' }, { name: 'Porch light', room: '' }];
    let state: Record<string, unknown> = off;
    await fakePhone(page, { ...NONE, status: PAIRED });
    page.on('dialog', async dialog => {
      if (dialog.message() !== 'lights') return dialog.dismiss();
      const action = dialog.defaultValue();
      asked.push(action);
      if (action === 'off') state = off;
      await dialog.accept(JSON.stringify(state));
      // The next read has them.
      if (state.reading) state = { ...state, reading: false, lights: found };
    });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page, 'Google Home');
    const card = part(page, 'Google Home');
    await expect(card).toContainText('only the accounts on its test list can connect');
    await card.getByRole('button', { name: 'Connect Google Home' }).click();
    await expect.poll(() => asked).toContain('connect');
    // Google's consent closes the page; it opens again on this part, which reads the lights.
    state = { ...off, on: true, reading: true };
    await page.reload();
    await page.evaluate(() => { window.location.hash = 'open=page:google-home'; });
    await expect(card).toContainText('Kitchen · Ceiling, Counter');
    await expect(card).toContainText('No room · Porch light');
    await expect(card).toContainText('turn off the kitchen lights');
    await expectTouchTargets(card);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    await card.getByRole('button', { name: 'Disconnect' }).click();
    await expect(card.getByRole('button', { name: 'Connect Google Home' })).toBeVisible();
    await expect(card).not.toContainText('Ceiling');
    await back(page);
    await expect(row(page, 'Google Home')).toContainText('Not connected');
  });
}

test('the open page sees Google Home connect a moment after it is back', async ({ page }) => {
  await page.setViewportSize({ width: 900, height: 800 });
  let on = false;
  await fakePhone(page, { ...NONE, status: PAIRED });
  page.on('dialog', dialog => dialog.message() === 'lights'
    ? dialog.accept(JSON.stringify({ available: true, on, reading: false, problem: '', lights: on ? [{ name: 'Ceiling', room: 'Kitchen' }] : [] })) : dialog.dismiss());
  await page.goto('/satellite/#dashboard=unlock');
  await settings(page, 'Google Home');
  const card = part(page, 'Google Home');
  await expect(card.getByRole('button', { name: 'Connect Google Home' })).toBeVisible();
  on = true;
  await expect(card).toContainText('Kitchen · Ceiling');
  await expect(row(page, 'Google Home')).not.toContainText('Not connected');
});

test('a build without lights leaves Google Home out', async ({ page }) => {
  await fakePhone(page, { ...NONE, status: PAIRED });
  page.on('dialog', dialog => dialog.message() === 'lights'
    ? dialog.accept('{"available":false,"on":false,"reading":false,"problem":"","lights":[]}') : dialog.dismiss());
  await page.goto('/satellite/#dashboard=unlock');
  await settings(page);
  await expect(row(page, 'Notifications')).toBeVisible();
  await expect(row(page, 'Google Home')).toHaveCount(0);
});

for (const width of [360, 900]) {
  test(`the Listen Echo card leads through the microphone, the assistant and the charger, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    const asked: string[] = [];
    let state = { available: true, on: false, assistant: false, microphone: false, charging: false, listening: false, problem: '' };
    await fakePhone(page, { ...NONE, status: PAIRED });
    page.on('dialog', async dialog => {
      if (dialog.message() !== 'listen-echo') return dialog.dismiss();
      const action = dialog.defaultValue();
      if (action !== 'status') asked.push(action);
      if (action === 'on' || action === 'off') state = { ...state, on: action === 'on', listening: false };
      await dialog.accept(JSON.stringify(state));
    });
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page, 'Echo');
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

test('a device that cannot hear the phrase by itself leaves Listen Echo out', async ({ page }) => {
  await fakePhone(page, { ...NONE, status: PAIRED });
  page.on('dialog', dialog => dialog.message() === 'listen-echo'
    ? dialog.accept('{"available":false,"on":false,"assistant":false,"microphone":false,"charging":true,"listening":false,"problem":""}') : dialog.dismiss());
  await page.goto('/satellite/#dashboard=unlock');
  await settings(page);
  await expect(row(page, 'Notifications')).toBeVisible();
  await expect(page.getByRole('switch')).toHaveCount(0);
});

test('a person chooses where Echo shows over other apps', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await fakePhone(page, { ...NONE, status: PAIRED });
  let place = 'card';
  page.on('dialog', async dialog => {
    if (dialog.message() !== 'echo-place') return dialog.dismiss();
    place = dialog.defaultValue() || place;
    await dialog.accept(JSON.stringify({ available: true, place }));
  });
  await page.goto('/satellite/#dashboard=unlock');
  await settings(page, 'Echo');
  const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Echo over other apps' }) });
  await expect(card.getByRole('radio', { name: 'Card' })).toBeChecked();
  await card.getByText('Beside').click();
  await expect(card.getByRole('radio', { name: 'Beside' })).toBeChecked();
  expect(place).toBe('beside');
  await back(page);
  await expect(row(page, 'Echo')).toContainText('Beside other apps');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
});

for (const width of [360, 1280]) {
  test(`a choice far down Settings leaves the app where it is, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 700 });
    await fakePhone(page, { status: { ...PAIRED, laptops: [{ fingerprint: 'studio', name: 'Studio' }, { fingerprint: 'field', name: 'Field' }], home_device: '' },
      ...NONE });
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
    await page.goto('/satellite/#dashboard=unlock');
    const pageBox = page.locator('#satellite-page');
    for (const [title, name] of [['Echo', 'satellite-look'], ['Echo', 'echo-place'], ['Who answers', 'satellite-home-device'],
      ['Appearance', 'satellite-theme'], ['Appearance', 'satellite-size']]) {
      await settings(page, title);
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
    await fakePhone(page, { ...NONE, status: PAIRED });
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
    await page.goto('/satellite/#dashboard=unlock');
    await settings(page, 'Echo');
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
