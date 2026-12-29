import { expect, test, type Locator, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';
import { native, phoneBoard, phoneTask, phoneWaitingAgents } from './satellite-fixtures';
import { checkStatistics, taskStats } from './task-stats';

// Ranyar's Board (T-3ndz4): from 768 px the desktop's BoardView and TaskDrawer
// on the phone's own views (ADR 0556), on a phone today's list (ADR 0559).
// Board changes use change/*, agent answers go through Android, and nothing asks a laptop's /api.
const TABLET = { width: 1500, height: 900 };
const PHONE = { width: 412, height: 915 };
const now = Math.floor(Date.now() / 1000);

const ada = { kind: 'agent', name: 'Ada', client: 'claude-code' };
const QUESTION = {
  id: 'q1', text: 'Which backoff curve should the relay use?', options: ['Linear', 'Exponential'], recommendation: 1,
  category: 'decision', assumed: null, assumed_at: null, until: null,
};
const FEATURE = { id: 'T-f0001', project: 'harbor', status: 'in_progress', title: 'Relay hardening', priority: 'P1',
  tasks: ['T-a1b2c', 'T-g5h6j'], progress: { done: 0, working: 1, total: 2 } };
const TASKS = [
  { id: 'T-a1b2c', project: 'harbor', status: 'in_progress', title: 'Rate limits for the sync relay', priority: 'P1', tags: ['relay'],
    feature: 'T-f0001', feature_title: 'Relay hardening', acceptance: ['A burst of 20 passes'],
    holder: { session: 's1', name: 'Ada', client: 'claude-code', device: 'Workstation', since: now - 5400, progress_at: now - 300 } },
  { id: 'T-g5h6j', project: 'harbor', status: 'backlog', title: 'Choose the backoff curve', priority: 'P1', feature: 'T-f0001',
    feature_title: 'Relay hardening', description: 'The relay retries too eagerly after a dropped link.',
    acceptance: ['The curve is in docs/sync.md'], comment_count: 1,
    blocked: { reason: QUESTION.text, by: ada, at: now - 1800, question: 'q1' } },
  { id: 'T-d3e4f', project: 'lighthouse', status: 'ready', title: 'Write the pairing guide', priority: 'P2', tags: ['docs'],
    acceptance: ['Covers the QR code and the share code'] },
  { id: 'T-k7m8n', project: 'harbor', status: 'review', title: 'Retry banner copy', priority: 'P3', assignees: ['user'] },
  { id: 'T-p9q0r', project: 'lighthouse', status: 'done', title: 'Refresh the app icon', priority: 'P3' },
];
const entry = (total: number, done: number, counts: Record<string, number>) => ({
  total, done, cancelled: 0, blocked: 1, stale: 0, finished_recently: done, pace: 0, days_left: null,
  counts: { backlog: 0, ready: 0, in_progress: 0, review: 0, done: 0, ...counts },
});
const PROGRESS = {
  projects: [{ name: 'harbor', ...entry(3, 0, { backlog: 1, in_progress: 1, review: 1 }) },
    { name: 'lighthouse', ...entry(2, 1, { ready: 1, done: 1 }), blocked: 0 }],
  features: [{ id: 'T-f0001', title: 'Relay hardening', project: 'harbor', ...entry(2, 0, { backlog: 1, in_progress: 1 }) }],
};
const NEEDS = [
  { kind: 'question', id: 'question:T-g5h6j:q1', task: 'T-g5h6j', title: 'Choose the backoff curve', since: now - 1800,
    reason: `Ada asks: ${QUESTION.text}`, workspace: 'default', project: 'harbor', question: QUESTION },
  { kind: 'assigned', id: 'assigned:T-k7m8n:1', task: 'T-k7m8n', title: 'Retry banner copy', since: now - 7200,
    reason: 'Assigned to you.', workspace: 'default', project: 'harbor' },
];

/** read/board: narrowed by the desktop's filters, its options over the whole Board. */
function board(filters: { project?: string }) {
  const shown = phoneBoard(TASKS.filter(t => !filters.project || t.project === filters.project), [FEATURE]);
  return { ...shown, options: { projects: ['harbor', 'lighthouse'], tags: ['docs', 'relay'], assignees: ['user'], holders: ['Ada'],
    features: [{ id: FEATURE.id, title: FEATURE.title }] } };
}

/** read/task: the desktop's TaskDetails, with the Question the drawer answers. */
function details(id: string) {
  const card = TASKS.find(t => t.id === id) ?? { ...FEATURE, kind: 'feature' };
  const asking = id === 'T-g5h6j';
  return phoneTask({ ...card, comments: asking ? [{ id: 'c1', text: 'Both work on a flaky link; exponential recovers faster.', to: ['user'], by: ada, at: now - 1700 }] : [] }, {
    question: asking ? QUESTION : null,
    history: [{ id: 'e1', kind: 'created', data: {}, hlc: '1', device: 'Workstation', actor: 'agent', session: 's1', agent: 'Ada', client: 'claude-code', recorded_at: now - 86_400 }],
    related: { 'T-f0001': { title: 'Relay hardening', status: 'in_progress', priority: 'P1', project: 'harbor', stale: false, blocked: false } },
  });
}

async function open(page: Page, viewport: { width: number; height: number } = TABLET, fragment = '', overrides: Record<string, unknown> = {}) {
  await page.setViewportSize(viewport);
  const filters: unknown[] = [];
  const views: Record<string, unknown> = {
    status: { pairs: [{ name: 'Workstation', workspace: 'default', last: now - 120, error: '', active: false }], pairing: {}, push: null },
    live: phoneWaitingAgents(), history: [], needs: NEEDS, progress: () => PROGRESS, summary: { state: 'none' },
    board: (body: { project?: string }) => { filters.push(body); return board(body); },
    stats: (body: { project?: string }) => taskStats(body.project),
    task: (body: { id: string }) => details(body.id),
    question: { reopened: false, follow_up: null },
    conversation: { client: 'claude', entries: [], start: 0, next: 0, size: 0, more_before: false, messages: [], transcript: true },
    ...overrides,
  };
  const phone = await fakePhone(page, views);
  await page.goto('/satellite/#dashboard=unlock' + fragment);
  return { ...phone, filters, views };
}

const needs = (page: Page) => page.getByRole('list', { name: 'What needs you' });

/** The Board, from a tablet's sidebar or rail, or More on a phone. */
async function reachBoard(page: Page) {
  if (page.viewportSize()!.width >= 768) {
    await page.getByRole('complementary').getByRole('button', { name: /^Board(,|$)/ }).first().click();
  } else {
    await page.getByRole('navigation', { name: 'Satellite' }).getByRole('button', { name: 'More', exact: true }).click();
    await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: /^Board(,|$)/ }).click();
  }
  await expect(page.getByRole('heading', { name: 'Board', level: 1 })).toBeVisible();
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

for (const viewport of [TABLET, PHONE]) {
  test(`Task statistics uses the local Board at ${viewport.width}px`, async ({ page }) => {
    const phone = await open(page, viewport);
    await reachBoard(page);
    const card = await checkStatistics(page);
    expect(await smallTargets(card)).toEqual([]);
    expect(phone.asked.filter(view => view === 'read/stats')).toHaveLength(2);
    expect(phone.laptop).toEqual([]);
  });
}

test.describe('on a tablet', () => {
  test.use({ viewport: TABLET, hasTouch: true });

  test('the Board is the desktop BoardView on the phone\'s Board: columns, cards, search, a filter, grouping, Progress and Needs you', async ({ page }) => {
    const phone = await open(page);
    await reachBoard(page);
    // The desktop's columns and cards, from read/board.
    const working = page.getByRole('region', { name: 'In progress, 1 task', exact: true });
    const card = working.locator('[data-task="T-a1b2c"]');
    await expect(card).toContainText('Rate limits for the sync relay');
    await expect(card).toContainText('#relay');
    await expect(card).toContainText('Ada');
    await expect(card.getByRole('button', { name: 'Relay hardening' })).toBeVisible();
    await expect(page.getByRole('region', { name: 'Backlog, 1 task', exact: true })).toContainText('Choose the backoff curve');
    await expect(page.getByRole('region', { name: 'Done, 1 task, folded', exact: true })).toBeVisible();
    // The strip combines the live agents with the Board's request and Question.
    await expect(page.getByRole('heading', { name: 'Needs you (4)' })).toBeVisible();
    await expect(needs(page)).toContainText('Field agent on Workstation asks: Bash: Rate limits');
    await expect(needs(page)).toContainText('Retry banner copy');
    await expect(page.getByRole('form', { name: `Answer: ${QUESTION.text}` })).toBeVisible();
    // Only the laptop knows its Dispatcher, and sets what agents take unasked; the page header makes a Task.
    await expect(page.getByRole('region', { name: 'Dispatcher' })).toHaveCount(0);
    await expect(page.getByText('Agents take unasked')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'New task', exact: true })).toHaveCount(0);
    await expect(page.locator('[data-tour="page-header"]').getByRole('button', { name: 'New Task', exact: true })).toBeVisible();
    expect(await smallTargets(page.locator('#satellite-page'))).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(TABLET.width);

    // Progress, from read/progress.
    await page.getByRole('button', { name: 'Progress' }).click();
    const progress = page.getByRole('dialog', { name: 'Progress' });
    await expect(progress.getByText('Relay hardening · harbor')).toBeVisible();
    await expect(progress.getByText('1 of 2 done · 50%')).toBeVisible();
    await page.keyboard.press('Escape');

    // The search narrows the cards as the person types.
    const search = page.getByLabel('Find tasks by id, title, description, criteria or tag');
    await search.fill('pairing');
    await expect(page.locator('[data-task]')).toHaveCount(1);
    await expect(page.locator('[data-task="T-d3e4f"]')).toBeVisible();
    await search.fill('');
    await expect(page.locator('[data-task="T-a1b2c"]')).toBeVisible();

    // A filter asks the phone's Board again with the desktop's filters.
    await page.getByRole('button', { name: 'Filters', exact: true }).click();
    await page.getByRole('combobox', { name: 'Project' }).click();
    await page.getByRole('option', { name: 'lighthouse' }).click();
    await page.keyboard.press('Escape');
    await expect(page.getByLabel('Filters on')).toContainText('Project: lighthouse');
    await expect(page.locator('[data-task="T-a1b2c"]')).toHaveCount(0);
    await expect(page.locator('[data-task="T-d3e4f"]')).toBeVisible();
    expect(phone.filters).toContainEqual({ project: 'lighthouse' });
    await page.getByRole('button', { name: 'Clear the project filter' }).click();
    await expect(page.locator('[data-task="T-a1b2c"]')).toBeVisible();

    // Grouping by project heads each column's groups.
    await page.getByRole('combobox', { name: 'Group by' }).click();
    await page.getByRole('option', { name: 'Group by project' }).click();
    await expect(working.getByRole('heading', { name: 'harbor', level: 3 })).toBeVisible();

    // Needs you's reasons open Ranyar's own Needs you page, not the laptop's Agents page.
    await page.getByRole('button', { name: '1 question: show it' }).click();
    await expect(page.getByRole('heading', { name: 'Needs you', level: 1 })).toBeVisible();
    expect(phone.laptop).toEqual([]);
  });

  test('a new prompt on the Board goes through Android confirmation and the counts follow', async ({ page }) => {
    await page.clock.install();
    const phone = await open(page, TABLET, '&open=task:T-d3e4f', { live: phoneWaitingAgents(false) });
    await page.getByRole('dialog').getByRole('button', { name: 'Close' }).click();
    const count = (n: number) => page.getByRole('complementary').getByRole('button', { name: `Needs you, ${n}` }).first();
    await expect(count(3)).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Needs you (3)' })).toBeVisible();
    // A fresh read on focus must include agents, even if Home already filled the shared cache.
    phone.views.live = phoneWaitingAgents();
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    const rate = needs(page).getByRole('listitem').filter({ hasText: 'Rate limits' });
    await expect(rate.getByText('npm test')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Needs you (4)' })).toBeVisible();
    // Let the shell poll once for the new prompt, then keep the next poll from masking a missed refresh after Allow.
    await page.clock.pauseAt(Date.now() + 5_000);
    await expect(count(4)).toBeVisible();
    const confirmations = native(page, () => {
      phone.views.live = phoneWaitingAgents(false);
      return { state: 'delivered' };
    });
    await rate.getByRole('button', { name: 'Allow', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Needs you (3)' })).toBeVisible();
    expect(confirmations).toEqual([{ op: 'answer', fingerprint: 'ws', body: { prompt: 'perm', answer: { decision: 'allow' }, agent: 'a1' } }]);
    await expect(count(3)).toBeVisible({ timeout: 1500 });
    expect(phone.writes).toEqual([]);
    expect(phone.laptop).toEqual([]);
  });

  test('the Board, Home and Needs you keep the same waiting agent, whose strip entry opens its session', async ({ page }) => {
    const phone = await open(page);
    await reachBoard(page);
    const sidebar = page.getByRole('complementary');
    for (const name of ['Home', 'Needs you', 'Board']) {
      await sidebar.getByRole('button', { name: new RegExp(`^${name}(,|$)`) }).first().click();
      await expect(page.getByRole('heading', { name, level: 1, exact: true })).toBeVisible();
      await expect(needs(page).getByText('npm test')).toBeVisible();
    }
    await needs(page).getByRole('button', { name: 'T-k7m8nRetry banner copy' }).click();
    await expect(page.getByRole('dialog', { name: 'Retry banner copy' })).toBeVisible();
    await page.getByRole('dialog').getByRole('button', { name: 'Close' }).click();
    await needs(page).getByRole('button', { name: 'Rate limits', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Rate limits', level: 1 })).toBeVisible();
    await expect(page.locator('[data-focused]')).toContainText('npm test');
    expect(phone.laptop).toEqual([]);
  });

  test('at 768 px even an empty Board opens sessions and tells where to enable answers on a device that refuses them', async ({ page }) => {
    const phone = await open(page, { width: 768, height: 1024 }, '', { board: phoneBoard(), needs: [] });
    await reachBoard(page);
    await expect(page.getByText("No tasks on this workspace's Board yet.")).toBeVisible();
    const docs = needs(page).getByRole('listitem').filter({ hasText: 'Docs pass' });
    const reason = docs.getByText('On MacBook, allow this device to answer agents in Devices and sync.');
    await expect(reason).toBeVisible();
    expect(await reason.evaluate(el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight)).toBe(true);
    await expect(docs.getByRole('button', { name: /^(Allow|Deny)/ })).toHaveCount(0);
    await docs.getByRole('button', { name: 'Dismiss: Docs pass' }).click();
    await expect(docs).toHaveCount(0);
    await needs(page).getByRole('button', { name: 'Rate limits', exact: true }).click();
    await expect(page.locator('[data-focused]')).toContainText('npm test');
    expect(phone.writes).toEqual([]);
    expect(phone.laptop).toEqual([]);
  });

  test('a card opens the desktop TaskDrawer, whose comment, move and answer are the phone\'s change/* views', async ({ page }) => {
    const phone = await open(page);
    await reachBoard(page);
    await page.getByRole('button', { name: /^T-g5h6j: Choose the backoff curve/ }).click();
    // The drawer is put in the page, so it takes the page's touch targets and keyboard room.
    const drawer = page.locator('#satellite-page').getByRole('dialog');
    await expect(drawer.getByRole('heading', { name: 'Choose the backoff curve' })).toBeVisible();
    await expect(drawer.getByText('The relay retries too eagerly after a dropped link.')).toBeVisible();
    await expect(drawer.getByText('Both work on a flaky link; exponential recovers faster.')).toBeVisible();
    await expect(drawer.getByText('P1 · high')).toBeVisible();
    await expect(drawer.getByRole('button', { name: /T-f0001: Relay hardening/ })).toBeVisible();
    // What no change/* view makes is left out: edits, tags, assignees, links, blocks, claims, pickup, Mend and Delete.
    for (const name of ['Rename the task', 'Copy link', 'Edit the description', 'Edit Acceptance criteria, one per line',
      'Add tag', 'Add assignee', 'Add a task it waits on', 'Mark blocked', 'Release', 'Ready for pickup', 'Mend this task', 'Delete']) {
      await expect(drawer.getByRole('button', { name, exact: true }), name).toHaveCount(0);
    }
    await expect(drawer.getByRole('combobox', { name: 'Priority' })).toHaveCount(0);
    await expect(drawer.getByRole('combobox', { name: 'Project' })).toHaveCount(0);
    expect(await smallTargets(drawer)).toEqual([]);

    // The Question, answered by its option: change/question.
    await drawer.getByRole('group', { name: 'Its options' }).getByRole('button', { name: 'Exponential (recommended)' }).click();
    await expect(drawer.getByTestId('question-answered')).toBeVisible();
    // A comment to the agent: change/comment.
    await drawer.getByLabel('Comment', { exact: true }).fill('Exponential, capped at a minute.');
    await drawer.getByLabel('To', { exact: true }).fill('Ada');
    await drawer.getByRole('button', { name: 'Send' }).click();
    await expect(drawer.getByLabel('Comment', { exact: true })).toHaveValue('');
    // A move: change/move.
    await drawer.getByRole('combobox', { name: 'Status' }).click();
    await page.getByRole('option', { name: 'Ready' }).click();
    await expect(page.getByText('Moved to Ready')).toBeVisible();
    expect(phone.writes).toEqual([
      ['question', { id: 'T-g5h6j', question: 'q1', option: 2 }],
      ['comment', { id: 'T-g5h6j', text: 'Exponential, capped at a minute.', to: ['Ada'] }],
      ['move', { id: 'T-g5h6j', status: 'ready' }],
    ]);
    await expect(page.getByRole('region', { name: 'Dispatcher' })).toHaveCount(0);
    expect(phone.laptop).toEqual([]);
  });

  test('a notification opens its Task in the drawer, which closes with the page', async ({ page }) => {
    const phone = await open(page, TABLET, '&open=task:T-d3e4f');
    await expect(page.getByRole('dialog').getByRole('heading', { name: 'Write the pairing guide' })).toBeVisible();
    await page.getByRole('dialog').getByRole('button', { name: 'Close' }).click();
    await expect(page.getByRole('heading', { name: 'Board', level: 1 })).toBeVisible();
    await page.getByRole('complementary').getByRole('button', { name: /^Home(,|$)/ }).first().click();
    await reachBoard(page);
    await expect(page.locator('[data-task="T-d3e4f"]')).toBeVisible();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    expect(page.url()).not.toContain('task=');
    expect(phone.laptop).toEqual([]);
  });
});

test.describe('on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('the Board stays today\'s list with 44 px targets: its search, a Task and a comment', async ({ page }) => {
    const phone = await open(page, PHONE);
    await expect(page.getByRole('heading', { name: 'Ranyar', level: 1 })).toBeVisible();
    await reachBoard(page);
    // A status at a time, each Task a card; not the desktop's columns.
    await expect(page.getByRole('heading', { name: 'backlog · 1' })).toBeVisible();
    await expect(page.getByRole('heading', { name: /^Needs you/ })).toHaveCount(0);
    await expect(needs(page)).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'P1 · T-a1b2c · harbor Rate limits for the sync relay' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Filters', exact: true })).toHaveCount(0);
    expect(await smallTargets(page.locator('#satellite-page'))).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(PHONE.width);
    // Its search.
    await page.getByLabel('Find Tasks').fill('pairing');
    await expect(page.getByRole('button', { name: /T-d3e4f/ })).toBeVisible();
    await expect(page.getByRole('button', { name: /T-a1b2c/ })).toHaveCount(0);
    await page.getByLabel('Find Tasks').fill('');
    // A Task, from the same read/task the drawer reads, with its Question and a comment.
    await page.getByRole('button', { name: /T-g5h6j/ }).click();
    await expect(page.getByRole('heading', { name: 'Choose the backoff curve' })).toBeVisible();
    await expect(page.getByRole('heading', { name: QUESTION.text })).toBeVisible();
    await expect(page.getByText('Both work on a flaky link; exponential recovers faster.')).toBeVisible();
    expect(await smallTargets(page.locator('#satellite-page'))).toEqual([]);
    await page.getByLabel('Comment', { exact: true }).fill('Exponential, please.');
    await page.getByRole('button', { name: 'Add comment' }).click();
    await expect(page.getByLabel('Comment', { exact: true })).toHaveValue('');
    expect(phone.writes).toEqual([['comment', { id: 'T-g5h6j', text: 'Exponential, please.' }]]);
    expect(phone.laptop).toEqual([]);
  });
});
