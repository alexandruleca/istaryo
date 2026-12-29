import { expect, test, type Page } from '@playwright/test';
import { changed, elsewhere, paired, type Change, type Paired } from './dispatcher-fixtures';
import { expectTouchTargets, native, phoneBoard, type NativePayload } from './satellite-fixtures';
import { slack } from './slack';

// The laptops' Dispatchers on Ranyar's Agents page (ADR 0698): the dashboard's controls, read through the phone's own
// server and changed only through Android, which decides itself what takes the PIN.

const now = Math.floor(Date.now() / 1000);
const SIZES = { phone: { width: 412, height: 915 }, tablet: { width: 900, height: 1500 } } as const;

const STUDIO = paired({ name: 'Studio PC', roles: ['review', 'work'] });
const OFFLINE = paired({ fingerprint: 'bbbbbbbb', name: 'MacBook', state: 'offline', roles: ['land'],
  why: 'MacBook is offline, so its Dispatcher takes no change now. Start Istaryo on MacBook and check its connection.' });
const REFUSED = paired({ fingerprint: 'cccccccc', name: 'Attic', state: 'refused', roles: [],
  why: "Attic doesn't let this device control its Dispatcher. On Attic, open Devices, then What Pixel may do here, and turn on Let Pixel control this Dispatcher. If it has no such switch, update Istaryo there." });

/** The Agents page of a phone or tablet paired with `devices`. `reply` answers each change as Android does: with the
 * Dispatcher after it, an error, or null for a PIN that was not entered. */
async function agents(page: Page, size: keyof typeof SIZES, devices: Paired[], options: {
  there?: ReturnType<typeof elsewhere>; reply?: (payload: NativePayload, there: ReturnType<typeof elsewhere>) => unknown;
} = {}) {
  await page.setViewportSize(SIZES[size]);
  const there = options.there ?? elsewhere({ roles: ['review', 'work'] });
  const list = { devices };
  const asked: unknown[] = [], others: string[] = [];
  const payloads = native(page, payload => options.reply ? options.reply(payload, there) : changed(there, payload.body.change as Change));
  const data: Record<string, (body: unknown) => unknown> = {
    status: () => ({ pairs: [{ name: 'Studio PC', workspace: 'default', last: now - 60, error: '', active: false }], pairing: {}, push: null }),
    live: () => [], history: () => [], needs: () => [], waiting: () => [], board: () => phoneBoard(), notes: () => ({ notes: [], total: 0 }),
    dispatchers: () => list.devices,
    dispatcher: body => { asked.push(body); return there; },
  };
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith('/api/satellite/read/')) others.push(path);
    return route.fulfill({ json: data[path.split('/').pop()!]?.(route.request().postDataJSON()) ?? {} });
  });
  await page.goto('/satellite/#dashboard=unlock');
  await page.getByRole('navigation', { name: size === 'phone' ? 'Satellite' : 'Pages' }).getByRole('button', { name: /^Agents/ }).click();
  const section = page.getByRole('region', { name: 'Dispatcher', exact: true });
  await expect(section).toBeVisible();
  return { section, asked, payloads, others, list, there, row: (name: string) => section.getByRole('button', { name: new RegExp(`^${name}`) }) };
}

for (const size of ['phone', 'tablet'] as const) {
  test(`on a ${size} each laptop's Dispatcher opens on its roles, clients and limits, and Android sends every change`, async ({ page }) => {
    const { section, asked, payloads, others, row } = await agents(page, size, [STUDIO, OFFLINE]);
    await expect(row('Studio PC')).toContainText('On: Review, Work');
    await expect(row('MacBook')).toContainText('Offline · last on: Land');
    expect(asked, 'closed, no laptop is asked').toEqual([]);

    await row('Studio PC').click();
    await expect(section.getByRole('switch', { name: 'Work', exact: true })).toBeChecked();
    expect(asked[0]).toEqual({ fingerprint: 'aaaaaaaa', pair: 'pair-aaaaaaaa' });
    await expect(section).toContainText('2 sessions running there');
    await expect(section).toContainText('7/20 today');
    await expectTouchTargets(section);

    // A finger's width beside the switch turns it too.
    const work = (await section.getByRole('switch', { name: 'Work', exact: true }).boundingBox())!;
    await page.mouse.click(work.x + work.width / 2, work.y - 9);
    await expect(page.getByText('Work off on Studio PC')).toBeVisible();
    await section.getByRole('switch', { name: 'Mend', exact: true }).click();
    await section.getByRole('checkbox', { name: /Decides for you/ }).click();
    await expect(section.getByRole('checkbox', { name: /Decides for you/ })).toBeChecked();
    await section.getByRole('combobox', { name: 'Client for Review' }).click();
    await page.getByRole('option', { name: 'Codex' }).click();
    await expect(section.getByRole('combobox', { name: 'Client for Review' })).toHaveText('Codex');
    await section.getByRole('switch', { name: 'Keep to Studio PC', exact: true }).click();
    await expect(section.getByRole('switch', { name: 'Keep to Studio PC', exact: true })).toBeChecked();
    const limits = section.getByRole('region', { name: 'Limits of Studio PC' });
    await limits.getByLabel('Sessions a day').fill('40');
    await limits.getByRole('button', { name: 'Save limits on Studio PC' }).click();
    await expect(section).toContainText('7/40 today');

    expect(payloads).toEqual([{ roles: ['review'] }, { roles: ['review', 'mend'] }, { mend_decides: true }, { role_clients: { review: 'codex' } },
      { keep: true }, { limits: { 'dispatch.daily_limit': 40 } }].map(change =>
      ({ op: 'dispatcher', fingerprint: 'aaaaaaaa', body: { pair: 'pair-aaaaaaaa', change } })));
    expect(others.filter(path => /dispatch/.test(path)), 'nothing but the reads goes over HTTP').toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(SIZES[size].width);
    // Closed again, nothing more is asked of it.
    await row('Studio PC').click();
    await expect(section.getByRole('switch')).toHaveCount(0);
  });
}

test('a change without the PIN leaves the switch as it is and says nothing', async ({ page }) => {
  const { section, payloads, row } = await agents(page, 'phone', [STUDIO], { reply: () => null });
  await row('Studio PC').click();
  const land = section.getByRole('switch', { name: 'Land', exact: true });
  await land.click();
  await expect.poll(() => payloads.length).toBe(1);
  await expect(land).toBeEnabled();
  await expect(land).not.toBeChecked();
  const limits = section.getByRole('region', { name: 'Limits of Studio PC' });
  await limits.getByLabel('Sessions a day').fill('40');
  await limits.getByRole('button', { name: 'Save limits on Studio PC' }).click();
  await expect.poll(() => payloads.length).toBe(2);
  await expect(limits.getByLabel('Sessions a day'), 'what was typed stays for another try').toHaveValue('40');
  await expect(page.locator('[data-sonner-toast]')).toHaveCount(0);
});

test('a refused change says why, and a lost answer says that it may have been made and asks the laptop', async ({ page }) => {
  const replies = [{ error: 'The change could not be made, and nothing was changed: database is locked' },
    { error: 'Studio PC did not answer, so the change may or may not have been made there.', unanswered: true }];
  const { section, asked, row } = await agents(page, 'phone', [STUDIO], { reply: (payload, there) => {
    const reply = replies.shift()!;
    if (reply.unanswered) changed(there, payload.body.change as Change);  // made there, and only the answer was lost
    return reply;
  } });
  await row('Studio PC').click();
  const land = section.getByRole('switch', { name: 'Land', exact: true });
  await land.click();
  await expect(page.getByText('Not changed on Studio PC')).toBeVisible();
  await expect(page.getByText('nothing was changed: database is locked')).toBeVisible();
  await expect(land).not.toBeChecked();
  const before = asked.length;
  await land.click();
  await expect(page.getByText('No answer from Studio PC')).toBeVisible();
  await expect(land).toBeChecked();
  expect(asked.length).toBeGreaterThan(before);
});

test('a laptop that is offline or does not let this device in says so first, takes no change and is not asked', async ({ page }) => {
  const { section, asked, payloads, list, row } = await agents(page, 'phone', [OFFLINE, REFUSED]);
  await expect(row('Attic')).toContainText("Doesn't let this device control it");
  for (const device of [REFUSED, OFFLINE]) {
    await row(device.name).click();
    await expect(section).toContainText(device.why!);
    for (const control of await section.getByRole('switch').all()) await expect(control).toBeDisabled();
    const why = await section.getByText(device.why!).boundingBox();
    expect(why!.y).toBeLessThan((await section.getByRole('switch', { name: 'Mend', exact: true }).boundingBox())!.y);
  }
  await expect(section.getByRole('switch', { name: 'Land', exact: true })).toBeChecked();  // as it last said
  expect([asked, payloads]).toEqual([[], []]);
  // The person turned the switch on there.
  list.devices = [OFFLINE, { ...REFUSED, state: 'ready', why: null }];
  await row('Attic').click();
  await expect(section.getByRole('switch', { name: 'Work', exact: true })).toBeEnabled({ timeout: slack(15_000) });
});

test('two workspaces of one laptop stand apart, and what it last said is claimed for neither', async ({ page }) => {
  const shared = { name: 'Studio PC', roles: [], unknown: true };
  const { section, asked, payloads, row } = await agents(page, 'phone', [paired({ ...shared, pair: 'p1' }),
    paired({ ...shared, pair: 'p2', workspace: 'shop', state: 'offline', why: 'Studio PC is offline.' })]);
  await expect(row('Studio PC · default')).toContainText('Open to see its roles');
  await row('Studio PC · shop').click();
  await expect(section).toContainText('Studio PC is offline.');
  await expect(section.getByRole('switch')).toHaveCount(0);
  await row('Studio PC · default').click();
  await section.getByRole('switch', { name: 'Work', exact: true }).click();
  await expect.poll(() => payloads.map(({ body }) => body.pair)).toEqual(['p1']);
  expect(asked[0]).toEqual({ fingerprint: 'aaaaaaaa', pair: 'p1' });
});

test('without a paired laptop the page has no Dispatcher', async ({ page }) => {
  const { list, section } = await agents(page, 'phone', [STUDIO]);
  list.devices = [];
  await expect(section).toHaveCount(0, { timeout: slack(15_000) });
});
