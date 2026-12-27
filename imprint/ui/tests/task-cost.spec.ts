import { test, expect, type Page } from '@playwright/test';
import { agentsTab, base } from './ui-fixtures';
import { device, tokenUse, tokensReport } from './tokens-fixtures';

// What a Task used on this device, in its drawer, and what the last 7 days
// were for, in Tokens (ADR 0661), with an estimate at API prices (ADR 0662)
// and the budget the person sets for a Task (ADR 0663).
// Missing use is said, never shown as zero, and an estimate is no bill.

const now = Date.now() / 1000;
const advanced = { mode: 'advanced', tutorials: false } as const;
const counts = (tokens: number) => ({ input: tokens, cache_read: 0, cache_write_5m: 0, cache_write_1h: 0, cache_write: 0, output: 0, thinking: 0 });
/** Priced at $4 a million, but for what `unpriced` takes out. */
const estimate = (tokens: number, unpriced: { model: string | null; why: string; tokens: number }[] = []) => {
  const without = unpriced.reduce((sum, item) => sum + item.tokens, 0);
  return { usd: without < tokens ? (tokens - without) * 4 / 1e6 : null, coverage: (tokens - without) / tokens, checked: '2026-12-27', unpriced };
};
const figures = (tokens: number | null, unpriced?: Parameters<typeof estimate>[1]) => tokens === null
  ? { tokens, counts: null, estimate: null } : { tokens, counts: counts(tokens), estimate: estimate(tokens, unpriced) };
const ODD = [{ model: 'some-other-model', why: 'model', tokens: 300_000 }];

const TASK = {
  id: 'T-aaaa1', title: 'Fix the tax rounding', kind: 'task', description: '', project: 'shop', status: 'in_progress', priority: 'P2', position: null,
  acceptance: ['x'], tags: [], assignees: [], feature: null, feature_title: null, blockers: [], open_blockers: [], tasks: [], blocking: [], blocked: null,
  holder: null, previous_holder: null, stalling: false, stale: false, worked_by: null, last_checkpoint: null, checkpoints: 0, comments: [],
  comment_count: 0, created_at: now - 3600, created_by: { kind: 'user', device: 'laptop' }, updated_at: now - 60, ended_at: null, status_at: now - 60,
};

const usage = (over: Record<string, unknown> = {}) => ({
  task: 'T-aaaa1', workspace: 'default', plans: [], ...figures(1_500_000, ODD),
  roles: [
    { role: 'work', ...figures(1_200_000), failed: 200_000, missing: [] },
    { role: 'rework', ...figures(300_000, ODD), failed: 0, missing: [] },
    { role: 'review', ...figures(null), failed: 0, missing: [{ role: 'review', client: 'cursor', why: 'not_reported', count: 2 }] }],
  missing: [{ role: 'review', client: 'cursor', why: 'not_reported', count: 2 }],
  elsewhere: 1, tasks: [], counted_at: now - 30, stale: false, ...over,
});

type Change = { method: string; body: unknown };
/** `change` answers a change of the budget. */
async function drawer(page: Page, answer: unknown, change?: (asked: Change) => { status?: number; json: unknown }, task: Record<string, unknown> = TASK) {
  await base(page, advanced);
  await page.route('**/api/tasks/**', route => {
    const [id, part] = new URL(route.request().url()).pathname.split('/').slice(3);
    if (id === 'board') {
      return route.fulfill({ json: { workspace: 'default', total: 1, autonomy: 'ready',
        columns: { backlog: [], ready: [], in_progress: [task], review: [], done: [], cancelled: [] },
        options: { projects: ['shop'], tags: [], assignees: [], holders: [], features: [] } } });
    }
    if (id === 'inbox') return route.fulfill({ json: { comments: [], review: [] } });
    if (id !== task.id) return route.fulfill({ status: 404, json: { error: `No task ${id}` } });
    if (part === 'budget' && change) return route.fulfill(change({ method: route.request().method(), body: route.request().postDataJSON() }));
    if (part === 'usage') return answer === null ? route.fulfill({ status: 404, json: { error: 'Not Found' } }) : route.fulfill({ json: answer });
    return route.fulfill({ json: { task, history: [], related: {}, handoff: { last_checkpoint: null, branch: null, commit: null, files: [], conversation: null } } });
  });
  await page.goto('/agents/?task=T-aaaa1#board');
  return page.getByRole('dialog');
}

test('the drawer shows work, rework and review apart, and says what is missing', async ({ page }) => {
  const sheet = await drawer(page, usage());
  const section = sheet.getByTestId('task-usage');
  await expect(section.getByRole('row').filter({ hasText: 'Rework' })).toContainText('300k');
  await expect(section.locator('[data-role=work]')).toContainText('1.2M');
  await expect(section.locator('[data-role=review]')).toHaveText('Review—');
  await expect(section.locator('[data-role=total]')).toContainText('1.5M');
  await expect(section).toContainText('200k of it went to runs that did not finish.');
  await expect(section).toContainText('Missing: Review, 2 sessions of Cursor without token numbers, which Cursor does not report.');
  await expect(section).toContainText('1 claim on other devices: each device counts its own.');
  await expect(section).not.toContainText('The count is old');
});

test('the drawer says how much has a price before the estimate, and that it is no bill', async ({ page }) => {
  const sheet = await drawer(page, usage());
  const section = sheet.getByTestId('task-usage');
  await expect(section.locator('[data-role=work]')).toHaveText('Work1.2M$4.80');
  await expect(section.locator('[data-role=rework]')).toHaveText('Rework300k—');
  await expect(section.locator('[data-role=total]')).toHaveText('In all1.5Mfrom $4.80');
  await expect(section.getByTestId('estimate')).toHaveText(
    /^80% of these tokens have a price: about \$4\.80 at API prices\.Without a price: 300k of some-other-model \(no confirmed price\)\.An estimate from the providers' prices as of .*2026, not a bill\. A subscription is not paid by the token\.$/);
});

test('a subscription is named, and a report without any price shows none', async ({ page }) => {
  const sheet = await drawer(page, usage({ ...figures(300_000, ODD), roles: [{ role: 'work', ...figures(300_000, ODD), failed: 0, missing: [] }],
    missing: [], plans: [{ client: 'codex', plan: 'pro' }] }));
  const note = sheet.getByTestId('estimate');
  await expect(note).toContainText('0% of these tokens have a price.');
  await expect(note).toContainText('Codex uses the pro subscription, which is not paid by the token.');
  await expect(sheet.getByTestId('task-usage')).not.toContainText('$');
});

test('nothing recorded and an old count are said', async ({ page }) => {
  const sheet = await drawer(page, usage({ ...figures(null), roles: [], missing: [], elsewhere: 0, counted_at: now - 9000, stale: true }));
  await expect(sheet.getByTestId('task-usage')).toContainText('Nothing recorded yet.');
  await expect(sheet.getByTestId('task-usage')).toContainText('The count is old');
});

test('an older server leaves the drawer as it was', async ({ page }) => {
  const older = await drawer(page, {});
  await expect(older.getByText('Acceptance criteria')).toBeVisible();
  await expect(older.getByTestId('task-usage')).toHaveCount(0);
});

const budget = (over: Record<string, unknown> = {}) => ({
  unit: 'tokens', amount: 2_000_000, pause: false, warned_at: null, used: 1_500_000, share: 0.75, reached: false, warn_percent: 80, ...over,
});

test('the person sets, changes and removes a budget in the drawer', async ({ page }) => {
  const asked: Change[] = [];
  let now: unknown = null;
  const sheet = await drawer(page, usage({ budget: null }), change => {
    asked.push(change);
    now = change.method === 'DELETE' ? null : budget(change.body as Record<string, unknown>);
    return { json: usage({ budget: now }) };
  });
  const part = sheet.getByTestId('task-budget');
  await part.getByRole('button', { name: 'Set a budget' }).click();
  const amount = part.getByRole('textbox', { name: 'Budget on this device' });
  for (const wrong of ['lots', '0', '-5', '2,5M', '']) {
    await amount.fill(wrong);
    await expect(part.getByRole('button', { name: 'Save' })).toBeDisabled();
  }
  await expect(part.getByRole('checkbox', { name: 'Hold new Dispatched sessions at the limit' })).not.toBeChecked();
  await amount.fill('2M');
  await part.getByRole('button', { name: 'Save' }).click();
  await expect(part).toContainText('Budget1.5M of 2M tokens · 75%');
  await expect(part.getByRole('meter', { name: 'Budget used' })).toHaveAttribute('aria-valuenow', '75');
  await expect(part).toContainText('The missing use and the claims on other devices are not in it.');

  await part.getByRole('button', { name: 'Change budget' }).click();
  await expect(amount).toHaveValue('2,000,000');
  await part.getByRole('combobox', { name: 'Budget unit' }).click();
  await page.getByRole('option', { name: 'Dollars, estimated' }).click();
  await amount.fill('$12.50');
  await part.getByRole('checkbox').click();
  await part.getByRole('button', { name: 'Save' }).click();
  await expect(part).toContainText('New Dispatched sessions wait for you at the limit.');

  await part.getByRole('button', { name: 'Change budget' }).click();
  await part.getByRole('button', { name: 'Remove budget' }).click();
  await expect(part.getByRole('button', { name: 'Set a budget' })).toBeVisible();
  expect(asked).toEqual([
    { method: 'PUT', body: { unit: 'tokens', amount: 2_000_000, pause: false } },
    { method: 'PUT', body: { unit: 'usd', amount: 12.5, pause: true } },
    { method: 'DELETE', body: null }]);
});

test('a reached budget says what waits, and a dollar budget what it leaves out', async ({ page }) => {
  const sheet = await drawer(page, usage({ missing: [], elsewhere: 0,
    budget: budget({ unit: 'usd', amount: 4, used: 4.8, share: 1.2, reached: true, pause: true }) }));
  const part = sheet.getByTestId('task-budget');
  await expect(part).toContainText('Budget$4.80 of $4.00 · 120%');
  await expect(part).toContainText('Used up: new Dispatched sessions wait until you raise or remove it.');
  await expect(part).toContainText('Counts only the 80% of its tokens that have a price.');
  await expect(part.getByRole('meter')).toHaveAttribute('aria-valuenow', '100');
});

test('a budget with nothing to count is not at zero, and a refused one says why', async ({ page }) => {
  const sheet = await drawer(page, usage({ ...figures(null), roles: [], missing: [], elsewhere: 0, budget: budget({ used: null, share: null }) }),
    () => ({ status: 400, json: { error: 'A budget in tokens is a whole number' } }));
  const part = sheet.getByTestId('task-budget');
  await expect(part).toContainText('Budget— of 2M tokens');
  await expect(part).toContainText('Nothing recorded to count yet.');
  await part.getByRole('button', { name: 'Change budget' }).click();
  await part.getByRole('button', { name: 'Save' }).click();
  await expect(part.getByRole('alert')).toContainText('A budget in tokens is a whole number');
});

test('a Feature and an older server have no budget to set', async ({ page }) => {
  const sheet = await drawer(page, usage());
  await expect(sheet.getByTestId('task-usage')).toBeVisible();
  await expect(sheet.getByTestId('task-budget')).toHaveCount(0);
});

const week = () => ({
  workspace: 'default', days: 7, plans: [], ...figures(2_000_000), assigned: figures(1_500_000), more_tasks: 0, unplaced: 5_000, counted_at: now - 30, stale: false,
  tasks: [{ id: 'T-aaaa1', title: 'Fix the tax rounding', ...figures(1_400_000) }, { id: null, title: null, ...figures(100_000) }],
  unassigned: [{ why: 'no_task', ...figures(450_000) }, { why: 'unknown_parent', ...figures(50_000) }],
  models: [{ model: 'claude-opus-5-5', ...figures(2_000_000) }],
});

async function tokens(page: Page, answer: unknown) {
  await base(page, advanced);
  const use = { new_input: 1_000_000, cached_input: 900_000, output: 100_000 };
  await page.route('**/api/agents/tokens', route => route.fulfill({ json: tokensReport([device('Workstation', {
    fingerprint: null, here: true, report_at: null, ...tokenUse(ago => ago === 0 ? { 'claude-code': use } : {}, { 'claude-opus-5-5': use }) })]) }));
  await page.route('**/api/agents/usage', route => route.fulfill({ json: answer }));
  await page.goto('/agents/');
  await agentsTab(page, 'Tokens').click();
}

test('Tokens says what the last 7 days were for, with what belongs to no Task in plain sight', async ({ page }) => {
  await tokens(page, week());
  const table = page.getByRole('table', { name: 'Token use by Task on this device, last 7 days' });
  await expect(table.locator('[data-usage="T-aaaa1"]')).toContainText('Fix the tax rounding');
  await expect(table.locator('[data-usage="T-aaaa1"]')).toContainText('1.4M');
  await expect(table.locator('[data-usage=no_task]')).toContainText('UnassignedNo Task held at the time');
  await expect(table.locator('[data-usage=unknown_parent]')).toContainText('50k');
  await expect(table).toContainText('A Task that was deleted');
  await expect(table.locator('[data-usage=total]')).toHaveText('Total2M$8.00');
  await expect(page.getByTestId('estimate')).toContainText('All of these tokens have a price: about $8.00 at API prices.');
  await expect(page.getByText('5k more tokens belong to sessions without a workspace')).toBeVisible();
});

test('Tokens keeps its page when a server has no such report', async ({ page }) => {
  await tokens(page, {});
  await expect(page.getByRole('heading', { name: /^By client/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'What it was for' })).toHaveCount(0);
});
