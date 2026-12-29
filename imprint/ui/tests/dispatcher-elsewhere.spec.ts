import { test, expect, type Page, type Route } from '@playwright/test';
import { base, type Ui } from './ui-fixtures';

// A paired device's Dispatcher in the Board's strip (ADR 0681): chosen by name, changed with the controls this
// device's own has, and asked for only while that device lets this one control it.

type Paired = { fingerprint: string; name: string; state: string; why: string | null; workspace: string;
  roles: string[]; mend_decides: boolean; keep: boolean };
type Change = { roles?: string[]; role_clients?: Record<string, string>; mend_decides?: boolean; keep?: boolean;
  limits?: Record<string, number> };

const paired = (over: Partial<Paired> = {}): Paired => ({ fingerprint: 'aaaaaaaa', name: 'Buildbox', state: 'ready', why: null,
  workspace: 'default', roles: ['work'], mend_decides: false, keep: false, ...over });

const limit = (value: number, low = 0, high = 1000, fixed = false) => ({ value, low, high, fixed });

/** What a paired device answers: its switches, limits and counts. */
function elsewhere(over: Record<string, unknown> = {}) {
  return {
    roles: ['work'], role_clients: {} as Record<string, string>, mend_decides: false, keep: false, board: true,
    all_roles: ['mend', 'review', 'work', 'refine', 'land'], clients: ['claude-code', 'codex'],
    limits: { 'dispatch.concurrency': limit(1, 0, 8), 'dispatch.daily_limit': limit(20, 0, 500),
      'dispatch.mend.daily_limit': limit(4, 0, 100), 'dispatch.session_minutes': limit(90, 5, 1440),
      'dispatch.failure_limit': limit(3, 0, 50), 'dispatch.review_rounds': limit(2, 1, 20),
      'dispatch.unlanded_limit': limit(5, 0, 100, true) } as Record<string, ReturnType<typeof limit>>,
    held: null, running: 2, today: 7, mend_today: 1, ...over,
  };
}

/** The Board with this device's Dispatcher, and its paired devices' behind their own routes. `answer` may stand in
 * for a paired device's answer to one request; returns what each was asked to change. */
async function dispatchers(page: Page, devices: Paired[] | undefined, options: {
  ui?: Ui; there?: ReturnType<typeof elsewhere>; answer?: (route: Route, change: Change | null) => Promise<void> | undefined;
} = {}) {
  await base(page, options.ui ?? { mode: 'advanced', tutorials: false });
  const at = Date.now() / 1000 - 60;
  const waiting = { id: 'T-aaaa1', title: 'Fix the tax rounding', kind: 'task', status: 'ready', project: 'shop', priority: 'P2', position: null,
    tags: [], assignees: [], acceptance: ['Totals include tax'], feature: null, feature_title: null, blockers: [], open_blockers: [],
    tasks: [], blocked: null, holder: null, previous_holder: null, stalling: false, stale: false, comment_count: 0,
    created_at: at, updated_at: at, status_at: at, ended_at: null };
  const columns = { backlog: [], ready: [waiting], in_progress: [], review: [], done: [], cancelled: [] };
  await page.route('**/api/tasks/board**', route => route.fulfill({ json: { workspace: 'default', columns, total: 1, autonomy: 'ready',
    options: { projects: ['shop'], tags: [], assignees: [], holders: [], features: [] } } }));
  await page.route('**/api/tasks/inbox**', route => route.fulfill({ json: { comments: [], review: [] } }));
  const there = options.there ?? elsewhere();
  const here = { workspace: 'default', on: true, server: true, autonomy: 'ready', running: [], recent: [], roles: ['review'],
    refine: false, held: null, next: [], devices: [], keep: false, role_clients: {}, mend_decides: false,
    limits: { today: 12, daily: 200, concurrency: 3 }, paired: devices,
    clients: [{ client: 'codex', label: 'Codex CLI', available: true, allowed: true, version: '1.0', reason: null, default: false, where: null }] };
  const changes: { local: Change[]; remote: { device: string; change: Change; secret?: string }[]; asked: string[] } = { local: [], remote: [], asked: [] };
  await page.route('**/api/tasks/dispatch**', async route => {
    const request = route.request();
    const change = request.method() === 'PUT' ? JSON.parse(request.postData() ?? '{}') as Change : null;
    const device = new URL(request.url()).pathname.match(/\/dispatch\/devices\/([^/]+)$/)?.[1];
    if (!device) {
      if (change) { changes.local.push(change); Object.assign(here, change); }
      return route.fulfill({ json: here });
    }
    if (change) changes.remote.push({ device, change, secret: request.headers()['x-imprint-dashboard'] });
    else changes.asked.push(device);
    const instead = options.answer?.(route, change);
    if (instead) return instead;
    if (change) {
      const { limits, role_clients, ...rest } = change;
      Object.assign(there, rest);
      there.role_clients = { ...there.role_clients, ...role_clients };
      for (const [key, value] of Object.entries(limits ?? {})) there.limits[key] = { ...there.limits[key], value };
    }
    return route.fulfill({ json: there });
  });
  await page.goto('/agents/#board');
  return { changes, here, strip: page.getByRole('region', { name: 'Dispatcher', exact: true }) };
}

async function choose(page: Page, name: string) {
  await page.getByRole('combobox', { name: 'Dispatcher of' }).click();
  await page.getByRole('option', { name }).click();
}

test('without a paired device the strip offers no choice of device', async ({ page }) => {
  const { strip } = await dispatchers(page, []);
  await expect(strip.getByRole('group', { name: 'Roles on this device' })).toBeVisible();
  await expect(strip.getByRole('combobox', { name: 'Dispatcher of' })).toHaveCount(0);
});

test('the person switches roles, pins clients and sets limits of a paired device with this one\'s controls', async ({ page }) => {
  const { strip, changes } = await dispatchers(page, [paired(), paired({ fingerprint: 'bbbbbbbb', name: 'Attic', state: 'offline', why: 'Attic is offline.' })]);
  const picker = strip.getByRole('combobox', { name: 'Dispatcher of' });
  await expect(picker).toHaveText('This device');
  await expect(strip.getByRole('group', { name: 'Roles on this device' }).getByRole('button', { name: 'Review' })).toHaveAttribute('aria-pressed', 'true');
  expect(changes.asked).toEqual([]);  // nobody is asked before a device is chosen

  // Folded: that device's name and its own roles, and a switch there leaves this device alone.
  await choose(page, 'Buildbox');
  await expect(picker).toHaveText('Buildbox');
  const pills = strip.getByRole('group', { name: 'Roles on Buildbox' });
  await expect(pills.getByRole('button', { name: 'Work' })).toHaveAttribute('aria-pressed', 'true');
  await expect(pills.getByRole('button', { name: 'Review' })).toHaveAttribute('aria-pressed', 'false');
  await expect(strip).toContainText('2 sessions running there, counting every workspace');
  await expect(strip).toContainText('7/20 today');
  await pills.getByRole('button', { name: 'Mend' }).click();
  await expect(page.getByText('Mend on for Buildbox')).toBeVisible();
  await expect(pills.getByRole('button', { name: 'Mend' })).toHaveAttribute('aria-pressed', 'true');

  // Open: the same switches, clients, Decides for you and Keep to, each naming the device in its section.
  await strip.getByRole('button', { name: 'More' }).click();
  await expect(picker).toHaveText('Buildbox');
  await expect(strip.getByRole('heading', { name: 'What Buildbox does' })).toBeVisible();
  await strip.getByRole('switch', { name: 'Land', exact: true }).click();
  await strip.getByRole('combobox', { name: 'Client for Review' }).click();
  await page.getByRole('option', { name: 'Claude Code' }).click();
  await expect(strip.getByRole('combobox', { name: 'Client for Review' })).toHaveText('Claude Code');
  await strip.getByRole('checkbox', { name: /Decides for you/ }).click();
  await expect(page.getByText('Mend decides what does not need you on Buildbox')).toBeVisible();
  await strip.getByRole('switch', { name: 'Keep to Buildbox', exact: true }).click();
  await expect(strip.getByRole('switch', { name: 'Keep to Buildbox', exact: true })).toBeChecked();

  // Its limits are the whole device's, said beside them, and go in one change.
  const limits = strip.getByRole('region', { name: 'Limits of Buildbox' });
  await expect(limits).toContainText('These hold for all of Buildbox, in every workspace there.');
  const save = limits.getByRole('button', { name: 'Save limits on Buildbox' });
  await expect(save).toBeDisabled();
  await expect(limits.getByLabel('Tasks waiting to land')).toBeDisabled();
  await expect(limits).toContainText('An environment variable there sets it');
  await limits.getByLabel('Sessions at once').fill('9');
  await expect(limits).toContainText('A whole number from 0 to 8');
  await expect(save).toBeDisabled();
  await limits.getByLabel('Sessions at once').fill('3');
  await limits.getByLabel('Sessions a day').fill('40');
  await save.click();
  await expect(page.getByText('Limits changed on Buildbox')).toBeVisible();
  await expect(limits.getByLabel('Sessions at once')).toHaveValue('3');
  await expect(save).toBeDisabled();

  expect(changes.remote.map(({ device, change }) => [device, change])).toEqual([
    ['aaaaaaaa', { roles: ['work', 'mend'] }], ['aaaaaaaa', { roles: ['work', 'mend', 'land'] }],
    ['aaaaaaaa', { role_clients: { review: 'claude-code' } }], ['aaaaaaaa', { mend_decides: true }], ['aaaaaaaa', { keep: true }],
    ['aaaaaaaa', { limits: { 'dispatch.concurrency': 3, 'dispatch.daily_limit': 40 } }]]);
  expect(new Set(changes.remote.map(({ secret }) => secret))).toEqual(new Set(['test-dashboard-secret']));
  expect(changes.local).toEqual([]);

  // Back to this device, and a new visit starts with it.
  await choose(page, 'This device');
  await expect(strip.getByRole('switch', { name: 'Review', exact: true })).toBeChecked();
  await expect(strip.getByRole('switch', { name: 'Work', exact: true })).not.toBeChecked();
  await choose(page, 'Buildbox');
  await expect(strip.getByRole('switch', { name: 'Work', exact: true })).toBeChecked();
  await page.reload();
  await expect(picker).toHaveText('This device');
});

for (const [state, why, link] of [
  ['offline', 'Buildbox is offline, so its Dispatcher takes no change now. Start Istaryo on Buildbox and check its connection.', false],
  ['refused', "Buildbox doesn't let this device control its Dispatcher. On Buildbox, open Devices.", false],
  ['paused', 'The pairing with Buildbox is paused. Resume it on the Devices page.', true],
] as const) {
  test(`a paired device whose Dispatcher is ${state} shows its last roles, takes no change and says what to do`, async ({ page }) => {
    const { strip, changes } = await dispatchers(page, [paired({ state, why, roles: ['mend', 'land'], mend_decides: true, keep: true })]);
    await choose(page, 'Buildbox');
    const pills = strip.getByRole('group', { name: 'Roles on Buildbox' });
    await expect(pills.getByRole('button', { name: 'Land' })).toHaveAttribute('aria-pressed', 'true');
    for (const pill of await pills.getByRole('button').all()) await expect(pill).toBeDisabled();
    await expect(strip).toContainText(why);
    await expect(strip.getByText('Last known')).toBeVisible();
    await strip.getByRole('button', { name: 'More' }).click();
    await expect(strip).toContainText(why);
    await expect(strip.getByRole('link', { name: 'Open Devices' })).toHaveCount(link ? 1 : 0);
    await expect(strip.getByRole('switch', { name: 'Mend', exact: true })).toBeChecked();
    await expect(strip.getByRole('switch', { name: 'Keep to Buildbox', exact: true })).toBeChecked();
    for (const control of await strip.getByRole('switch').all()) await expect(control).toBeDisabled();
    await expect(strip.getByRole('region', { name: 'Limits of Buildbox' })).toHaveCount(0);  // only the device itself knows them
    expect(changes.asked).toEqual([]);
    expect(changes.remote).toEqual([]);
  });
}

test('a change the other device refuses is told with its reason, and the switch shows what it is there', async ({ page }) => {
  const { strip } = await dispatchers(page, [paired()], { answer: (route, change) => change
    ? route.fulfill({ status: 409, json: { error: 'The change could not be made, and nothing was changed: database is locked' } }) : undefined });
  await choose(page, 'Buildbox');
  const review = strip.getByRole('group', { name: 'Roles on Buildbox' }).getByRole('button', { name: 'Review' });
  await review.click();
  await expect(page.getByText('Not changed on Buildbox')).toBeVisible();
  await expect(page.getByText('nothing was changed: database is locked')).toBeVisible();
  await expect(review).toHaveAttribute('aria-pressed', 'false');
  await expect(review).toBeEnabled();
});

test('no answer to a change says it may have been made, and the device is asked what it is now', async ({ page }) => {
  const there = elsewhere();
  let answers = () => {};
  const { strip, changes } = await dispatchers(page, [paired()], { there, answer: (route, change) => {
    // Its next answer waits until the test lets it through.
    if (!change) return changes.remote.length ? new Promise<void>(done => { answers = done; }).then(() => route.fulfill({ json: there })) : undefined;
    there.roles = change.roles!;  // made there, and only the answer was lost
    return route.fulfill({ status: 504, json: { unanswered: true, error: 'Buildbox did not answer, so the change may or may not have been made there.' } });
  } });
  await choose(page, 'Buildbox');
  const review = strip.getByRole('group', { name: 'Roles on Buildbox' }).getByRole('button', { name: 'Review' });
  await expect(review).toBeEnabled();
  const asked = changes.asked.length;
  await review.click();
  await expect(page.getByText('No answer from Buildbox')).toBeVisible();
  await expect(page.getByText('may or may not have been made')).toBeVisible();
  await expect(strip).toContainText('Asking Buildbox what it is now');
  await expect(review).toBeDisabled();
  await expect.poll(() => changes.asked.length).toBeGreaterThan(asked);
  answers();
  await expect(review).toHaveAttribute('aria-pressed', 'true');
  await expect(review).toBeEnabled();
});

test('a device that never answers keeps its controls closed until it is asked again', async ({ page }) => {
  let silent = true;
  const { strip } = await dispatchers(page, [paired({ roles: ['work', 'land'] })], { answer: (route) => silent
    ? route.fulfill({ status: 504, json: { unanswered: true, error: 'Buildbox did not answer.' } }) : undefined });
  await choose(page, 'Buildbox');
  const pills = strip.getByRole('group', { name: 'Roles on Buildbox' });
  await expect(strip).toContainText('Buildbox did not answer.');
  await expect(strip.getByText('Last known')).toBeVisible();
  await expect(pills.getByRole('button', { name: 'Land' })).toHaveAttribute('aria-pressed', 'true');
  await expect(pills.getByRole('button', { name: 'Land' })).toBeDisabled();
  silent = false;
  await strip.getByRole('button', { name: 'Ask again' }).click();
  await expect(pills.getByRole('button', { name: 'Land' })).toBeEnabled();
  await expect(pills.getByRole('button', { name: 'Land' })).toHaveAttribute('aria-pressed', 'false');
  await expect(strip.getByText('Last known')).toHaveCount(0);
});

test('a device that goes offline while it is shown keeps its last answer, closed', async ({ page }) => {
  const { strip, here } = await dispatchers(page, [paired({ roles: [] })], { there: elsewhere({ roles: ['land'], role_clients: { land: 'codex' } }) });
  await choose(page, 'Buildbox');
  await strip.getByRole('button', { name: 'More' }).click();
  await expect(strip.getByRole('switch', { name: 'Land', exact: true })).toBeChecked();
  here.paired = [paired({ roles: [], state: 'offline', why: 'Buildbox is offline.' })];
  await expect(strip).toContainText('Buildbox is offline.', { timeout: 15_000 });
  await expect(strip.getByText('Last known')).toBeVisible();
  await expect(strip.getByRole('switch', { name: 'Land', exact: true })).toBeChecked();
  await expect(strip.getByRole('switch', { name: 'Land', exact: true })).toBeDisabled();
  await expect(strip.getByRole('combobox', { name: 'Client for Land' })).toHaveText('Codex CLI');
  await expect(strip.getByLabel('Sessions a day')).toHaveValue('20');
  await expect(strip.getByLabel('Sessions a day')).toBeDisabled();
});

test('a device with Board work off says so, and only its limits and Keep to can change', async ({ page }) => {
  const { strip } = await dispatchers(page, [paired({ roles: [] })], { there: elsewhere({ board: false, roles: [], running: 0 }) });
  await choose(page, 'Buildbox');
  await strip.getByRole('button', { name: 'More' }).click();
  await expect(strip).toContainText('Board work is off on Buildbox');
  await expect(strip.getByRole('switch', { name: 'Work', exact: true })).toBeDisabled();
  await expect(strip.getByRole('switch', { name: 'Keep to Buildbox', exact: true })).toBeEnabled();
  await expect(strip.getByLabel('Sessions at once')).toBeEnabled();
});

test('the chosen device stays through an answer without the paired devices, and gives way once it is unpaired', async ({ page }) => {
  const { strip, here } = await dispatchers(page, [paired(), paired({ fingerprint: 'bbbbbbbb', name: 'Attic' })]);
  const picker = strip.getByRole('combobox', { name: 'Dispatcher of' });
  await choose(page, 'Buildbox');
  await expect(strip.getByRole('group', { name: 'Roles on Buildbox' })).toBeVisible();
  here.paired = undefined;
  here.limits.today = 13;
  await page.waitForResponse(answer => answer.url().endsWith('/api/tasks/dispatch') && answer.request().method() === 'GET');
  await page.waitForResponse(answer => answer.url().endsWith('/api/tasks/dispatch') && answer.request().method() === 'GET');
  await expect(picker).toHaveText('Buildbox');
  await expect(strip.getByRole('group', { name: 'Roles on Buildbox' })).toBeVisible();
  here.paired = [paired({ fingerprint: 'bbbbbbbb', name: 'Attic' })];
  await expect(picker).toHaveText('This device', { timeout: 15_000 });
  await expect(strip.getByRole('group', { name: 'Roles on this device' })).toBeVisible();
});

test('on a phone, in simple mode, the device\'s name stays beside its controls and nothing sticks out', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const { strip } = await dispatchers(page, [paired({ name: 'A build machine with quite a long name' })], { ui: { mode: 'simple', tutorials: false } });
  await choose(page, 'A build machine');
  const picker = strip.getByRole('combobox', { name: 'Dispatcher of' });
  await expect(picker).toBeVisible();
  await strip.getByRole('button', { name: 'More' }).click();
  await expect(picker).toBeVisible();
  await expect(strip.getByRole('heading', { name: 'What A build machine with quite a long name does' })).toBeVisible();
  await expect(strip.getByRole('button', { name: 'Save limits on A build machine with quite a long name' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test('the switch that lets a device in is set for one workspace, and says what it changes on the whole device', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  const peer = { id: 'p1', peer: { hostname: 'Laptop', fingerprint: 'cccccccc', os: 'linux', user: 'user' }, workspace: 'default',
    remote_workspace: 'default', relay: 'wss://relay.example', direction: 'both', enabled: true, state: 'active', created_at: 1, last_seen: 1,
    last_sync: null, last_error: '', lets_peer_dispatch: false };
  const asked: unknown[] = [];
  await page.route('**/api/sync/peers', route => route.fulfill({ json: { peers: [peer] } }));
  await page.route('**/api/sync/peers/p1', route => {
    const body = route.request().postDataJSON();
    asked.push(body);
    peer.lets_peer_dispatch = body.enabled;
    return route.fulfill({ json: { peers: [peer] } });
  });
  await page.goto('/sync/');
  await page.getByRole('button', { name: 'What Laptop may do here' }).click();
  const control = page.getByRole('switch', { name: 'Let Laptop control this Dispatcher · default', exact: true });
  await expect(control).not.toBeChecked();
  await expect(control).toHaveAccessibleDescription(/roles in that workspace.*starts agents here.*limits, which hold for this whole device in every workspace/);
  await control.click();
  await expect(control).toBeChecked();
  expect(asked).toEqual([{ action: 'lets_peer_dispatch', enabled: true }]);
});
