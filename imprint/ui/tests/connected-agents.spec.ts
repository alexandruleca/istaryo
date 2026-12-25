import { test, expect, type Page, type Route } from '@playwright/test';
import { commands } from './command-catalog';

// Settings → Connected agents lists the clients GET /api/commands reports
// (`istaryo clients --json`) and runs `istaryo connect|disconnect <name>`
// through the queue, one row at a time. The page names no client itself.
type Client = { name: string; label: string; connected: boolean; error?: string; wsl_places?: { name: string; custom?: boolean; unfinished?: boolean }[]; shared_with?: string[] };

const initial = (): Client[] => [
  { name: 'claude-code', label: 'Claude Code', connected: true, wsl_places: [{ name: 'WSL Ubuntu-26.04' }] },
  { name: 'cursor', label: 'Cursor', connected: false },
  { name: 'codex', label: 'Codex', connected: false },
  { name: 'cline', label: 'Cline', connected: false, wsl_places: [{ name: 'WSL Ubuntu-26.04 (bob)', custom: true }] },
  { name: 'copilot', label: 'GitHub Copilot', connected: false, error: 'could not read its settings: permission denied' },
];

type Run = {
  output?: string; exit?: number; gate?: Promise<void>; then?: () => void;
  /** The done event's own fields, or null for a stream that drops without one. */
  done?: { exit_code: number | null; status: string } | null;
  /** The stream fails while the job goes on, as when its log cannot be read. */
  error?: string;
};

const sse = (events: Record<string, unknown>[]) => events.map(e => `data: ${JSON.stringify(e)}\n\n`).join('');

async function mockApi(page: Page, runs: Record<string, Run> = {}) {
  const state = { clients: initial(), posts: [] as { command: string; body: unknown }[], loads: 0, unreadable: false };
  await page.route('**/api/**', route => route.fulfill({ json: {} }));
  await page.route('**/api/ping', route => route.fulfill({ json: { ok: true } }));
  await page.route('**/api/version', route => route.fulfill({ json: { version: 'test' } }));
  await page.route('**/api/workspaces', route => route.fulfill({ json: { active: 'default', workspaces: ['default'] } }));
  await page.route('**/api/fs/roots', route => route.fulfill({ json: { platform: 'Linux', roots: [], wsl: false } }));
  await page.route('**/api/config', route => route.fulfill({ json: { settings: [] } }));
  await page.route('**/api/stream', route => route.fulfill({ status: 204 }));
  await page.route('**/api/commands', route => {
    state.loads++;
    if (state.unreadable) return route.fulfill({ status: 500, json: { error: 'istaryo clients did not answer' } });
    return route.fulfill({ json: { commands, clients: state.clients } });
  });
  await page.route('**/api/commands/*', async route => {
    const command = route.request().url().split('/').pop()!;
    const body = route.request().postDataJSON() as { target: string };
    state.posts.push({ command, body });
    await route.fulfill({ json: { job_id: `${command}-${body.target}`, position: 0 } });
  });
  await page.route('**/api/jobs/*/stream', async (route: Route) => {
    const id = route.request().url().split('/').at(-2)!;
    const run = runs[id] ?? {};
    await run.gate;
    run.then?.();
    await route.fulfill({
      headers: { 'content-type': 'text/event-stream' },
      body: sse([
        ...(run.output ? [{ type: 'output', text: run.output }] : []),
        ...(run.error ? [{ type: 'error', error: run.error }] : run.done === null ? [] : [{ type: 'done', exit_code: run.exit ?? 0, status: (run.exit ?? 0) === 0 ? 'done' : 'failed', ...run.done }]),
      ]),
    });
  });
  return state;
}

const section = (page: Page) => page.locator('#connected-agents');
const row = (page: Page, label: string) => section(page).getByRole('listitem').filter({ hasText: new RegExp(`^${label}`) });

function set(state: { clients: Client[] }, name: string, connected: boolean, error?: string) {
  state.clients = state.clients.map(c => (c.name === name ? { ...c, connected, error } : c));
}

/** Check again, until its answer is in. */
async function checkAgain(page: Page, state: { loads: number }) {
  const loads = state.loads;
  await section(page).getByRole('button', { name: 'Check again' }).click();
  await expect.poll(() => state.loads).toBeGreaterThan(loads);
  await expect(section(page).getByRole('button', { name: 'Check again' })).toBeEnabled();
}

test('lists every agent the CLI reports, with its state, WSL profiles and errors', async ({ page }) => {
  await mockApi(page);
  await page.goto('/settings/#connected-agents');
  await expect(page.getByRole('link', { name: 'Connected agents' })).toBeVisible();
  await expect(section(page)).toContainText('1 of 5 use Istaryo on this computer');
  await expect(section(page).getByRole('listitem')).toHaveCount(5);

  await expect(row(page, 'Claude Code')).toContainText('Connected');
  await expect(row(page, 'Claude Code')).toContainText('Also in WSL Ubuntu-26.04');
  await expect(row(page, 'Claude Code').getByRole('button', { name: 'Disconnect Claude Code' })).toBeVisible();
  await expect(row(page, 'Cursor')).toContainText('Not connected');
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Connect Cursor' })).toBeVisible();
  // Cline has no profile folders in WSL, yet it is registered there.
  await expect(row(page, 'Cline')).toContainText('Connected in WSL Ubuntu-26.04 (bob)');
  await expect(row(page, 'GitHub Copilot')).toContainText('Its state could not be read: could not read its settings: permission denied');
});

test('connecting runs istaryo connect for that agent, shows it working, then its new state', async ({ page }) => {
  let release = () => {};
  const runs: Record<string, Run> = { 'connect-cursor': { output: '\u001b[0;32m[+]\u001b[0m Cursor configured\n', gate: new Promise(r => { release = r; }) } };
  const state = await mockApi(page, runs);
  runs['connect-cursor'].then = () => set(state, 'cursor', true);
  await page.goto('/settings/#connected-agents');

  await row(page, 'Cursor').getByRole('button', { name: 'Connect Cursor' }).click();
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Connecting…' })).toBeDisabled();
  await expect(row(page, 'Cursor')).toHaveAttribute('aria-busy', 'true');
  expect(state.posts).toEqual([{ command: 'connect', body: { target: 'cursor' } }]);

  release();
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' })).toBeVisible();
  await expect(row(page, 'Cursor')).toContainText('Connected');
  await expect(row(page, 'Cursor')).toHaveAttribute('aria-busy', 'false');
  await expect(section(page)).toContainText('2 of 5 use Istaryo');
});

test('disconnecting asks first, names the WSL profiles it leaves, and runs only once confirmed', async ({ page }) => {
  const runs: Record<string, Run> = { 'disconnect-claude-code': { output: '[+] Disconnected Istaryo from Claude Code.\n' } };
  const state = await mockApi(page, runs);
  runs['disconnect-claude-code'].then = () => set(state, 'claude-code', false);
  await page.goto('/settings/#connected-agents');

  await row(page, 'Claude Code').getByRole('button', { name: 'Disconnect Claude Code' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Disconnect Claude Code?' });
  await expect(dialog).toContainText('Memories, the runtime and this dashboard stay');
  await expect(dialog).toContainText('It is removed in WSL Ubuntu-26.04 too. Enroll WSL Ubuntu-26.04 again under WSL profiles.');
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  await expect(dialog).toHaveCount(0);
  expect(state.posts).toEqual([]);

  await row(page, 'Claude Code').getByRole('button', { name: 'Disconnect Claude Code' }).click();
  await dialog.getByRole('button', { name: 'Disconnect' }).click();
  await expect(row(page, 'Claude Code')).toContainText('Not connected');
  await expect(row(page, 'Claude Code').getByRole('button', { name: 'Connect Claude Code' })).toBeVisible();
  expect(state.posts).toEqual([{ command: 'disconnect', body: { target: 'claude-code' } }]);
});

test('a failed connect shows its reason on its own row and leaves the others alone', async ({ page }) => {
  let release = () => {};
  const runs: Record<string, Run> = {
    'connect-cursor': {
      output: '[*] Connecting Cursor\n\u001b[0;31m[x]\u001b[0m Could not write ~/.cursor/mcp.json: permission denied\n',
      exit: 1, gate: new Promise(r => { release = r; }),
    },
    'connect-codex': { output: '[+] Codex configured\n' },
  };
  const state = await mockApi(page, runs);
  runs['connect-codex'].then = () => set(state, 'codex', true);
  await page.goto('/settings/#connected-agents');

  await row(page, 'Cursor').getByRole('button', { name: 'Connect Cursor' }).click();
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Connecting…' })).toBeDisabled();
  // Another row runs while Cursor's run waits.
  await row(page, 'Codex').getByRole('button', { name: 'Connect Codex' }).click();
  await expect(row(page, 'Codex').getByRole('button', { name: 'Disconnect Codex' })).toBeVisible();
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Connecting…' })).toBeDisabled();

  release();
  await expect(row(page, 'Cursor').getByRole('alert')).toHaveText('Could not connect: Could not write ~/.cursor/mcp.json: permission denied');
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Connect Cursor' })).toBeEnabled();
  await expect(row(page, 'Codex').getByRole('alert')).toHaveCount(0);
  await expect(row(page, 'Codex')).toContainText('Connected');
  await expect(row(page, 'Claude Code').getByRole('button', { name: 'Disconnect Claude Code' })).toBeEnabled();
  expect(state.posts).toEqual([
    { command: 'connect', body: { target: 'cursor' } },
    { command: 'connect', body: { target: 'codex' } },
  ]);
});

test('a connect that leaves the agent unconnected says why', async ({ page }) => {
  await mockApi(page, { 'connect-cline': { output: '[!] Cline is not installed on this computer; skipped\n' } });
  await page.goto('/settings/#connected-agents');
  await row(page, 'Cline').getByRole('button', { name: 'Connect Cline' }).click();
  await expect(row(page, 'Cline').getByRole('status')).toHaveText('Still not connected: Cline is not installed on this computer; skipped');
  await expect(row(page, 'Cline').getByRole('button', { name: 'Connect Cline' })).toBeEnabled();
});

// Setup keeps a Codex server the person wrote, including one at an address,
// and says so with a skip; the numbered steps after it are not the reason
// the agent stays unconnected (T-6zc8n).
test('a connect that leaves a user-managed Codex server says why, not the setup instruction', async ({ page }) => {
  const skip = "Leaving the MCP server in ~/.codex/config.toml as you wrote it. For setup to manage it, remove the entry and run setup again (already done)";
  await mockApi(page, {
    'connect-codex': {
      output: [
        '[*] Checking Codex MCP registration...',
        `\u001b[0;32m[-]\u001b[0m ${skip}`,
        '[*] Next steps:',
        "[*]   3. Use 'istaryo ingest <dir>' to index your project directories",
        '',
      ].join('\n'),
    },
  });
  await page.goto('/settings/#connected-agents');
  await row(page, 'Codex').getByRole('button', { name: 'Connect Codex' }).click();
  await expect(row(page, 'Codex').getByRole('status')).toHaveText(`Still not connected: ${skip}`);
  await expect(row(page, 'Codex').getByRole('button', { name: 'Connect Codex' })).toBeEnabled();
});

test('a list that cannot load says why and offers to try again', async ({ page }) => {
  const state = await mockApi(page);
  let fail = true;
  await page.route('**/api/commands', route => {
    state.loads++;
    return fail
      ? route.fulfill({ status: 502, json: { error: 'Could not list clients: istaryo clients failed (exit 1)' } })
      : route.fulfill({ json: { commands, clients: state.clients } });
  });
  await page.goto('/settings/#connected-agents');
  await expect(section(page).getByRole('alert')).toContainText('Connected agents could not be listed');
  fail = false;
  await section(page).getByRole('button', { name: 'Try again' }).click();
  await expect(section(page).getByRole('listitem')).toHaveCount(5);
});

test('an older catalog answer released last cannot undo a newer row', async ({ page }) => {
  const runs: Record<string, Run> = {
    'connect-cline': { output: '[+] Cline configured\n' },
    'connect-grok': { output: '[+] Grok configured\n' },
  };
  const state = await mockApi(page, runs);
  state.clients = [
    { name: 'cline', label: 'Cline', connected: false },
    { name: 'grok', label: 'Grok', connected: false },
  ];
  runs['connect-cline'].then = () => set(state, 'cline', true);
  runs['connect-grok'].then = () => set(state, 'grok', true);

  // Hold the catalog read that follows the first connect — its answer
  // names only that connect — and answer the second one at once.
  let loads = 0;
  let release = () => {};
  let heldAsked = () => {};
  const asked = new Promise<void>((resolve) => { heldAsked = resolve; });
  await page.route('**/api/commands', async (route) => {
    loads++;
    const snapshot = state.clients.map((c) => ({ ...c }));
    if (loads === 2) {
      heldAsked();
      await new Promise<void>((resolve) => { release = resolve; });
    }
    await route.fulfill({ json: { commands, clients: snapshot } });
  });

  await page.goto('/settings/#connected-agents');
  await row(page, 'Cline').getByRole('button', { name: 'Connect Cline' }).click();
  await asked;
  await row(page, 'Grok').getByRole('button', { name: 'Connect Grok' }).click();
  await expect(row(page, 'Grok').getByRole('button', { name: 'Disconnect Grok' })).toBeVisible();
  await expect(row(page, 'Cline')).toContainText('Connecting…');

  // The held answer is the older one: shown last, it must not undo the
  // newer row, and the row that asked for it settles on the list as it is.
  release();
  await expect(row(page, 'Cline').getByRole('button', { name: 'Disconnect Cline' })).toBeVisible();
  await expect(row(page, 'Grok').getByRole('button', { name: 'Disconnect Grok' })).toBeVisible();
  await expect(section(page)).toContainText('2 of 2 use Istaryo on this computer.');
});

test('a run whose stream drops before it says done shows how the job ended', async ({ page }) => {
  await mockApi(page);
  let release = () => {};
  const gate = new Promise<void>((resolve) => { release = resolve; });
  // The stream sends its output and then closes without a done event, as
  // when the connection drops.
  await page.route('**/api/jobs/*/stream', async (route) => {
    await gate;
    await route.fulfill({
      headers: { 'content-type': 'text/event-stream' },
      body: sse([{ type: 'output', text: '[*] Connecting Cline\n[x] Could not write ~/.cline/mcp.json: permission denied\n' }]),
    });
  });
  await page.route('**/api/jobs/connect-cline', route => route.fulfill({
    json: { id: 'connect-cline', command: 'connect', body: { target: 'cline' }, status: 'failed', exit_code: 1, error: 'exit status 1', created_at: 0 },
  }));
  await page.goto('/settings/#connected-agents');
  await row(page, 'Cline').getByRole('button', { name: 'Connect Cline' }).click();
  await expect(row(page, 'Cline')).toContainText('Connecting…');
  await expect(row(page, 'Cline')).toHaveAttribute('aria-busy', 'true');
  release();
  // The row asks the queue how its job ended instead of staying busy.
  await expect(row(page, 'Cline').getByRole('alert')).toHaveText('Could not connect: Could not write ~/.cline/mcp.json: permission denied');
  await expect(row(page, 'Cline').getByRole('button', { name: 'Connect Cline' })).toBeEnabled();
});

/** What GET /api/jobs/<id> answers for one job; `answer` may change between reads. */
async function mockJob(page: Page, id: string, answer: () => { status?: number; json: Record<string, unknown> }) {
  const reads = { count: 0 };
  await page.route(`**/api/jobs/${id}`, route => {
    reads.count++;
    return route.fulfill(answer());
  });
  return reads;
}

for (const [how, job, reason] of [
  ['was cancelled in the queue', { status: 'cancelled', exit_code: null, error: null }, 'The run was cancelled.'],
  ['could not start', { status: 'failed', exit_code: null, error: 'dispatcher: [Errno 13] Permission denied' }, 'dispatcher: [Errno 13] Permission denied'],
  ['failed without a word', { status: 'failed', exit_code: 7, error: null }, 'It ended with exit code 7.'],
] as const) {
  test(`a run that ${how} says so on its row`, async ({ page }) => {
    await mockApi(page, { 'connect-cline': { done: { status: job.status, exit_code: job.exit_code } } });
    await mockJob(page, 'connect-cline', () => ({ json: { id: 'connect-cline', command: 'connect', created_at: 0, ...job } }));
    await page.goto('/settings/#connected-agents');
    await row(page, 'Cline').getByRole('button', { name: 'Connect Cline' }).click();
    await expect(row(page, 'Cline').getByRole('alert')).toHaveText(`Could not connect: ${reason}`);
    await expect(row(page, 'Cline').getByRole('button', { name: 'Connect Cline' })).toBeEnabled();
  });
}

for (const [how, done] of [
  ['ends without an exit code', { status: 'failed', exit_code: null }],
  ['loses its stream', null],
  ['fails without naming a reason', { status: 'failed', exit_code: 1 }],
] as const) {
  test(`a run that ${how} after some progress shows what the queue recorded`, async ({ page }) => {
    await mockApi(page, { 'connect-cursor': { output: '[*] Checking Cursor MCP registration...\n', done } });
    await mockJob(page, 'connect-cursor', () => ({ json: { id: 'connect-cursor', command: 'connect', created_at: 0, status: 'failed', exit_code: null, error: 'api_restart' } }));
    await page.goto('/settings/#connected-agents');
    await row(page, 'Cursor').getByRole('button', { name: 'Connect Cursor' }).click();
    await expect(row(page, 'Cursor').getByRole('alert')).toHaveText('Could not connect: api_restart');
  });
}

/** The stream drops after `seen`; the next one reads the ended job's log from its first line. */
async function dropOnce(page: Page, id: string, seen: string, log: string) {
  let streams = 0;
  await page.route(`**/api/jobs/${id}/stream`, route => {
    const first = ++streams === 1;
    return route.fulfill({
      headers: { 'content-type': 'text/event-stream' },
      body: sse(first ? [{ type: 'output', text: seen }] : [{ type: 'output', text: log }, { type: 'done', exit_code: 1, status: 'failed' }]),
    });
  });
}

for (const [log, reason] of [
  ['[*] Checking Codex AGENTS.md...\n[x] Could not write ~/.codex/AGENTS.md: permission denied\n', 'Could not write ~/.codex/AGENTS.md: permission denied'],
  ['[*] Checking Codex AGENTS.md...\n', 'It ended with exit code 1. Its last message: Checking Codex AGENTS.md...'],
] as const) {
  // The queue records no error for a command that simply failed (T-gd27b).
  test(`a run whose stream drops before its failure is not shown as failing with a line of progress: ${reason}`, async ({ page }) => {
    await mockApi(page);
    await dropOnce(page, 'connect-codex', '[*] Checking Codex AGENTS.md...\n', log);
    await mockJob(page, 'connect-codex', () => ({ json: { id: 'connect-codex', command: 'connect', created_at: 0, status: 'failed', exit_code: 1, error: null } }));
    await page.goto('/settings/#connected-agents');
    await row(page, 'Codex').getByRole('button', { name: 'Connect Codex' }).click();
    await expect(row(page, 'Codex').getByRole('alert')).toHaveText(`Could not connect: ${reason}`);
  });
}

test('a WSL profile whose setup failed is not shown as connected, and what it left can be removed', async ({ page }) => {
  const runs: Record<string, Run> = { 'disconnect-codex': { output: '[+] Disconnected Istaryo from Codex.\n' } };
  const state = await mockApi(page, runs);
  state.clients = [{ name: 'codex', label: 'Codex', connected: false, wsl_places: [{ name: 'WSL Ubuntu-26.04', unfinished: true }] }];
  runs['disconnect-codex'].then = () => { state.clients = [{ name: 'codex', label: 'Codex', connected: false }]; };
  await page.goto('/settings/#connected-agents');
  await expect(section(page)).toContainText('None of them uses Istaryo yet.');
  await expect(row(page, 'Codex')).toContainText('Setup did not finish in WSL Ubuntu-26.04');
  await expect(row(page, 'Codex')).not.toContainText('Connected in');
  await expect(row(page, 'Codex')).not.toContainText('Not connected here');
  await row(page, 'Codex').getByRole('button', { name: 'Disconnect in WSL: Codex' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Disconnect' }).click();
  await expect(row(page, 'Codex')).not.toContainText('Setup did not finish');
});

test('a stream that fails after the job was accepted leaves the outcome to the job', async ({ page }) => {
  const runs: Record<string, Run> = { 'connect-cursor': { output: '[+] Cursor configured\n', error: 'database is locked' } };
  const state = await mockApi(page, runs);
  runs['connect-cursor'].then = () => set(state, 'cursor', true);
  const reads = await mockJob(page, 'connect-cursor', () => ({ json: { id: 'connect-cursor', command: 'connect', created_at: 0, status: 'done', exit_code: 0, error: null } }));
  await page.goto('/settings/#connected-agents');
  await row(page, 'Cursor').getByRole('button', { name: 'Connect Cursor' }).click();
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' })).toBeVisible();
  await expect(row(page, 'Cursor').getByRole('alert')).toHaveCount(0);
  expect(reads.count).toBe(1);
});

test('a refused connect says why at once and clears on the first check that shows the agent connected', async ({ page }) => {
  const state = await mockApi(page);
  await page.route('**/api/commands/connect', route => route.fulfill({ status: 409, json: { error: 'An update is being installed' } }));
  await page.goto('/settings/#connected-agents');
  const cursor = row(page, 'Cursor');
  await cursor.getByRole('button', { name: 'Connect Cursor' }).click();
  await expect(cursor.getByRole('alert')).toContainText('Could not connect: ');
  await expect(cursor.getByRole('alert')).toContainText('An update is being installed');
  await expect(cursor.getByRole('button', { name: 'Connect Cursor' })).toBeEnabled();

  set(state, 'cursor', true);
  await checkAgain(page, state);
  await expect(cursor.getByRole('button', { name: 'Disconnect Cursor' })).toBeVisible();
  await expect(cursor.getByRole('alert')).toHaveCount(0);
});

test('a refused disconnect keeps its reason until the agent is disconnected here and in WSL', async ({ page }) => {
  const state = await mockApi(page);
  await page.route('**/api/commands/disconnect', route => route.fulfill({ status: 409, json: { error: 'An update is being installed' } }));
  await page.goto('/settings/#connected-agents');
  const claude = row(page, 'Claude Code');
  await claude.getByRole('button', { name: 'Disconnect Claude Code' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Disconnect' }).click();
  await expect(claude.getByRole('alert')).toContainText('Could not disconnect: ');

  set(state, 'claude-code', false);
  await checkAgain(page, state);
  await expect(claude).toContainText('Connected in WSL Ubuntu-26.04');
  await expect(claude.getByRole('alert')).toContainText('An update is being installed');

  state.clients = state.clients.map(c => c.name === 'claude-code' ? { ...c, wsl_places: [] } : c);
  await checkAgain(page, state);
  await expect(claude).not.toContainText('Connected in WSL');
  await expect(claude.getByRole('alert')).toHaveCount(0);
});

test('a failed check keeps Disconnect from confirming a stale WSL list', async ({ page }) => {
  const state = await mockApi(page);
  state.clients = [
    { name: 'cursor', label: 'Cursor', connected: true },
    { name: 'cline', label: 'Cline', connected: false, wsl_places: [{ name: 'WSL Ubuntu-26.04 (bob)', custom: true }] },
  ];
  await page.goto('/settings/#connected-agents');
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' })).toBeEnabled();
  await expect(row(page, 'Cline').getByRole('button', { name: 'Disconnect in WSL: Cline' })).toBeEnabled();

  // The last list named no custom profile for Cursor. A failed refresh must
  // not let Disconnect run against that list after one was enrolled.
  state.unreadable = true;
  await section(page).getByRole('button', { name: 'Check again' }).click();
  await expect(section(page)).toContainText('Connected agents could not be checked again');
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' })).toBeDisabled();
  await expect(row(page, 'Cline').getByRole('button', { name: 'Disconnect in WSL: Cline' })).toBeDisabled();
  expect(state.posts).toEqual([]);

  state.clients = [
    { name: 'cursor', label: 'Cursor', connected: true, wsl_places: [{ name: 'WSL Ubuntu-26.04 (custom home)', custom: true }] },
    { name: 'cline', label: 'Cline', connected: false, wsl_places: [{ name: 'WSL Ubuntu-26.04 (bob)', custom: true }] },
  ];
  state.unreadable = false;
  await checkAgain(page, state);
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' })).toBeEnabled();
  await row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Disconnect Cursor?' });
  await expect(dialog).toContainText('It is removed in WSL Ubuntu-26.04 (custom home) too.');
  await expect(dialog).toContainText('run istaryo wsl setup');
  await expect(dialog.getByRole('button', { name: 'Disconnect' })).toBeEnabled();
});

test('an open disconnect cannot confirm after the list could not be checked again', async ({ page }) => {
  const state = await mockApi(page);
  state.clients = [{ name: 'cursor', label: 'Cursor', connected: true }];
  await page.goto('/settings/#connected-agents');
  await row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Disconnect Cursor?' });
  const confirm = dialog.getByRole('button', { name: 'Disconnect' });
  await expect(confirm).toBeEnabled();

  // The dialog covers Check again; a focus revalidation is the read that fails.
  state.unreadable = true;
  const loads = state.loads;
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect.poll(() => state.loads).toBeGreaterThan(loads);
  await expect(section(page)).toContainText('Connected agents could not be checked again');
  await expect(confirm).toBeDisabled();
  expect(state.posts).toEqual([]);

  state.clients = [{ name: 'cursor', label: 'Cursor', connected: true, wsl_places: [{ name: 'WSL Ubuntu-26.04 (custom home)', custom: true }] }];
  state.unreadable = false;
  const again = state.loads;
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect.poll(() => state.loads).toBeGreaterThan(again);
  await expect(section(page)).not.toContainText('Connected agents could not be checked again');
  await expect(dialog).toContainText('It is removed in WSL Ubuntu-26.04 (custom home) too.');
  await expect(dialog).toContainText('run istaryo wsl setup');
  await expect(confirm).toBeEnabled();
});

test('the confirmation follows the list, and waits while it is read', async ({ page }) => {
  const state = await mockApi(page);
  state.clients = [{ name: 'cursor', label: 'Cursor', connected: true }];
  await page.goto('/settings/#connected-agents');
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' })).toBeVisible();
  let release = () => {};
  const hold = () => page.route('**/api/commands', async (route) => {
    await new Promise<void>((resolve) => { release = resolve; });
    await route.fulfill({ json: { commands, clients: state.clients } });
  });
  await hold();
  await section(page).getByRole('button', { name: 'Check again' }).click();
  await row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Disconnect Cursor?' });
  const confirm = dialog.getByRole('button', { name: 'Disconnect' });
  await expect(confirm).toBeDisabled();
  await expect(dialog).not.toContainText('WSL');

  // The read finds a WSL profile that was not there when the dialog opened.
  state.clients = [{ name: 'cursor', label: 'Cursor', connected: true, wsl_places: [{ name: 'WSL Ubuntu-26.04 (custom home)', custom: true }] }];
  release();
  await expect(dialog).toContainText('It is removed in WSL Ubuntu-26.04 (custom home) too.');
  await expect(dialog).toContainText('run istaryo wsl setup');
  await expect(confirm).toBeEnabled();
  await dialog.getByRole('button', { name: 'Cancel' }).click();

  // Disconnected elsewhere while the dialog is open: nothing is left to confirm.
  await section(page).getByRole('button', { name: 'Check again' }).click();
  await row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' }).click();
  state.clients = [{ name: 'cursor', label: 'Cursor', connected: false }];
  release();
  await expect(dialog).toContainText('Cursor is not connected any more.');
  await expect(confirm).toBeDisabled();
  expect(state.posts).toEqual([]);
});

test('a disconnect that leaves a WSL profile behind can be tried again', async ({ page }) => {
  const wsl = [{ name: 'WSL Ubuntu-26.04' }];
  const runs: Record<string, Run> = { 'disconnect-claude-code': { output: '[x] Cleanup incomplete; run istaryo disconnect again after fixing it: WSL Ubuntu-26.04: WSL is not running\n', exit: 1 } };
  const state = await mockApi(page, runs);
  runs['disconnect-claude-code'].then = () => set(state, 'claude-code', false);
  await page.goto('/settings/#connected-agents');
  const claude = row(page, 'Claude Code');
  await claude.getByRole('button', { name: 'Disconnect Claude Code' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Disconnect' }).click();
  await expect(claude).toContainText('Connected in WSL Ubuntu-26.04');
  await expect(claude.getByRole('alert')).toContainText('Could not disconnect: Cleanup incomplete');
  // It can be connected here again, or the rest of the disconnect retried.
  await expect(claude.getByRole('button', { name: 'Connect Claude Code' })).toBeEnabled();
  expect(state.clients.find(c => c.name === 'claude-code')!.wsl_places).toEqual(wsl);

  runs['disconnect-claude-code'] = { output: '[+] Disconnected Istaryo from Claude Code.\n', then: () => {
    state.clients = state.clients.map(c => (c.name === 'claude-code' ? { ...c, wsl_places: undefined } : c));
  } };
  await claude.getByRole('button', { name: 'Disconnect in WSL: Claude Code' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Disconnect Claude Code?' });
  await expect(dialog).toContainText('Claude Code stops using Istaryo in WSL.');
  await expect(dialog).toContainText('It is removed in WSL Ubuntu-26.04. Enroll WSL Ubuntu-26.04 again under WSL profiles.');
  await dialog.getByRole('button', { name: 'Disconnect' }).click();
  await expect(claude.getByRole('button', { name: 'Disconnect in WSL: Claude Code' })).toHaveCount(0);
  await expect(claude).toContainText('Not connected');
  await expect(claude.getByRole('alert')).toHaveCount(0);
  expect(state.posts).toEqual([
    { command: 'disconnect', body: { target: 'claude-code' } }, { command: 'disconnect', body: { target: 'claude-code' } }]);
});

test('a disconnect that ends well but leaves a WSL profile says where', async ({ page }) => {
  const runs: Record<string, Run> = { 'disconnect-claude-code': { output: '[!] WSL did not answer\n' } };
  const state = await mockApi(page, runs);
  runs['disconnect-claude-code'].then = () => set(state, 'claude-code', false);
  await page.goto('/settings/#connected-agents');
  await row(page, 'Claude Code').getByRole('button', { name: 'Disconnect Claude Code' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Disconnect' }).click();
  await expect(row(page, 'Claude Code').getByRole('status')).toHaveText('Still connected in WSL Ubuntu-26.04: WSL did not answer');
});

test("a run's message goes once the list shows what it asked for", async ({ page }) => {
  const runs: Record<string, Run> = {
    'connect-cursor': { output: '[!] Cursor is not installed on this computer; skipped\n' },
    'connect-codex': { output: '[x] Could not write its settings\n', exit: 1 },
  };
  const state = await mockApi(page, runs);
  await page.goto('/settings/#connected-agents');
  await row(page, 'Cursor').getByRole('button', { name: 'Connect Cursor' }).click();
  await expect(row(page, 'Cursor').getByRole('status')).toContainText('Still not connected');
  await row(page, 'Codex').getByRole('button', { name: 'Connect Codex' }).click();
  await expect(row(page, 'Codex').getByRole('alert')).toContainText('Could not write its settings');

  // Both are connected from a terminal meanwhile.
  set(state, 'cursor', true);
  set(state, 'codex', true);
  await section(page).getByRole('button', { name: 'Check again' }).click();
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' })).toBeVisible();
  await expect(row(page, 'Cursor').getByRole('status')).toHaveCount(0);
  await expect(row(page, 'Codex').getByRole('alert')).toHaveCount(0);
});

test('a run that failed although the agent is connected keeps its message', async ({ page }) => {
  const runs: Record<string, Run> = { 'connect-codex': { output: '[x] Could not write its instructions\n', exit: 1 } };
  const state = await mockApi(page, runs);
  runs['connect-codex'].then = () => set(state, 'codex', true);
  await page.goto('/settings/#connected-agents');
  await row(page, 'Codex').getByRole('button', { name: 'Connect Codex' }).click();
  await expect(row(page, 'Codex').getByRole('button', { name: 'Disconnect Codex' })).toBeVisible();
  await expect(row(page, 'Codex').getByRole('alert')).toHaveText('Could not connect: Could not write its instructions');
});

// The list cannot be read right after the run fails, so only the next one
// can say whether the agent is connected all the same (T-rnne0).
for (const [connected, title] of [
  [true, 'a run that failed halfway keeps its message when the list could not be read at once'],
  [false, 'a failure the first readable list confirms goes once the agent is connected'],
] as const) {
  test(title, async ({ page }) => {
    const runs: Record<string, Run> = { 'connect-codex': { output: '[x] Could not write its instructions\n', exit: 1 } };
    const state = await mockApi(page, runs);
    runs['connect-codex'].then = () => { set(state, 'codex', connected); state.unreadable = true; };
    await page.goto('/settings/#connected-agents');
    const codex = row(page, 'Codex');
    const message = 'Could not connect: Could not write its instructions';
    await codex.getByRole('button', { name: 'Connect Codex' }).click();
    await expect(section(page)).toContainText('Connected agents could not be checked again');
    await expect(codex.getByRole('alert')).toHaveText(message);

    state.unreadable = false;
    await checkAgain(page, state);
    await expect(section(page)).not.toContainText('Connected agents could not be checked again');
    await expect(codex.getByRole('button', { name: connected ? 'Disconnect Codex' : 'Connect Codex' })).toBeVisible();
    await expect(codex.getByRole('alert')).toHaveText(message);

    // Connected from a terminal meanwhile, or still.
    set(state, 'codex', true);
    await checkAgain(page, state);
    await expect(codex.getByRole('button', { name: 'Disconnect Codex' })).toBeVisible();
    await expect(codex.getByRole('alert')).toHaveCount(connected ? 1 : 0);
  });
}

// The run ends well, but the list cannot be read, so only the next one says
// whether the agent is connected (T-pegrp).
test('a run that connected nothing says why once the list can be read again', async ({ page }) => {
  const runs: Record<string, Run> = { 'connect-codex': { output: '[!] Codex is not installed on this computer; skipped\n' } };
  const state = await mockApi(page, runs);
  runs['connect-codex'].then = () => { state.unreadable = true; };
  await page.goto('/settings/#connected-agents');
  const codex = row(page, 'Codex');
  await codex.getByRole('button', { name: 'Connect Codex' }).click();
  await expect(section(page)).toContainText('Connected agents could not be checked again');
  await expect(codex.getByRole('button', { name: 'Connect Codex' })).toBeEnabled();
  await expect(codex.getByRole('status')).toHaveCount(0);

  state.unreadable = false;
  await checkAgain(page, state);
  await expect(codex.getByRole('status')).toHaveText('Still not connected: Codex is not installed on this computer; skipped');
});

test('a message the list has overtaken does not come back', async ({ page }) => {
  const runs: Record<string, Run> = { 'connect-codex': { output: '[+] Codex configured\n' }, 'connect-cursor': { output: '[x] Could not write its settings\n', exit: 1 } };
  const state = await mockApi(page, runs);
  runs['connect-codex'].then = () => { set(state, 'codex', true); state.unreadable = true; };
  await page.goto('/settings/#connected-agents');
  await row(page, 'Codex').getByRole('button', { name: 'Connect Codex' }).click();
  await expect(section(page)).toContainText('Connected agents could not be checked again');
  state.unreadable = false;
  await row(page, 'Cursor').getByRole('button', { name: 'Connect Cursor' }).click();
  await expect(row(page, 'Cursor').getByRole('alert')).toHaveText('Could not connect: Could not write its settings');
  set(state, 'cursor', true);
  await checkAgain(page, state);
  await expect(row(page, 'Cursor').getByRole('button', { name: 'Disconnect Cursor' })).toBeVisible();
  await expect(row(page, 'Codex').getByRole('button', { name: 'Disconnect Codex' })).toBeVisible();

  // Both disconnected from a terminal.
  set(state, 'cursor', false);
  set(state, 'codex', false);
  await checkAgain(page, state);
  for (const label of ['Cursor', 'Codex']) {
    await expect(row(page, label).getByRole('button', { name: `Connect ${label}` })).toBeVisible();
    await expect(row(page, label).getByRole('alert')).toHaveCount(0);
    await expect(row(page, label).getByRole('status')).toHaveCount(0);
  }
});

// A client whose settings cannot be read is listed as not connected, which
// says nothing about how the run ended (T-z1jt4).
test('a run that failed halfway keeps its message when the settings could not be read at once', async ({ page }) => {
  const runs: Record<string, Run> = { 'connect-codex': { output: '[x] Could not write its instructions\n', exit: 1 } };
  const state = await mockApi(page, runs);
  runs['connect-codex'].then = () => set(state, 'codex', false, 'config.toml: permission denied');
  await page.goto('/settings/#connected-agents');
  const codex = row(page, 'Codex');
  await codex.getByRole('button', { name: 'Connect Codex' }).click();
  await expect(codex).toContainText('Its state could not be read: config.toml: permission denied');
  await expect(codex.getByRole('alert')).toHaveText('Could not connect: Could not write its instructions');

  set(state, 'codex', true);
  await checkAgain(page, state);
  await expect(codex.getByRole('button', { name: 'Disconnect Codex' })).toBeVisible();
  await expect(codex.getByRole('alert')).toHaveText('Could not connect: Could not write its instructions');
});

test('a disconnect is not taken as done while the settings cannot be read', async ({ page }) => {
  const runs: Record<string, Run> = { 'disconnect-codex': { output: '[x] Could not write config.toml\n', exit: 1 } };
  const state = await mockApi(page, runs);
  set(state, 'codex', true);
  await page.goto('/settings/#connected-agents');
  const codex = row(page, 'Codex');
  await codex.getByRole('button', { name: 'Disconnect Codex' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Disconnect', exact: true }).click();
  const message = 'Could not disconnect: Could not write config.toml';
  await expect(codex.getByRole('alert')).toHaveText(message);

  set(state, 'codex', false, 'config.toml: permission denied');
  await checkAgain(page, state);
  await expect(codex).toContainText('Its state could not be read');
  await expect(codex.getByRole('alert')).toHaveText(message);
});

test('a run cancelled while it ran is not shown as its last output line', async ({ page }) => {
  const cancelled = { status: 'cancelled', exit_code: 143 };
  await mockApi(page, { 'connect-cline': { output: '[*] Connecting Cline\n', done: cancelled } });
  await mockJob(page, 'connect-cline', () => ({ json: { id: 'connect-cline', command: 'connect', created_at: 0, error: 'cancelled by user; ', ...cancelled } }));
  await page.goto('/settings/#connected-agents');
  await row(page, 'Cline').getByRole('button', { name: 'Connect Cline' }).click();
  await expect(row(page, 'Cline').getByRole('alert')).toHaveText('Could not connect: The run was cancelled.');
});

test('a row that cannot read its job says the outcome is unknown, and reads the list again', async ({ page }) => {
  const runs: Record<string, Run> = { 'connect-cline': { output: '[x] Could not write ~/.cline/mcp.json\n', done: null }, 'disconnect-cline': {} };
  const state = await mockApi(page, runs);
  runs['disconnect-cline'].then = () => set(state, 'cline', false);
  const reads = await mockJob(page, 'connect-cline', () => ({ status: 502, json: { error: 'Bad gateway' } }));
  await page.clock.install();
  await page.goto('/settings/#connected-agents');
  await row(page, 'Cline').getByRole('button', { name: 'Connect Cline' }).click();
  // It tries a few times first: the dashboard may be restarting.
  for (let read = 1; read < 5; read++) {
    await expect.poll(() => reads.count).toBe(read);
    await expect(row(page, 'Cline')).toContainText('Connecting…');
    await page.clock.runFor(2000);
  }
  await expect(row(page, 'Cline').getByRole('alert')).toHaveText(
    'Connecting may not have finished: the dashboard lost track of the run. Its last message: Could not write ~/.cline/mcp.json');
  await expect(row(page, 'Cline').getByRole('button', { name: 'Connect Cline' })).toBeEnabled();
  expect(reads.count).toBe(5);
  expect(state.posts).toHaveLength(1);

  // The job was still going and has now written the server entry. It can fail
  // after that, so the message stays, also in the lists that follow (T-1pcay).
  set(state, 'cline', true);
  for (let check = 0; check < 2; check++) {
    await checkAgain(page, state);
    await expect(row(page, 'Cline').getByRole('button', { name: 'Disconnect Cline' })).toBeVisible();
    await expect(row(page, 'Cline').getByRole('alert')).toContainText('Connecting may not have finished');
  }

  // Another run on the row has the last word.
  await row(page, 'Cline').getByRole('button', { name: 'Disconnect Cline' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Disconnect' }).click();
  await expect(row(page, 'Cline').getByRole('button', { name: 'Connect Cline' })).toBeVisible();
  await expect(row(page, 'Cline').getByRole('alert')).toHaveCount(0);
});

// The agent's server entry is written first, so a connected agent does not
// show that the run finished (T-y8h4h).
test('a run nobody saw end keeps its message although the agent is connected', async ({ page }) => {
  const runs: Record<string, Run> = { 'connect-cline': { output: '[x] Could not write its instructions\n', done: null } };
  const state = await mockApi(page, runs);
  runs['connect-cline'].then = () => set(state, 'cline', true);
  const reads = await mockJob(page, 'connect-cline', () => ({ status: 502, json: { error: 'Bad gateway' } }));
  await page.clock.install();
  await page.goto('/settings/#connected-agents');
  await row(page, 'Cline').getByRole('button', { name: 'Connect Cline' }).click();
  for (let read = 1; read < 5; read++) {
    await expect.poll(() => reads.count).toBe(read);
    await page.clock.runFor(2000);
  }
  const message = 'Connecting may not have finished: the dashboard lost track of the run. Its last message: Could not write its instructions';
  await expect(row(page, 'Cline').getByRole('button', { name: 'Disconnect Cline' })).toBeVisible();
  await expect(row(page, 'Cline').getByRole('alert')).toHaveText(message);
  const loads = state.loads;
  await section(page).getByRole('button', { name: 'Check again' }).click();
  await expect.poll(() => state.loads).toBeGreaterThan(loads);
  await expect(row(page, 'Cline').getByRole('alert')).toHaveText(message);
});

test('a row whose job can be read again after a restart shows how it ended', async ({ page }) => {
  await mockApi(page, { 'connect-cline': { done: null } });
  const reads = await mockJob(page, 'connect-cline', () => reads.count < 3
    ? { status: 502, json: { error: 'Bad gateway' } }
    : { json: { id: 'connect-cline', command: 'connect', created_at: 0, status: 'failed', exit_code: null, error: 'api_restart' } });
  await page.clock.install();
  await page.goto('/settings/#connected-agents');
  await row(page, 'Cline').getByRole('button', { name: 'Connect Cline' }).click();
  for (let read = 1; read < 3; read++) {
    await expect.poll(() => reads.count).toBe(read);
    await page.clock.runFor(2000);
  }
  await expect(row(page, 'Cline').getByRole('alert')).toHaveText('Could not connect: api_restart');
});

test("a second row's run does not swallow the first one's outcome", async ({ page }) => {
  const runs: Record<string, Run> = {
    'connect-cline': { output: '[!] Cline is not installed on this computer; skipped\n' },
    'connect-codex': { output: '[+] Codex configured\n' },
  };
  const state = await mockApi(page, runs);
  runs['connect-codex'].then = () => set(state, 'codex', true);
  // Hold the read that follows Cline's run until Codex's has been answered.
  let loads = 0;
  let release = () => {};
  let heldAsked = () => {};
  const asked = new Promise<void>((resolve) => { heldAsked = resolve; });
  await page.route('**/api/commands', async (route) => {
    loads++;
    const clients = state.clients.map((c) => ({ ...c }));
    if (loads === 2) {
      heldAsked();
      await new Promise<void>((resolve) => { release = resolve; });
    }
    await route.fulfill({ json: { commands, clients } });
  });
  await page.goto('/settings/#connected-agents');
  await row(page, 'Cline').getByRole('button', { name: 'Connect Cline' }).click();
  await asked;
  await row(page, 'Codex').getByRole('button', { name: 'Connect Codex' }).click();
  await expect(row(page, 'Codex').getByRole('button', { name: 'Disconnect Codex' })).toBeVisible();
  release();
  await expect(row(page, 'Cline').getByRole('status')).toHaveText('Still not connected: Cline is not installed on this computer; skipped');
  await expect(row(page, 'Codex').getByRole('button', { name: 'Disconnect Codex' })).toBeVisible();
});

test('disconnecting names the connected clients that share its settings', async ({ page }) => {
  const state = await mockApi(page);
  state.clients = [
    { name: 'codex', label: 'Codex', connected: true, shared_with: ['chatgpt-desktop'] },
    { name: 'chatgpt-desktop', label: 'ChatGPT Desktop', connected: true, shared_with: ['codex'] },
  ];
  await page.goto('/settings/#connected-agents');

  await row(page, 'ChatGPT Desktop').getByRole('button', { name: 'Disconnect ChatGPT Desktop' }).click();
  await expect(page.getByRole('alertdialog', { name: 'Disconnect ChatGPT Desktop?' }))
    .toContainText('Disconnecting also removes the settings Codex is connected through, so it stops using Istaryo too.');
  await page.getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByRole('alertdialog')).toHaveCount(0);

  // The other direction names ChatGPT Desktop too.
  await row(page, 'Codex').getByRole('button', { name: 'Disconnect Codex' }).click();
  await expect(page.getByRole('alertdialog', { name: 'Disconnect Codex?' }))
    .toContainText('Disconnecting also removes the settings ChatGPT Desktop is connected through, so it stops using Istaryo too.');
  await page.getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByRole('alertdialog')).toHaveCount(0);

  // A client that shares the settings but is not connected is not named.
  set(state, 'chatgpt-desktop', false);
  await section(page).getByRole('button', { name: 'Check again' }).click();
  await row(page, 'Codex').getByRole('button', { name: 'Disconnect Codex' }).click();
  await expect(page.getByRole('alertdialog', { name: 'Disconnect Codex?' })).not.toContainText('ChatGPT Desktop');
});

test('the disconnect dialog sends a WSL profile for another user or home to the CLI', async ({ page }) => {
  const state = await mockApi(page);
  state.clients = [
    { name: 'claude-code', label: 'Claude Code', connected: true, wsl_places: [{ name: 'WSL Ubuntu-26.04' }, { name: 'WSL Debian (bob)', custom: true }] },
    { name: 'cline', label: 'Cline', connected: true, wsl_places: [{ name: 'WSL Ubuntu-26.04 (custom home)', custom: true }, { name: 'WSL Debian (bob)', custom: true }] },
  ];
  await page.goto('/settings/#connected-agents');

  // A default profile goes to the WSL profiles screen; another user's or
  // home's does not, and the dialog says how to enroll it again instead.
  await row(page, 'Claude Code').getByRole('button', { name: 'Disconnect Claude Code' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Disconnect Claude Code?' });
  await expect(dialog).toContainText('It is removed in WSL Ubuntu-26.04, WSL Debian (bob) too.');
  await expect(dialog).toContainText('Enroll WSL Ubuntu-26.04 again under WSL profiles.');
  await expect(dialog).toContainText('To bring back WSL Debian (bob), run istaryo wsl setup with the same distribution, user and home options as before; the WSL profiles screen cannot do it.');
  await page.getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByRole('alertdialog')).toHaveCount(0);

  await row(page, 'Cline').getByRole('button', { name: 'Disconnect Cline' }).click();
  const clineDialog = page.getByRole('alertdialog', { name: 'Disconnect Cline?' });
  await expect(clineDialog).toContainText('It is removed in WSL Ubuntu-26.04 (custom home), WSL Debian (bob) too.');
  await expect(clineDialog).toContainText('To bring back WSL Ubuntu-26.04 (custom home), WSL Debian (bob), run istaryo wsl setup');
  await expect(clineDialog).not.toContainText('again under WSL profiles.');
});

test('the summary counts this computer, not the WSL profiles', async ({ page }) => {
  const state = await mockApi(page);
  state.clients = [
    { name: 'cline', label: 'Cline', connected: false, wsl_places: [{ name: 'WSL Ubuntu-26.04' }, { name: 'WSL Debian (bob)', custom: true }] },
    { name: 'cursor', label: 'Cursor', connected: false },
  ];
  await page.goto('/settings/#connected-agents');
  await expect(section(page)).toContainText('None of them uses Istaryo on this computer, though some are connected in WSL.');
});
