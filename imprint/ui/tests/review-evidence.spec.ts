import { test, expect, type Page } from '@playwright/test';
import { base } from './ui-fixtures';

// What a Task's review and checks rest on (ADR 0660), in the Task's drawer and
// under Waiting to land. The API answers one of the four main states; the page
// shows it, names every revision and source, and offers nothing that acts.

const now = Date.now() / 1000;
const REVIEWED = 'c83df10'.padEnd(40, '0');
const PUSHED = 'a51fe28'.padEnd(40, '0');
const PULL = 'https://github.com/octo/shop/pull/84';

const check = (name: string, outcome: string, over: Record<string, unknown> = {}) => ({
  name, outcome, workflow: 'CI', url: `${PULL}/checks`, os: null, arch: null, emulated: null, ...over,
});
const linux = (outcome: string) => check('test (ubuntu-latest)', outcome, { os: 'linux' });

function evidence(state: 'running' | 'new_commit' | 'passed' | 'offline') {
  const commit = state === 'new_commit' ? PUSHED : REVIEWED;
  const items = state === 'running' || state === 'new_commit' ? [linux('running'), check('lint', 'passed')] : [linux('passed'), check('lint', 'passed')];
  const short = commit.slice(0, 7);
  const next = {
    running: { label: 'CI is next', advice: 'Wait for test (ubuntu-latest). No action is needed from the author.', owner: 'CI', reason: `1 of 2 checks on ${short} not finished.` },
    new_commit: { label: 'Review the new revision', advice: 'The passed verdict and its test results refer to c83df10. Review the new diff and wait for checks on a51fe28.', owner: 'a reviewer', reason: 'The verdict was given on c83df10.' },
    passed: { label: 'Review it for merge', advice: "The pull request's checks passed on c83df10. Confirm the scope and any native evidence it needs.", owner: 'you', reason: 'The review and the checks are on the current revision, and the merge is yours.' },
    offline: { label: 'Current status unavailable', advice: 'The last report was for c83df10. Do not infer the current revision from an old result.', owner: 'Istaryo', reason: 'GitHub has not answered this device lately, or its Dispatcher is off.' },
  }[state];
  const stale = state === 'new_commit';
  return {
    next: { state, ...next },
    head: { commit, change: commit, branch: 'task/evid1-sort', source: 'observed on GitHub', at: now - 60, on_pull: true, text: short },
    base: { branch: 'dev', commit: null, source: 'observed on GitHub', at: now - 60, tested_merge: null, text: 'dev', notes: ['GitHub may test a merge of the head and this base. Its answer does not name that commit.'] },
    pull: { number: 84, url: PULL, state: 'OPEN', draft: false, merge_commit: null },
    review: { outcome: 'passed', commit: REVIEWED, at: now - 600, by: 'Ness (codex)', stale, source: 'recorded on the Board', text: stale ? 'Stale · passed c83df10' : 'Passed c83df10' },
    earlier: [], approval: null, landed: null,
    checks: { commit, outcome: state === 'passed' || state === 'offline' ? 'passed' : 'running', current: true, fresh: state !== 'offline', source: 'observed from CI',
      seen_at: now - 60, items, text: state === 'offline' ? '2 passed, when last seen' : state === 'passed' ? '2 passed' : '1 running, 1 passed', notes: [] },
    native: { platforms: [], needs: null, covered: null, text: `Linux: ${items[0].outcome}`, notes: ['No passed check names Windows or macOS.'] },
    reported: [check('npm test', 'passed', { url: null, platform: 'Windows 11 x64', source: 'reported by reviewer', by: 'Ness (codex)', at: now - 620, commit: REVIEWED, current: !stale })],
    independence: { worker_client: 'claude-code', reviewer_client: 'codex', relation: 'different_client', provider: 'unknown', source: 'recorded on the Board', text: 'Worked by claude-code, reviewed by codex · provider unknown' },
    observed_at: state === 'offline' ? now - 7200 : now - 60,
  };
}

const task = {
  id: 'T-evid1', title: 'Sort the table', kind: 'task', description: '', project: 'shop', status: 'done', priority: 'P2', position: null, acceptance: ['Sorted'],
  tags: [], assignees: [], feature: null, feature_title: null, blockers: [], open_blockers: [], tasks: [], blocking: [], blocked: null, holder: null,
  previous_holder: null, stalling: false, stale: false, worked_by: null, last_checkpoint: null, checkpoints: 0, comments: [], comment_count: 0,
  created_at: now - 3600, created_by: { kind: 'user', device: 'laptop' }, updated_at: now - 60, ended_at: now - 60, status_at: now - 60,
};

/** The Board with one Task and its Waiting to land row; returns every request that was not a read. */
async function mock(page: Page, shown: unknown) {
  const changes: string[] = [];
  await page.route('**/api/tasks/**', route => {
    const request = route.request();
    const path = new URL(request.url()).pathname.split('/').slice(3).join('/');
    // The page tells the Dispatcher's strip to look again, whatever a Task shows.
    if (request.method() !== 'GET' && path !== 'dispatch/refresh') changes.push(`${request.method()} ${path}`);
    if (path === 'board') {
      return route.fulfill({ json: { workspace: 'default', total: 1, autonomy: 'ready',
        columns: { backlog: [], ready: [], in_progress: [], review: [], done: [task], cancelled: [] },
        options: { projects: ['shop'], tags: [], assignees: [], holders: [], features: [] } } });
    }
    if (path === 'needs-you') {
      return route.fulfill({ json: { workspace: 'default', mend: { devices: [] }, rows: [{ kind: 'landing', id: 'landing:T-evid1:1', task: task.id, title: task.title,
        reason: 'Waiting to land: waiting for your merge. Merge it yourself into its base.', since: now - 600, workspace: 'default', project: 'shop',
        links: [{ label: 'Pull request', url: PULL }], ...(shown ? { evidence: shown } : {}) }] } });
    }
    if (path === task.id) {
      return route.fulfill({ json: { task, history: [], related: {}, evidence: shown, handoff: { previous_holder: null, last_checkpoint: null, checkpoints: [],
        branch: null, commit: null, files: [], conversation: null } } });
    }
    if (path === 'inbox') return route.fulfill({ json: { comments: [], review: [] } });
    return route.fulfill({ status: 404, json: { error: `No task ${path}` } });
  });
  return changes;
}

for (const { state, label, review, checks, owner } of [
  { state: 'running', label: 'CI is next', review: 'Passed c83df10', checks: '1 running, 1 passed on c83df10', owner: 'CI' },
  { state: 'new_commit', label: 'Review the new revision', review: 'Stale · passed c83df10', checks: '1 running, 1 passed on a51fe28', owner: 'a reviewer' },
  { state: 'passed', label: 'Review it for merge', review: 'Passed c83df10', checks: '2 passed on c83df10', owner: 'you' },
  { state: 'offline', label: 'Current status unavailable', review: 'Passed c83df10', checks: '2 passed, when last seen on c83df10', owner: 'Istaryo' },
] as const) {
  test(`the drawer shows ${state}, with the revision and source of each piece and nothing to press`, async ({ page }) => {
    await base(page, { mode: 'advanced', tutorials: false });
    const changes = await mock(page, evidence(state));
    await page.goto(`/agents/?task=${task.id}#board`);
    const shown = page.getByRole('dialog').locator(`[data-evidence="${state}"]`);
    await expect(shown.getByText(label, { exact: true })).toBeVisible();
    await expect(shown).toContainText(`Next: ${owner}.`);
    await expect(shown.getByRole('definition').filter({ hasText: review })).toContainText('recorded on the Board');
    await expect(shown.getByRole('definition').filter({ hasText: checks })).toContainText('observed from CI');
    await expect(shown.getByRole('definition').filter({ hasText: 'npm test' })).toContainText('reported by reviewer · on c83df10');
    await expect(shown).toContainText('Worked by claude-code, reviewed by codex · provider unknown');
    await expect(shown).toContainText('No decisions or changes are made here.');
    await expect(shown.getByRole('button')).toHaveCount(0);
    await expect(shown.getByRole('link', { name: 'Pull request #84' })).toHaveAttribute('href', PULL);
    expect(changes).toEqual([]);
  });
}

test('a report about an earlier revision says so beside the new head', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mock(page, evidence('new_commit'));
  await page.goto(`/agents/?task=${task.id}#board`);
  await expect(page.getByRole('dialog').getByRole('definition').filter({ hasText: 'npm test' })).toContainText('on c83df10, an earlier revision');
});

test('Waiting to land shows the next step, and its pieces when asked, on a phone too', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const changes = await mock(page, evidence('new_commit'));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/agents/#needs-you');
  const shown = page.locator('[data-entry="T-evid1"]').locator('[data-evidence="new_commit"]');
  await expect(shown.getByText('Review the new revision', { exact: true })).toBeVisible();
  await expect(shown.getByText('Stale · passed c83df10')).toHaveCount(0);
  await shown.getByRole('button', { name: 'Revisions and checks' }).click();
  await expect(shown.getByText('Stale · passed c83df10')).toBeVisible();
  await expect(shown.getByRole('button')).toHaveCount(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect(changes).toEqual([]);
});

test('evidence that could not be read says so, and a Task without any shows no section', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  await mock(page, { next: { state: 'unknown', label: 'The evidence could not be read', advice: 'KeyError: gone', owner: 'you', reason: 'Look at the Task and its pull request themselves.' } });
  await page.goto(`/agents/?task=${task.id}#board`);
  await expect(page.getByRole('dialog').getByText('The evidence could not be read')).toBeVisible();
  await mock(page, null);
  await page.reload();
  await expect(page.getByRole('dialog').getByText('Acceptance criteria')).toBeVisible();
  await expect(page.getByRole('dialog').getByText('Review evidence')).toHaveCount(0);
});
