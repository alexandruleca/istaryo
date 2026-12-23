import { expect, test, type Locator, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';
import { answerNative, phoneBoard, phonePeers, phoneTask } from './satellite-fixtures';

// Ranyar's Needs you (T-qh2jr): the desktop's Needs-you list on its own page
// and on Home, read from the phone's views through the data seam (ADR 0556).
// The Board's requests and Questions come from read/needs and are answered or
// dismissed through change/*, also with no laptop reachable; agents waiting for
// an answer come from read/live, and a prompt is answered through Android's own
// confirmation. Nothing on the page asks a laptop's /api.
const SIZES = { tablet: { width: 1500, height: 900 }, phone: { width: 412, height: 915 } } as const;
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
const prompt = (id: string, preview: string) => ({ id, kind: 'permission', tool: 'Bash', description: null, preview, questions: [],
  suggestions: [], created_at: now - 60, expires_at: null });
const agent = (id: string, name: string, title: string, workspace: string, state = 'needs_answer', prompts: unknown[] = []) => ({
  id, client: 'claude-code', name, project: 'harbor', workspace, state, title, task: null, since: now - 60,
  question: state === 'needs_answer' ? `Bash: ${title}` : null, prompts,
  activity: { kind: 'asking', label: 'Needs your answer', detail: '', since: now - 60, long: false },
});
/** Workstation lets this phone answer its agents in team; MacBook lets it answer none. */
const live = (asking = true) => [
  { name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: [],
    report: { agents: [agent('a1', 'Field agent', 'Rate limits', 'team', asking ? 'needs_answer' : 'working', [prompt('perm', 'npm test')])] } },
  { name: 'MacBook', fingerprint: 'mb', online: true, answer_workspaces: [], start_workspaces: [],
    report: { agents: [agent('a2', 'Bo', 'Docs pass', 'atlas', 'needs_answer', [prompt('docs', 'npm run docs')])] } },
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
    status, peers: phonePeers(status.pairs), live: live(), needs: NEEDS, history: [], summary: { state: 'none' },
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
        phone.views.live = live(false);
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

    test('Home lists the same entries, answers a Question in place and opens the whole list on a reason', async ({ page }) => {
      const phone = await open(page, size, { live: [] });
      const needs = homeNeeds(page);
      await expect(needs.getByRole('heading', { name: 'Needs you (2)' })).toBeVisible();
      await expect(needs.getByRole('list', { name: 'What needs you' }).getByRole('listitem')).toHaveCount(2);
      await item(needs, 'Choose the backoff curve').getByRole('button', { name: 'Linear', exact: true }).click();
      await expect(item(needs, 'Choose the backoff curve').getByTestId('question-answered')).toBeVisible();
      expect(phone.writes).toEqual([['question', { id: 'T-g5h6j', question: 'q1', option: 1 }]]);
      // Its reasons open the page on that reason, as the desktop's Home does.
      await needs.getByRole('button', { name: '1 assigned: show them all' }).click();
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
  { devices: [{ name: 'Northrend', here: false }], line: 'Mend decides for you on Northrend' },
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
  const devices = live().map((peer, i) => ({ ...peer, report: { agents: [],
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
