import { expect, test, type Locator, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';
import { answerNative, native, phoneBoard, phonePeers, phoneTask, phoneWaitingAgents } from './satellite-fixtures';

// Ranyar's Needs you (T-qh2jr): the desktop's Needs-you list on its own page
// and on Home, read from the phone's views through the data seam (ADR 0556).
// The Board's requests and Questions come from read/needs and are answered or
// dismissed through change/*, also with no laptop reachable; agents waiting for
// an answer come from read/live, and a prompt is answered through Android's own
// confirmation. Nothing on the page asks a laptop's /api.
const SIZES = {
  tablet: { width: 1500, height: 900 }, smallTablet: { width: 1024, height: 728 }, phone: { width: 412, height: 915 },
} as const;
const now = Math.floor(Date.now() / 1000);

const QUESTION = {
  id: 'q1', text: 'Which backoff curve should the relay use?', options: ['Linear', 'Exponential'], recommendation: 1,
  category: 'decision', assumed: null, assumed_at: null, until: null,
};
const NEEDS = [
  { kind: 'question', id: 'question:T-g5h6j:q1', task: 'T-g5h6j', title: 'Choose the backoff curve', since: now - 1800,
    reason: `Ada asks: ${QUESTION.text}`, workspace: 'default', project: 'harbor', question: QUESTION },
  { kind: 'assigned', id: 'assigned:T-k7m8n:1', task: 'T-k7m8n', title: 'Retry banner copy', since: now - 7200,
    reason: 'Assigned to you.', workspace: 'default', project: 'harbor' },
];
const status = { pairs: [{ name: 'Workstation', workspace: 'team', last: now - 120, error: '', active: false }], pairing: {}, push: null };
const TASKS = [
  { id: 'T-g5h6j', project: 'harbor', status: 'backlog', title: 'Choose the backoff curve', priority: 'P1',
    description: 'The relay retries too eagerly after a dropped link.' },
  { id: 'T-k7m8n', project: 'harbor', status: 'review', title: 'Retry banner copy', priority: 'P3', assignees: ['user'],
    description: 'Shorten the banner to one line.' },
];

async function open(page: Page, size: keyof typeof SIZES, views: Record<string, unknown> = {}) {
  await page.setViewportSize(SIZES[size]);
  const all: Record<string, unknown> = {
    status, peers: phonePeers(status.pairs), live: phoneWaitingAgents(), needs: NEEDS, history: [], summary: { state: 'none' },
    board: phoneBoard(TASKS), progress: { projects: [], features: [] },
    task: (body: { id: string }) => phoneTask(TASKS.find(t => t.id === body.id) ?? TASKS[0],
      { question: body.id === 'T-g5h6j' ? QUESTION : null }),
    question: { reopened: false, follow_up: null },
    conversation: { client: 'claude', entries: [], start: 0, next: 0, size: 0, more_before: false, messages: [], transcript: true },
    ...views,
  };
  const phone = await fakePhone(page, all);
  await page.goto('/satellite/#dashboard=unlock');
  await expect(page.getByRole('heading', { name: size === 'phone' ? 'Ranyar' : 'Home', level: 1, exact: true })).toBeVisible();
  return { ...phone, views: all };
}

/** The shell's Needs-you entry: the sidebar's on a tablet, More's on a phone. */
async function reachNeeds(page: Page) {
  if (page.viewportSize()!.width >= 1024) {
    await page.getByRole('complementary').getByRole('button', { name: /^Needs you(,|$)/ }).first().click();
  } else {
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More', exact: true }).click();
    await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: /^Needs you(,|$)/ }).click();
  }
  await expect(page.getByRole('heading', { name: 'Needs you', level: 1 })).toBeVisible();
}

/** Where the shell shows the Needs-you count: the sidebar on a tablet, Home in a phone's bottom bar. */
const counted = (page: Page, count: number) => page.viewportSize()!.width >= 1024
  ? page.getByRole('complementary').getByRole('button', { name: `Needs you, ${count}` }).first()
  : page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: `Home, ${count} need you` });

/** Home, from the sidebar or the bottom bar. */
const goHome = (page: Page) => (page.viewportSize()!.width >= 1024 ? page.getByRole('complementary')
  : page.getByRole('navigation', { name: 'Satellite' })).getByRole('button', { name: /^Home/ }).first().click();

/** The list on the page, and one entry of it by its text. */
const list = (page: Page) => page.getByRole('list', { name: 'What needs you' });
const item = (scope: Locator, text: string) => scope.getByRole('listitem').filter({ hasText: text });
/** Home's Needs you. */
const homeNeeds = (page: Page) => page.getByRole('region', { name: /^Needs you/ });

const permission = (id: string, preview: string) => ({
  id, kind: 'permission', tool: 'Bash', preview, questions: [], suggestions: ['Allow for this session'], created_at: now - 60,
});

for (const surface of ['Home', 'Needs you', 'tablet Board']) {
  test(`${surface} shows two agents on one Task and advances only the one answered`, async ({ page }) => {
    const [workstation, mac] = phoneWaitingAgents();
    // The newest comes first, so its time counts from now and not from when the fixtures were loaded.
    const first = { ...workstation.report.agents[0], task: TASKS[1], since: now - 60 };
    const second = { ...first, id: 'a3', name: 'Ada', question: 'Run lint?', since: now - 180,
      prompts: [permission('lint', 'npm run lint'), permission('build', 'npm run build')] };
    const [docs] = mac.report.agents;
    const blocked = { ...docs, id: 'a4', name: 'Eve', task: TASKS[1], since: now - 300,
      question: 'Run the checks?', prompts: [permission('check', 'npm run check')] };
    const live = [{ ...workstation, report: { agents: [first, second] } }, { ...mac, report: { agents: [docs, blocked] } }];
    const phone = await open(page, surface === 'tablet Board' ? 'tablet' : 'phone', { live, needs: [] });
    await expect(counted(page, 2)).toBeVisible();
    if (surface === 'Needs you') await reachNeeds(page);
    if (surface === 'tablet Board') {
      await page.getByRole('complementary').getByRole('button', { name: /^Board(,|$)/ }).first().click();
      await expect(page.getByRole('heading', { name: 'Board', level: 1 })).toBeVisible();
    }
    // The agent working on Docs pass has no Task, so it gets its own entry.
    await expect(list(page).getByRole('listitem')).toHaveCount(2);
    await expect(item(list(page), 'Docs pass')).toBeVisible();
    const task = item(list(page), 'Retry banner copy');
    const prompts = task.getByTestId('prompt-answer');
    await expect(prompts).toHaveCount(2);
    await expect(prompts).toContainText(['npm test', 'npm run lint']);
    await expect(task).not.toContainText('npm run build');
    await expectUncut(task.getByText('On MacBook, allow this device to answer agents in Devices and sync.'));
    const confirmations: unknown[] = [];
    page.on('dialog', async dialog => {
      confirmations.push(JSON.parse(dialog.defaultValue()));
      second.prompts.shift();
      await answerNative(dialog, { state: 'delivered' });
    });
    await prompts.filter({ hasText: 'npm run lint' }).getByRole('button', { name: 'Allow', exact: true }).click();
    await expect(prompts).toContainText(['npm test', 'npm run build']);
    expect(confirmations).toEqual([{ op: 'answer', fingerprint: 'ws', body: { prompt: 'lint', answer: { decision: 'allow' }, agent: 'a3' } }]);
    await expect(counted(page, 2)).toBeVisible();
    expect(phone.writes).toEqual([]);
    expect(phone.laptop).toEqual([]);
  });
}

/** The buttons and fields under `scope` smaller than 44 px either way. */
async function smallTargets(scope: Locator) {
  return scope.locator('button, select, summary, textarea, input:not([type=checkbox]):not([type=radio]):not([aria-hidden=true])')
    .evaluateAll(elements => elements.flatMap(element => {
      const box = element.getBoundingClientRect();
      if (!box.width || !box.height || getComputedStyle(element).visibility === 'hidden') return [];
      return box.width < 43.5 || box.height < 43.5
        ? [`${element.tagName} "${(element.getAttribute('aria-label') || element.textContent || '').trim().slice(0, 30)}" ${box.width}x${box.height}`] : [];
    }));
}

/** Text can still match a locator when a line clamp or ellipsis hides its end. */
async function expectUncut(text: Locator) {
  await expect(text).toBeVisible();
  await text.scrollIntoViewIfNeeded();
  expect(await text.evaluate(el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight)).toBe(true);
}

test('Home keeps the agent title readable beside the expanded sidebar at 1024 px', async ({ page }) => {
  const live = phoneWaitingAgents();
  live[0].report.agents[0].title = 'Bash: Run the tests';
  const phone = await open(page, 'smallTablet', { live });
  await expect(page.getByRole('button', { name: 'Collapse sidebar' })).toBeVisible();
  await expectUncut(homeNeeds(page).getByRole('button', { name: 'Bash: Run the tests', exact: true }));
  expect(phone.laptop).toEqual([]);
});

for (const surface of ['Home', 'Needs you']) {
  test(`phone ${surface} shows the full allow hint and wraps prompt buttons within the entry`, async ({ page }) => {
    const live = phoneWaitingAgents();
    live[0].report.agents[0].prompts = [permission('perm', 'npm test')];
    const phone = await open(page, 'phone', { live });
    if (surface === 'Needs you') await reachNeeds(page);
    const refused = item(list(page), 'Docs pass');
    await expectUncut(refused.getByText('On MacBook, allow this device to answer agents in Devices and sync.'));
    await expect(refused.getByTestId('prompt-answer')).toHaveCount(0);
    const entry = item(list(page), 'Rate limits');
    const buttons = entry.getByTestId('prompt-answer').getByRole('button');
    await expect(buttons).toHaveText(['Allow', 'Allow always', 'Deny']);
    const bounds = await entry.boundingBox();
    const boxes = await buttons.evaluateAll(elements => elements.map(el => {
      const { left, right, top } = el.getBoundingClientRect();
      return { left, right, top };
    }));
    for (const box of boxes) {
      expect(box.left).toBeGreaterThanOrEqual(bounds!.x);
      expect(box.right).toBeLessThanOrEqual(bounds!.x + bounds!.width);
    }
    expect(new Set(boxes.map(box => box.top)).size).toBeLessThan(3);
    expect(await smallTargets(entry)).toEqual([]);
    expect(phone.laptop).toEqual([]);
  });
}

for (const size of ['tablet', 'phone'] as const) {
  test.describe(`on a ${size}`, () => {
    test.use({ viewport: SIZES[size], hasTouch: true });

    test('a decision Question shows its options and recommendation and is answered in place, with no laptop reachable', async ({ page }) => {
      // No device reports over the live link: the answer is the phone's own change/question, which syncs later.
      const phone = await open(page, size, { live: [] });
      await reachNeeds(page);
      await expect(list(page).getByRole('listitem')).toHaveCount(2);
      // The desktop's filters: a reason at a time, and the search.
      const filters = page.getByRole('toolbar', { name: 'Needs-you filters' });
      await expect(filters.getByRole('button', { name: 'Questions 1' })).toBeVisible();
      await expect(filters.getByLabel('Find in what needs you')).toBeVisible();
      const question = item(list(page), 'Choose the backoff curve');
      const form = question.getByRole('form', { name: `Answer: ${QUESTION.text}` });
      await expect(form.getByText('No device assumes its recommendation, so it waits for your answer.')).toBeVisible();
      await expect(form.getByRole('group', { name: 'Its options' }).getByRole('button')).toHaveText(['Linear', 'Exponentialrecommended']);
      await form.getByRole('button', { name: 'Exponential (recommended)' }).click();
      await expect(question.getByTestId('question-answered')).toHaveText('Answered.');
      await expect(page.getByText('Answered: Exponential')).toBeVisible();
      expect(phone.writes).toEqual([['question', { id: 'T-g5h6j', question: 'q1', option: 2 }]]);
      if (size === 'tablet') expect(await smallTargets(page.locator('#satellite-page'))).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(SIZES[size].width);
      expect(phone.laptop).toEqual([]);
    });

    test('an agent\'s prompt is answered through Android\'s confirmation, and the counts follow at once', async ({ page }) => {
      const phone = await open(page, size);
      const confirmations: unknown[] = [];
      page.on('dialog', async dialog => {
        expect(dialog.message()).toBe('agent');
        confirmations.push(JSON.parse(dialog.defaultValue()));
        // Workstation takes the answer: its agent goes on.
        phone.views.live = phoneWaitingAgents(false);
        await answerNative(dialog, { state: 'delivered' });
      });
      await expect(counted(page, 4)).toBeVisible();
      await reachNeeds(page);
      // Agents waiting for an answer come first, each naming its device.
      await expect(list(page).getByRole('listitem').first()).toContainText('Field agent on Workstation asks: Bash: Rate limits');
      // MacBook does not let this phone answer: its agent shows, with no way to answer that would fail.
      const docs = item(list(page), 'Docs pass');
      await expect(docs).toContainText('On MacBook, allow this device to answer agents in Devices and sync.');
      await expect(docs.getByRole('button', { name: 'Allow', exact: true })).toHaveCount(0);
      const rate = item(list(page), 'Rate limits');
      await expect(rate.getByText('npm test')).toBeVisible();
      await rate.getByRole('button', { name: 'Allow', exact: true }).click();
      // The row's "answered" note lasts only until the list reads the device again, so the test waits on the confirmation instead.
      await expect.poll(() => confirmations.length).toBe(1);
      expect(confirmations).toEqual([{ op: 'answer', fingerprint: 'ws', body: { prompt: 'perm', answer: { decision: 'allow' }, agent: 'a1' } }]);
      expect(phone.writes).toEqual([]);
      // The shell reads its counts every 5 s; the answer asks for them at once, and the list follows.
      await expect(counted(page, 3)).toBeVisible({ timeout: 1500 });
      await expect(list(page).getByRole('listitem')).toHaveCount(3, { timeout: 1500 });
      expect(phone.laptop).toEqual([]);
    });

    test('with nothing waiting, Needs you and Home say so', async ({ page }) => {
      const phone = await open(page, size, { needs: [], live: [] });
      await expect(homeNeeds(page).getByText('Nothing waits for you.')).toBeVisible();
      await expect(homeNeeds(page).getByRole('heading', { name: 'Needs you', exact: true })).toBeVisible();
      await reachNeeds(page);
      await expect(page.getByText('Nothing waits for you.')).toBeVisible();
      await expect(page.getByRole('toolbar', { name: 'Needs-you filters' })).toHaveCount(0);
      expect(phone.laptop).toEqual([]);
    });

    test('Home names one comment and two answers in words that fit, and each opens its list', async ({ page }) => {
      const comment = { kind: 'comment', id: 'comment:1', task: 'T-k7m8n', title: 'Retry banner copy', since: now - 60,
        reason: 'Ada wrote to you: Which banner?', workspace: 'default', project: 'harbor' };
      await open(page, size, { needs: [...NEEDS, comment] });
      const reasons = homeNeeds(page).getByRole('list', { name: 'Needs you by reason' }).getByRole('button');
      await expect(reasons).toHaveText(['2 answers', '1 question', '1 comment', '1 assigned']);
      for (const [name, filter] of [['1 comment: show it', 'Comments 1'], ['2 answers: show them all', 'Answers 2']]) {
        await homeNeeds(page).getByRole('button', { name, exact: true }).click();
        await expect(page.getByRole('heading', { name: 'Needs you', level: 1 })).toBeVisible();
        await expect(page.getByRole('button', { name: filter, pressed: true })).toBeVisible();
        await goHome(page);
      }
    });

    test('Home lists the same entries, answers a Question in place and opens the whole list on a reason', async ({ page }) => {
      const phone = await open(page, size, { live: [] });
      const needs = homeNeeds(page);
      await expect(needs.getByRole('heading', { name: 'Needs you (2)' })).toBeVisible();
      await expect(needs.getByRole('list', { name: 'What needs you' }).getByRole('listitem')).toHaveCount(2);
      await item(needs, 'Choose the backoff curve').getByRole('button', { name: 'Linear', exact: true }).click();
      await expect(item(needs, 'Choose the backoff curve').getByTestId('question-answered')).toBeVisible();
      expect(phone.writes).toEqual([['question', { id: 'T-g5h6j', question: 'q1', option: 1 }]]);
      // Its reasons open the page on that reason, as the desktop's Home does.
      await needs.getByRole('button', { name: '1 assigned: show it' }).click();
      await expect(page.getByRole('heading', { name: 'Needs you', level: 1 })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Assigned 1', pressed: true })).toBeVisible();
      await expect(list(page).getByRole('listitem')).toHaveCount(1);
      // Leaving the page forgets the reason: the next visit lists them all.
      await goHome(page);
      await expect(homeNeeds(page)).toBeVisible();
      expect(new URL(page.url()).searchParams.get('needs')).toBeNull();
      await reachNeeds(page);
      await expect(page.getByRole('button', { name: /^All \d/, pressed: true })).toBeVisible();
      expect(phone.laptop).toEqual([]);
    });
  });
}

for (const { devices, line } of [
  { devices: [{ name: 'Northgate', here: false }], line: 'Mend decides for you on Northgate' },
  { devices: [], line: "No device's Mend decides for you: what waits stays with you" },
]) {
  test(`the phone shows the last synced Mend choices offline — ${line}`, async ({ page }) => {
    const needs = ({ mend }: { mend?: boolean }) => mend ? { workspace: 'default', rows: NEEDS, mend: { devices } } : NEEDS;
    const phone = await open(page, 'phone', { live: [], needs });
    await expect(counted(page, 2)).toBeVisible();
    await expect(homeNeeds(page).getByText(line, { exact: true })).toBeVisible();
    await reachNeeds(page);
    await expect(page.getByText(line, { exact: true })).toBeVisible();
    await expect(list(page).getByRole('listitem')).toHaveCount(2);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(SIZES.phone.width);
    expect(phone.laptop).toEqual([]);
  });
}

test('paired devices add read-only rows once to Home, the shell count and Needs you', async ({ page }) => {
  const symptom = { kind: 'symptom', id: 'symptom:ci', task: null, title: 'Checks on main', reason: 'Two checks failed.',
    workspace: 'team', since: now - 60 };
  const folder = { ...symptom, kind: 'workspace', id: 'workspace:root', title: 'Use team for /work', reason: 'Approve this folder.',
    approval: { workspace: 'team', folder: '/work', client: 'codex', asked_at: now } };
  const devices = phoneWaitingAgents().map((peer, i) => ({ ...peer, report: { agents: [],
    needs_you: i ? [symptom] : [symptom, folder, { ...symptom, id: NEEDS[0].id, title: 'Already on the Board' }] } }));
  const phone = await open(page, 'phone', { live: devices });
  await expect(counted(page, 4)).toBeVisible();
  await expect(item(homeNeeds(page), 'Checks on main')).toContainText('on Workstation');
  await reachNeeds(page);
  await expect(list(page).getByRole('listitem')).toHaveCount(4);
  await expect(list(page).getByText('Already on the Board')).toHaveCount(0);
  await expect(item(list(page), 'Checks on main').getByRole('button', { name: /Dismiss/ })).toHaveCount(0);
  await expect(item(list(page), 'Use team for /work')).toContainText('Approve on Workstation');
  await expect(item(list(page), 'Use team for /work').getByRole('button')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Dismiss all 2', exact: true })).toBeVisible();
  expect(phone.writes).toEqual([]);
  expect(phone.laptop).toEqual([]);
});

test('a copy an agent prepared on a laptop is trimmed and approved through the native confirmation', async ({ page }) => {
  const item = (n: number, title: string) => ({ n, kind: 'source', title, project: 'shop', memories: 4, fits: 2, whole: false });
  const copy = { id: 'W-0123456789ab', seal: 's'.repeat(32), state: 'waiting', subject: 'payment gateway', from: 'team', to: 'gateway',
    target_exists: false, reaches: [], items: [item(1, 'shop/pay.py'), item(2, 'shop/stock.py')], counts: { memories: 8, sources: 2 } };
  const waits = { kind: 'copy', id: `copy:${copy.id}`, task: null, title: 'Copy “payment gateway” to a new workspace gateway',
    reason: 'Claude Code asks to copy 8 memories from team to a new workspace gateway.', workspace: 'team', since: now - 60, copy };
  const [peer, other] = phoneWaitingAgents();
  const laptop = (allowed: string[]) => [{ ...peer, answer_workspaces: allowed, report: { agents: [], needs_you: [waits] } },
    { ...other, report: { agents: [], needs_you: [] } }];
  const phone = await open(page, 'phone', { live: laptop([]) });
  const payloads = native(page, () => ({ state: 'copying' }));
  await reachNeeds(page);
  const entry = page.locator(`[data-entry="copy:${copy.id}"]`);
  await expect(entry).toContainText(`On ${peer.name}, allow this device to answer agents in Devices and sync.`);
  await expect(entry).toContainText(`Decide on ${peer.name}`);
  await expect(entry.getByRole('button', { name: /^(Copy|Decline)/ })).toHaveCount(0);

  phone.views.live = laptop(['team']);
  await goHome(page);
  await reachNeeds(page);
  await entry.getByRole('checkbox', { name: 'shop/stock.py' }).uncheck();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(SIZES.phone.width);
  await entry.getByRole('button', { name: 'Copy 1 of 2' }).click();
  await expect(entry).toContainText('Copying to gateway…');
  expect(payloads).toEqual([{ op: 'copy', fingerprint: peer.fingerprint,
    body: { copy: copy.id, approve: true, seal: copy.seal, leave_out: [2] } }]);
  expect(phone.writes).toEqual([]);
  expect(phone.laptop).toEqual([]);
});

test('a change an agent asks for in a laptop\'s connector is approved through the native confirmation', async ({ page }) => {
  const change = { id: 'X-0123456789ab', seal: 's'.repeat(32), state: 'waiting', workspace: 'team', tool: 'create_draft', client: 'claude-code',
    asked_at: now - 60, changed_at: now - 60, until: now + 3500, connector: 'Work mail', service: 'Gmail', account: 'ada@example.org', address: '', host: 'gmailmcp.googleapis.com',
    says: 'Creates a draft.', destructive: false, note: 'Only a draft is written. No mail is sent until you send it in Gmail',
    arguments: [['to', { list: [{ text: 'grace@example.org' }] }], ['subject', { text: 'Minutes of Tuesday' }]], left_out: [], before: null };
  const waits = { kind: 'change', id: `change:${change.id}`, task: null, title: 'create_draft in Work mail',
    reason: 'Claude Code asks to change something in Work mail. Nothing happens until you approve it.', workspace: 'team', since: now - 60, change };
  const [peer, other] = phoneWaitingAgents();
  const phone = await open(page, 'phone', { live: [{ ...peer, answer_workspaces: ['team'], report: { agents: [], needs_you: [waits] } }, { ...other, report: { agents: [], needs_you: [] } }] });
  const payloads = native(page, () => ({ ...change, state: 'done' }));
  await reachNeeds(page);
  const entry = page.locator(`[data-entry="change:${change.id}"]`);
  await expect(entry).toContainText('In Work mail, Gmail of ada@example.org, with the tool create_draft.');
  await expect(entry).toContainText('grace@example.org');
  await expect(entry.getByRole('button', { name: /^Dismiss/ })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(SIZES.phone.width);
  await entry.getByRole('button', { name: 'Approve this once' }).click();
  await expect(entry).toContainText('Work mail says it is done.');
  expect(payloads).toEqual([{ op: 'connector_change', fingerprint: peer.fingerprint, body: { change: change.id, approve: true, seal: change.seal } }]);
  expect(phone.writes).toEqual([]);
  expect(phone.laptop).toEqual([]);
});

test('on a tablet a Task opens in the Board\'s drawer and a waiting agent in its session', async ({ page }) => {
  const phone = await open(page, 'tablet');
  await reachNeeds(page);
  await item(list(page), 'Retry banner copy').getByRole('button', { name: 'T-k7m8nRetry banner copy' }).click();
  const drawer = page.getByRole('dialog', { name: 'Retry banner copy' });
  await expect(drawer.getByText('Shorten the banner to one line.')).toBeVisible();
  await drawer.getByRole('button', { name: 'Close' }).click();
  await expect(page.getByRole('heading', { name: 'Board', level: 1 })).toBeVisible();
  await reachNeeds(page);
  await item(list(page), 'Rate limits').getByRole('button', { name: 'Rate limits', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Rate limits', level: 1 })).toBeVisible();
  await expect(page.locator('[data-focused]')).toContainText('npm test');
  expect(phone.laptop).toEqual([]);
});

test('on a phone a Task opens here and Back returns to the list; a dismissal puts a request or an agent away', async ({ page }) => {
  const phone = await open(page, 'phone');
  // The phone's Board leaves out what was dismissed on it.
  phone.views.needs = () => NEEDS.filter(row => !phone.writes.some(([name, body]) => name === 'dismiss' && (body as { id: string }).id === row.id));
  await reachNeeds(page);
  await item(list(page), 'Retry banner copy').getByRole('button', { name: 'T-k7m8nRetry banner copy' }).click();
  await expect(page.getByRole('heading', { name: 'Retry banner copy', level: 2 })).toBeVisible();
  await page.getByRole('button', { name: '← Back' }).click();
  await expect(list(page).getByRole('listitem')).toHaveCount(4);
  // A Board request is dismissed on the phone's Board, synced as any change; an agent's row on this phone alone.
  await list(page).getByRole('button', { name: 'Dismiss: Retry banner copy' }).click();
  await list(page).getByRole('button', { name: 'Dismiss: Docs pass' }).click();
  await expect(list(page).getByRole('listitem')).toHaveCount(2);
  expect(phone.writes).toEqual([['dismiss', { id: 'assigned:T-k7m8n:1' }]]);
  await expect(counted(page, 2)).toBeVisible({ timeout: 1500 });
  expect(phone.laptop).toEqual([]);
});
