import { test, expect, type Page, type Route } from '@playwright/test';
import { commands } from './command-catalog';

// Settings → Connected agents lists the clients GET /api/commands reports
// (`istaryo clients --json`) and runs `istaryo connect|disconnect <name>`
// through the queue, one row at a time. The page names no client itself.
type Client = { name: string; label: string; connected: boolean; error?: string; wsl_places?: string[] };

const initial = (): Client[] => [
  { name: 'claude-code', label: 'Claude Code', connected: true, wsl_places: ['WSL Ubuntu-26.04'] },
  { name: 'cursor', label: 'Cursor', connected: false },
  { name: 'codex', label: 'Codex', connected: false },
  { name: 'cline', label: 'Cline', connected: false, wsl_places: ['WSL Ubuntu-26.04 (bob)'] },
  { name: 'copilot', label: 'GitHub Copilot', connected: false, error: 'could not read its settings: permission denied' },
];

type Run = { output?: string; exit?: number; gate?: Promise<void>; then?: () => void };

const sse = (events: Record<string, unknown>[]) => events.map(e => `data: ${JSON.stringify(e)}\n\n`).join('');

async function mockApi(page: Page, runs: Record<string, Run> = {}) {
  const state = { clients: initial(), posts: [] as { command: string; body: unknown }[], loads: 0 };
  await page.route('**/api/**', route => route.fulfill({ json: {} }));
  await page.route('**/api/ping', route => route.fulfill({ json: { ok: true } }));
  await page.route('**/api/version', route => route.fulfill({ json: { version: 'test' } }));
  await page.route('**/api/workspaces', route => route.fulfill({ json: { active: 'default', workspaces: ['default'] } }));
  await page.route('**/api/fs/roots', route => route.fulfill({ json: { platform: 'Linux', roots: [], wsl: false } }));
  await page.route('**/api/config', route => route.fulfill({ json: { settings: [] } }));
  await page.route('**/api/stream', route => route.fulfill({ status: 204 }));
  await page.route('**/api/commands', route => {
    state.loads++;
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
        { type: 'done', exit_code: run.exit ?? 0, status: (run.exit ?? 0) === 0 ? 'done' : 'failed' },
      ]),
    });
  });
  return state;
}

const section = (page: Page) => page.locator('#connected-agents');
const row = (page: Page, label: string) => section(page).getByRole('listitem').filter({ hasText: new RegExp(`^${label}`) });

function set(state: { clients: Client[] }, name: string, connected: boolean) {
  state.clients = state.clients.map(c => (c.name === name ? { ...c, connected } : c));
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
  await expect(dialog).toContainText('It is removed in WSL Ubuntu-26.04 too; enroll it there again under WSL profiles.');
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
