import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { attach, bytes, chips, imageSize, png } from './attachment-fixtures';
import { answerNative, dictation, expectPageFrame, native, phoneBoard, phoneTask, rendersWhileTyping } from './satellite-fixtures';
import { slack } from './slack';

// Agents in the phone and tablet app (T-yqjw8, ADR 0539): the sessions on every
// paired device, each opened as a chat with its permission card, Stop,
// messages with Live's delivery states and a details sheet; Needs you counted
// as the laptop counts it; a notification opening the session at its prompt.
const TABLET = { width: 1500, height: 900 };
const PHONE = { width: 412, height: 915 };
const now = Math.floor(Date.now() / 1000);

const perm = { id: 'perm', kind: 'permission', tool: 'Bash', description: null, preview: 'npm test -- uploads', questions: [],
  suggestions: [], created_at: now - 30, expires_at: null };
const ada = {
  id: 'a1', client: 'claude-code', name: 'Ada', project: 'harbor', workspace: 'team', state: 'needs_answer', title: null,
  directory: '/home/dev/harbor', model: 'claude-opus-5-5', started_at: now - 1800, last_seen: now - 30, question: 'Bash: npm test',
  since: now - 30, activity: { kind: 'asking', label: 'Needs your answer', detail: '', since: now - 30, long: false },
  task: { id: 'T-rate', title: 'Rate limits for uploads', status: 'in_progress', role: 'working' },
  dispatched: { run: 'r1', role: 'work' }, prompts: [perm], tokens: { context: 52000, window: 200000 },
};
const hosted = {
  id: 'h1', client: 'cursor-hosted', hosted: true, name: null, project: 'harbor', workspace: 'team', state: 'working',
  title: 'Schema move', directory: '/home/dev/harbor', model: 'auto', started_at: now - 600, last_seen: now - 5, task: null,
  dispatched: null, prompts: [], activity: { kind: 'thinking', label: 'Working', detail: '', since: now - 5, long: false },
};
const docs = {
  id: 'm1', client: 'codex', name: 'Cy', project: 'atlas', workspace: 'home', state: 'idle', title: 'Docs pass',
  started_at: now - 7200, last_seen: now - 900, task: null, dispatched: null, prompts: [],
  activity: { kind: 'idle', label: 'Idle', detail: '', since: now - 900, long: false },
};

const edit = JSON.stringify({ file_path: 'src/upload.ts', old_string: 'const limit = 0;', new_string: 'const limit = 10;\nconst burst = 20;' });
const trail = {
  client: 'claude', start: 0, next: 900, size: 900, more_before: false, transcript: true, messages: [] as unknown[],
  entries: [
    { kind: 'prompt', id: '10:p', at: now - 1700, text: 'Add rate limiting to the upload endpoint.' },
    { kind: 'reply', id: '20:r', at: now - 1650, text: 'I will add a token bucket in front of the upload handler.' },
    { kind: 'tool', id: '30:e', call: 'e', at: now - 1600, tool: 'Edit', label: 'Editing', detail: 'src/upload.ts', input: edit },
    { kind: 'result', id: '40:e', call: 'e', at: now - 1599, text: 'Updated src/upload.ts' },
    { kind: 'reply', id: '50:r', at: now - 60, text: 'Now I need to run the upload tests.' },
  ],
};

type Data = Record<string, unknown | ((body: Record<string, unknown>) => unknown)>;

/** Between the line under the session's message box and the page's bottom edge. */
const boxGap = (page: Page) => page.getByTestId('message-note').evaluate(el =>
  document.getElementById('satellite-page')!.getBoundingClientRect().bottom - el.getBoundingClientRect().bottom);

/** How many of the toasts showing, once they stop moving, overlap any of `controls` (T-0t41h). */
async function toastsOver(page: Page, ...controls: Locator[]) {
  const boxes = () => page.locator('[data-sonner-toast]').evaluateAll(toasts =>
    toasts.map(toast => { const { left, top, right, bottom } = toast.getBoundingClientRect(); return [left, top, right, bottom]; }));
  let last = '';
  await expect.poll(async () => {
    const now = JSON.stringify(await boxes());
    const settled = now === last && now !== '[]';
    last = now;
    return settled;
  }).toBe(true);
  const toasts: number[][] = JSON.parse(last);
  let overlaps = 0;
  for (const control of controls) {
    const box = (await control.boundingBox())!;
    overlaps += toasts.filter(([left, top, right, bottom]) =>
      left < box.x + box.width && box.x < right && top < box.y + box.height && box.y < bottom).length;
  }
  return overlaps;
}

async function open(page: Page, viewport: { width: number; height: number }, extra: Data = {}, fragment = '') {
  await page.setViewportSize(viewport);
  const writes: unknown[] = [];
  const asked: Record<string, unknown>[] = [];
  const data: Data = {
    status: { pairs: [{ name: 'Workstation', workspace: 'team', last: now - 60, error: '', active: false },
      { name: 'MacBook', workspace: 'home', last: now - 120, error: '', active: false }], pairing: {}, push: null },
    live: [
      { name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: [],
        report: { agents: [ada, hosted] } },
      { name: 'MacBook', fingerprint: 'mb', online: true, answer_workspaces: [], start_workspaces: [], report: { agents: [docs] } },
    ],
    history: [{ id: 'old', fingerprint: 'ws', device: 'Workstation', client: 'codex', name: 'Bo', project: 'harbor',
      title: 'Fix the flaky upload test', hosted: false, task: null, started_at: now - 9000, seen_at: now }],
    needs: [], board: phoneBoard(), notes: { notes: [], total: 0 },
    task: phoneTask({ id: 'T-rate', project: 'harbor', status: 'in_progress', priority: 'P1', title: 'Rate limits for uploads',
      description: 'Limit uploads per client.', acceptance: [], comments: [],
      last_checkpoint: { text: 'Bucket in', branch: 'task/rate-limits', files: ['src/upload.ts', 'tests/upload.test.ts'] } }),
    conversation: trail,
    ...extra,
  };
  await page.route('**/api/**', async route => {
    const req = route.request();
    const name = new URL(req.url()).pathname.split('/').pop()!;
    expect(req.headers()['x-imprint-dashboard']).toBe('unlock');
    const body = req.postDataJSON() ?? {};
    if (name === 'conversation') asked.push(body);
    if (req.url().includes('/change/')) writes.push([name, body]);
    const value = data[name];
    await route.fulfill({ json: (typeof value === 'function' ? value(body) : value) ?? {} });
  });
  await page.goto('about:blank');
  await page.goto('/satellite/#dashboard=unlock' + fragment);
  return { writes, asked, data };
}

const session = (page: Page, title: string) => page.getByRole('heading', { name: title, level: 1 });
/** Open a session from the Agents page's own list (a tablet's sidebar lists them too). */
const fromList = (page: Page, title: string) =>
  page.getByRole('region', { name: /^Running ·/ }).getByRole('button', { name: new RegExp(title) }).click();

/** Whether `text` in `row` shows whole: on screen, and cut by no box that clips it, an ellipsis's included. */
const shownWhole = (row: Locator, text: string) => row.evaluate((element, text) => {
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const at = node.textContent!.indexOf(text);
    if (at < 0) continue;
    const range = document.createRange();
    range.setStart(node, at);
    range.setEnd(node, at + text.length);
    const word = range.getBoundingClientRect();
    for (let box = node.parentElement; box && box !== element.parentElement; box = box.parentElement) {
      if (getComputedStyle(box).overflowX === 'visible') continue;
      const clip = box.getBoundingClientRect();
      if (word.left < clip.left - 0.5 || word.right > clip.right + 0.5) return false;
    }
    return word.left >= 0 && word.right <= window.innerWidth + 0.5;
  }
  return false;
}, text);

/** What in `row`, itself included, reaches past the right edge of its card, which clips it without an ellipsis. */
const spills = (row: Locator) => row.evaluate(element => {
  const edge = Math.min(element.closest('ul')!.getBoundingClientRect().right, window.innerWidth) + 0.5;
  return [element, ...element.querySelectorAll('*')].filter(part => part.getBoundingClientRect().right > edge)
    .map(part => `${part.tagName} "${part.textContent!.slice(0, 30)}"`);
});

/** The Agents page's Running rows, reached as the size reaches it. */
async function runningRows(page: Page, viewport: { width: number }) {
  const where = viewport.width >= 1024 ? page.getByRole('complementary')
    : page.getByRole('navigation', { name: viewport.width >= 768 ? 'Pages' : 'Satellite' });
  await where.getByRole('button', { name: /^Agents/ }).click();
  await expect(session(page, 'Agents')).toBeVisible();
  const rows = page.getByRole('region', { name: /^Running ·/ }).getByRole('button');
  await expect(rows).toHaveCount(3);
  return rows;
}

// The device of each running session always shows, the one that needs you first of all (T-9xpmw).
test('on a phone the session that needs an answer shows its whole device name, and every row its state, client and project', async ({ page }) => {
  await open(page, PHONE);
  const rows = await runningRows(page, PHONE);
  await expectPageFrame(page, 'Agents', 1280);
  await expect(rows.nth(0)).toContainText('Needs your answer');
  for (const part of ['Workstation', 'Needs your answer', 'Claude Code', 'harbor']) expect(await shownWhole(rows.nth(0), part), part).toBe(true);
  for (const [n, parts] of [[1, ['Working', 'Cursor (hosted)', 'harbor', 'Workstation']], [2, ['Idle', 'Codex', 'atlas', 'MacBook']]] as const)
    for (const part of parts) expect(await shownWhole(rows.nth(n), part), `row ${n}: ${part}`).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(PHONE.width);
});

const longProject = 'harbor-payments-gateway-and-upload-rate-limiting-service-for-the-mobile-clients';
for (const viewport of [PHONE, { width: 900, height: 1500 }, TABLET]) {
  test(`with a long project name each running row's device still shows whole at ${viewport.width} px`, async ({ page }) => {
    await open(page, viewport, { live: [
      { name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: [],
        report: { agents: [{ ...ada, project: longProject }, { ...hosted, project: longProject }] } },
      { name: 'MacBook', fingerprint: 'mb', online: true, answer_workspaces: [], start_workspaces: [],
        report: { agents: [{ ...docs, project: longProject }] } },
    ] });
    const rows = await runningRows(page, viewport);
    for (const [n, device, state] of [[0, 'Workstation', 'Needs your answer'], [1, 'Workstation', 'Working'], [2, 'MacBook', 'Idle']] as const) {
      expect(await shownWhole(rows.nth(n), device), `row ${n}'s device`).toBe(true);
      expect(await shownWhole(rows.nth(n), state), `row ${n}'s state`).toBe(true);
      expect(await shownWhole(rows.nth(n), longProject.slice(0, 12)), `row ${n}'s project`).toBe(true);
      expect(await spills(rows.nth(n)), `row ${n}`).toEqual([]);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width);
  });
}

test.describe('on a landscape tablet', () => {
  test.use({ viewport: TABLET, hasTouch: true });

  test('Agents lists what runs on every device with its state and device, and History', async ({ page }) => {
    // History shows just the time for today. Keep the fixture and the page on the same day even at midnight.
    await page.clock.setFixedTime(now * 1000);
    await open(page, TABLET);
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await expect(session(page, 'Agents')).toBeVisible();
    const running = page.getByRole('region', { name: /^Running ·/ });
    const rows = running.getByRole('button');
    await expect(rows).toHaveCount(3);
    // The agent that needs an answer first, each with its state, client, project and device.
    await expect(rows.nth(0)).toContainText('Rate limits for uploads');
    await expect(rows.nth(0)).toContainText('Needs your answer · Claude Code · harbor · Workstation');
    await expect(rows.nth(1)).toContainText('Working · Cursor (hosted) · harbor · Workstation');
    await expect(rows.nth(2)).toContainText('Idle · Codex · atlas · MacBook');
    const history = page.getByRole('region', { name: 'History' });
    await expect(history).toContainText('Fix the flaky upload test');
    await expect(history).toContainText(/Ended \d{1,2}:\d{2}/);
    await expectPageFrame(page, 'Agents', 1280);
    // The sidebar's running rows open the same sessions.
    const sidebar = page.getByRole('region', { name: 'Running', exact: true });
    await sidebar.getByText('Schema move').click();
    await expect(session(page, 'Schema move')).toBeVisible();
    await expect(sidebar.getByRole('button', { name: /Schema move/ })).toHaveAttribute('aria-current', 'page');
  });

  for (const [when, hour, minute] of [['just after midnight', 0, 20], ['in the afternoon', 15, 0]] as const) {
    test(`History ${when} gives the time alone for today and the day with it before`, async ({ page }) => {
      const at = new Date(now * 1000);
      at.setHours(hour, minute, 0, 0);
      await page.clock.setFixedTime(at);
      const ended = (id: string, title: string, minutesAgo: number) => ({ id, fingerprint: 'ws', device: 'Workstation', client: 'codex',
        name: 'Bo', project: 'harbor', title, hosted: false, task: null, started_at: at.getTime() / 1000 - 90_000,
        seen_at: at.getTime() / 1000 - minutesAgo * 60 });
      await open(page, TABLET, { history: [ended('today', 'Fix the upload test', 10), ended('before', 'Sort the labels', hour * 60 + minute + 45)] });
      await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
      const history = page.getByRole('region', { name: 'History' });
      await expect(history.getByRole('listitem').filter({ hasText: 'Fix the upload test' })).toContainText(/Ended \d{1,2}:\d{2}/);
      // 45 minutes before midnight was yesterday, however short ago that is.
      await expect(history.getByRole('listitem').filter({ hasText: 'Sort the labels' })).toContainText(/Ended [A-Z][a-z]{2}, [A-Z][a-z]{2} \d{1,2} 11:15/);
    });
  }

  test('dictation writes in an agent\'s message box, which sends nothing by itself and stops with the session', async ({ page }) => {
    const { data } = await open(page, TABLET);
    const payloads: unknown[] = [];
    const host = dictation(page, dialog => {
      payloads.push(JSON.parse(dialog.defaultValue()));
      return answerNative(dialog, { prompt: { id: 'q', text: 'Run the tests again', sent_at: now, state: 'waiting' } });
    });
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Schema move');
    const box = page.getByRole('textbox', { name: /^Message to/ });
    const send = page.getByRole('button', { name: 'Send', exact: true });
    await page.getByRole('button', { name: 'Start dictation' }).click();
    await host.listening();
    await host.say('Run the tests');
    await host.say('again');
    await expect(box).toHaveValue('Run the tests again');
    await box.press('Enter');
    await expect(send).toBeDisabled();
    await page.getByRole('button', { name: 'Stop dictation' }).click();
    await host.end();
    await expect(send).toBeEnabled();
    expect(payloads).toEqual([]);
    await box.fill('Run the tests again');
    await send.click();
    await expect(page.getByText('Sent to Cursor (hosted) as a prompt')).toBeVisible();
    expect(payloads).toEqual([{ op: 'prompt', fingerprint: 'ws', body: { agent: 'h1', text: 'Run the tests again', waits: { title: 'Schema move' } } }]);
    // The session ends while the person speaks: the box is off, and what it could not take is shown.
    await page.getByRole('button', { name: 'Start dictation' }).click();
    await host.listening();
    data.live = [{ ...(data.live as object[])[0], report: { agents: [ada] } }];
    await expect(box).toBeDisabled({ timeout: 15_000 });
    await host.say('and deploy');
    await expect(page.getByText('This box takes no words now. Not written: “and deploy”')).toBeVisible();
    expect(host.stopped).toEqual(host.started);
    await host.end();
    await page.getByRole('complementary').getByRole('button', { name: /^Board/ }).click();
    await expect(box).toHaveCount(0);
    expect(host.stopped).toEqual(host.started);
  });

  test('a session shows its conversation and the permission request, which Allow answers natively', async ({ page }) => {
    const { asked } = await open(page, TABLET);
    const payloads = native(page, () => ({ state: 'delivered' }));
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Rate limits for uploads');
    await expect(session(page, 'Rate limits for uploads')).toBeVisible();
    const log = page.getByRole('log', { name: 'Conversation with Ada' });
    await expect(log.getByText('Add rate limiting to the upload endpoint.')).toBeVisible();
    await expect(log.getByText('Now I need to run the upload tests.')).toBeVisible();
    expect(asked[0]).toEqual({ fingerprint: 'ws', agent: 'a1' });
    // Read again after what it has, while it shows.
    await expect.poll(() => asked.length, { timeout: 8000 }).toBeGreaterThan(1);
    expect(asked[1]).toEqual({ fingerprint: 'ws', agent: 'a1', after: 900 });
    const asks = page.getByRole('region', { name: 'It asks you' });
    await expect(asks).toContainText('npm test -- uploads');
    await asks.getByRole('button', { name: 'Allow', exact: true }).click();
    await expect(asks.getByTestId('prompt-answered')).toBeVisible();
    expect(payloads).toEqual([{ op: 'answer', fingerprint: 'ws', body: { agent: 'a1', prompt: 'perm', answer: { decision: 'allow' } } }]);
    // The state, client, project and device beside the title.
    await expect(page.locator('header')).toContainText('Claude Code · harbor · Workstation');
    // The message box sits at the bottom of the page however short the conversation is (T-0kf3p).
    await expect.poll(() => boxGap(page)).toBeLessThan(48);
  });

  test('Stop stops a Dispatched run, or a hosted session\'s turn, and a message to a hosted one goes as a prompt', async ({ page }) => {
    await open(page, TABLET);
    const payloads = native(page, payload => payload.op === 'cancel' ? { cancelled: true }
      : payload.op === 'prompt' ? { prompt: { id: 'q', text: 'Run it', sent_at: now, state: 'waiting' } } : { stopped: true });
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Rate limits for uploads');
    // A run asks first, on the phone as on the computer (T-3v522).
    await page.getByRole('button', { name: 'Stop run' }).click();
    const asking = page.getByRole('alertdialog', { name: 'Stop Ada?' });
    await expect(asking).toContainText('Other sessions in the same folder keep running.');
    expect(payloads).toHaveLength(0);
    await asking.getByRole('button', { name: 'Stop run' }).click();
    await expect(page.getByText('Stopped Ada')).toBeVisible();
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Schema move');
    await expect(page.getByTestId('message-note')).toHaveText('Goes as a prompt: it starts its next turn now, or when the current one ends.');
    await page.getByRole('button', { name: 'Stop the turn' }).click();
    await expect(page.getByText("Stopping Cursor (hosted)'s turn")).toBeVisible();
    // Its toasts leave the message box's Send and the header clear (T-0t41h).
    expect(await toastsOver(page, page.getByRole('button', { name: 'Send', exact: true }), page.locator('header'))).toBe(0);
    await page.getByLabel('Message to Cursor (hosted)').fill('Run it');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await expect(page.getByText('Sent to Cursor (hosted) as a prompt')).toBeVisible();
    expect(payloads).toEqual([
      { op: 'stop', fingerprint: 'ws', body: { agent: 'a1', run: 'r1' } },
      { op: 'cancel', fingerprint: 'ws', body: { agent: 'h1' } },
      { op: 'prompt', fingerprint: 'ws', body: { agent: 'h1', text: 'Run it', waits: { title: 'Schema move' } } },
    ]);
  });

  test('a message reaches the session and shows how far it got, as Live shows it', async ({ page }) => {
    const message = { id: 'msg', text: 'Use a burst of 20', sent_at: now, state: 'waiting', via: null, delivered_at: null, note: null, task: null };
    const { data } = await open(page, TABLET);
    const payloads = native(page, () => ({ message }));
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Rate limits for uploads');
    await expect(page.getByTestId('message-note')).toHaveText('Goes as a message: it hears it after its next tool call.');
    await page.getByLabel('Message to Ada').fill('Use a burst of 20');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    const log = page.getByRole('log', { name: 'Conversation with Ada' });
    await expect(log.getByText('Use a burst of 20')).toBeVisible();
    await expect(log.getByTestId('message-state')).toHaveText('Waiting for its next tool call');
    await expect(log).toContainText('From this device');
    await expect(page.getByLabel('Message to Ada')).toHaveValue('');
    // The laptop tells it after its next tool call, and it reads it.
    data.conversation = { ...trail, entries: [], messages: [{ ...message, state: 'delivered', via: 'tool', delivered_at: now + 1, seen_at: now + 2 }] };
    await expect(log.getByTestId('message-state')).toHaveText('Told after its next tool call · seen', { timeout: 8000 });
    expect(payloads).toEqual([{ op: 'message', fingerprint: 'ws', body: { agent: 'a1', text: 'Use a burst of 20', waits: { title: 'Rate limits for uploads' } } }]);
  });

  test('typing a message renders the box alone, and a failed send keeps its text (T-w81en)', async ({ page }) => {
    await open(page, TABLET);
    const payloads = native(page, () => null);
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Rate limits for uploads');
    const log = page.getByRole('log', { name: 'Conversation with Ada' });
    const said = log.getByText('Now I need to run the upload tests.');
    await expect(said).toBeVisible();
    // Hold the page's reads (the devices' reports, the trail), so only typing could render the conversation.
    await page.route('**/api/satellite/read/**', () => {});
    const box = page.getByLabel('Message to Ada');
    expect(await rendersWhileTyping(said, box, 'Use a burst of 20')).toBe(false);
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await expect(page.getByText('Not sent')).toBeVisible();
    await expect(box).toHaveValue('Use a burst of 20');
    expect(payloads).toHaveLength(1);
  });

  test('while a stop and a message wait for the laptop, the page goes on and neither is sent twice', async ({ page }) => {
    await open(page, TABLET);
    const waiting = new Map<string, (answer: unknown) => void>();
    const payloads = native(page, payload => new Promise(done => waiting.set(payload.op, done)));
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Rate limits for uploads');
    await page.getByRole('button', { name: 'Stop run' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: 'Stop run' }).click();
    const stopping = page.getByRole('button', { name: 'Stopping…' });
    await expect(stopping).toBeVisible();
    await stopping.click();
    // A second action beside the first: each reply finds its own.
    const box = page.getByLabel('Message to Ada');
    await box.fill('Use a burst of 20');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await expect.poll(() => payloads.map(p => p.op)).toEqual(['stop', 'message']);
    await expect(page.getByRole('button', { name: 'Send', exact: true })).toBeDisabled();
    waiting.get('message')!({ error: 'Workstation refused the message.' });
    await expect(page.getByText('Workstation refused the message.')).toBeVisible();
    await expect(box).toHaveValue('Use a burst of 20');
    await expect(stopping).toBeVisible();
    waiting.get('stop')!({ stopped: true });
    await expect(page.getByText('Stopped Ada')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Stop run' })).toBeVisible();
    expect(payloads).toHaveLength(2);
  });

  test('a session that ends keeps what was read, stops reading it and shows no failed read', async ({ page }) => {
    const { data } = await open(page, TABLET);
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Rate limits for uploads');
    const log = page.getByRole('log', { name: 'Conversation with Ada' });
    await expect(log.getByText('Now I need to run the upload tests.')).toBeVisible();
    // It ends: the laptop stops reporting it and refuses its trail, as live_link's trail op does.
    let reads = 0;
    await page.route('**/api/satellite/read/conversation', route => {
      reads += 1;
      return route.fulfill({ status: 400, json: { error: 'That agent is not shared with this device' } });
    });
    data.live = [{ name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: [],
      report: { agents: [hosted] } }];
    await expect(page.getByTestId('message-note')).toHaveText(
      'Workstation no longer reports this session: it ended.', { timeout: 8000 });
    // Neither the refusal nor an offline note heads what was read.
    const notes = page.getByRole('alert').filter({ hasText: /not shared|is offline/ });
    await expect(notes).toHaveCount(0);
    await expect(log.getByText('Add rate limiting to the upload endpoint.')).toBeVisible();
    const after = reads;
    await page.waitForTimeout(6000); // over two of the trail's 2.5 s polls
    expect(reads).toBe(after);
    await expect(notes).toHaveCount(0);
  });

  test('what the person writes while the laptop is away waits above the box, to be sent, rewritten or removed', async ({ page }) => {
    const laptop = { name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], words_workspaces: ['team'],
      attachments: true, report: { agents: [{ ...ada, attachments: { images: true, documents: false, max_files: 6, max_image_bytes: 2 << 20,
        max_text_bytes: 256 << 10, max_document_bytes: 10 << 20 } }] } };
    const outbox: Record<string, unknown>[] = [];
    const { data, writes } = await open(page, TABLET, { live: [laptop], waiting: () => outbox });
    data['take-back'] = (body: Record<string, unknown>) => {
      const at = outbox.findIndex(m => m.id === body.id);
      return { taken: at >= 0 && !!outbox.splice(at, 1) };
    };
    // As the phone's outbox answers once Android confirmed the message (ADR 0669).
    const payloads = native(page, ({ fingerprint, body }) => {
      outbox.push({ id: `w${outbox.length}`, fingerprint, agent: body.agent, title: (body.waits as { title: string }).title, text: body.text,
        at: now, state: 'waiting', error: null, confirmed: true });
      return { waiting: 'w' };
    });
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Rate limits for uploads');
    const note = page.getByTestId('message-note');
    const box = page.getByRole('textbox', { name: 'Message to Ada' });
    await expect(note).toContainText('it counts as your own words');
    // The link drops: the laptop's last report is gone, the session stays with what was read.
    data.live = [{ ...laptop, online: false, report: null, answer_workspaces: [], words_workspaces: [], attachments: false }];
    data.conversation = { offline: true, error: 'Workstation is offline' };
    await expect(note).toHaveText('Workstation is out of reach. What you send waits here and goes when it is back.', { timeout: 8000 });
    await expect(page.getByRole('log').getByText('Now I need to run the upload tests.')).toBeVisible();
    await expect(box).toBeEnabled();
    for (const text of ['Run them on the small set', 'Then open the pull request']) {
      await box.fill(text);
      await page.getByRole('button', { name: 'Send', exact: true }).click();
      await expect(box).toHaveValue('');
    }
    const list = page.getByRole('region', { name: 'Waiting to go' });
    await expect(list.getByText('Goes when Workstation is back.')).toHaveCount(2);
    await expect(page.getByText('Not sent')).toHaveCount(0);
    // Allow needs the laptop now: it does not wait.
    await expect(page.getByRole('button', { name: 'Allow', exact: true })).toBeDisabled();
    await expect(page.getByText('Workstation is offline: it takes an answer once it is back.')).toBeVisible();
    // Edit puts the words back in the box, before what it holds, for the person to confirm again.
    await box.fill('Tell me when it is up');
    await list.getByRole('button', { name: 'Edit this message' }).nth(1).click();
    await expect(box).toHaveValue('Then open the pull request\n\nTell me when it is up');
    await expect(list.getByText('Then open the pull request')).toHaveCount(0);
    outbox[0].state = 'refused';
    outbox[0].error = "That agent's session has ended on this device";
    await expect(list.getByText("Not sent: That agent's session has ended on this device")).toBeVisible();
    await list.getByRole('button', { name: 'Remove this message' }).click();
    await expect(list).toHaveCount(0);
    expect(writes).toEqual([['take-back', { id: 'w1' }], ['take-back', { id: 'w0' }]]);
    expect(payloads.map(p => p.body.text)).toEqual(['Run them on the small set', 'Then open the pull request']);
    // Back: the box is as before, with the words still in it.
    data.live = [laptop];
    data.conversation = trail;
    await expect(note).toContainText('it counts as your own words', { timeout: 8000 });
    await expect(box).toHaveValue('Then open the pull request\n\nTell me when it is up');
  });

  test('the message box says when what it sends counts as your own words', async ({ page }) => {
    const laptop = { name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], report: { agents: [ada] } };
    const { data } = await open(page, TABLET, { live: [{ ...laptop, words_workspaces: ['other'] }] });
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Rate limits for uploads');
    const note = page.getByTestId('message-note');
    await expect(note).toHaveText('Goes as a message: it hears it after its next tool call.');
    const outbox: Record<string, unknown>[] = [];
    data.waiting = () => outbox;
    const payloads = native(page, ({ fingerprint, body }) => {
      if (data.live !== away) return { message: { id: 'm', text: body.text, state: 'delivered', created_at: now } };
      outbox.push({ id: 'w', fingerprint, agent: body.agent, title: 'Uploads', text: body.text, at: now, state: 'waiting', error: null, confirmed: true });
      return { waiting: 'w' };
    });
    const away = [{ ...laptop, online: false, report: null, answer_workspaces: [], words_workspaces: [] }];
    const send = async (text: string) => {
      await page.getByRole('textbox', { name: 'Message to Ada' }).fill(text);
      await page.getByRole('button', { name: 'Send', exact: true }).click();
      await expect(page.getByRole('textbox', { name: 'Message to Ada' })).toHaveValue('');
    };
    await send('Go on');
    data.live = [{ ...laptop, words_workspaces: ['team'] }];
    await expect(note).toHaveText('Sent under your PIN, it counts as your own words: it starts its next turn now, or when the current one ends.',
      { timeout: 8000 });
    await send('Yes, merge it');
    // Android asks for a new PIN by that, once the last one is too old for the laptop (ADR 0693): also while the laptop is
    // away and says nothing of its switch.
    data.live = away;
    data.conversation = { offline: true, error: 'Workstation is offline' };
    await expect(note).toContainText('Workstation is out of reach', { timeout: 8000 });
    await send('Merge the other one too');
    expect(payloads.map(payload => payload.own)).toEqual([undefined, true, true]);
    const list = page.getByRole('region', { name: 'Waiting to go' });
    await expect(list).toContainText('Goes when Workstation is back.');
    outbox[0].confirmed = false;
    await expect(list).toContainText('Goes when Workstation is back, as a message and not as your own words: your PIN no longer counts.');
  });

  test('the laptop can withhold the grant while still showing its sessions', async ({ page }) => {
    await open(page, TABLET, { live: [{ name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: [], report: { agents: [ada] } }] });
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Rate limits for uploads');
    await expect(page.getByRole('button', { name: 'Allow', exact: true })).toBeDisabled();
    await expect(page.getByLabel('Message to Ada')).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Stop run' })).toHaveCount(0);
    await expect(page.getByTestId('message-note')).toHaveText('On Workstation, allow this device to answer agents in Devices and sync.');
  });
});

test.describe('on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  // Automode (ADRs 0554, 0565): Android confirms each action, and the device keeps the end within a day. It heads the
  // page in one compact row per device (the owner, 2026-12-22).
  test('Automode heads the page, turns on for a day on a device that lets it, extends from a menu and turns off', async ({ page }) => {
    const until = now + 24 * 3600;
    const payloads = native(page, payload => payload.body.on ? { on: true, since: now, until } : { on: false, since: null, until: null });
    await open(page, PHONE, { live: [
      { name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], automode_workspaces: ['team'], start_workspaces: [],
        report: { agents: [ada], automode: { on: false, since: null, until: null } } },
      { name: 'MacBook', fingerprint: 'mb', online: true, answer_workspaces: [], start_workspaces: [], report: { agents: [docs] } },
    ] });
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: /^Agents/ }).click();
    const automode = page.getByRole('region', { name: 'Automode' });
    const running = page.getByRole('region', { name: /^Running/ });
    expect((await automode.boundingBox())!.y).toBeLessThan((await running.boundingBox())!.y);
    const mac = automode.getByRole('listitem').filter({ hasText: 'MacBook' });
    await expect(mac).toContainText("Allow it in MacBook's Devices page");
    await expect(mac.getByRole('button')).toHaveCount(0);
    const row = automode.getByRole('listitem').filter({ hasText: 'Workstation' });
    // One row: the name and state beside the three choices, no taller than two lines of text and its buttons.
    expect((await row.boundingBox())!.height).toBeLessThanOrEqual(70);
    await expect(row).toContainText('Off');
    const turnOn = (duration: string) => row.getByRole('button', { name: `Turn on automode on Workstation for ${duration}`, exact: true });
    for (const [duration, label] of [['1 hour', '1 h'], ['8 hours', '8 h'], ['24 hours', '24 h']]) {
      await expect(turnOn(duration)).toHaveText(label);
      expect((await turnOn(duration).boundingBox())!.height).toBeGreaterThanOrEqual(44);
    }
    expect(await spills(row)).toEqual([]);
    await turnOn('24 hours').click();
    await expect(row).toContainText('On until');
    await expect(row.getByRole('button', { name: /^Turn on/ })).toHaveCount(0);
    expect((await row.boundingBox())!.height).toBeLessThanOrEqual(70);
    expect(await spills(row)).toEqual([]);

    await row.getByRole('button', { name: 'Extend automode on Workstation' }).click();
    const menu = page.getByRole('menu');
    for (const [duration, label] of [['1 hour', '+1 h'], ['8 hours', '+8 h'], ['24 hours', '+24 h']]) {
      const item = menu.getByRole('menuitem', { name: `Extend automode on Workstation by ${duration}`, exact: true });
      await expect(item).toHaveText(label);
      expect(await item.evaluate(element => (element as HTMLElement).offsetHeight)).toBeGreaterThanOrEqual(44);
    }
    await menu.getByRole('menuitem', { name: 'Extend automode on Workstation by 8 hours' }).click();
    await expect(menu).toHaveCount(0);
    const turnOff = row.getByRole('button', { name: 'Turn off' });
    expect((await turnOff.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await turnOff.click();
    await expect(turnOn('8 hours')).toBeVisible();
    expect(payloads).toEqual([
      { op: 'automode', fingerprint: 'ws', body: { on: true, hours: 24 } },
      { op: 'automode', fingerprint: 'ws', body: { on: true, hours: 8, extend: true } },
      { op: 'automode', fingerprint: 'ws', body: { on: false } },
    ]);
  });

  // The phone's own answer stands only until a report the device read after it arrives (T-fa00z): a report read
  // before it is outdated, and from then on the device says, its own Turn off or a switch taken back included.
  test('Automode follows the device once its report overtakes the answer to the phone\'s action', async ({ page }) => {
    const until = now + 3600;
    native(page, () => ({ on: true, since: now, until, at: now + 10 }));
    const workstation = (automode: Record<string, unknown>, automode_workspaces = ['team']) => [{ name: 'Workstation',
      fingerprint: 'ws', online: true, answer_workspaces: ['team'], automode_workspaces, start_workspaces: [], report: { agents: [ada], automode } }];
    let shown = workstation({ on: false, since: null, until: null, at: now });
    let polls = 0;
    await open(page, PHONE, { live: () => { polls++; return shown; } });
    const nextPoll = async () => { const after = polls; await expect.poll(() => polls, { timeout: slack(15000) }).toBeGreaterThan(after); };
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: /^Agents/ }).click();
    const automode = page.getByRole('region', { name: 'Automode' });
    await automode.getByRole('button', { name: 'Turn on automode on Workstation for 1 hour' }).click();
    await expect(automode).toContainText('On until');
    await nextPoll();
    await nextPoll();
    await expect(automode, 'a report read before the action does not undo it').toContainText('On until');

    shown = workstation({ on: true, since: now, until, at: now + 20 });
    await nextPoll();
    shown = workstation({ on: false, since: null, until: null, at: now + 30 });
    await expect(automode.getByRole('button', { name: 'Turn on automode on Workstation for 1 hour' }))
      .toBeVisible({ timeout: slack(15000) });
    await expect(automode).not.toContainText('On until');
  });

  test('Automode follows a device that does not say when it read it once a report agrees, and a switch taken back', async ({ page }) => {
    const until = now + 3600;
    native(page, () => ({ on: true, since: now, until }));
    const workstation = (automode: Record<string, unknown>, automode_workspaces = ['team']) => [{ name: 'Workstation',
      fingerprint: 'ws', online: true, answer_workspaces: ['team'], automode_workspaces, start_workspaces: [], report: { agents: [ada], automode } }];
    let shown = workstation({ on: false, since: null, until: null });
    let polls = 0;
    await open(page, PHONE, { live: () => { polls++; return shown; } });
    const nextPoll = async () => { const after = polls; await expect.poll(() => polls, { timeout: slack(15000) }).toBeGreaterThan(after); };
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: /^Agents/ }).click();
    const automode = page.getByRole('region', { name: 'Automode' });
    await automode.getByRole('button', { name: 'Turn on automode on Workstation for 1 hour' }).click();
    await expect(automode).toContainText('On until');
    await nextPoll();
    await expect(automode, 'until a report agrees, the answer stands').toContainText('On until');

    shown = workstation({ on: true, since: now, until });
    await nextPoll();
    shown = workstation({ on: false, since: null, until: null }, []);
    await expect(automode).toContainText("Allow it in Workstation's Devices page", { timeout: slack(15000) });
    await expect(automode).not.toContainText('On until');
  });

  // Forty tool calls in a row read as one row (T-macxn): the failed one and the
  // newest, still running, stay in view under it.
  test('a run of forty tool calls folds into one 44 px row that opens to each of them (T-macxn)', async ({ page }) => {
    const change = JSON.stringify({ file_path: 'src/upload.ts', old_string: 'a', new_string: 'b\nc' });
    const tools = Array.from({ length: 40 }, (_, i) => {
      const [tool, label, input] = i < 20 ? ['Read', 'Read', '{}'] : i < 30 ? ['Grep', 'Searched', '{}'] : i < 39 ? ['Edit', 'Edited', change]
        : ['Bash', 'Running', '{"command": "npm test -- uploads"}'];
      const at = now - 50 + i;
      const call = { kind: 'tool', id: `60:${i}`, call: `c${i}`, at, tool, label, detail: i === 39 ? 'npm test -- uploads' : `src/file${i}.ts`, input };
      return i === 39 ? [call] : [call, { kind: 'result', id: `61:${i}`, call: `c${i}`, at, text: i === 12 ? 'No such file' : 'ok', error: i === 12 }];
    }).flat();
    await open(page, PHONE, { conversation: { ...trail, entries: [...trail.entries, ...tools] } });
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'Agents', exact: true }).click();
    await fromList(page, 'Rate limits for uploads');
    const log = page.getByRole('log', { name: 'Conversation with Ada' });
    const run = log.getByRole('button', { name: /tool calls:/ });
    await expect(run).toHaveAccessibleName('40 tool calls: Read 20, Search 10, Edit 9, Shell 1; 18 lines added, 9 removed; 1 failed');
    expect((await run.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    const rows = log.getByRole('button', { name: /src\/file\d+\.ts|npm test/ });
    // Folded: the failed call and the newest, which still runs.
    await expect(rows).toHaveCount(2);
    await expect(log.getByRole('button', { name: /src\/file12\.ts/ })).toContainText('Read');
    await expect(log.getByRole('button', { name: /npm test -- uploads/ })).toContainText('running');
    await run.tap();
    await expect(run).toHaveAttribute('aria-expanded', 'true');
    await expect(rows).toHaveCount(40);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(PHONE.width);
  });

  test('an open session hides the bottom bar, Back returns, and Deny answers with a reason', async ({ page }) => {
    await open(page, PHONE);
    const payloads = native(page, () => ({ state: 'sent' }));
    const bar = page.getByRole('navigation', { name: 'Satellite' });
    await bar.getByRole('button', { name: 'Agents', exact: true }).click();
    await fromList(page, 'Rate limits for uploads');
    await expect(session(page, 'Rate limits for uploads')).toBeVisible();
    await expect(bar).toBeHidden();
    await expect.poll(() => boxGap(page)).toBeLessThan(48);
    const asks = page.getByRole('region', { name: 'It asks you' });
    await expect(asks).toBeInViewport();
    await asks.getByRole('button', { name: 'Deny', exact: true }).click();
    await asks.getByLabel('Why (optional)').fill('Run only the upload tests');
    await asks.getByRole('button', { name: 'Deny', exact: true }).click();
    await expect(asks.getByTestId('prompt-answered')).toBeVisible();
    expect(payloads).toEqual([{ op: 'answer', fingerprint: 'ws', body: { agent: 'a1', prompt: 'perm',
      answer: { decision: 'deny', message: 'Run only the upload tests' } } }]);
    await page.getByRole('button', { name: 'Back' }).click();
    await expect(session(page, 'Agents')).toBeVisible();
    await expect(bar).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(PHONE.width);
  });

  test('a toast leaves Back and the message box\'s Send clear (T-0t41h)', async ({ page }) => {
    await open(page, PHONE);
    native(page, () => ({ cancelled: true }));
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'Agents', exact: true }).click();
    await fromList(page, 'Schema move');
    await page.getByRole('button', { name: 'Stop the turn' }).click();
    await expect(page.getByText("Stopping Cursor (hosted)'s turn")).toBeVisible();
    expect(await toastsOver(page, page.getByRole('button', { name: 'Send', exact: true }),
      page.getByRole('button', { name: 'Back' }), page.locator('header'))).toBe(0);
  });

  test('the details sheet shows the device, project, branch, how it runs, its files and Stop', async ({ page }) => {
    await open(page, PHONE);
    const payloads = native(page, () => ({ stopped: true }));
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'Agents', exact: true }).click();
    await fromList(page, 'Rate limits for uploads');
    await expect(page.getByRole('log', { name: 'Conversation with Ada' }).getByText('Now I need to run the upload tests.')).toBeVisible();
    await page.getByRole('button', { name: 'Session details' }).click();
    const sheet = page.getByRole('dialog');
    await expect(sheet.getByText('Workstation · online')).toBeVisible();
    await expect(sheet.getByText('harbor', { exact: true })).toBeVisible();
    await expect(sheet.getByText('task/rate-limits')).toBeVisible();
    await expect(sheet.getByText('Dispatched · work · claude-opus-5-5')).toBeVisible();
    await expect(sheet.getByText('26% of its window')).toBeVisible();
    const files = sheet.getByRole('region', { name: 'Files' });
    await expect(files.getByRole('listitem').filter({ hasText: 'src/upload.ts' })).toContainText('+2 −1');
    await expect(files.getByText('tests/upload.test.ts')).toBeVisible();
    await sheet.getByRole('button', { name: 'Stop run' }).click();
    await expect(sheet).toBeHidden();
    await page.getByRole('alertdialog').getByRole('button', { name: 'Stop run' }).click();
    await expect(page.getByText('Stopped Ada')).toBeVisible();
    expect(payloads).toEqual([{ op: 'stop', fingerprint: 'ws', body: { agent: 'a1', run: 'r1' } }]);
    await page.getByRole('button', { name: 'Session details' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Open T-rate' }).click();
    await expect(page.getByRole('heading', { name: 'Rate limits for uploads', level: 2 })).toBeVisible();
    await expect(session(page, 'Board')).toBeVisible();
  });

  test('Needs you counts its entries as the laptop\'s dashboard does', async ({ page }) => {
    // The laptop's count for these is checked by test_android_satellite against needs_you.entries.
    const scenario = JSON.parse(readFileSync(join(__dirname, '..', '..', '..', 'tests', 'fixtures', 'satellite-needs-you.json'), 'utf8'));
    await open(page, PHONE, {
      live: [{ name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], report: { agents: scenario.agents } }],
      // The phone's read/needs answers its own Board, the workspace it calls default.
      needs: scenario.rows.map((row: object) => ({ ...row, workspace: 'default' })),
    });
    const bar = page.getByRole('navigation', { name: 'Satellite' });
    await expect(bar.getByRole('button', { name: `Home, ${scenario.entries} need you` })).toBeVisible();
    const entries = page.getByRole('region', { name: /^Needs you/ }).getByRole('list', { name: 'What needs you' }).getByRole('listitem');
    await expect(entries).toHaveCount(scenario.entries);
    // Ada's prompt and her Task's Question are one entry; it offers her first prompt, as the laptop's list does.
    const rate = entries.filter({ hasText: 'Rate limits for uploads' });
    await expect(rate.getByRole('button', { name: 'Allow', exact: true })).toHaveCount(1);
    await expect(rate.getByRole('button', { name: '1 more' })).toBeVisible();
    await expect(entries.filter({ hasText: 'Which colour should the badge be?' })).toBeVisible();
    await bar.getByRole('button', { name: 'More', exact: true }).click();
    await expect(page.getByRole('button', { name: `Needs you, ${scenario.entries}` })).toBeVisible();
    await page.getByRole('button', { name: `Needs you, ${scenario.entries}` }).click();
    const listed = page.getByRole('list', { name: 'What needs you' }).getByRole('listitem');
    await expect(listed).toHaveCount(scenario.entries);
    // An entry an agent waits on opens its session at its prompt.
    await listed.filter({ hasText: 'Plan the migration' }).getByRole('button', { name: 'T-planPlan the migration' }).click();
    await expect(session(page, 'Plan the migration')).toBeVisible();
    await expect(page.locator('[data-focused]')).toContainText('plan.md');
  });

  test('a notification opens the session at its prompt, after unlock and while open', async ({ page }) => {
    const { data } = await open(page, PHONE, { live: [] }, '&open=agent:perm');
    await expect(page.getByText('Looking for the agent that asked.')).toBeVisible();
    expect(page.url()).not.toContain('open=');
    // The laptop's report arrives with the agent that asked.
    data.live = [{ name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], report: { agents: [ada, hosted] } }];
    await expect(session(page, 'Rate limits for uploads')).toBeVisible({ timeout: 8000 });
    await expect(page.locator('[data-focused]')).toContainText('npm test -- uploads');
    await expect(page.getByRole('navigation', { name: 'Satellite' })).toBeHidden();
    // Answered elsewhere, the prompt goes; the session stays open.
    data.live = [{ name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'],
      report: { agents: [{ ...ada, state: 'working', prompts: [] }, hosted] } }];
    await expect(page.getByRole('region', { name: 'It asks you' })).toHaveCount(0, { timeout: 8000 });
    await expect(session(page, 'Rate limits for uploads')).toBeVisible();
    // The Android host sets the fragment again when another notification is tapped.
    await page.evaluate(() => { window.location.hash = 'open=task:T-rate'; });
    await expect(page.getByRole('heading', { name: 'Rate limits for uploads', level: 2 })).toBeVisible();
    await expect(session(page, 'Board')).toBeVisible();
  });
});

// Files with a message to an agent (T-nxm5g, ADRs 0596, 0601, 0602): Android's picker attaches them, the page stages
// them on the phone's own server, and Android's one confirmation says how many go and names them only by id.
const takesFiles = (images = true) => ({ images, documents: false, max_files: 6, max_image_bytes: 2 << 20,
  max_text_bytes: 256 << 10, max_document_bytes: 10 << 20, ...(images ? {} : { note: 'Cursor takes no images here: send text or documents instead' }) });
const photo = { name: 'photo.png', mimeType: 'image/png', buffer: png(3000, 2000, [200, 120, 60, 255]) };
const notes = { name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('Pack the tickets') };
type Posted = { name: string; mime: string; data: string };

/** Workstation with Ada (started in a terminal) and the hosted session, as a device that takes files reports them (ADR 0601). */
function withFiles(agents: { ada?: object; hosted?: object; device?: object } = {}) {
  const staged: Posted[][] = [];
  const dropped: string[] = [];
  return { staged, dropped, data: {
    live: [{ name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: [], attachments: true,
      ...agents.device, report: { agents: [{ ...ada, attachments: takesFiles(), ...agents.ada },
        { ...hosted, attachments: takesFiles(), ...agents.hosted }] } }],
    // staged/add and staged/drop, as the phone's server answers them.
    add: (body: Record<string, unknown>) => {
      staged.push(body.attachments as Posted[]);
      return { id: `s${staged.length}`, count: (body.attachments as Posted[]).length };
    },
    drop: (body: Record<string, unknown>) => { dropped.push(body.id as string); return { dropped: true }; },
  } };
}

/** Pick files and count the pickers that opened. */
const pickers = (page: Page) => {
  const opened: unknown[] = [];
  page.on('filechooser', chooser => opened.push(chooser));
  return opened;
};

test.describe('files with a message', () => {
  test.use({ viewport: TABLET, hasTouch: true });

  test('a prompt carries the files from Android\'s picker after one confirmation that counts them, also while it works', async ({ page }) => {
    const { staged, dropped, data } = withFiles();
    await open(page, TABLET, data);
    const payloads = native(page, () => ({ prompt: { id: 'q', text: '', sent_at: now, state: 'waiting' } }));
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Schema move');
    await attach(page, [photo, notes]);
    await expect(page.getByRole('img', { name: 'photo.jpg' })).toBeVisible();
    await expect(chips(page)).toHaveCount(2);
    // Files alone are a message, and go while its turn runs: the prompt waits for the next one.
    const send = page.getByRole('button', { name: 'Send', exact: true });
    await expect(send).toBeEnabled();
    await send.click();
    await expect(page.getByText('Sent to Cursor (hosted) as a prompt')).toBeVisible();
    await expect(page.getByRole('list', { name: 'Attachments' })).toHaveCount(0);
    expect(staged).toHaveLength(1);
    expect(staged[0].map(({ name, mime }) => [name, mime])).toEqual([['photo.jpg', 'image/jpeg'], ['notes.txt', 'text/plain']]);
    expect(imageSize(bytes(staged[0][0]))).toEqual({ type: 'jpeg', width: 1568, height: 1045 });
    expect(bytes(staged[0][1]).toString()).toBe('Pack the tickets');
    // Android's prompt names them by id and count: their bytes never pass through it.
    expect(payloads).toEqual([{ op: 'prompt', fingerprint: 'ws', body: { agent: 'h1', text: '', staged: { id: 's1', count: 2 } } }]);
    expect(dropped).toEqual([]);
  });

  test('a cancelled confirmation or an offline laptop keeps the text and the files, and a send empties only what it took', async ({ page }) => {
    const { staged, dropped, data } = withFiles();
    await open(page, TABLET, data);
    let release: (answer: unknown) => void = () => {};
    const answers: unknown[] = [null, { error: 'Workstation is offline' }, new Promise(done => { release = done; })];
    const payloads = native(page, () => answers.shift());
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Rate limits for uploads');
    const box = page.getByLabel('Message to Ada');
    await box.fill('What do these say?');
    await attach(page, [notes]);
    const send = page.getByRole('button', { name: 'Send', exact: true });
    await send.click();
    await expect(page.getByText('Confirmation canceled.')).toBeVisible();
    await expect(box).toHaveValue('What do these say?');
    await expect(chips(page)).toHaveCount(1);
    // The phone lets the staged files go at once: the draft keeps its own copy for the next try.
    await expect.poll(() => dropped).toEqual(['s1']);
    await send.click();
    await expect(page.getByText('Workstation is offline')).toBeVisible();
    await expect(box).toHaveValue('What do these say?');
    await expect(chips(page)).toHaveCount(1);
    await expect.poll(() => dropped).toEqual(['s1', 's2']);
    // A third try goes; a file attached while it waits stays for the next message.
    await send.click();
    await expect.poll(() => payloads.length).toBe(3);
    await expect(send).toBeDisabled();
    await attach(page, [{ ...notes, name: 'later.txt' }]);
    await expect(chips(page)).toHaveCount(2);
    release({ message: { id: 'msg', text: 'What do these say?', sent_at: now, state: 'waiting', via: null, delivered_at: null, note: null, task: null } });
    await expect(chips(page)).toHaveCount(1);
    await expect(chips(page)).toContainText('later.txt');
    await expect(box).toHaveValue('');
    expect(payloads.map(p => p.body)).toEqual(['s1', 's2', 's3'].map(id =>
      ({ agent: 'a1', text: 'What do these say?', staged: { id, count: 1 } })));
    expect(staged.map(files => files.map(file => file.name))).toEqual([['notes.txt'], ['notes.txt'], ['notes.txt']]);
    expect(dropped).toEqual(['s1', 's2']);
  });

  test('a session or a device that takes no files, or no images, says why before anything is sent', async ({ page }) => {
    // The same reasons the desktop's box gives for a paired device's agent (components/agents/files.ts).
    const { data } = withFiles({ ada: { attachments: null }, hosted: { attachments: takesFiles(false) } });
    const { data: earlier } = withFiles({ device: { attachments: false } });
    const { data: stopping } = withFiles({ hosted: { attachments: null } });
    const said = await open(page, TABLET, data);
    const payloads = native(page, () => ({ prompt: { id: 'q', text: '', sent_at: now, state: 'waiting' } }));
    const opened = pickers(page);
    const toast = (title: string) => page.locator('[data-sonner-toast]').filter({ hasText: title });
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    // A session started in a terminal whose files could not be opened where it runs.
    await fromList(page, 'Rate limits for uploads');
    await page.getByRole('button', { name: 'Attach files' }).click();
    await expect(toast("Can't attach files")).toContainText("Ada on Workstation can't open files sent from here, so send it text only.");
    expect(opened).toHaveLength(0);
    // A client that takes no images: the text file stays, the picture is refused with its reason.
    await page.getByRole('complementary').getByRole('button', { name: /^Agents/ }).click();
    await fromList(page, 'Schema move');
    await attach(page, [photo, notes]);
    await expect(toast("Can't attach photo.png")).toContainText('Cursor takes no images here: send text or documents instead');
    await expect(chips(page)).toHaveCount(1);
    await expect(chips(page)).toContainText('notes.txt');
    // Its device turns out to be an earlier release: the message, files and all, waits in the box.
    said.data.live = earlier.live;
    const attachButton = page.getByRole('button', { name: 'Attach files' });
    await expect(attachButton).toHaveAttribute('title', /runs an earlier Istaryo/, { timeout: 8000 });
    const send = page.getByRole('button', { name: 'Send', exact: true });
    await send.click();
    await expect(toast('Not sent')).toContainText('Workstation runs an earlier Istaryo, which takes no files with a message. Update it to send them.');
    await expect(chips(page)).toHaveCount(1);
    // The session stops while they wait: they are refused, not dropped.
    said.data.live = stopping.live;
    await expect(attachButton).toHaveAttribute('title', /is stopping/, { timeout: 8000 });
    await send.click();
    await expect(toast('Not sent').last()).toContainText('Cursor (hosted) on Workstation is stopping, so it takes no more files.');
    await expect(chips(page)).toHaveCount(1);
    expect(payloads).toEqual([]);
    expect(opened).toHaveLength(1);
  });
});

test.describe('files with a message on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('Attach and each chip\'s Remove are 44 px targets with their names, and the box fits the phone', async ({ page }) => {
    const { data } = withFiles();
    await open(page, PHONE, data);
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'Agents', exact: true }).click();
    await fromList(page, 'Schema move');
    await attach(page, [photo, notes]);
    await expect(chips(page)).toHaveCount(2);
    for (const name of ['Attach files', 'Remove photo.jpg', 'Remove notes.txt']) {
      const box = (await page.getByRole('button', { name, exact: true }).boundingBox())!;
      expect([name, box.width >= 44 && box.height >= 44]).toEqual([name, true]);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(PHONE.width);
    await page.getByRole('button', { name: 'Remove notes.txt', exact: true }).click();
    await expect(chips(page)).toHaveCount(1);
  });
});

for (const [viewport, line] of [[PHONE, 'a phone'], [TABLET, 'a tablet']] as const) {
  test(`the Agents page lists what waits for a laptop, each with its session and what became of it, on ${line}`, async ({ page }) => {
    const item = { fingerprint: 'ws', agent: 'a1', title: 'Rate limits for uploads', at: now, error: null, confirmed: false };
    const outbox = [
      { ...item, id: 'w0', state: 'unsure', text: 'Run them on the small set' },
      { ...item, id: 'w1', state: 'waiting', text: 'Then '.repeat(80) },
      { ...item, id: 'w2', state: 'old', text: 'Good morning' },
    ];
    await open(page, viewport, { waiting: outbox,
      live: [{ name: 'Workstation', fingerprint: 'ws', online: false, answer_workspaces: [], report: null }] });
    await page.getByRole('button', { name: /^Agents/ }).first().click();
    const list = page.getByRole('region', { name: 'Waiting to go' });
    await expect(list.getByText('Rate limits for uploads · Workstation')).toHaveCount(3);
    await expect(list.getByText('it may have reached Workstation')).toBeVisible();
    await expect(list.getByText('Not sent: Workstation was away for a day.')).toBeVisible();
    await expect(list.getByRole('button', { name: 'Remove this message' })).toHaveCount(3);
    await expect(list.getByRole('button', { name: 'Edit this message' })).toHaveCount(0);
    expect(await list.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  });
}
