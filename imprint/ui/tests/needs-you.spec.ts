import { test, expect, type Locator, type Page } from '@playwright/test';
import { agentsTab, base } from './ui-fixtures';

// The Needs-you list (ADRs 0241, 0248): rows grouped into one entry per Task,
// the first five on Home and the Board, and the whole list on the Agents
// page's tab, filtered, paged and dismissed one entry or all at once.

const now = Date.now() / 1000;
type Row = { kind: string; id: string; task: string | null; title: string; reason: string; since: number | null; workspace: string; project?: string | null };

const row = (over: Partial<Row> & { id: string }): Row => ({
  kind: 'assigned', task: null, title: 'A task', reason: 'Assigned to you.', since: now - 600, workspace: 'default', project: 'shop', ...over,
});

/** Three reasons on T-many, an answer, eleven assigned Tasks over two projects, and a comment from another workspace. */
function rows(): Row[] {
  return [
    row({ kind: 'comment', id: 'c1', task: 'T-many1', title: 'Fix the tax rounding', reason: 'anvil (codex) wrote to you: Which table?', since: now - 60 }),
    row({ kind: 'comment', id: 'c2', task: 'T-many1', title: 'Fix the tax rounding', reason: 'anvil (codex) wrote to you: And rounding?', since: now - 120 }),
    row({ kind: 'assigned', id: 'assigned:T-many1:1', task: 'T-many1', title: 'Fix the tax rounding', since: now - 7200 }),
    row({ kind: 'answer', id: 'answer:s1:5', task: null, title: 'grimforge', reason: 'grimforge asks: Ship it?', since: now - 30000 }),
    ...Array.from({ length: 11 }, (_, i) => row({ id: `assigned:T-as${String(i).padStart(3, '0')}:1`, task: `T-as${String(i).padStart(3, '0')}`,
      title: `Assigned task ${i}`, since: now - 1000 - i, project: i % 2 ? 'site' : 'shop' })),
    row({ kind: 'comment', id: 'c9', task: 'T-else1', title: 'Elsewhere', reason: 'quill wrote to you: hi', since: now - 50, workspace: 'research' }),
  ];
}

/** The list and its dismissals; with `fail`, every dismissal is refused. */
async function mockNeedsYou(page: Page, list: Row[] = rows(), { fail = false, devices = [] }: {
  fail?: boolean; devices?: { name: string; here: boolean }[];
} = {}) {
  const dismissed: Record<string, unknown>[] = [];
  let current = [...list];
  await page.route('**/api/tasks/needs-you', route => route.fulfill({ json: { workspace: 'default', rows: current, mend: { devices } } }));
  await page.route('**/api/tasks/needs-you/dismiss', route => {
    const body = JSON.parse(route.request().postData() ?? '{}');
    dismissed.push(body);
    if (fail) return route.fulfill({ status: 500, json: { error: 'The Board could not be written.' } });
    const ids: string[] = body.rows ? body.rows.map((r: Row) => r.id) : [body.id];
    current = current.filter(r => !ids.includes(r.id));
    return route.fulfill({ json: { dismissed: body.rows ? ids.length : true } });
  });
  await page.route('**/api/tasks/board**', route => route.fulfill({ json: { workspace: 'default', total: 0, autonomy: 'ready',
    columns: { backlog: [], ready: [], in_progress: [], review: [], done: [], cancelled: [] },
    options: { projects: [], tags: [], assignees: [], holders: [], features: [] } } }));
  return dismissed;
}

test('a prompt that waits a few seconds is on the list before its time ends, without reading the list all the time', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mockNeedsYou(page, []);
  const list: Row[] = [];
  let prompts = 100, reads = 0;
  await page.route('**/api/queue?*', route => route.fulfill({ json: { active: null, queued: [], recent: [], prompts } }));
  await page.route('**/api/tasks/needs-you', route => { reads += 1; return route.fulfill({ json: { workspace: 'default', rows: list, mend: { devices: [] } } }); });
  await page.goto('/agents/#needs-you');
  await expect(page.getByText('Nothing waits for you.')).toBeVisible();
  // Looks at the queue that say nothing new do not read the list; its own 15 seconds may end once meanwhile.
  await page.waitForResponse('**/api/queue?*');
  const before = reads;
  for (let i = 0; i < 3; i += 1) await page.waitForResponse('**/api/queue?*');
  expect(reads - before).toBeLessThanOrEqual(1);
  list.push(row({ kind: 'answer', id: 'prompt:1', title: 'Codex in shop', reason: 'Codex asks: Bash: make', since: Date.now() / 1000 }));
  prompts = 101;
  await expect(page.getByText('Codex in shop').first()).toBeVisible({ timeout: 5_000 });
  list.pop();
  prompts = 102;
  await expect(page.getByText('Codex in shop')).toHaveCount(0, { timeout: 5_000 });
});

const none = "No device's Mend decides for you: what waits stays with you";
for (const { devices, line } of [
  { devices: [{ name: 'Northgate', here: false }], line: 'Mend decides for you on Northgate' },
  { devices: [], line: none },
]) {
  test(`Home and Needs you show who decides while entries wait — ${line}`, async ({ page }) => {
    await base(page, { mode: 'advanced', tutorials: false });
    await mockNeedsYou(page, rows(), { devices });
    await page.goto('/');
    const card = page.locator('[data-tour="home-needs-you"]');
    await expect(card.getByText(line, { exact: true })).toBeVisible();
    await card.getByRole('button', { name: 'See all 14' }).click();
    await expect(page.getByRole('toolbar', { name: 'Needs-you filters' })).toBeVisible();
    await expect(page.getByText(line, { exact: true })).toBeVisible();
    await page.getByLabel('Find in what needs you').fill('nothing matches this');
    await expect(page.getByText('Nothing matches', { exact: true })).toBeVisible();
    await expect(page.getByText(line, { exact: true })).toHaveCount(0);
  });
}

test('Mend looks first names this device and its peer above the waiting entries', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const devices = [{ name: 'Outpost', here: true }, { name: 'Northgate', here: false }];
  const waiting = { ...row({ id: 'c1', kind: 'comment', task: 'T-waits' }), mend: { state: 'looking', why: null } };
  await mockNeedsYou(page, [waiting], { devices });
  await page.goto('/agents/?show=looking#needs-you');
  await expect(page.getByRole('list', { name: 'What Mend looks at first' })).toBeVisible();
  await expect(page.getByText('Mend decides for you on this device, Northgate', { exact: true })).toBeVisible();
});

test('a linked device names its rows and only its granted prompt can be answered here', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const device = { fingerprint: 'bbbbbbbb', name: 'Outpost' };
  const prompt = { id: 'perm', kind: 'permission', tool: 'Bash', preview: 'npm test', questions: [], suggestions: [],
    created_at: now - 60, expires_at: null };
  const allowed = { ...row({ kind: 'answer', id: 'remote:bbbbbbbb:answer:s1:1', reason: 'Anvil asks: Run tests?' }),
    device, agent: 's1', answerable: true, prompt };
  const refused = { ...row({ kind: 'answer', id: 'remote:bbbbbbbb:answer:s2:2', reason: 'Bo asks: Build docs?' }),
    device, agent: 's2', answerable: false, prompt: { ...prompt, id: 'other', preview: 'npm run docs' } };
  const symptom = { ...row({ kind: 'symptom', id: 'symptom:ci_failed:shop', reason: 'CI failed on main.' }), device, remote: true };
  const folder = { ...row({ kind: 'workspace', id: 'workspace:root', title: 'Use workspace shop for /work', reason: 'Approve this folder.' }),
    device, remote: true, approval: { workspace: 'shop', folder: '/work', client: 'codex', asked_at: now } };
  const copy = { ...row({ kind: 'copy', id: 'copy:W-0123456789ab', title: 'Copy “rates” to a new workspace rates', reason: 'Codex asks to copy 2 memories.' }),
    device, remote: true, copy: { id: 'W-0123456789ab', seal: 's', state: 'waiting', items: [], counts: {}, reaches: [] } };
  const dismissed = await mockNeedsYou(page, [allowed, refused, symptom, folder, copy]);
  const answers: unknown[] = [];
  await page.route('**/api/agents/remote/bbbbbbbb/s1/actions/answer', route => {
    answers.push([route.request().method(), route.request().postDataJSON()]);
    return route.fulfill({ json: { state: 'delivered' } });
  });
  await page.goto('/agents/#needs-you');
  const list = page.getByRole('list', { name: 'What needs you' });
  const entry = (id: string) => list.locator(`[data-entry="${id}"]`);
  await expect(entry(symptom.id)).toContainText('on Outpost');
  await expect(entry(refused.id)).toContainText('Build docs?');
  await expect(entry(refused.id)).toContainText('Answer on Outpost');
  await expect(entry(refused.id).getByTestId('prompt-answer')).toHaveCount(0);
  await expect(entry(folder.id)).toContainText('Approve on Outpost');
  await expect(entry(folder.id).getByRole('button')).toHaveCount(0);
  // Only its own device or a phone's native confirmation decides on a copy (ADR 0678).
  await expect(entry(copy.id)).toContainText('Decide on Outpost');
  await expect(entry(copy.id).getByRole('button')).toHaveCount(0);
  await entry(allowed.id).getByRole('button', { name: 'Allow', exact: true }).click();
  await expect(entry(allowed.id).getByTestId('prompt-answered')).toBeVisible();
  expect(answers).toEqual([['POST', { prompt: 'perm', answer: { decision: 'allow' } }]]);
  await page.getByRole('button', { name: 'Dismiss all 3', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Dismiss' }).click();
  await expect(entry(symptom.id)).toHaveCount(0);
  await expect(entry(folder.id)).toBeVisible();
  expect(dismissed).toEqual([{ rows: [allowed, refused, symptom].map(({ id, workspace }) => ({ id, workspace })) }]);
});

test('Home shows the first five entries, one per Task, and leads to the whole list', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mockNeedsYou(page);
  await page.goto('/');
  const card = page.locator('[data-tour="home-needs-you"]');
  await expect(card.getByRole('heading', { name: 'Needs you (14)' })).toBeVisible();  // 16 rows, 14 entries
  const list = card.getByRole('list', { name: 'What needs you' });
  await expect(list.locator(':scope > li')).toHaveCount(5);
  // The agent waiting for an answer comes first though it is the oldest: it is blocked.
  await expect(list.locator(':scope > li').first()).toContainText('grimforge asks: Ship it?');
  const many = list.locator('li[data-entry="T-many1"]');
  await expect(many).toContainText('Which table?');
  await many.getByRole('button', { name: '2 more' }).click();
  await expect(many.getByRole('list', { name: 'More for T-many1' }).getByRole('listitem')).toHaveCount(2);
  await expect(card.getByRole('list', { name: 'Needs you by reason' }).getByRole('button')).toHaveText(['1 answer', '2 comments', '12 assigned']);
  await card.getByRole('button', { name: '1 answer: show it', exact: true }).click();
  await expect(page).toHaveURL(/\/agents\/\?needs=answer#needs-you$/);
  await expect(page.getByRole('group', { name: 'Reason' }).getByRole('button', { name: 'Answers 1' })).toHaveAttribute('aria-pressed', 'true');
  await page.goBack();
  await card.getByRole('button', { name: '2 comments: show them all', exact: true }).click();
  await expect(page).toHaveURL(/\/agents\/\?needs=comment#needs-you$/);
  await expect(agentsTab(page, /Needs you/)).toHaveAttribute('aria-current', 'page');
  await expect(page.getByRole('group', { name: 'Reason' }).getByRole('button', { name: 'Comments 2' })).toHaveAttribute('aria-pressed', 'true');
});

test('the tab filters by reason, project and text, and pages ten entries at a time', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mockNeedsYou(page);
  await page.goto('/agents/#needs-you');
  await expect(agentsTab(page, /Needs you/)).toContainText('14');
  const list = page.getByRole('list', { name: 'What needs you' });
  const entries = list.locator(':scope > li');
  await expect(entries).toHaveCount(10);
  await expect(page.getByRole('navigation', { name: 'Needs-you pages' })).toContainText('1–10 of 14');
  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(entries).toHaveCount(4);
  await expect(page.getByRole('navigation', { name: 'Needs-you pages' })).toContainText('11–14 of 14');

  const reasons = page.getByRole('group', { name: 'Reason' });
  await reasons.getByRole('button', { name: 'Assigned 12' }).click();
  await expect(page.getByRole('navigation', { name: 'Needs-you pages' })).toContainText('1–10 of 12');  // back to the first page
  await expect(list.locator('li[data-entry="T-many1"]')).toContainText('Assigned to you.');  // only that reason's row
  await expect(list.locator('li[data-entry="T-many1"]')).not.toContainText('Which table?');

  await page.getByRole('combobox', { name: 'Project' }).click();
  await page.getByRole('option', { name: 'site' }).click();
  await expect(entries).toHaveCount(5);
  await expect(page.getByRole('navigation', { name: 'Needs-you pages' })).toHaveCount(0);

  await page.getByRole('textbox', { name: 'Find in what needs you' }).fill('task 3');
  await expect(entries).toHaveCount(1);
  await expect(entries.first()).toContainText('Assigned task 3');
  await page.getByRole('textbox', { name: 'Find in what needs you' }).fill('nothing like this');
  await expect(page.getByText('Nothing matches')).toBeVisible();
  await page.getByRole('button', { name: 'Clear filters' }).first().click();
  await expect(page.getByRole('navigation', { name: 'Needs-you pages' })).toContainText('1–10 of 14');
});

test("an entry's dismissal takes all its rows in one call, and Dismiss all asks first", async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const dismissed = await mockNeedsYou(page);
  await page.goto('/agents/#needs-you');
  const list = page.getByRole('list', { name: 'What needs you' });
  await list.getByRole('button', { name: 'Dismiss all 3: Fix the tax rounding' }).click();
  await expect(list.locator('li[data-entry="T-many1"]')).toHaveCount(0);
  expect(dismissed[0]).toEqual({ rows: [{ id: 'c1', workspace: 'default' }, { id: 'c2', workspace: 'default' },
    { id: 'assigned:T-many1:1', workspace: 'default' }] });

  // One reason's entries, all at once, after the person confirms it.
  await page.getByRole('group', { name: 'Reason' }).getByRole('button', { name: 'Comments 1' }).click();
  await page.getByRole('button', { name: 'Dismiss it' }).click();
  const confirm = page.getByRole('alertdialog');
  await expect(confirm).toContainText('Only what the filters show is dismissed.');
  await confirm.getByRole('button', { name: 'Dismiss' }).click();
  await expect.poll(() => dismissed.length).toBe(2);
  expect(dismissed[1]).toEqual({ id: 'c9', workspace: 'research' });  // the other workspace's comment, in its own workspace
  await expect(page.getByText('Dismissed 1 entry')).toBeVisible();

  await page.getByRole('group', { name: 'Reason' }).getByRole('button', { name: /^All/ }).click();
  await page.getByRole('button', { name: 'Dismiss all 12' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Keep them' }).click();
  expect(dismissed).toHaveLength(2);
  await page.getByRole('button', { name: 'Dismiss all 12' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Dismiss' }).click();
  await expect(page.getByText('Nothing waits for you.')).toBeVisible();
  expect((dismissed[2].rows as Row[]).length).toBe(12);
});

test('Dismiss all takes entries of several workspaces in one call', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const dismissed = await mockNeedsYou(page);
  await page.goto('/agents/#needs-you');
  // Two comments on T-many1 here, and one from the research workspace.
  await page.getByRole('group', { name: 'Reason' }).getByRole('button', { name: 'Comments 2' }).click();
  await page.getByRole('button', { name: 'Dismiss all 2', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Dismiss' }).click();
  await expect(page.getByText('Dismissed 2 entries')).toBeVisible();
  expect(dismissed).toHaveLength(1);
  expect(Object.keys(dismissed[0])).toEqual(['rows']);
  expect((dismissed[0].rows as Row[]).map(r => `${r.workspace}/${r.id}`).sort()).toEqual(['default/c1', 'default/c2', 'research/c9']);
});

test('a refused Dismiss all says so, never that it dismissed, and keeps the entries', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  // One workspace's entries, so the request is the same before and after the fix: only what the person is told differs.
  const dismissed = await mockNeedsYou(page, rows().filter(r => r.workspace === 'default'), { fail: true });
  await page.goto('/agents/#needs-you');
  await page.getByRole('button', { name: 'Dismiss all 13', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Dismiss' }).click();
  await expect(page.getByText('Not dismissed')).toBeVisible();
  await expect(page.getByText('The Board could not be written.')).toBeVisible();
  await expect(page.locator('[data-sonner-toast]')).toHaveCount(1);  // the failure, and no "Dismissed 13 entries"
  await expect(page.getByText(/^Dismissed \d+ entr/)).toHaveCount(0);
  const list = page.getByRole('list', { name: 'What needs you' });
  await expect(list.locator('li[data-entry]')).toHaveCount(10);  // back on the first page
  expect(dismissed).toHaveLength(1);
});

test('Ready for pickup hands an entry\'s Task back to agents, and only where it can (ADR 0266)', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mockNeedsYou(page);
  const picked: string[] = [];
  await page.route('**/api/tasks/*/pickup', route => {
    const id = new URL(route.request().url()).pathname.split('/')[3];
    picked.push(id);
    return route.fulfill({ json: { task: { id, status: 'ready', assignees: [] }, read: 2 } });
  });
  await page.goto('/agents/#needs-you');
  const list = page.getByRole('list', { name: 'What needs you' });
  await list.getByRole('button', { name: 'Ready for pickup: Fix the tax rounding' }).click();
  await expect(list.locator('li[data-entry="T-many1"]')).toHaveCount(0);
  expect(picked).toEqual(['T-many1']);
  await expect(page.getByText('T-many1 is ready for pickup')).toBeVisible();
  // An agent's question has no Task to hand back, and another workspace's Task is not on this Board.
  await expect(list.locator('li[data-entry="answer:s1:5"]').getByRole('button', { name: /Ready for pickup/ })).toHaveCount(0);
  await expect(list.locator('li[data-entry="T-else1"]').getByRole('button', { name: /Ready for pickup/ })).toHaveCount(0);
});

test('a reviewed task waiting to be merged links to where the person merges it (ADR 0270)', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mockNeedsYou(page, [{ ...row({ kind: 'merge', id: 'merge:T-mrg01:abc', task: 'T-mrg01', title: 'Billing page',
    reason: "Reviewed and ready to merge, but Imprint will not deploy it: its base is the remote's default branch." }),
    links: [{ label: 'Pull request', url: 'https://github.com/alex/shop/pull/7' }] } as Row]);
  await page.goto('/agents/#needs-you');
  const entry = page.getByRole('list', { name: 'What needs you' }).locator('li[data-entry="T-mrg01"]');
  await expect(entry.getByRole('link', { name: 'Pull request' })).toHaveAttribute('href', 'https://github.com/alex/shop/pull/7');
  await expect(entry).toContainText('Reviewed and ready to merge');
  await expect(entry.getByRole('button', { name: /Ready for pickup/ })).toHaveCount(0);  // nothing to hand back
});

test('Waiting to land lists a Done Task with its reason and link (ADR 0288)', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mockNeedsYou(page, [{ ...row({ kind: 'landing', id: 'landing:T-land1:waiting_for_your_merge:1', task: 'T-land1',
    title: 'Ship the checkout', reason: 'Waiting to land: waiting for your merge. Merge it yourself into its base.',
    since: now - 90_000 }),
    links: [{ label: 'Pull request', url: 'https://github.com/alex/shop/pull/84' }], escalated: true } as Row]);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/agents/#needs-you');
  const entry = page.getByRole('list', { name: 'What needs you' }).locator('li[data-entry="T-land1"]');
  await expect(entry).toContainText('Waiting to land');
  await expect(entry.getByRole('link', { name: 'Pull request' })).toHaveAttribute('href', 'https://github.com/alex/shop/pull/84');
  await expect(page.getByRole('group', { name: 'Reason' }).getByRole('button', { name: /Waiting to land/ })).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(entry).toBeVisible();
  await expect(page.locator('body')).not.toHaveCSS('overflow-x', 'scroll');
});

test('the Symptoms group shows facts and age at phone and desktop widths (ADR 0299)', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mockNeedsYou(page, [row({
    kind: 'symptom', id: 'symptom:pass_over:default:T-stuck:1', task: 'T-stuck',
    title: 'Unblock the remote agents',
    reason: 'Passed over for the same reason for 30+ minutes: waiting for T-byg45 to reach dev.',
    since: now - 3 * 3600,
  })]);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/agents/#needs-you');
  const entry = page.getByRole('list', { name: 'What needs you' }).locator('li[data-entry="T-stuck"]');
  await expect(entry).toContainText('waiting for T-byg45 to reach dev');
  await expect(page.getByRole('group', { name: 'Reason' }).getByRole('button', { name: /Symptoms/ })).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(entry).toBeVisible();
  await expect(page.locator('body')).not.toHaveCSS('overflow-x', 'scroll');
});

test('a refused pickup keeps the entry and says why', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mockNeedsYou(page);
  await page.route('**/api/tasks/*/pickup', route => route.fulfill({ status: 400,
    json: { error: 'T-many1 has no acceptance criteria: add some so an agent knows when it is done, then mark it ready for pickup' } }));
  await page.goto('/agents/#needs-you');
  const list = page.getByRole('list', { name: 'What needs you' });
  await list.getByRole('button', { name: 'Ready for pickup: Fix the tax rounding' }).click();
  await expect(page.getByText('Not handed back')).toBeVisible();
  await expect(list.locator('li[data-entry="T-many1"]')).toHaveCount(1);
});

test('the Board shows five one-line entries and its See all opens the tab', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mockNeedsYou(page);
  await page.goto('/agents/#board');
  const card = page.locator('[data-tour="home-needs-you"]');
  await expect(card.getByRole('list', { name: 'What needs you' }).locator(':scope > li')).toHaveCount(5);
  await card.getByRole('button', { name: 'See all 14' }).click();
  await expect(page).toHaveURL(/#needs-you$/);
  await expect(page.getByRole('navigation', { name: 'Needs-you pages' })).toContainText('1–10 of 14');
  // Opening the tab from the page is a step, as from the navigation (ADR 0442).
  await page.goBack();
  await expect(page).toHaveURL(/#board$/);
  // The fold stays where the person left it.
  await card.getByRole('button', { name: 'Needs you (14)' }).click();
  await expect(card.getByRole('list', { name: 'What needs you' })).toHaveCount(0);
  await page.reload();
  await expect(page.locator('[data-tour="home-needs-you"]').getByRole('list', { name: 'What needs you' })).toHaveCount(0);
});

test('a list that cannot be read says why on Home and the tab, and Retry reads it again', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mockNeedsYou(page);
  let failing = true;
  await page.route('**/api/tasks/needs-you', route => failing
    ? route.fulfill({ status: 500, json: { error: 'The Board could not be read' } })
    : route.fulfill({ json: { workspace: 'default', rows: rows() } }));
  await page.goto('/');
  const card = page.locator('[data-tour="home-needs-you"]');
  await expect(card.getByRole('alert')).toContainText('Needs you could not be loaded. The Board could not be read');
  await page.goto('/agents/#needs-you');
  const alert = page.getByRole('alert').filter({ hasText: 'Needs you could not be loaded.' });
  await expect(alert).toContainText('The Board could not be read');
  failing = false;
  await alert.getByRole('button', { name: 'Retry' }).click();
  await expect(page.getByRole('list', { name: 'What needs you' }).locator(':scope > li')).toHaveCount(10);
  await expect(alert).toHaveCount(0);
});

test('the simple dashboard lists the Needs-you tab too', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  await mockNeedsYou(page, []);
  await page.goto('/');
  const card = page.locator('[data-tour="home-needs-you"]');
  await expect(card.getByText('Nothing waits for you.')).toBeVisible();
  await expect(card.getByText(none)).toHaveCount(0);
  await page.goto('/agents/#needs-you');
  await expect(agentsTab(page, /Needs you/)).toHaveAttribute('aria-current', 'page');
  await expect(page.getByText('Nothing waits for you.')).toBeVisible();
  await expect(page.getByText(none)).toHaveCount(0);
});

test('a Question is answered in its entry: an option, or the person\'s own words (ADR 0256)', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const question = { id: 'q1', text: 'Which tax table applies?', options: ['2025', '2026'], recommendation: 1,
    category: 'decision', assumed: null, assumed_at: null, until: now + 11 * 3600 };
  const security = { ...question, id: 'q2', text: 'May I rotate the API key?', options: ['Rotate it', 'Leave it'],
    recommendation: 0, category: 'security', until: null };
  const assumed = { ...question, id: 'q3', text: 'Round to cents?', options: ['Yes', 'No'], recommendation: 0,
    assumed: 'Yes', assumed_at: now - 600, until: null };
  await mockNeedsYou(page, [
    { ...row({ kind: 'question', id: 'question:T-q1:q1', task: 'T-q1', title: 'Fix the tax table', reason: 'anvil (codex) asks: Which tax table applies?' }), question } as Row,
    { ...row({ kind: 'question', id: 'question:T-q2:q2', task: 'T-q2', title: 'Rotate keys', reason: 'anvil asks: May I rotate the API key?' }), question: security } as Row,
    { ...row({ kind: 'question', id: 'assumed:T-q3:q3', task: 'T-q3', title: 'Round totals', reason: 'Imprint assumed "Yes"' }), question: assumed } as Row,
  ]);
  const answers: { task: string; body: Record<string, unknown> }[] = [];
  await page.route('**/api/tasks/*/answer', route => {
    const task = new URL(route.request().url()).pathname.split('/')[3];
    answers.push({ task, body: JSON.parse(route.request().postData() ?? '{}') });
    return route.fulfill({ json: { task: { id: task, status: 'ready' }, reopened: task === 'T-q3', follow_up: null } });
  });
  await page.goto('/agents/#needs-you');
  const list = page.getByRole('list', { name: 'What needs you' });
  const first = list.locator('li[data-entry="T-q1"]');
  await expect(first.getByText('Without your answer, the recommendation is assumed in 10 h')).toBeVisible();
  await first.getByRole('button', { name: '2026 (recommended)' }).click();
  await expect(first.getByTestId('question-answered')).toBeVisible();
  expect(answers[0]).toEqual({ task: 'T-q1', body: { option: 2, question: 'q1', workspace: 'default' } });

  const second = list.locator('li[data-entry="T-q2"]');
  await expect(second.getByText('Security: it waits for your answer.')).toBeVisible();
  await second.getByRole('textbox', { name: 'Your own answer to: May I rotate the API key?' }).fill('Ask me tomorrow');
  await second.getByRole('button', { name: 'Answer', exact: true }).click();
  await expect(second.getByTestId('question-answered')).toBeVisible();
  expect(answers[1].body).toEqual({ text: 'Ask me tomorrow', question: 'q2', workspace: 'default' });

  const third = list.locator('li[data-entry="T-q3"]');
  await expect(third.getByText(/Istaryo assumed\s*Yes/)).toBeVisible();
  await third.getByRole('button', { name: 'No', exact: true }).click();
  await expect(page.getByText('The work followed a different assumption, so it goes back to Ready.')).toBeVisible();
});

test('on a phone what answers an entry has its whole width, and on a desktop its column', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const question = { id: 'q1', text: 'Which tax table applies?', options: ['2025', '2026'], recommendation: 1,
    category: 'decision', assumed: null, assumed_at: null, until: null };
  await mockNeedsYou(page, [
    { ...row({ kind: 'question', id: 'question:T-q1:q1', task: 'T-q1', title: 'Fix the tax table', reason: 'anvil (codex) asks: Which tax table applies?' }), question } as Row,
  ]);
  const entry = page.locator('li[data-entry="T-q1"]');
  const own = entry.getByRole('textbox', { name: 'Your own answer to: Which tax table applies?' });
  /** The room its placeholder has beyond what it needs; below 0 its end is cut off. */
  const spare = () => own.evaluate((input: HTMLInputElement) => {
    const style = getComputedStyle(input);
    const context = document.createElement('canvas').getContext('2d')!;
    context.font = style.font;
    return input.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight) - context.measureText(input.placeholder).width;
  });
  const box = async (locator: Locator) => (await locator.boundingBox())!;
  await page.setViewportSize({ width: 390, height: 844 });
  for (const at of ['/', '/agents/#needs-you']) {
    await page.goto(at);
    await expect(own).toBeVisible();
    expect(await spare(), at).toBeGreaterThanOrEqual(0);
    const [form, item] = [await box(entry.getByTestId('question-answer')), await box(entry)];
    expect(form.width, at).toBeGreaterThan(item.width - 30);  // all of it but the entry's padding
  }
  await page.setViewportSize({ width: 1280, height: 900 });
  const [form, title, away] = [await box(entry.getByTestId('question-answer')), await box(entry.getByRole('button', { name: /Fix the tax table/ }).first()),
    await box(entry.getByRole('button', { name: 'Dismiss: Fix the tax table' }))];
  expect(form.x).toBe(title.x);
  expect(form.x + form.width).toBeLessThan(away.x);
});

test('a Question Mend settled says so with its reason, and the person can still change it (ADR 0491)', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const question = { id: 'q5', text: 'Which Mac runs the check?', options: ['The build server', 'Your laptop'], recommendation: 1,
    category: 'access', assumed: 'The build server', assumed_at: now - 600, until: null, why: 'It needs nothing from you.' };
  await mockNeedsYou(page, [
    { ...row({ kind: 'question', id: 'assumed:T-q5:q5', task: 'T-q5', title: 'Check on a Mac', reason: 'Mend settled it' }), question } as Row,
  ]);
  const answers: Record<string, unknown>[] = [];
  await page.route('**/api/tasks/*/answer', route => {
    answers.push(JSON.parse(route.request().postData() ?? '{}'));
    return route.fulfill({ json: { task: { id: 'T-q5', status: 'ready' }, reopened: true, follow_up: null } });
  });
  await page.goto('/agents/#needs-you');
  const entry = page.getByRole('list', { name: 'What needs you' }).locator('li[data-entry="T-q5"]');
  await expect(entry.getByText(/Mend settled it with\s*The build server.*: It needs nothing from you\. Answer to change it\./)).toBeVisible();
  await expect(entry.getByText(/Istaryo assumed/)).toHaveCount(0);
  await entry.getByRole('button', { name: /Your laptop/ }).click();
  await expect.poll(() => answers).toEqual([{ option: 2, question: 'q5', workspace: 'default' }]);
});

test('a decision nobody would assume promises no deadline and waits for the person (ADR 0256)', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const question = { id: 'q4', text: 'Which tax table applies?', options: ['2025', '2026'], recommendation: 1,
    category: 'decision', assumed: null, assumed_at: null, until: null };
  await mockNeedsYou(page, [
    { ...row({ kind: 'question', id: 'question:T-q4:q4', task: 'T-q4', title: 'Fix the tax table', reason: 'anvil asks: Which tax table applies?' }), question } as Row,
  ]);
  await page.goto('/agents/#needs-you');
  const entry = page.getByRole('list', { name: 'What needs you' }).locator('li[data-entry="T-q4"]');
  await expect(entry.getByText('No device assumes its recommendation, so it waits for your answer.')).toBeVisible();
  await expect(entry.getByText(/recommendation is assumed/)).toHaveCount(0);
});
