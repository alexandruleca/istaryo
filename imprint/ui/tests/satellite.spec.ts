import { expect, test, type Page } from '@playwright/test';

test.use({ viewport: { width: 360, height: 740 } });

async function phone(page: Page, grant = true, opened = '') {
  const calls: string[] = [];
  const writes: unknown[] = [];
  const prompt = { id: 'perm', kind: 'permission', tool: 'Bash', preview: 'printf hello', questions: [], suggestions: [] };
  const agent = { id: 'a', workspace: 'team', state: 'needs_answer', name: 'Field agent', prompts: [prompt], dispatched: { run: 'r' } };
  const data: Record<string, unknown> = {
    status: { pairs: [{ name: 'Laptop', workspace: 'team' }], pairing: {}, push: 'ntfy.example.org', channel: 'stable' },
    board: [{ id: 'T-test', project: 'field', status: 'backlog', title: 'Plans' }],
    task: { id: 'T-test', project: 'field', status: 'review', priority: 'P2', title: 'Plans', description: 'Check the plans',
      acceptance: [], comments: [] },
    needs: [], notes: { notes: [], total: 0 },
    live: [{ name: 'Laptop', fingerprint: 'fp', online: true, answer_workspaces: grant ? ['team'] : [], report: { agents: [agent] } }],
    artifacts: [{ id: 'paper', title: 'Brief', kind: 'page' }],
    artifact: { title: 'Brief', version: 'v', type: 'text/html', path: 'index.html', files: ['index.html'],
      text: '<p>Local preview</p><script>parent.document.title="ran"</script>', comments: [] },
  };
  await page.route('**/api/**', async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    calls.push(path);
    expect(req.headers()['x-imprint-dashboard']).toBe('unlock');
    if (path.includes('/change/')) writes.push([path.split('/').pop(), req.postDataJSON()]);
    await route.fulfill({ json: data[path.split('/').pop()!] ?? {} });
  });
  await page.goto('/satellite/#dashboard=unlock' + opened);
  await expect(page.getByRole('heading', { name: opened.startsWith('&open=agent:') ? 'Needs you' : 'Board' })).toBeVisible();
  expect(page.url()).not.toContain('unlock');
  return { calls, writes };
}

test('the phone shows portable pages and writes Tasks and Notes to the local backend', async ({ page }) => {
  const { calls, writes } = await phone(page);
  await expect(page.getByRole('navigation')).toHaveCount(1);
  await expect(page.getByRole('link')).toHaveCount(0);
  await page.getByText('New Task').click();
  await page.getByLabel('Task title').fill('Plans');
  await page.getByLabel('Project').fill('field');
  await page.getByText('Add to Backlog').click();
  await expect(page.getByText('New Task')).toBeVisible();
  await page.getByRole('button', { name: 'Notes' }).click();
  await page.getByText('New Note').click();
  await page.getByLabel('Note text').fill('Local draft');
  await page.getByText('Save Note').click();
  await expect(page.getByText('New Note')).toBeVisible();
  expect(writes).toEqual([['create', { title: 'Plans', project: 'field', description: '' }],
    ['save-note', { title: '', body: 'Local draft' }]]);
  await page.getByText('More', { exact: true }).click();
  await expect(page.getByText('Skills and personas')).toBeVisible();
  await expect(page.getByText('Core memories')).toBeVisible();
  await page.getByText('Artifacts').click();
  await page.getByText('Brief').click();
  await expect(page.frameLocator('iframe').getByText('Local preview')).toBeVisible();
  await expect(page.locator('iframe')).toHaveAttribute('sandbox', '');
  expect(await page.title()).not.toBe('ran');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
  expect(calls.every(path => path.startsWith('/api/satellite/'))).toBe(true);
});

test('a canceled answer requires another native confirmation, as do messages and stops', async ({ page }) => {
  const { writes } = await phone(page);
  const approvals: unknown[] = [];
  page.on('dialog', async dialog => {
    expect(dialog.message()).toBe('agent');
    approvals.push(JSON.parse(dialog.defaultValue()));
    if (approvals.length === 1) await dialog.dismiss();
    else await dialog.accept('{"state":"delivered"}');
  });
  await page.getByText('Needs you').click();
  const allow = page.getByRole('button', { name: 'Allow', exact: true });
  await allow.click();
  await expect(page.getByText('Confirmation canceled.')).toBeVisible();
  await allow.click();
  await expect(page.getByTestId('prompt-answered')).toBeVisible();
  await page.getByLabel('Message', { exact: true }).fill('Go ahead');
  await page.getByText('Send message').click();
  await page.getByText('Stop run').click();
  const answer = { fingerprint: 'fp', op: 'answer', body: { agent: 'a', prompt: 'perm', answer: { decision: 'allow' } } };
  expect(approvals).toEqual([answer, answer, { fingerprint: 'fp', op: 'message', body: { agent: 'a', text: 'Go ahead' } },
    { fingerprint: 'fp', op: 'stop', body: { agent: 'a', run: 'r' } }]);
  expect(writes).toEqual([]);
});

test('the laptop can withhold the grant while continuing to show its agents', async ({ page }) => {
  await phone(page, false);
  await page.getByRole('button', { name: 'Live', exact: true }).click();
  await expect(page.getByText('Field agent')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Allow', exact: true })).toBeDisabled();
  await expect(page.getByText('Send message')).toHaveCount(0);
  await expect(page.getByText('Stop run')).toHaveCount(0);
});

test('a notification opens the prompt it names, or its Task, after unlock and while open', async ({ page }) => {
  await phone(page, true, '&open=agent:perm');
  await expect(page.locator('article[data-focused]')).toContainText('Field agent');
  expect(page.url()).not.toContain('open=');
  // The Android host sets the fragment again when another notification is tapped.
  await page.evaluate(() => { window.location.hash = 'open=task:T-test'; });
  await expect(page.getByRole('heading', { name: 'Plans' })).toBeVisible();
  await expect(page.getByText('Check the plans')).toBeVisible();
  await page.getByRole('button', { name: 'Needs you' }).click();
  await expect(page.locator('article[data-focused]')).toHaveCount(0);
  await page.getByRole('button', { name: 'Board' }).click();
  await expect(page.getByText('New Task')).toBeVisible();
});

test('Devices names the push service and offers updates only through the Android host', async ({ page }) => {
  const { writes } = await phone(page);
  const asked: string[] = [];
  page.on('dialog', async dialog => {
    expect(dialog.message()).toBe('update');
    asked.push(dialog.defaultValue());
    const ready = asked.includes('check') ? '0.82.0' : null;
    await dialog.accept(JSON.stringify({ version: '0.81.0', status: ready ? 'Istaryo 0.82.0 is ready to install' : 'Up to date', checked: 0, ready }));
  });
  await page.getByText('More', { exact: true }).click();
  await page.getByText('Devices').click();
  await expect(page.getByText('Through ntfy.example.org, end-to-end encrypted.')).toBeVisible();
  await expect(page.getByText('istaryo config set sync.push_hosts push.quentistaryo.com,ntfy.example.org')).toBeVisible();
  await expect(page.getByText('Istaryo 0.81.0')).toBeVisible();
  await page.getByLabel('Update channel').selectOption('dev');
  await page.getByText('Check for updates').click();
  await page.getByText('Install 0.82.0').click();
  // A ready update can still be checked again.
  await expect(page.getByText('Check for updates')).toBeVisible();
  expect(asked.slice(0, 1)).toEqual(['status']);
  expect(asked).toContain('check');
  expect(asked).toContain('install');
  expect(writes).toEqual([['update-channel', { channel: 'dev' }]]);
});

test('without the Android host the Devices page leaves updates out', async ({ page }) => {
  await phone(page);
  page.on('dialog', dialog => dialog.dismiss());
  await page.getByText('More', { exact: true }).click();
  await page.getByText('Devices').click();
  await expect(page.getByRole('heading', { name: 'Notifications' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Updates' })).toHaveCount(0);
});
