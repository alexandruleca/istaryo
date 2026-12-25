// PROTOTYPE (T-txysw): Ranyar's phone pages at three page scales of the same 1080 x 2340 px, 6.1 inch screen. Throwaway.
import { expect, test, type Page } from '@playwright/test';
import { fakePhone } from './phone-fixtures';
import { phoneBoard, phonePeers } from './satellite-fixtures';

const OUT = process.env.PROTO_OUT!;
const now = Math.floor(Date.now() / 1000);
// Android's density 480: 3 real px to a dp. The page gets what the status and gesture bars leave.
const SCREEN = { width: 1080, height: 2340 - 100 - 60 };
const SCALES = [['today', 1], ['real', 0.885], ['compact', 0.8]] as const;

const month = (back: number) => { const at = new Date(); at.setDate(1); at.setMonth(at.getMonth() - back);
  return `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, '0')}`; };
const perm = { id: 'perm', kind: 'permission', tool: 'Bash', description: null, preview: 'npm test -- uploads', questions: [], suggestions: [],
  created_at: now - 30, expires_at: null };
const agent = (id: string, client: string, name: string, title: string, state: string, more = {}) => ({ id, client, name, project: 'harbor',
  workspace: 'team', state, title, directory: '/home/dev/harbor', model: null, started_at: now - 1800, last_seen: now - 30, task: null,
  dispatched: null, prompts: [], since: now - 90, activity: { kind: 'thinking', label: 'Working', detail: '', since: now - 90, long: false }, ...more });
const pairs = [{ name: 'Workstation', workspace: 'team', last: now - 60, error: '', active: false },
  { name: 'MacBook', workspace: 'team', last: now - 120, error: '', active: false }];
const need = (i: number, title: string, reason: string) => ({ kind: 'question', id: `q${i}`, task: `T-q${i}`, project: 'harbor', title, reason,
  workspace: 'default', since: now - i * 900 });
const card = (id: string, status: string, title: string, priority: string, more = {}) => ({ id, project: 'harbor', status, title, priority, ...more });

async function phone(page: Page) {
  const board = phoneBoard([
    card('T-rate', 'in_progress', 'Rate limits for uploads', 'P1', { tags: ['api'] }),
    card('T-move', 'in_progress', 'Move the schema to the new store', 'P2'),
    card('T-docs', 'ready', 'Write the upload guide', 'P2', { tags: ['docs'] }),
    card('T-retry', 'ready', 'Resume an upload after the connection drops', 'P1'),
    card('T-logo', 'review', 'New icon on the start page', 'P3'),
    card('T-old', 'done', 'Clean up the old export', 'P3'),
  ]);
  await fakePhone(page, {
    status: { pairs, pairing: {}, push: null }, peers: phonePeers(pairs), history: [], stats: {}, progress: { projects: [], features: [] },
    live: [
      { name: 'Workstation', fingerprint: 'ws', online: true, answer_workspaces: ['team'], start_workspaces: ['team'], report: { agents: [
        agent('a1', 'claude-code', 'Ada', 'Rate limits for uploads', 'needs_answer', { prompts: [perm], question: 'Bash: npm test -- uploads',
          activity: { kind: 'asking', label: 'Needs your answer', detail: '', since: now - 30, long: false } }),
        agent('a2', 'codex', 'Bo', 'Move the schema to the new store', 'working')] } },
      { name: 'MacBook', fingerprint: 'mb', online: true, answer_workspaces: [], start_workspaces: [], report: { agents: [
        agent('a3', 'claude-code', 'Cy', 'Upload guide', 'idle', { activity: { kind: 'idle', label: 'Idle', detail: '', since: now - 900, long: false } })] } },
    ],
    needs: [need(1, 'Which retry ceiling should uploads keep?', 'Ada asks whether to stop after five tries or go on for an hour.'),
      need(2, 'Rename the export command?', 'Bo found two names for it in the guide.')],
    board, notes: { notes: [], total: 0 }, home: { device: 'Workstation', cloud: null, keeps: true }, chats: { home: [], phone: [] },
    summary: { state: 'live', received_at: now, summary: { device: 'Workstation', built_at: now - 300, stale: false, total: 48213, added_7d: 120,
      project_count: 12, source_count: 340, topic_count: 57, lang_count: 9, timeline: Array.from({ length: 12 }, (_, i) => ({ month: month(11 - i), count: 200 + 37 * i })), recent: [] } },
  });
  const event = (value: object) => JSON.stringify(value) + '\n';
  await page.route('**/api/satellite/chat', route => route.fulfill({ contentType: 'application/x-ndjson', body: [
    event({ type: 'source', device: 'Workstation' }),
    event({ type: 'chat', where: 'home', id: 'c1', device: 'ws', device_name: 'Workstation', title: 'Upload limits' }),
    event({ type: 'token', text: 'You settled on **10 uploads a minute** for each account, with a burst of 20.\n\nThe reasons you noted:\n\n- One account could fill the queue for everyone else\n- A burst of 20 lets a phone send a whole album at once\n- Past the limit, the reply says when to try again\n\nAda is building it now, and its tests are waiting for your permission.' }),
  ].join('') }));
  await page.goto('/satellite/#dashboard=unlock');
  await expect(page.getByRole('heading', { name: 'Ranyar', level: 1, exact: true })).toBeVisible();
}

for (const dark of [false, true]) for (const [name, scale] of SCALES) {
  test.describe(`${name} ${dark ? 'dark' : 'light'}`, () => {
    const dsf = 3 * scale;
    test.use({ viewport: { width: Math.round(SCREEN.width / dsf), height: Math.round(SCREEN.height / dsf) }, deviceScaleFactor: dsf, hasTouch: true,
      colorScheme: dark ? 'dark' : 'light' });
    test('pages', async ({ page }) => {
      await phone(page);
      const bar = page.getByRole('navigation', { name: 'Satellite' });
      const shot = async (what: string) => { await page.waitForTimeout(500); await page.screenshot({ path: `${OUT}/${what}-${name}-${dark ? 'dark' : 'light'}.png` }); };
      await page.waitForTimeout(400);
      await shot('home');
      await bar.getByRole('button', { name: /^Agents/ }).click();
      await shot('agents');
      await bar.getByRole('button', { name: 'More', exact: true }).click();
      await shot('more');
      await page.getByRole('navigation', { name: 'More pages' }).getByRole('button', { name: /^Board/ }).click();
      await shot('board');
      await bar.getByRole('button', { name: 'Ask', exact: true }).click();
      await page.getByLabel('Message', { exact: true }).fill('What did we decide about upload limits?');
      await page.getByRole('button', { name: 'Send' }).click();
      await expect(page.getByText('waiting for your permission')).toBeVisible();
      await page.getByLabel('Message', { exact: true }).blur();
      await shot('ask');
    });
  });
}
