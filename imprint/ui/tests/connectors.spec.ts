import { test, expect, type Page } from '@playwright/test';
import { base } from './ui-fixtures';

// Connectors (imprint/connectors): services the person signs in to in their
// browser, which agents then read through Istaryo.

type Row = Record<string, unknown> & { id: string; name: string };
const row = (rest: Partial<Row>): Row => ({
  id: 'gmail', name: 'Gmail', kind: 'gmail', url: 'https://gmailmcp.googleapis.com/mcp/v1self', reads: 'Search and read your mail', scopes: ['mail.readonly'],
  offered: [], granted: [], open: false, ready: false, kept_in: '', signed_in_at: null, problem: '', waiting: false, error: '', ...rest,
});
const SERVICES = [
  { id: 'gmail', title: 'Gmail', reads: 'Search and read your mail' },
  { id: 'google-calendar', title: 'Google Calendar', reads: 'Read your calendars' },
  { id: 'server', title: 'MCP server', reads: 'What the server marks as reading' },
];

/** The routes of connectors_api.py. `finish` is the browser coming back from the sign-in page. */
async function connectors(page: Page, { rows = [] as Row[], google = false, confirmed = true } = {}) {
  let client = google ? '123.apps.googleusercontent.com' : '';
  const requests: { method: string; path: string; body: Record<string, unknown> | null }[] = [];
  const change = (id: string, rest: Partial<Row>) => { rows = rows.map(found => (found.id === id ? { ...found, ...rest } : found)); };
  await page.context().route('https://id.example/**', route => route.fulfill({ contentType: 'text/html', body: '<h1>Allow Istaryo?</h1>' }));
  await page.route('**/api/connectors**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace('/api/connectors', '');
    const body = request.postData() ? request.postDataJSON() : null;
    const method = request.method();
    if (method !== 'GET') requests.push({ method, path, body });
    const id = path.split('/')[1];
    let more: Record<string, unknown> = {};
    if (method === 'PUT') client = body.client_id;
    if (method === 'POST' && !path) {
      if (body.url === 'http://notes.example/mcp') return route.fulfill({ status: 400, json: { error: 'The address must start with https://' } });
      const added = body.kind === 'server' ? row({ id: 'notes', name: body.name, kind: 'server', url: body.url, scopes: ['notes:read'], offered: ['notes:read', 'notes:write'] })
        : row({ id: body.kind, kind: body.kind, name: SERVICES.find(service => service.id === body.kind)!.title });
      rows = [...rows, added];
      more = { id: added.id };
    }
    if (path.endsWith('/sign-in')) {
      change(id, { waiting: method === 'POST', error: '' });
      if (method === 'POST') return route.fulfill({ json: { url: 'https://id.example/authorize?state=x' } });
    }
    if (path.endsWith('/sign-out')) { change(id, { ready: false }); more = { confirmed }; }
    if (method === 'DELETE' && !path.endsWith('/sign-in')) { rows = rows.filter(found => found.id !== id); more = { confirmed }; }
    await route.fulfill({ json: { connectors: rows, services: SERVICES, google: { client_id: client, ready: !!client }, ...more } });
  });
  return { requests, finish: (id: string, rest: Partial<Row>) => change(id, { waiting: false, ...rest }) };
}

test('Gmail is set up with the person’s own Google client, signed in to in the browser and connected', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  const { requests, finish } = await connectors(page);
  await page.goto('/connectors/');
  await expect(page.getByText('No connectors yet')).toBeVisible();
  await page.getByRole('button', { name: 'Add a connector' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('link', { name: /Google's setup for personal use/ })).toHaveAttribute('href', /^https:\/\/console\.cloud\.google\.com\/auth\/overview\/personal\?.*clientType=desktop&isAgent=true$/);
  await dialog.getByLabel('Client ID').fill('123.apps.googleusercontent.com');
  await dialog.getByLabel('Client secret').fill('GOCSPX-typed');
  await dialog.getByRole('button', { name: 'Continue' }).click();
  await expect(dialog.getByRole('heading', { name: 'Sign in to Gmail' })).toBeVisible();
  const opened = page.waitForEvent('popup');
  await dialog.getByRole('button', { name: 'Open the sign-in page' }).click();
  await expect((await opened).getByRole('heading', { name: 'Allow Istaryo?' })).toBeVisible();
  await expect(dialog.getByRole('status')).toContainText('Waiting for you to sign in');
  await expect(dialog.getByRole('link', { name: 'Open it here' })).toHaveAttribute('href', 'https://id.example/authorize?state=x');
  finish('gmail', { ready: true });
  await expect(dialog).toBeHidden();
  await expect(page.getByRole('list', { name: 'Connectors' }).getByRole('listitem')).toContainText(['Connected']);
  expect(requests).toEqual([
    { method: 'PUT', path: '/google', body: { client_id: '123.apps.googleusercontent.com', client_secret: 'GOCSPX-typed' } },
    { method: 'POST', path: '', body: { kind: 'gmail' } },
    { method: 'POST', path: '/gmail/sign-in', body: {} },
  ]);
  await expect(page.locator('body')).not.toContainText('GOCSPX-typed');
  // The client is there now, so Google Calendar needs none of it, and Gmail is not offered twice.
  await page.getByRole('button', { name: 'Add a connector' }).click();
  await expect(dialog.getByRole('combobox', { name: 'Service' })).toHaveText('Google Calendar');
  await expect(dialog.getByLabel('Client secret')).toHaveCount(0);
});

test('a server is added by its address and asked only for the chosen permissions', async ({ page }) => {
  await base(page, { mode: 'advanced', tutorials: false });
  const { requests, finish } = await connectors(page, { google: true });
  await page.goto('/connectors/');
  await page.getByRole('button', { name: 'Add a connector' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('combobox', { name: 'Service' }).click();
  await page.getByRole('option', { name: 'MCP server' }).click();
  await dialog.getByLabel('Name').fill('Notes');
  await dialog.getByLabel('Address').fill('http://notes.example/mcp');
  await dialog.getByRole('button', { name: 'Continue' }).click();
  await expect(dialog.getByRole('alert')).toHaveText('The address must start with https://');
  await dialog.getByLabel('Address').fill('https://notes.example/mcp');
  await dialog.getByRole('button', { name: 'Continue' }).click();
  await expect(dialog.getByRole('checkbox', { name: 'notes:read' })).toBeChecked();
  await expect(dialog.getByRole('checkbox', { name: 'notes:write' })).not.toBeChecked();
  const start = dialog.getByRole('button', { name: 'Open the sign-in page' });
  await dialog.getByRole('checkbox', { name: 'notes:read' }).click();
  await expect(start).toBeDisabled();
  await dialog.getByRole('checkbox', { name: 'notes:read' }).click();
  await start.click();
  await expect(dialog.getByRole('status')).toBeVisible();
  finish('notes', { error: 'Notes was not connected: the sign-in was declined' });
  await expect(dialog.getByRole('alert')).toHaveText('Notes was not connected: the sign-in was declined');
  await dialog.getByRole('button', { name: 'Try again' }).click();
  await expect(dialog.getByRole('status')).toBeVisible();
  finish('notes', { ready: true, granted: ['notes:read'] });
  await expect(dialog).toBeHidden();
  await expect(page.getByRole('listitem').filter({ hasText: 'https://notes.example/mcp' })).toContainText('Allowed: notes:read');
  expect(requests.filter(request => request.path === '/notes/sign-in').map(request => request.body)).toEqual([{ scopes: ['notes:read'] }, { scopes: ['notes:read'] }]);
});

test('leaving a sign-in stops waiting for it, and one that ended says so', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  const { requests } = await connectors(page, { google: true, rows: [row({ problem: 'The sign-in ended' })] });
  await page.goto('/connectors/');
  await expect(page.getByRole('listitem').filter({ hasText: 'Gmail' })).toContainText('The sign-in ended. Agents cannot read it until you sign in again.');
  await page.getByRole('button', { name: 'Sign in to Gmail' }).click();
  await page.getByRole('button', { name: 'Open the sign-in page' }).click();
  await page.getByRole('button', { name: 'Stop waiting' }).click();
  await expect(page.getByRole('dialog')).toBeHidden();
  await expect.poll(() => requests.at(-1)).toEqual({ method: 'DELETE', path: '/gmail/sign-in', body: null });
});

test('signing out and removing are confirmed, and say when the service did not', async ({ page }) => {
  await base(page, { mode: 'simple', tutorials: false });
  const { requests } = await connectors(page, { google: true, confirmed: false, rows: [row({ ready: true })] });
  await page.goto('/connectors/');
  await page.getByRole('button', { name: 'Sign out of Gmail' }).click();
  const dialog = page.getByRole('alertdialog');
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  expect(requests).toEqual([]);
  await page.getByRole('button', { name: 'Sign out of Gmail' }).click();
  await dialog.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByText('Google may still list Istaryo')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sign in to Gmail' })).toBeVisible();
  await page.getByRole('button', { name: 'Remove Gmail' }).click();
  await dialog.getByRole('button', { name: 'Remove' }).click();
  await expect(page.getByText('No connectors yet')).toBeVisible();
  expect(requests.map(request => `${request.method} ${request.path}`)).toEqual(['POST /gmail/sign-out', 'DELETE /gmail']);
});

test('the page fits a phone', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await base(page, { mode: 'simple', tutorials: false });
  await connectors(page, { rows: [row({ ready: true }), row({ id: 'notes', name: 'A server with quite a long name of its own', kind: 'server', ready: true, url: 'https://a-long-host-name.example.org/some/longer/path/mcp', granted: ['notes:read', 'calendar.events.freebusy:read'] })] });
  await page.goto('/connectors/');
  await expect(page.getByRole('listitem').filter({ hasText: 'A server with' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});
