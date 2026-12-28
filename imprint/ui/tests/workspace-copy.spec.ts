import { test, expect, type Page } from '@playwright/test';
import { base } from './ui-fixtures';

// A copy to another workspace that an agent prepared: the person sees every item and decides
// on that very list, in Needs you or under the chat reply that asked (ADR 0678).

const now = Date.now() / 1000;
const ID = 'W-0123456789ab';
const item = (n: number, kind: string, title: string, more: object = {}) =>
  ({ n, kind, title, project: '', memories: 1, fits: 1, whole: false, ...more });
const copy = (more: object = {}) => ({
  id: ID, seal: 's'.repeat(32), state: 'waiting', subject: 'payment gateway', from: 'default', to: 'gateway', target_exists: false,
  reaches: [] as string[],
  items: [item(1, 'project', 'payment-gateway', { memories: 1240 }),
    item(2, 'passages', 'How do we sign the webhooks?', { project: 'shop', memories: 310, fits: 4 }),
    item(3, 'note', 'Gateway call')],
  counts: { memories: 1244, existing: 0, sources: 31, projects: [], facts: 6, notes: 1, artifacts: 0 },
  result: {}, client: 'claude-code', session: null, changed_at: now - 40, job: null, job_status: null, ...more,
});
const row = (held: ReturnType<typeof copy>) => ({ kind: 'copy', id: `copy:${held.id}`, task: null,
  title: 'Copy “payment gateway” to a new workspace gateway', reason: 'Claude Code asks to copy 1,244 memories from default to gateway.',
  since: held.changed_at, workspace: 'default', copy: held });

async function needsYou(page: Page, held: ReturnType<typeof copy>) {
  await base(page, { mode: 'advanced', tutorials: false });
  const sent: { url: string; body: unknown }[] = [];
  let rows = [row(held)];
  await page.route('**/api/tasks/needs-you', route => route.fulfill({ json: { workspace: 'default', rows } }));
  await page.route(/\/api\/workspace\/copies\/[^/]+\/(approve|decline)$/, route => {
    const url = new URL(route.request().url()).pathname;
    sent.push({ url, body: JSON.parse(route.request().postData()!) });
    rows = [];
    return route.fulfill({ json: { ...held, state: url.endsWith('approve') ? 'copying' : 'declined' } });
  });
  await page.goto('/');
  return { sent, list: page.getByRole('list', { name: 'What needs you' }) };
}

for (const width of [1280, 390]) {
  test(`at ${width}px: the person sees every item, leaves one out and approves the rest`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    const { sent, list } = await needsYou(page, copy({ reaches: ['Laptop'] }));
    const card = list.getByTestId('workspace-copy');
    await expect(card).toContainText('1,244 memories from 31 sources, 1 note and 6 facts from default to gateway, a new workspace. The originals stay.');
    await expect(card).toContainText('gateway syncs with Laptop: what you copy goes there too.');
    await expect(card.getByRole('listitem')).toHaveText([
      'Project payment-gateway · 1,240 memories', 'Conversation How do we sign the webhooks? · shop · 4 of 310 passages', 'Note Gateway call']);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
    await expect(card.getByRole('button', { name: 'Copy all 3' })).toBeVisible();
    await card.getByRole('checkbox', { name: /How do we sign/ }).click();
    await card.getByRole('button', { name: 'Copy 2 of 3' }).click();
    await expect(page.getByText('Copying to gateway', { exact: true })).toBeVisible();
    expect(sent).toEqual([{ url: `/api/workspace/copies/${ID}/approve`, body: { seal: 's'.repeat(32), leave_out: [2] } }]);
    await expect(page.getByText('Nothing waits for you.')).toBeVisible();
  });
}

test('nothing is approved with every item left out, and Decline copies nothing', async ({ page }) => {
  const { sent, list } = await needsYou(page, copy({ items: [item(1, 'memory', 'Decision: sign webhooks')] }));
  const card = list.getByTestId('workspace-copy');
  await expect(card.getByRole('button', { name: 'Copy it' })).toBeEnabled();
  await card.getByRole('checkbox').click();
  await expect(card.getByRole('button', { name: /^Copy/ })).toBeDisabled();
  await card.getByRole('button', { name: 'Decline' }).click();
  await expect(page.getByText('Nothing was copied.')).toBeVisible();
  expect(sent.map(one => one.url)).toEqual([`/api/workspace/copies/${ID}/decline`]);
});

test('a refused approval stays on the list and says why', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await page.route('**/api/tasks/needs-you', route => route.fulfill({ json: { workspace: 'default', rows: [row(copy())] } }));
  await page.route(/\/api\/workspace\/copies\/[^/]+\/approve$/, route =>
    route.fulfill({ status: 409, json: { error: 'The list changed since it was shown. Look at it again before you approve.' } }));
  await page.goto('/');
  await page.getByRole('button', { name: 'Copy all 3' }).click();
  await expect(page.getByText('The list changed since it was shown.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Copy all 3' })).toBeEnabled();
});

test('a long list opens in full', async ({ page }) => {
  const { list } = await needsYou(page, copy({ items: Array.from({ length: 12 }, (_, i) => item(i + 1, 'source', `docs/${i + 1}.md`)) }));
  const card = list.getByTestId('workspace-copy');
  await expect(card.getByRole('listitem')).toHaveCount(8);
  await card.getByRole('button', { name: 'Show all 12' }).click();
  await expect(card.getByRole('listitem')).toHaveCount(12);
});

test('a chat reply that asked shows the list, and then how the copy went', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  let held: object = copy();
  const session = { id: 'chat1', title: 'Gateway', created_at: now, updated_at: now, replying: false };
  const messages = [
    { role: 'user', content: 'Make a workspace with everything about the payment gateway' },
    { role: 'tool', tool_name: 'workspace_copy', tool_args: { action: 'find', subject: 'payment gateway' }, content: `${ID}: what fits` },
    { role: 'tool', tool_name: 'workspace_copy', tool_args: { action: 'ask', copy: ID, to: 'gateway' },
      content: `Asked the person to copy 1,244 memories to workspace gateway. They approve or decline ${ID} on the dashboard.` },
    { role: 'assistant', content: 'Look through the list and approve it.' }];
  await page.route('**/api/chat/status', route => route.fulfill({ json: {
    provider: 'local', model_path: '', model_file: 'model.gguf', error: null, installed: true, model_ready: true } }));
  await page.route('**/api/chat/sessions', route => route.fulfill({ json: { sessions: [session] } }));
  await page.route('**/api/chat/sessions/*', route => route.fulfill({ json: { ...session, messages, summary: null } }));
  await page.route(`**/api/workspace/copies/${ID}`, route => route.fulfill({ json: held }));
  await page.route(`**/api/workspace/copies/${ID}/approve`, route => {
    held = copy({ state: 'done', target_exists: true, result: { memories: 1244, notes: 1, artifacts: 0, facts: 6, left: [] } });
    return route.fulfill({ json: copy({ state: 'copying' }) });
  });
  await page.goto('/chat/?id=chat1');
  const card = page.getByRole('region', { name: 'Copy to workspace gateway' });
  await expect(card).toHaveCount(1);
  await card.getByRole('button', { name: 'Copy all 3' }).click();
  await expect(card).toContainText('Copied 1,244 memories, 1 note and 6 facts to gateway.');
});
