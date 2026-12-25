import { expect, test, type Page } from '@playwright/test';
import { native } from './satellite-fixtures';

// New session on a paired device from the phone and tablet app (T-z9w5j, ADR
// 0542): one start sheet from Home's device cards, the sidebar and a session's
// header. Its options come from the device that would run the session, a
// device without "Let this device start sessions here" says why, the start
// goes only through Android's native confirmation, and the started session
// opens in the session view.
const TABLET = { width: 1500, height: 900 };
const PHONE = { width: 412, height: 915 };
const now = Math.floor(Date.now() / 1000);

const running = {
  id: 'a1', client: 'codex', name: 'Cy', project: 'atlas', workspace: 'team', state: 'working', title: 'Docs pass',
  started_at: now - 600, last_seen: now - 5, task: null, dispatched: null, prompts: [],
  activity: { kind: 'thinking', label: 'Working', detail: '', since: now - 5, long: false },
};
const started = {
  id: 'n1', client: 'claude-code-hosted', hosted: true, name: null, project: 'harbor', workspace: 'team', state: 'working',
  title: 'Dark mode', directory: '/home/dev/harbor', model: null, started_at: now, last_seen: now, task: null, dispatched: null,
  prompts: [], activity: { kind: 'thinking', label: 'Working', detail: '', since: now, long: false },
};
const offered = {
  workspaces: ['lab', 'team'],
  projects: [
    { workspace: 'team', project: 'harbor', place: '', available: true, reason: null },
    { workspace: 'team', project: 'atlas', place: 'Ubuntu', available: false, reason: 'Ubuntu is not running' },
  ],
  clients: {
    '': [
      { client: 'cursor', label: 'Cursor CLI', modes: ['agent', 'plan', 'ask'], available: true, reason: null },
      { client: 'claude-code', label: 'Claude Code', modes: ['agent', 'plan'], available: true, reason: null },
      { client: 'grok', label: 'Grok', modes: ['agent', 'plan', 'ask'], available: false, reason: 'Grok was not found' },
    ],
    Ubuntu: [{ client: 'cursor', label: 'Cursor CLI', modes: ['agent', 'plan', 'ask'], available: true, reason: null }],
  },
  ideas: { dir: '~/istaryo-ideas', place: '' },
  max: 4, running: 1,
};

const workstation = (agents: unknown[]) => ({ name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'],
  start_workspaces: ['lab', 'team'], report: { agents } });

type Reply = unknown | ((body: Record<string, unknown>) => unknown);
/** A route's answer with a status other than 200. */
const failing = (status: number, error: string) => ({ __status: status, error });

async function open(page: Page, viewport: { width: number; height: number }, extra: Record<string, Reply> = {}) {
  await page.setViewportSize(viewport);
  const asked: Record<string, unknown>[] = [];
  const writes: unknown[] = [];
  const data: Record<string, Reply> = {
    status: { pairs: [{ name: 'Workstation', workspace: 'team', last: now - 60, error: '', active: false },
      { name: 'MacBook', workspace: 'home', last: now - 120, error: '', active: false },
      { name: 'Old box', workspace: 'team', last: null, error: '', active: false }], pairing: {}, push: null },
    live: [workstation([running]),
      { name: 'MacBook', fingerprint: 'mb', online: true, answer_workspaces: [], start_workspaces: [], report: { agents: [] } },
      { name: 'Old box', fingerprint: 'ob', online: false, answer_workspaces: [], start_workspaces: [] }],
    'start-options': offered,
    history: [], needs: [], board: [],
    conversation: { client: 'claude', entries: [], start: 0, next: 0, size: 0, more_before: false, messages: [], transcript: true },
    ...extra,
  };
  await page.route('**/api/**', async route => {
    const req = route.request();
    const name = new URL(req.url()).pathname.split('/').pop()!;
    expect(req.headers()['x-imprint-dashboard']).toBe('unlock');
    const body = req.postDataJSON() ?? {};
    if (name === 'start-options') asked.push(body);
    if (req.url().includes('/change/')) writes.push([name, body]);
    const value = data[name];
    const answer = (typeof value === 'function' ? value(body) : value) ?? {};
    if (answer && typeof answer === 'object' && '__status' in answer) {
      const { __status, ...json } = answer as { __status: number };
      return route.fulfill({ status: __status, json });
    }
    await route.fulfill({ json: answer });
  });
  await page.goto('about:blank');
  await page.goto('/satellite/#dashboard=unlock');
  // Home is titled in its page header from 768 px, and Ranyar in the top bar on a phone (ADR 0559).
  await expect(page.getByRole('heading', { name: viewport.width >= 768 ? 'Home' : 'Ranyar', level: 1 })).toBeVisible();
  return { asked, writes, data };
}

const card = (page: Page, name: string) => page.getByRole('region', { name: 'Your devices' }).getByRole('article')
  .filter({ has: page.getByRole('heading', { name }) });
const sheet = (page: Page) => page.getByRole('dialog', { name: 'New session' });
/** The options of the open searchable picker, which opens over the sheet. */
const options = (page: Page) => page.getByRole('listbox').getByRole('option');
/** Opens the sheet's picker labelled `label` and chooses the option named `name`. */
async function choose(page: Page, label: string, name: string | RegExp) {
  await sheet(page).getByLabel(label, { exact: true }).click();
  await options(page).filter({ hasText: name }).click();
}

test.describe('on a landscape tablet', () => {
  test.use({ viewport: TABLET, hasTouch: true });

  test('a device card opens the sheet on that device with what it can start, and the start opens the new session', async ({ page }) => {
    const { asked, data, writes } = await open(page, TABLET);
    const payloads = native(page, () => ({ session: { id: 'n1', state: 'starting' } }));
    await card(page, 'Workstation').getByRole('button', { name: 'New session' }).click();
    const form = sheet(page);
    await expect(form.getByLabel('Device')).toHaveText('Workstation');
    // Asked of that device, over the live link, with no confirmation.
    await expect.poll(() => asked).toEqual([{ fingerprint: 'ws' }]);
    // The workspace where this device may answer what it starts comes first.
    await expect(form.getByLabel('Workspace')).toHaveText('team');
    await expect(form.getByRole('radio', { name: 'A project' })).toBeChecked();
    await expect(form.getByLabel('Project', { exact: true })).toHaveText('harbor');
    await form.getByLabel('Project', { exact: true }).click();
    await expect(page.getByRole('option', { name: 'atlas Ubuntu is not running' })).toBeDisabled();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('listbox')).toHaveCount(0);
    // Only the clients installed there.
    await form.getByLabel('Client').click();
    await expect(options(page)).toHaveText(['Cursor CLI', 'Claude Code']);
    await options(page).filter({ hasText: 'Claude Code' }).click();
    await expect(form.getByLabel('Client')).toHaveText('Claude Code');
    await expect(form.getByLabel('Mode').getByRole('option')).toHaveText(['Its default', 'Agent', 'Plan']);
    await form.getByLabel('Mode').selectOption('plan');
    await expect(form.getByText('1 of 4 hosted sessions run on Workstation.')).toBeVisible();
    await expect(form.getByTestId('start-note')).toHaveText('Write the first prompt.');
    await expect(form.getByRole('button', { name: 'Start' })).toBeDisabled();
    await form.getByLabel('First prompt').fill('Add a dark mode');
    await expect(form.getByTestId('start-note')).toHaveText('Android asks you to confirm the start.');
    await form.getByRole('button', { name: 'Start' }).click();

    await expect.poll(() => payloads).toEqual([{ op: 'start', fingerprint: 'ws', body: { request: {
      workspace: 'team', project: 'harbor', idea: '', client: 'claude-code', model: '', mode: 'plan', text: 'Add a dark mode',
    } } }]);
    await expect(form).toHaveCount(0);
    await expect(page.getByText('Started on Workstation')).toBeVisible();
    // The session view looks for it until Workstation's next report names it, then opens it.
    await expect(page.getByRole('status').filter({ hasText: 'Looking for the session' }))
      .toHaveText('Looking for the session. It shows here once Workstation reports it, in a few seconds.');
    data.live = [workstation([running, started])];
    await expect(page.getByRole('heading', { name: 'Dark mode', level: 1 })).toBeVisible({ timeout: 8000 });
    await expect(page.getByRole('log', { name: /^Conversation with/ })).toBeVisible();
    await expect(page.getByRole('textbox', { name: /^Message to/ })).toBeEnabled();
    // Nothing reached the host's HTTP change routes: the start is native-only.
    expect(writes).toEqual([]);
  });

  test('while the device takes its time to start, the sheet says so and the page still answers taps', async ({ page }) => {
    await open(page, TABLET);
    let started: (answer: unknown) => void = () => {};
    const payloads = native(page, () => new Promise(done => { started = done; }));
    const begin = async () => {
      await card(page, 'Workstation').getByRole('button', { name: 'New session' }).click();
      await sheet(page).getByLabel('First prompt').fill('Add a dark mode');
      await sheet(page).getByRole('button', { name: 'Start' }).click();
      await expect(sheet(page).getByTestId('start-note')).toHaveText(
        'Starting on Workstation… This can take up to 90 seconds. You can close this meanwhile.');
      await expect(sheet(page).getByRole('button', { name: 'Starting…' })).toBeDisabled();
    };
    await begin();
    // The sheet still answers taps, and a refusal that comes late shows in it.
    await sheet(page).getByText('A new idea', { exact: true }).click();
    await expect(sheet(page).getByRole('radio', { name: 'A new idea' })).toBeChecked();
    started({ error: 'Workstation did not respond.' });
    await expect(sheet(page).getByRole('alert')).toHaveText('Not started: Workstation did not respond.');
    await sheet(page).getByRole('button', { name: 'Close' }).click();
    await begin();
    // Closed while it starts: the page stays where the person went, and the session is one tap away.
    await sheet(page).getByRole('button', { name: 'Close' }).click();
    await expect(sheet(page)).toHaveCount(0);
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await expect(page.getByRole('heading', { name: 'Agents', level: 1 })).toBeVisible();
    started({ session: { id: 'n1', state: 'starting' } });
    await expect(page.getByText('Started on Workstation')).toBeVisible();
    await expect(page.getByText('Looking for the session.')).toHaveCount(0);
    await page.getByRole('button', { name: 'Open', exact: true }).click();
    await expect(page.getByText('Looking for the session.')).toBeVisible();
    expect(payloads).toHaveLength(2);
  });

  test('Escape closes only the open picker, also before its search box has focus, and leaves the sheet open', async ({ page }) => {
    await open(page, TABLET);
    await card(page, 'Workstation').getByRole('button', { name: 'New session' }).click();
    const form = sheet(page);
    const project = form.getByLabel('Project', { exact: true });
    await expect(project).toHaveText('harbor');
    await project.click();
    await expect(page.getByRole('listbox')).toBeVisible();
    // A busy device may take the key before focus reaches the search box: the trigger still has it.
    await page.locator('button[role="combobox"][aria-expanded="true"]').evaluate(el => (el as HTMLElement).focus());
    await page.keyboard.press('Escape');
    await expect(page.getByRole('listbox')).toHaveCount(0);
    await expect(form).toBeVisible();
    await expect(form.getByLabel('Client')).toBeVisible();
    // With the search box focused, as usual, the same.
    await project.click();
    await expect(page.getByRole('combobox', { name: 'Find a project' })).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('listbox')).toHaveCount(0);
    await expect(form).toBeVisible();
  });

  test('the sidebar offers every device, and one without the grant or offline says why and asks it nothing', async ({ page }) => {
    const { asked } = await open(page, TABLET);
    const payloads = native(page, () => ({}));
    await page.getByRole('complementary').getByRole('button', { name: 'New session on a device' }).click();
    const form = sheet(page);
    // The first device that lets this one start sessions.
    await expect(form.getByLabel('Device')).toHaveText('Workstation');
    await expect.poll(() => asked.length).toBe(1);
    await form.getByLabel('Device').click();
    await expect(options(page)).toHaveText(['Workstation', 'MacBook not allowed', 'Old box offline']);
    await options(page).filter({ hasText: 'MacBook' }).click();
    await expect(form.getByTestId('start-reason')).toHaveText(
      "MacBook doesn't let this device start sessions. On MacBook, turn on Let this device start sessions here in Devices and sync.");
    await expect(form.getByRole('button', { name: 'Start' })).toBeDisabled();
    await expect(form.getByLabel('Project', { exact: true })).toHaveCount(0);
    await choose(page, 'Device', 'Old box');
    await expect(form.getByTestId('start-reason')).toHaveText('Old box is not reachable. Open Istaryo there to start sessions from here.');
    await expect(form.getByRole('button', { name: 'Start' })).toBeDisabled();
    await page.waitForTimeout(300);
    expect(asked).toEqual([{ fingerprint: 'ws' }]);
    expect(payloads).toEqual([]);
  });

  test('the sheet opens on the default device while it allows starts, and on a card\'s own device either way (T-kf07j)', async ({ page }) => {
    const pairs = { pairs: [{ name: 'Workstation', workspace: 'team', last: now - 60, error: '', active: false }], pairing: {}, push: null };
    const live = (starts: string[]) => [workstation([running]),
      { name: 'MacBook', fingerprint: 'mb', online: true, answer_workspaces: [], start_workspaces: starts, report: { agents: [] } }];
    const sidebar = page.getByRole('complementary').getByRole('button', { name: 'New session on a device' });
    await open(page, TABLET, { status: { ...pairs, home_device: 'mb' }, live: live(['team']) });
    await sidebar.click();
    await expect(sheet(page).getByLabel('Device')).toHaveText('MacBook');
    await sheet(page).getByRole('button', { name: 'Close' }).click();
    await card(page, 'Workstation').getByRole('button', { name: 'New session' }).click();
    await expect(sheet(page).getByLabel('Device')).toHaveText('Workstation');
    await open(page, TABLET, { status: { ...pairs, home_device: 'mb' }, live: live([]) });
    await sidebar.click();
    await expect(sheet(page).getByLabel('Device')).toHaveText('Workstation');
  });

  test('a session header starts another session on its own device', async ({ page }) => {
    await open(page, TABLET);
    await page.getByRole('complementary').getByRole('region', { name: 'Running', exact: true }).getByText('Docs pass').click();
    await expect(page.getByRole('heading', { name: 'Docs pass', level: 1 })).toBeVisible();
    await page.getByRole('button', { name: 'New session on Workstation' }).click();
    await expect(sheet(page).getByLabel('Device')).toHaveText('Workstation');
    await expect(sheet(page).getByLabel('Project', { exact: true })).toHaveText('harbor');
  });

  test('a device that refuses, cannot be reached or answers nothing usable says so in the sheet', async ({ page }) => {
    const { data } = await open(page, TABLET, {
      'start-options': failing(400, "Workstation doesn't let device-b start sessions here"),
    });
    await card(page, 'Workstation').getByRole('button', { name: 'New session' }).click();
    await expect(sheet(page).getByTestId('start-note')).toHaveText("Workstation doesn't let device-b start sessions here");
    await expect(sheet(page).getByRole('button', { name: 'Start' })).toBeDisabled();
    await page.keyboard.press('Escape');
    data['start-options'] = { offline: true, error: 'Workstation did not answer' };
    await card(page, 'Workstation').getByRole('button', { name: 'New session' }).click();
    await expect(sheet(page).getByTestId('start-note')).toHaveText('Workstation did not answer');
    await page.keyboard.press('Escape');
    data['start-options'] = {};
    await card(page, 'Workstation').getByRole('button', { name: 'New session' }).click();
    await expect(sheet(page).getByTestId('start-note')).toHaveText('That device did not say what it can start.');
  });
});

test.describe('on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('a new idea sends the idea as its first prompt when none is written, and a refused or canceled start keeps the sheet', async ({ page }) => {
    await open(page, PHONE);
    let answer: unknown = { error: "Workstation doesn't let device-b start sessions here" };
    const payloads = native(page, () => answer);
    await card(page, 'Workstation').getByRole('button', { name: 'New session' }).click();
    const form = sheet(page);
    await expect(form.getByLabel('Workspace')).toHaveText('team');
    // In lab, Workstation lets this device start sessions but not answer them: the sheet names that switch.
    await choose(page, 'Workspace', 'lab');
    await expect(form.getByTestId('start-answers')).toContainText("Workstation doesn't let this device answer its agents in lab");
    await expect(form.getByText('Workstation knows no project folder in this workspace: start a new idea.')).toBeVisible();
    await form.getByText('A new idea', { exact: true }).click();
    await expect(form.getByText('A new folder in ~/istaryo-ideas, named by today’s date and the idea, made a git repository.')).toBeVisible();
    await expect(form.getByTestId('start-note')).toHaveText('Write the idea.');
    await form.getByLabel('The idea').fill('Plant watering app');
    await expect(form.getByTestId('start-note')).toHaveText('Android asks you to confirm the start.');
    await form.getByRole('button', { name: 'Start' }).click();
    await expect(form.getByRole('alert')).toHaveText("Not started: Workstation doesn't let device-b start sessions here");
    expect(payloads.at(-1)).toEqual({ op: 'start', fingerprint: 'ws', body: { request: {
      workspace: 'lab', project: '', idea: 'Plant watering app', client: 'cursor', model: '', mode: '', text: 'Plant watering app',
    } } });
    answer = null;  // the person cancels Android's confirmation
    await form.getByRole('button', { name: 'Start' }).click();
    await expect(form.getByRole('alert')).toHaveText('Not started: Confirmation canceled.');
    await expect(form.getByLabel('The idea')).toHaveValue('Plant watering app');
    expect(payloads).toHaveLength(2);
    // Every control in the sheet is a 44 px target.
    const small = await form.locator('button, select, input:not([type=radio]), textarea, label:has(input[type=radio])').evaluateAll(
      found => found.flatMap(element => {
        const box = element.getBoundingClientRect();
        return box.height < 43.5 ? [`${element.tagName} ${element.textContent?.slice(0, 20)} ${box.height}`] : [];
      }));
    expect(small).toEqual([]);
  });
});
