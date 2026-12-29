import { test, expect, type Page, type Route } from '@playwright/test';
import { base } from './ui-fixtures';

// New session on a linked device, from its section on Live (ADR 0698): what may be started is that device's, one that does
// not let this device start sessions says why instead, and a start without an answer is never taken for one that failed.

const now = Date.now() / 1000;
const WHY = "attic doesn't let this device start sessions there. On attic, open Devices, then What desk may do here, "
  + 'and turn on Let desk start sessions here. If it has no such switch, update Istaryo there.';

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
      { client: 'grok', label: 'Grok', modes: ['agent'], available: false, reason: 'Grok was not found' },
    ],
  },
  ideas: { dir: '~/istaryo-ideas', place: '' }, max: 4, running: 1,
};

const device = (over: Record<string, unknown> = {}) => ({
  fingerprint: 'bbbbbbbb', name: 'buildbox', online: true, since: now - 3600, seen_at: now - 1, report_at: now - 2,
  answer_workspaces: ['team'], start: { state: 'ready', why: null, keys: true }, agents: [],
  counts: { needs_answer: 0, waiting: 0, working: 0, idle: 0 }, truncated: 0, error: null, ...over,
});
const started = {
  id: 'n1', board_session: null, name: null, client: 'claude-code-hosted', hosted: true, client_version: null, model: null,
  directory: '/srv/harbor', project: 'harbor', workspace: 'team', pid: null, started_at: now, last_seen: now, state: 'working',
  activity: { kind: 'thinking', label: 'Working', detail: '', since: now, long: false }, title: 'Dark mode',
  task: null, dispatched: null, actions: [], transcript: true, last_call_at: null, tokens: null, messages: [], prompts: [],
};
/** What the form sends when it is filled in as below. */
const request = { workspace: 'team', project: 'harbor', idea: '', client: 'claude-code', model: '', mode: 'plan', text: 'Add a dark mode' };

type Sent = { request: unknown; key: string };
type Answer = (route: Route) => Promise<void> | void;
const says = (status: number, json: unknown): Answer => (route) => route.fulfill({ status, json });
const session = says(200, { session: { id: 'n1', state: 'starting' } });
const unanswered = says(504, { error: 'buildbox did not answer, so the session may have started there.', unanswered: true });

/** Live with these linked devices; what was started on buildbox, each answered with the next of `answers`. */
async function live(page: Page, devices: unknown[], answers: Answer[] = [session]) {
  await base(page, { mode: 'advanced', tutorials: false });
  const data = { now, device: 'device-a', agents: [], others: [], counts: { working: 0, waiting: 0, idle: 0, others: 0 }, today: [], devices };
  const sent: Sent[] = [];
  let asked = 0;
  await page.route('**/api/agents/live', (route) => route.fulfill({ json: data }));
  // Nothing of this device's own projects or clients belongs in the form.
  await page.route('**/api/agents/hosted/options**', (route) => route.abort());
  await page.route('**/api/agents/remote/bbbbbbbb/start-options', (route) => {
    asked += 1;
    expect(route.request().headers()['x-imprint-dashboard']).toBe('test-dashboard-secret');
    return route.fulfill({ json: offered });
  });
  await page.route('**/api/agents/remote/bbbbbbbb/start', (route) => {
    expect(route.request().headers()['x-imprint-dashboard']).toBe('test-dashboard-secret');
    sent.push(route.request().postDataJSON());
    return answers[Math.min(sent.length, answers.length) - 1](route);
  });
  await page.route('**/api/agents/remote/bbbbbbbb/*/conversation**', (route) => route.fulfill({ json: {
    client: 'claude', entries: [], start: 0, next: 0, size: 0, more_before: false, messages: [], transcript: true } }));
  await page.goto('/agents/#live');
  return { data, sent, asked: () => asked };
}

const dialog = (page: Page) => page.getByRole('dialog', { name: 'New session on buildbox' });
const open = (page: Page) => page.getByRole('button', { name: 'New session on buildbox' }).click();

/** Opens the form and fills it in as `request`. */
async function fill(page: Page) {
  await open(page);
  const form = dialog(page);
  await form.getByLabel('Agent', { exact: true }).click();
  await page.getByRole('listbox').getByRole('option', { name: 'Claude Code' }).click();
  await form.getByRole('button', { name: 'Plan' }).click();
  await form.getByLabel('First message').fill('Add a dark mode');
  return form;
}

for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
  test.describe(`at ${viewport.width} px`, () => {
    test.use({ viewport });

    test('a device that lets this one start sessions offers its own projects and agents, and the session opens here', async ({ page }) => {
      const { data, sent, asked } = await live(page, [device()]);
      const box = page.getByRole('region', { name: 'On buildbox, 0 agents' });
      await expect(box.getByRole('button', { name: 'New session' })).toBeVisible();
      expect(asked()).toBe(0);  // not before the person asks
      await open(page);
      const form = dialog(page);
      // First the workspace where this device may answer what it starts, and what buildbox has there.
      await expect(form.getByLabel('Workspace')).toHaveText('team');
      await expect(form.getByLabel('Project', { exact: true })).toHaveText('harbor');
      await form.getByLabel('Project', { exact: true }).click();
      await expect(page.getByRole('option', { name: 'atlas Ubuntu is not running' })).toBeDisabled();
      await page.keyboard.press('Escape');
      await form.getByLabel('Agent', { exact: true }).click();
      await expect(page.getByRole('listbox').getByRole('option')).toHaveText(['Cursor CLI', 'Claude Code']);
      await page.getByRole('option', { name: 'Claude Code' }).click();
      await expect(form.getByRole('group', { name: 'Mode' }).getByRole('button')).toHaveText(['Agent', 'Plan']);
      await form.getByRole('button', { name: 'Plan' }).click();
      await expect(form.getByText('1 of 4 hosted sessions run on buildbox. It starts with remote control on.')).toBeVisible();
      await expect(form.getByTestId('start-note')).toHaveText('Write the first message.');
      await expect(form.getByRole('button', { name: 'Start' })).toBeDisabled();
      await form.getByLabel('First message').fill('Add a dark mode');
      // The dialog fits the window, its buttons in reach.
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      await form.getByRole('button', { name: 'Start' }).click();

      await expect.poll(() => sent).toEqual([{ request, key: expect.stringMatching(/^[0-9a-f]{32}$/) }]);
      await expect(form.getByRole('button', { name: 'Start' })).toHaveCount(0);
      // The panel looks for it until buildbox reports it, then shows its conversation.
      await expect(page.getByRole('dialog').getByRole('status'))
        .toHaveText('Looking for the session. It shows here once buildbox reports it, in a few seconds.');
      data.devices = [device({ agents: [started] })];
      const panel = page.getByRole('dialog', { name: 'Claude Code' });
      await expect(panel).toContainText("Read from Istaryo's session record on buildbox", { timeout: 10_000 });
      await expect(panel.getByRole('textbox')).toBeEnabled();
      // Once seen, it closes as any other panel does when its session ends.
      data.devices = [device()];
      await expect(panel).toHaveCount(0, { timeout: 10_000 });
    });

    test('a device that does not allow it, or is asleep, says so and offers no form; a phone says nothing', async ({ page }) => {
      await live(page, [
        device({ fingerprint: 'a', name: 'attic', start: { state: 'refused', why: WHY, keys: true } }),
        device({ fingerprint: 'c', name: 'cellar', online: false, report_at: null, start: { state: 'offline', why: 'cellar is offline.', keys: false } }),
        device({ fingerprint: 'p', name: 'pocket', start: null }),
        device({ fingerprint: 'q', name: 'tablet', online: false, report_at: null, start: null }),
      ]);
      await expect(page.getByRole('region', { name: 'On attic, 0 agents' }).getByTestId('start-refused')).toHaveText(WHY);
      const offline = page.getByRole('list', { name: 'Linked devices offline' });
      await expect(offline.getByRole('listitem').first()).toContainText('its agents show here once it is back. Open Istaryo there to start a session on it.');
      await expect(offline.getByRole('listitem').last()).toHaveText(/^tablet is offline .* once it is back\.$/);
      await expect(page.getByTestId('start-refused')).toHaveCount(1);
      await expect(page.getByRole('button', { name: /^New session on/ })).toHaveCount(0);
    });
  });
}

test('a start without an answer may have gone through: it is asked about again under its key, never started twice', async ({ page }) => {
  const { data, sent } = await live(page, [device()], [unanswered, unanswered, session]);
  const form = await fill(page);
  await form.getByRole('button', { name: 'Start' }).click();
  const lost = form.getByTestId('start-lost');
  await expect(lost).toContainText('buildbox did not answer, so the session may have started there. Look for it under buildbox on Live first.');
  await expect(lost).toContainText('Ask again asks about this same start and never starts a second one.');
  await expect(form.getByText('Not started')).toHaveCount(0);
  // What was asked for stays as it was, and Start is gone, also after a look at Live.
  await expect(form.getByLabel('First message')).toBeDisabled();
  await expect(form.getByRole('button', { name: 'Start', exact: true })).toHaveCount(0);
  await form.getByRole('button', { name: 'Close' }).first().click();
  await expect(form).toHaveCount(0);
  await open(page);
  await expect(lost).toBeVisible();
  // While buildbox is away there is nobody to ask.
  data.devices = [device({ online: false, report_at: null, answer_workspaces: [], start: { state: 'offline', why: 'buildbox is offline. Open Istaryo there to start a session on it.', keys: false } })];
  await expect(form.getByTestId('start-reason')).toContainText('buildbox is offline', { timeout: 10_000 });
  await expect(lost).toContainText('Ask again asks about this same start and never starts a second one.');
  await expect(form.getByRole('button', { name: 'Ask again' })).toBeDisabled();
  await expect(form.getByTestId('start-answers')).toHaveCount(0);
  data.devices = [device()];
  await expect(form.getByRole('button', { name: 'Ask again' })).toBeEnabled({ timeout: 10_000 });
  await form.getByRole('button', { name: 'Ask again' }).click();
  await expect.poll(() => sent.length).toBe(2);
  await expect(lost).toBeVisible();
  await form.getByRole('button', { name: 'Ask again' }).click();
  await expect(page.getByRole('dialog').getByRole('status')).toContainText('Looking for the session.');
  expect(sent).toEqual([sent[0], sent[0], sent[0]]);
  expect(sent[0].request).toEqual(request);
});

test('asked again, a device that never got the start says why, and the form can be used again', async ({ page }) => {
  const { sent } = await live(page, [device()], [
    (route) => route.abort(),  // this dashboard went away as the start was on its way
    says(503, { error: 'buildbox is offline. Open Istaryo there to start a session on it.', state: 'offline' }),
    says(409, { error: '4 hosted sessions run already' })]);
  const form = await fill(page);
  await form.getByRole('button', { name: 'Start' }).click();
  await expect(form.getByTestId('start-lost')).toContainText('This dashboard did not answer, so the session may have started on buildbox.');
  await form.getByRole('button', { name: 'Ask again' }).click();
  // Nobody could be asked, so what became of the start is still not known.
  await expect(form.getByText('buildbox is offline. Open Istaryo there to start a session on it.')).toBeVisible();
  await expect(form.getByText('Not started')).toHaveCount(0);
  await expect(form.getByTestId('start-lost')).toBeVisible();
  await form.getByRole('button', { name: 'Ask again' }).click();
  await expect(form.getByText('Not started: 4 hosted sessions run already')).toBeVisible();
  await expect(form.getByTestId('start-lost')).toHaveCount(0);
  await expect(form.getByLabel('First message')).toHaveValue('Add a dark mode');
  await form.getByRole('button', { name: 'Start' }).click();
  await expect.poll(() => sent.length).toBe(4);
  expect(sent[2].key).toBe(sent[0].key);
  expect(sent[3].key).not.toBe(sent[0].key);
});

test('an earlier release cannot be asked again, so another start is the person\'s own choice', async ({ page }) => {
  const { sent } = await live(page, [device({ start: { state: 'ready', why: null, keys: false } })], [unanswered, session]);
  const form = await fill(page);
  await form.getByRole('button', { name: 'Start' }).click();
  await expect(form.getByTestId('start-lost')).toContainText('Start another may start a second one.');
  await expect(form.getByRole('button', { name: 'Ask again' })).toHaveCount(0);
  await form.getByRole('button', { name: 'Start another' }).click();
  await expect(form.getByLabel('First message')).toHaveValue('Add a dark mode');
  await form.getByRole('button', { name: 'Start', exact: true }).click();
  await expect.poll(() => sent.length).toBe(2);
  expect(sent[1].key).not.toBe(sent[0].key);
});

test('a start goes on while its form is closed, and says how it ended', async ({ page }) => {
  let answer = () => {};
  const waiting = new Promise<void>((resolve) => { answer = resolve; });
  const { data, sent } = await live(page, [device()], [async (route) => { await waiting; await session(route); }]);
  const form = await fill(page);
  await form.getByRole('button', { name: 'Start' }).click();
  await expect(form.getByTestId('start-note')).toHaveText('Starting on buildbox… This can take up to 90 seconds. You can close this meanwhile.');
  await form.getByRole('button', { name: 'Close' }).first().click();
  await expect(form).toHaveCount(0);
  await open(page);  // a second press has nothing to press
  await expect(form.getByRole('button', { name: 'Start' })).toBeDisabled();
  await form.getByRole('button', { name: 'Close' }).first().click();
  data.devices = [device({ agents: [started] })];
  answer();
  const toast = page.getByRole('listitem').filter({ hasText: 'Started on buildbox' });
  await toast.getByRole('button', { name: 'Open' }).click();
  await expect(page.getByRole('dialog', { name: 'Claude Code' })).toBeVisible();
  expect(sent).toHaveLength(1);
});

test('a session its device never reports is said to have ended there, not looked for without end', async ({ page }) => {
  await page.clock.install();
  await live(page, [device()]);
  const form = await fill(page);
  await form.getByRole('button', { name: 'Start' }).click();
  const status = page.getByRole('dialog').getByRole('status');
  await expect(status).toContainText('Looking for the session.');
  await page.clock.runFor(31_000);
  await expect(status).toHaveText('buildbox has not reported the session. It may have ended: look in History on buildbox.');
});

test('what the device offers is asked for again after it did not say, and it names the switch a workspace lacks', async ({ page }) => {
  await live(page, [device()]);
  let failing = true;
  await page.route('**/api/agents/remote/bbbbbbbb/start-options', (route) => failing
    ? route.fulfill({ status: 504, json: { error: 'buildbox did not answer.', unanswered: true } }) : route.fulfill({ json: offered }));
  await open(page);
  const form = dialog(page);
  await expect(form.getByText('buildbox did not answer.')).toBeVisible();
  await expect(form.getByRole('button', { name: 'Start' })).toBeDisabled();
  failing = false;
  await form.getByRole('button', { name: 'Try again' }).click();
  await expect(form.getByLabel('Workspace')).toHaveText('team');
  await expect(form.getByTestId('start-answers')).toHaveCount(0);
  await form.getByLabel('Workspace').click();
  await page.getByRole('option', { name: 'lab' }).click();
  await expect(form.getByTestId('start-answers')).toContainText("buildbox doesn't let this device answer its agents in lab");
  // No project there: a new idea, which is its own first message.
  await form.getByText('A new idea', { exact: true }).click();
  await expect(form.getByTestId('start-note')).toHaveText('Write the idea.');
  await form.getByLabel('The idea').fill('Plant watering app');
  await expect(form.getByRole('button', { name: 'Start' })).toBeEnabled();
});
